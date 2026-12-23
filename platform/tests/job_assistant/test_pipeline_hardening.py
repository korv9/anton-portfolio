"""Hardening tests for pipeline orchestration, dq_gate row counts, bronze/gold resilience, and R2 CAS retries."""
from __future__ import annotations

import argparse
import io
import json
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from botocore.exceptions import ClientError

from bronze.job_assistant import ads, annual_reports, ats
from gold.job_assistant import organisations, signals
from helpers.publish import release
from helpers.storage import rawstore
from helpers.validation import dq_gate
from orchestration import pipeline

ROOT = Path(__file__).resolve().parents[3]


def _make_args(**overrides):
    defaults = {
        "all": False,
        "subjects": ["s"],
        "named": ["s"],
        "only": "ingest,dbt,export",
        "full_refresh": False,
        "dry_run": False,
        "results": None,
        "ingest_results": None,
    }
    defaults.update(overrides)
    return argparse.Namespace(**defaults)


def test_critical_ingest_failure_fails_loud_and_blocks_downstream(monkeypatch, capsys):
    calls = []

    def fake_run(argv, cwd=None, env=None, timeout=None):
        calls.append(argv)
        return SimpleNamespace(returncode=1 if "ads.py" in argv[-1] else 0)

    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    monkeypatch.setattr(pipeline.rawstore, "mismatched", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline.ingest_status, "record", lambda *a, **kw: None)
    monkeypatch.setattr(pipeline, "tests_passed", lambda target: True)
    monkeypatch.setattr(pipeline, "built", lambda target: Path(f"unused/{target}/built"))
    monkeypatch.setattr(pipeline, "mark_built", lambda target: None)
    monkeypatch.setattr(pipeline.pipeline_quality, "record_dq", lambda *a, **kw: None)

    config = {
        "subjects": {
            "s": {
                "group": "g",
                "steps": [
                    {"ingest": "python platform/bronze/job_assistant/ads.py"},
                    {"ingest": "python platform/bronze/job_assistant/varsel.py", "optional": True},
                    {"dbt": {"select": ["tag:job_assistant"]}},
                    {"export": "python platform/gold/job_assistant/export.py"},
                ],
            },
            "downstream": {
                "needs": ["s"],
                "steps": [{"dbt": {"select": ["tag:downstream"]}}],
            },
        },
        "groups": {"g": {"publish": ["python publish.py"]}},
    }

    code = pipeline.command_run(_make_args(subjects=["s", "downstream"], named=["s", "downstream"]), config)
    assert code == 1
    assert len(calls) == 1 and "ads.py" in calls[0][-1]
    out = capsys.readouterr().out
    assert "Failed:" in out and "s:" in out and "downstream: needs s" in out


def test_optional_ingest_failure_warns_records_stale_and_continues(monkeypatch, tmp_path, capsys):
    calls = []

    def fake_run(argv, cwd=None, env=None, timeout=None):
        calls.append("dbt" if "dbt.cli.main" in argv else Path(argv[-1]).name)
        return SimpleNamespace(returncode=1 if "varsel.py" in argv[-1] else 0)

    recorded_status = []
    monkeypatch.setattr(pipeline, "PLATFORM", tmp_path)
    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    monkeypatch.setattr(pipeline.rawstore, "mismatched", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline.ingest_status, "record", lambda name, subj, started, err, warnings: recorded_status.append((name, err, warnings)))
    monkeypatch.setattr(pipeline, "tests_passed", lambda target: True)
    monkeypatch.setattr(pipeline.pipeline_quality, "record_dq", lambda *a, **kw: None)

    config = {
        "subjects": {
            "s": {
                "steps": [
                    {"ingest": "python platform/bronze/job_assistant/ads.py"},
                    {"ingest": "python platform/bronze/job_assistant/varsel.py", "optional": True},
                    {"ingest": "python platform/silver/job_assistant/names.py"},
                    {"dbt": {"select": ["tag:job_assistant"]}},
                    {"export": "python platform/gold/job_assistant/export.py"},
                ],
            }
        },
        "groups": {},
    }

    code = pipeline.command_run(_make_args(), config)
    assert code == 0
    assert calls == ["ads.py", "varsel.py", "names.py", "dbt", "export.py"]
    assert recorded_status[0][:2] == ("s", None) and "varsel.py" in recorded_status[0][2][0]
    out = capsys.readouterr().out
    assert "::warning::s: optional ingest failed; continuing" in out
    assert "Completed with optional failures." in out


def test_optional_then_critical_ingest_failure_still_fails(monkeypatch, tmp_path):
    calls = []

    def fake_run(argv, cwd=None, env=None, timeout=None):
        calls.append(Path(argv[-1]).name)
        return SimpleNamespace(returncode=1 if Path(argv[-1]).name in ("varsel.py", "names.py") else 0)

    monkeypatch.setattr(pipeline, "PLATFORM", tmp_path)
    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    monkeypatch.setattr(pipeline.rawstore, "mismatched", lambda *a, **kw: [])
    monkeypatch.setattr(pipeline.ingest_status, "record", lambda *a, **kw: None)

    config = {
        "subjects": {
            "s": {
                "steps": [
                    {"ingest": "python platform/bronze/job_assistant/varsel.py", "optional": True},
                    {"ingest": "python platform/silver/job_assistant/names.py"},
                    {"dbt": {"select": ["tag:job_assistant"]}},
                ],
            }
        },
        "groups": {},
    }

    assert pipeline.command_run(_make_args(), config) == 1
    assert calls == ["varsel.py", "names.py"]


def test_pipeline_yml_job_assistant_steps_and_no_duplicate_checks():
    config = yaml.safe_load((ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8"))
    delivery = json.loads((ROOT / "platform/configs/delivery/job-assistant.json").read_text(encoding="utf-8"))

    publish_cmds = config["groups"]["job-assistant"]["publish"]
    assert not any("--check" in cmd for cmd in publish_cmds)
    assert len(publish_cmds) == 1 and "helpers.publish.release publish" in publish_cmds[0]
    assert len(delivery["checks"]) == 5

    core = config["subjects"]["job_assistant"]
    steps = [s for s in core["steps"] if "ingest" in s]
    assert [s["ingest"].split("/")[-1] for s in steps] == [
        "ads.py --stream-only", "ads.py --reconcile-only", "names.py"]
    assert [bool(s.get("optional")) for s in steps] == [False, True, False]
    assert core["ingest_timeout"] == 16 and steps[1]["reserve_seconds"] >= 240
    secondary = config["subjects"]["job_enrichment"]
    assert "group" not in secondary and secondary["lane"] == core["lane"]
    assert all(s["optional"] and s["timeout_seconds"] > 0 for s in secondary["steps"])
    assert any("annual_reports.py" in s["ingest"] for s in secondary["steps"])
    # Bolagsverket's bulk host can be paused as one: exactly its two readers share the switch.
    assert [s["ingest"].split("/")[-1].split()[0] for s in secondary["steps"]
            if s.get("when_env") == "BOLAGSVERKET_BULK_ENABLED"] == ["register.py", "annual_reports.py"]
    # The shadow model has a switch of its own.
    assert [s["ingest"].split("/")[-1].split()[0] for s in secondary["steps"]
            if s.get("when_env") == "SENIORITY_SHADOW_ENABLED"] == ["seniority_shadow.py"]
    workflow = (ROOT / ".github/workflows/data-subject.yml").read_text(encoding="utf-8")
    assert "vars.SENIORITY_SHADOW_ENABLED == 'true' && 'true' || ''" in workflow


def test_dq_gate_catches_row_drops_for_dict_keyed_job_assistant_files(monkeypatch):
    spec = json.loads((ROOT / "platform/configs/delivery/job-assistant.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(dq_gate, "dq", lambda group: {"status": "pass", "subjects": {}})

    def encode(obj) -> bytes:
        return json.dumps(obj).encode("utf-8")

    payloads = {
        "job-assistant/status.json": encode({"fetched_until": datetime.now(UTC).isoformat()}),
        "job-assistant/ads.json": encode({"ads": [{"id": str(i)} for i in range(200)]}),
        "job-assistant/links.json": encode({"ads": [{"link_id": str(i)} for i in range(150)]}),
        "job-assistant/employers.json": encode({"employers": {f"55600000{i:02d}": {} for i in range(120)}}),
        "job-assistant/organisations.json": encode({"organisations": {f"55600000{i:02d}": {} for i in range(180)}}),
        "job-assistant/texts-remaining.json": encode({"texts": {str(i): {} for i in range(200)}}),
        "job-assistant/time-to-close.json": encode({"rows": [{"occupation": "all"} for _ in range(10)]}),
        "job-assistant/signals.json": encode({"gate": {"passed": False}, "employers": {}}),
    }
    active_rows = {
        "job-assistant/ads.json": 200,
        "job-assistant/links.json": 150,
        "job-assistant/employers.json": 120,
        "job-assistant/organisations.json": 180,
        "job-assistant/texts-remaining.json": 200,
        "job-assistant/time-to-close.json": 10,
    }

    _, counts = dq_gate.gate("job-assistant", payloads, active_rows, spec["count_rows"])
    assert counts["rows"] == {
        "job-assistant/ads.json": 200,
        "job-assistant/links.json": 150,
        "job-assistant/employers.json": 120,
        "job-assistant/organisations.json": 180,
        "job-assistant/texts-remaining.json": 200,
        "job-assistant/time-to-close.json": 10,
    }

    dropped_variants = [
        ("job-assistant/ads.json", encode({"ads": [{"id": str(i)} for i in range(100)]})),
        ("job-assistant/links.json", encode({"ads": [{"link_id": str(i)} for i in range(50)]})),
        ("job-assistant/employers.json", encode({"employers": {f"55600000{i:02d}": {} for i in range(50)}})),
        ("job-assistant/organisations.json", encode({"organisations": {f"55600000{i:02d}": {} for i in range(50)}})),
        ("job-assistant/texts-remaining.json", encode({"texts": {str(i): {} for i in range(50)}})),
        ("job-assistant/time-to-close.json", encode({"rows": [{"occupation": "all"} for _ in range(5)]})),
    ]
    for path, bad_payload in dropped_variants:
        broken = {**payloads, path: bad_payload}
        with pytest.raises(ValueError, match=path):
            dq_gate.gate("job-assistant", broken, active_rows, spec["count_rows"])

    # Automatic detection without count_rows and list-style count_rows also work, as do nested jobs-analysis specs.
    auto = dq_gate.reconcile(payloads)
    assert auto["rows"]["job-assistant/ads.json"] == 200
    assert auto["rows"]["job-assistant/employers.json"] == 120
    assert auto["rows"]["job-assistant/organisations.json"] == 180
    assert "job-assistant/signals.json" not in auto["rows"]

    list_spec = dq_gate.reconcile(payloads, [{"path": "job-assistant/ads.json", "key": "ads"}, "job-assistant/time-to-close.json"])
    assert list_spec["rows"]["job-assistant/ads.json"] == 200
    assert list_spec["rows"]["job-assistant/time-to-close.json"] == 10

    analysis = dq_gate.reconcile(
        {
            "jobs/rising-terms.json": encode({"rows": [{"rising": [1, 2], "falling": [3]}]}),
            "jobs/employer-top.json": encode({"rows": [{"employers": [1, 2, 3]}]}),
        },
        {"jobs/rising-terms.json": ["rising", "falling"], "jobs/employer-top.json": ["employers"]},
    )
    assert analysis["rows"] == {"jobs/rising-terms.json": 3, "jobs/employer-top.json": 3}


def test_ads_bootstrap_splits_day_over_2000_ads(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ads, "BOOTSTRAP_DAYS", 1)
    monkeypatch.setattr(ads, "pause", lambda _s: None)

    all_ads = [
        {"id": f"ad-{i}", "published": f"2026-12-04T{(i * 24) // 2500:02d}:{(i * 60 // 2500) % 60:02d}:00"}
        for i in range(2500)
    ]

    class FakeHttp:
        def get(self, url, params, timeout):
            lo = params["published-after"]
            hi = params["published-before"]
            in_window = [a for a in all_ads if lo <= a["published"] < hi]
            offset = params["offset"]
            limit = params["limit"]
            body = json.dumps({"total": {"value": len(in_window)}, "hits": in_window[offset:offset + limit]}).encode()
            return SimpleNamespace(content=body, raise_for_status=lambda: None, json=lambda: json.loads(body))

    got = ads.bootstrap(FakeHttp(), datetime(2026, 12, 5, 0, 0, 0))
    assert len(got) == 2500
    assert {a["id"] for a in got} == {a["id"] for a in all_ads}


def test_ats_partial_outage_guard_refuses_sparse_day(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ats.rawstore, "RAW", tmp_path)
    found = {
        ("lever", f"company-{i:02d}"): {"organisation_number": f"55600000{i:02d}", "employer": f"Co {i}", "sources": ["store"]}
        for i in range(10)
    }
    monkeypatch.setattr(ats, "found_boards", lambda *a: found)
    monkeypatch.setattr(ats, "load_ads", lambda _p: {})

    def answer(ok: bool):
        status = 200 if ok else 500
        body = json.dumps([{"text": "Data Engineer", "country": "SE", "categories": {"location": "Stockholm"},
                            "createdAt": 1700000000000, "hostedUrl": "https://jobs.lever.co/x/1"}]).encode()
        return SimpleNamespace(
            content=body, status_code=status, headers={},
            raise_for_status=(lambda: None) if ok else (lambda: (_ for _ in ()).throw(RuntimeError("HTTP 500"))),
        )

    class SequenceHttp:
        def __init__(self, answers):
            self.answers = list(answers)

        def get(self, url, timeout=60):
            return self.answers.pop(0)

    # 4/10 ok (<50%): refuses to write day snapshot
    with pytest.raises(RuntimeError, match="partial ATS outage"):
        ats.run(SequenceHttp([answer(i < 4) for i in range(10)]), day="2026-12-04")
    assert not (tmp_path / "job_ats/boards/2026-12-04.jsonl.gz").exists()
    assert not (tmp_path / "job_ats/positions/2026-12-04.jsonl.gz").exists()

    # 5/10 ok (50%): succeeds and writes snapshot
    got = ats.run(SequenceHttp([answer(i < 5) for i in range(10)]), day="2026-12-04")
    assert got["boards"] == 10 and got["failed"] == 5 and got["positions"] == 5
    assert (tmp_path / "job_ats/positions/2026-12-04.jsonl.gz").exists()


def test_annual_reports_skips_unexpected_s3_keys(tmp_path, monkeypatch):
    assert annual_reports.key_year("arsredovisningar/2025/01_1.zip") == 2025
    assert annual_reports.key_year("arsredovisningar/") is None
    assert annual_reports.key_year("arsredovisningar/2025/") is None
    assert annual_reports.key_year("arsredovisningar/metadata/schema.xsd") is None
    assert annual_reports.key_year("readme.txt") is None

    monkeypatch.setattr(annual_reports, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(annual_reports, "followed", lambda: {"5560360793"})
    monkeypatch.setattr(
        annual_reports,
        "listing",
        lambda _http, _budget: [
            ("readme.txt", "e0", 10),
            ("arsredovisningar/", "e1", 0),
            ("arsredovisningar/2025/", "e2", 0),
            ("arsredovisningar/bad/01_1.zip", "e3", 10),
            ("arsredovisningar/2025/01_1.zip", "e4", len(bulk_buf.getvalue())),
        ],
    )

    report_buf = io.BytesIO()
    with zipfile.ZipFile(report_buf, "w") as inner:
        inner.writestr("report.xhtml", "<html/>")
    bulk_buf = io.BytesIO()
    with zipfile.ZipFile(bulk_buf, "w") as bulk:
        bulk.writestr("5560360793_2025-12-31.zip", report_buf.getvalue())

    downloaded = []

    class FakeResponse:
        def __init__(self, payload: bytes):
            self.raw = io.BytesIO(payload)
            self.status_code = 200
            self.headers = {"ETag": '"e4"'}

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def raise_for_status(self):
            return None

    class FakeSession:
        def get(self, url, **kwargs):
            downloaded.append(url)
            return FakeResponse(bulk_buf.getvalue())

        def close(self):
            pass

    monkeypatch.setattr(annual_reports.rawstore, "session", lambda **kwargs: FakeSession())
    monkeypatch.setattr(annual_reports, "archive_figures", lambda _data: {"2025-12-31": {"revenue": 100.0}})
    monkeypatch.setattr("sys.argv", ["annual_reports.py", "--from-year", "2025"])

    annual_reports.main()
    assert downloaded == [f"{annual_reports.BASE}/arsredovisningar/2025/01_1.zip"]
    saved = json.loads((tmp_path / "annual_reports.json").read_text(encoding="utf-8"))
    assert "arsredovisningar/2025/01_1.zip" in saved["read"]
    assert saved["companies"]["5560360793"]["2025-12-31"]["revenue"] == 100.0


def test_release_activate_retries_on_precondition_failed(monkeypatch):
    monkeypatch.setattr(release.time, "sleep", lambda _s: None)

    def pointer_and_manifest(group: str, rel_char: str, file_path: str):
        rel = rel_char * 64
        idx_bytes = release.encoded({file_path: {"key": f"releases/{group}/{rel}/files/{file_path}", "bytes": 2, "sha256": "0" * 64}})
        idx_entry = {"key": f"releases/{group}/{rel}/indexes/{release.digest(idx_bytes)}.json",
                     "bytes": len(idx_bytes), "sha256": release.digest(idx_bytes), "last": file_path}
        manifest_bytes = release.encoded({
            "schema_version": 2,
            "group": group,
            "release": rel,
            "files": {file_path: {"key": f"releases/{group}/{rel}/files/{file_path}", "bytes": 2, "sha256": "0" * 64}},
            "indexes": {file_path: idx_entry},
            "dependencies": {},
            "published_at": "2026-12-04T00:00:00+00:00",
        })
        pointer = {"key": f"releases/{group}/{rel}/manifest.json",
                   "bytes": len(manifest_bytes), "sha256": release.digest(manifest_bytes),
                   "release": rel, "published_at": "2026-12-04T00:00:00+00:00", "dependencies": {}}
        return pointer, manifest_bytes

    jobs_old, jobs_old_bytes = pointer_and_manifest("jobs", "1", "jobs/market.json")
    jobs_new, jobs_new_bytes = pointer_and_manifest("jobs", "2", "jobs/market.json")
    ja_old, ja_old_bytes = pointer_and_manifest("job-assistant", "a", "job-assistant/ads.json")
    ja_new, ja_new_bytes = pointer_and_manifest("job-assistant", "b", "job-assistant/ads.json")

    class FakeS3:
        def __init__(self, fail_for_same_group=False, fail_always=False):
            self.objects = {
                jobs_old["key"]: (jobs_old_bytes, '"j1"'),
                jobs_new["key"]: (jobs_new_bytes, '"j2"'),
                ja_old["key"]: (ja_old_bytes, '"a1"'),
                ja_new["key"]: (ja_new_bytes, '"a2"'),
                release.CURRENT: (release.encoded({"schema_version": 2, "groups": {"jobs": jobs_old, "job-assistant": ja_old}}), '"c1"'),
            }
            self.puts = 0
            self.fail_for_same_group = fail_for_same_group
            self.fail_always = fail_always

        def get_object(self, Bucket, Key):
            if Key not in self.objects:
                raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
            body, etag = self.objects[Key]
            return {"Body": io.BytesIO(body), "ETag": etag}

        def put_object(self, Bucket, Key, Body, IfMatch=None, **_):
            self.puts += 1
            _, current_etag = self.objects[Key]
            if self.fail_always:
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
            if self.puts == 1:
                updated = {"jobs": jobs_new, "job-assistant": ja_new if self.fail_for_same_group else ja_old}
                self.objects[Key] = (release.encoded({"schema_version": 2, "groups": updated}), '"c2"')
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
            if IfMatch != current_etag:
                raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
            self.objects[Key] = (Body, '"c3"')

    s3 = FakeS3()
    snapshot = release.activate(s3, "bucket", {"job-assistant": ja_new}, expected={"job-assistant": ja_old["release"]})
    assert s3.puts == 2
    assert snapshot["groups"]["jobs"]["release"] == jobs_new["release"]
    assert snapshot["groups"]["job-assistant"]["release"] == ja_new["release"]

    with pytest.raises(ValueError, match="Concurrent writer changed group job-assistant"):
        release.activate(FakeS3(fail_for_same_group=True), "bucket", {"job-assistant": ja_new},
                         expected={"job-assistant": ja_old["release"]})

    with pytest.raises(ClientError):
        release.activate(FakeS3(fail_always=True), "bucket", {"job-assistant": ja_new},
                         expected={"job-assistant": ja_old["release"]})


def test_duckdb_memory_limit_set_in_organisations_and_signals(tmp_path, monkeypatch):
    import duckdb

    executed = []
    closed = []

    class FakeConn:
        def execute(self, sql, *_):
            executed.append(sql)
            return self

        def close(self):
            closed.append(True)

    folder = tmp_path / "job-assistant"
    folder.mkdir()
    (folder / "employers.json").write_text(json.dumps({"employers": {}}), encoding="utf-8")

    monkeypatch.setattr(duckdb, "connect", lambda *a, **kw: FakeConn())
    monkeypatch.setattr(organisations, "OUT", folder)
    monkeypatch.setattr(organisations, "build", lambda db, now: {"organisations": {}})
    monkeypatch.setattr(
        organisations,
        "build_contract_matches",
        lambda db, now: {"baselines": {}, "by_contract": {}, "by_job": {}},
    )
    monkeypatch.setattr("sys.argv", ["organisations.py"])
    organisations.main()

    monkeypatch.setattr(signals, "OUT", folder)
    monkeypatch.setattr(signals, "star", lambda db, today: {})
    monkeypatch.setattr(signals, "build", lambda today, emp, s: {"gate": {"passed": False}, "employers": {}})
    monkeypatch.setattr("sys.argv", ["signals.py"])
    signals.main()

    assert executed == [
        "set memory_limit = '1GB'",
        "set TimeZone = 'UTC'",
        "set memory_limit = '1GB'",
        "set TimeZone = 'UTC'",
    ]
    assert len(closed) == 2


def test_remaining_ingest_budget_protects_required_step(monkeypatch, capsys):
    calls = []

    def fake_run(argv, **kwargs):
        calls.append((argv[-1], kwargs["timeout"]))
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    monkeypatch.setattr(pipeline, "time", SimpleNamespace(monotonic=lambda: 0))
    run = pipeline.Runner(False)
    subject = {"ingest_timeout": 4, "steps": [
        {"ingest": "python optional.py", "optional": True, "reserve_seconds": 240},
        {"ingest": "python required.py", "timeout_seconds": 300},
    ]}
    pipeline.run_subject("core", subject, {"ingest"}, run)
    assert calls == [("required.py", 240)]
    assert "time_budget_exceeded" in run.warnings["core"][0]
    assert "pipeline_step " in capsys.readouterr().out
    subject["ingest_timeout"] = 0
    with pytest.raises(RuntimeError, match="time_budget_exceeded"):
        pipeline.run_subject("core", subject, {"ingest"}, run)
    assert len(calls) == 1


@pytest.mark.parametrize("fail_at", ["dbt.cli.main", "second.py"])
def test_failed_build_or_export_invalidates_previous_release_marker(tmp_path, monkeypatch, fail_at):
    monkeypatch.setattr(pipeline, "PLATFORM", tmp_path)
    monkeypatch.setattr(pipeline.pipeline_quality, "record_dq", lambda *args: None)
    for key in pipeline.CREDENTIALS:
        monkeypatch.setenv(key, "fixture")
    config = {"subjects": {"s": {"group": "g", "steps": [
        {"dbt": {"select": ["tag:s"]}}, {"export": "python first.py"}, {"export": "python second.py"},
    ]}}, "groups": {"g": {"publish": ["python publish.py"]}}}
    pipeline.mark_built("s", "exported")
    (pipeline.built("s").parent / "run_results.json").write_text('{"results":[{"status":"pass"}]}')
    calls = []

    def fake_run(argv, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=int(fail_at in argv))

    monkeypatch.setattr(pipeline.subprocess, "run", fake_run)
    assert pipeline.command_run(_make_args(only="dbt,export"), config) == 1
    assert pipeline.command_run(_make_args(only="publish"), config) == 1
    assert not any("publish.py" in args for args in calls)


def test_missing_dbt_evidence_and_unusable_cursors_block_release(tmp_path, monkeypatch):
    monkeypatch.setattr(dq_gate, "TARGET", tmp_path)
    with pytest.raises(ValueError, match="not run"):
        dq_gate.gate("job-assistant", {})
    monkeypatch.setattr(dq_gate, "dq", lambda _: {"status": "pass"})
    for cursor in [None, "2020-01-01T10:00:00", "2999-01-01T10:00:00", "invalid"]:
        payload = json.dumps({"fetched_until": cursor}).encode()
        with pytest.raises(ValueError, match="Freshness gate"):
            dq_gate.gate("job-assistant", {"job-assistant/status.json": payload})
