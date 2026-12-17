import hashlib
import json
from datetime import UTC, datetime

import pytest
from helpers.publish import restore
from orchestration import heartbeat, ingest_status

NOW = datetime(2026, 6, 1, 12, tzinfo=UTC)
FRESH = NOW.isoformat()
OLD = "2026-05-30T00:00:00+00:00"


def test_optional_warning_keeps_enrichment_success_and_reports_actual_source_age(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest_status.rawstore, "RAW", tmp_path)
    path = tmp_path / "job_assistant/annual_reports_status.json"
    path.parent.mkdir()
    path.write_text(json.dumps({"last_success_at": OLD, "last_checked_at": FRESH, "files_remaining": 3,
                                "failed_files": {"private": {}}, "error": "private"}))
    subject = {"steps": [{"ingest": "python path/annual_reports.py", "optional": True}]}
    previous = json.dumps({"subjects": {"job_enrichment": {"outcome": "success", "recorded_at": OLD}}})
    value = ingest_status.entry(subject, FRESH, None, ["timeout"])
    merged = ingest_status.merged(previous.encode(), "job_enrichment", value)["subjects"]["job_enrichment"]
    assert merged["warnings"] == ["timeout"]
    expected = (datetime.fromisoformat(merged["recorded_at"]) - NOW).total_seconds()
    assert expected <= merged["duration_seconds"] <= expected + 1
    assert merged["outcome"] == "degraded"
    assert merged["last_success_at"] == OLD
    assert merged["annual_reports"] == {"last_success_at": OLD, "last_checked_at": FRESH, "files_remaining": 3}
    subject["steps"].append({"ingest": "required"})
    core = ingest_status.entry(subject, FRESH, None, ["timeout"])
    assert heartbeat.last_success(core) == core["recorded_at"]
    assert ingest_status.entry(subject, FRESH, "failed")["outcome"] == "failure"


def test_independent_clocks():
    subjects = {"jobs": {"sla": {"fresh_within": "8h"}, "steps": [{"ingest": "cmd"}], "group": "job-assistant"}}
    entry = {"outcome": "success", "recorded_at": FRESH}
    pointer = {"published_at": FRESH}
    args = subjects, {"subjects": {"jobs": entry}}, NOW, {"groups": {"job-assistant": pointer}}
    assert not heartbeat.stale(*args)
    assert not heartbeat.stale(*args, {"fetched_until": "2026-06-01T14:00:00"})
    jobs = {"fetched_until": OLD}
    reason = heartbeat.stale(*args, jobs)["jobs"]
    assert "fetched_until" in reason and "published_at" not in reason and "ingestion" not in reason
    pointer["published_at"] = entry["recorded_at"] = OLD
    reason = heartbeat.stale(*args, jobs)["jobs"]
    assert all(label in reason for label in ("ingestion", "published_at", "fetched_until"))


def test_cursor_comes_from_verified_active_release(monkeypatch):
    objects = {}

    def store(key, value):
        body = objects[key] = json.dumps(value).encode()
        return {"key": key, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}

    release = "a" * 64
    prefix = f"releases/job-assistant/{release}/"
    status = store(prefix + "files/" + heartbeat.JOB_STATUS, {"fetched_until": OLD})
    manifest = store(prefix + "manifest.json", {"schema_version": 2, "group": "job-assistant", "release": release,
                                              "published_at": FRESH, "files": {heartbeat.JOB_STATUS: status}})
    pointer = {**manifest, "release": release, "published_at": FRESH}
    current = {"schema_version": 2, "groups": {"job-assistant": pointer}}
    monkeypatch.setattr(restore, "fetch", objects.__getitem__)
    assert json.loads(heartbeat.published(heartbeat.JOB_STATUS, current))["fetched_until"] == OLD
    objects[status["key"]] += b" "
    with pytest.raises(ValueError):
        heartbeat.published(heartbeat.JOB_STATUS, current)


def test_enrichment_operational_states_in_heartbeat(tmp_path, monkeypatch):
    """Incident A regression: preserve distinct states for all-optional enrichment without hiding hard crashes or staleness."""
    monkeypatch.setattr(ingest_status.rawstore, "RAW", tmp_path)
    subject = {"sla": {"fresh_within": "48h"}, "steps": [{"ingest": "cmd1", "optional": True}, {"ingest": "cmd2", "optional": True}]}
    subjects = {"job_enrichment": subject}

    # 1. Never collected -> missing
    assert "missing" in heartbeat.stale(subjects, {"subjects": {}}, NOW)["job_enrichment"]

    # 2. Soft exit-3 degradation with verified progress -> fresh (no false alert), keeps outcome='degraded'
    soft = ingest_status.entry(
        subject, FRESH, None, ["exit 3: annual_reports.py"],
        step_outcomes=[
            {"step": "cmd1", "status": "success", "optional": True},
            {"step": "cmd2", "status": "degraded", "optional": True},
        ],
    )
    assert soft["outcome"] == "degraded"
    assert soft["last_completed_at"] == soft["recorded_at"]
    assert "last_success_at" not in soft
    assert not heartbeat.stale(subjects, {"subjects": {"job_enrichment": {**soft, "last_completed_at": FRESH}}}, NOW)

    # 3. Hard exit-1 crash (like ted_nlp TypeError) -> MUST alert even if other steps succeeded
    hard = ingest_status.entry(
        subject, FRESH, None, ["exit 1: ted_nlp.py"],
        step_outcomes=[
            {"step": "cmd1", "status": "success", "optional": True},
            {"step": "cmd2", "status": "failed", "optional": True},
        ],
    )
    assert hard["steps_failed"] == 1
    assert "step failure" in heartbeat.stale(subjects, {"subjects": {"job_enrichment": hard}}, NOW)["job_enrichment"]

    # 4. Total failure (0 optional steps succeeded) -> outcome='failure' and alerts
    total_fail = ingest_status.entry(
        subject, FRESH, None, ["exit 3: cmd1", "exit 3: cmd2"],
        step_outcomes=[
            {"step": "cmd1", "status": "degraded", "optional": True},
            {"step": "cmd2", "status": "degraded", "optional": True},
        ],
    )
    assert total_fail["outcome"] == "failure"
    assert "job_enrichment" in heartbeat.stale(subjects, {"subjects": {"job_enrichment": total_fail}}, NOW)

    # 5. Stale (>48h old last_completed_at) -> alerts
    stale_entry = {"outcome": "degraded", "recorded_at": OLD, "last_completed_at": OLD, "steps_succeeded": 1, "steps_failed": 0}
    assert "job_enrichment" in heartbeat.stale(subjects, {"subjects": {"job_enrichment": stale_entry}}, NOW)


def test_sprint27_orchestration_order_manifests_summary_and_tavily_checkpoint(tmp_path, monkeypatch):
    """Sprint 2.7 regression: discovery runs before ATS polling, manifests are in read_raw,
    step summary escapes Markdown, and Tavily persists partial progress on mid-batch error."""
    from pathlib import Path
    import yaml
    from bronze.job_assistant import web_discovery
    from orchestration import pipeline_quality

    cfg = yaml.safe_load((Path(__file__).resolve().parents[2] / "orchestration/pipeline.yml").read_text(encoding="utf-8"))

    # 1. job_assistant.read_raw restores manifests needed by stg_raw_file (incident 50082597689)
    read_raw = set(cfg["subjects"]["job_assistant"]["read_raw"])
    assert {"job_links/_manifest.jsonl", "ted/_manifest.jsonl", "job_ats/_manifest.jsonl"}.issubset(read_raw)

    # 2. job_enrichment executes web_discovery -> ats --discover-only -> ats --max-boards -> annual_reports
    steps = [s["ingest"] for s in cfg["subjects"]["job_enrichment"]["steps"] if "ingest" in s]
    idx = lambda needle: next(i for i, cmd in enumerate(steps) if needle in cmd)
    assert idx("web_discovery.py") < idx("--discover-only") < idx("--max-boards") < idx("annual_reports.py")

    # 3. format_run_summary produces clean Markdown and escapes pipe/newline characters
    md = pipeline_quality.format_run_summary(
        [
            {"step": "links.py", "status": "success", "duration_seconds": 12.3},
            {"step": "ats.py|weird\nname", "status": "skipped_budget", "duration_seconds": 0.0},
        ],
        workflow="job_enrichment",
        status="degraded",
        duration_seconds=12.3,
        tests={"pass": 42, "warn": 1, "fail": 0},
    )
    assert "| `links.py` | success | 12.3s |" in md
    assert "**skipped_budget**" in md
    assert "ats.py\\|weird name" in md
    assert "42 passed, 1 warn, 0 failed" in md

    # 4. Tavily auth uses Bearer header + country='sweden' and persists partial progress on mid-batch error
    monkeypatch.setattr(web_discovery.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(web_discovery.ingest_run, "get_checkpoint", lambda *a, **kw: None)
    committed = []
    monkeypatch.setattr(web_discovery.ingest_run, "commit_checkpoint", lambda *a, **kw: committed.append(kw))
    calls = []

    class FakeResp:
        def raise_for_status(self): pass
        def json(self): return {"results": [{"url": "https://acme.teamtailor.com/jobs/1"}]}

    class FakeHttp:
        def post(self, url, json=None, headers=None, timeout=None):
            calls.append((url, json, headers))
            if len(calls) == 2:
                raise OSError("network drop on query 2")
            return FakeResp()

    pool = [{"query": "q1", "kind": "k"}, {"query": "q2", "kind": "k"}]
    with pytest.raises(OSError):
        web_discovery.run(http=FakeHttp(), provider="tavily", api_key="tvly-secret", pool=pool)
    assert calls[0][2]["Authorization"] == "Bearer tvly-secret"
    assert "api_key" not in calls[0][1]
    assert calls[0][1]["country"] == "sweden"
    # Even though query 2 failed, query 1's monthly budget, cursor & status.json were committed!
    assert any(str(c.get("partition_key", "")).startswith("monthly_budget:") and c.get("checkpoint_value") == "1" for c in committed)
    assert any(c.get("partition_key") == "query_cursor" and c.get("checkpoint_value") == "1" for c in committed)
    wd_status = json.loads((tmp_path / "web_discovery" / "status.json").read_text(encoding="utf-8"))
    assert wd_status["queries"] == 1 and wd_status["new_boards"] == 1 and wd_status["remaining_budget"] == 399


def test_tavily_rotation_cooldown_pacing_and_same_day_ats_polling(tmp_path, monkeypatch):
    """Sprint 2.7 gap closure: Tavily rotates >=30 unique queries with cooldown & monthly pacing,
    and newly discovered boards are polled same-day even when today's ATS snapshot already exists."""
    from bronze.job_assistant import ats, web_discovery

    # 1. Query pool has >=30 unique queries even without DuckDB, and cooldown skips recent queries
    pool = web_discovery.build_query_pool()
    assert len(pool) >= 30
    assert len({q["query"] for q in pool}) == len(pool)
    batch1, next_cur = web_discovery.select_batch(pool, 0, 5, today="2026-12-17")
    recent = {item["query"]: "2026-12-17" for item in batch1}
    batch2, _ = web_discovery.select_batch(pool, 0, 5, recent_queries=recent, today="2026-12-17")
    assert len(batch2) == 5
    assert {q["query"] for q in batch1}.isdisjoint({q["query"] for q in batch2})
    assert next_cur == 5

    # 2. Monthly budget pacing caps daily usage smoothly across remaining days in the month
    monkeypatch.setattr(web_discovery.rawstore, "RAW", tmp_path)
    checkpoints: dict[str, str] = {}
    monkeypatch.setattr(
        web_discovery.ingest_run, "get_checkpoint",
        lambda src, key: {"checkpoint_value": checkpoints[key]} if key in checkpoints else None,
    )
    monkeypatch.setattr(
        web_discovery.ingest_run, "commit_checkpoint",
        lambda src, partition_key, checkpoint_value, **kw: checkpoints.__setitem__(partition_key, str(checkpoint_value)),
    )

    class _OkHttp:
        def post(self, *a, **kw):
            return type("R", (), {"raise_for_status": lambda self: None, "json": lambda self: {"results": []}})()

    # On Dec 1 with 400 monthly cap (31 days left), daily cap = ceil(400/31) = 13 queries/day
    res = web_discovery.run(http=_OkHttp(), provider="tavily", api_key="tvly-k", today="2026-12-01", pool=pool, pace=True)
    assert res is not None and res["queries"] == 13 and res["remaining_budget"] == 387
    # Second run same day is paced to 0 (returns None) so 6h schedule cannot burn 400 in 5 days
    assert web_discovery.run(http=_OkHttp(), provider="tavily", api_key="tvly-k", today="2026-12-01", pool=pool, pace=True) is None

    # 3. Same-day incremental polling of newly discovered ATS boards merges into existing snapshot
    day = "2026-12-17"
    monkeypatch.setattr(ats.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ats, "store_dir", lambda: tmp_path / "job_assistant")
    monkeypatch.setattr(ats, "hand_list", lambda: {})
    monkeypatch.setattr(ats, "latest_links", lambda: [])
    monkeypatch.setattr(ats, "searched", lambda: [])
    monkeypatch.setattr(ats, "_priority_orgs", lambda *a, **kw: (set(), set()))
    monkeypatch.setattr(ats, "load_discover_state", lambda: {})
    ats_dir = tmp_path / "job_ats"
    ats.write_rows(ats_dir / "boards" / f"{day}.jsonl.gz", [
        {"day": day, "board": "teamtailor/existing", "system": "teamtailor", "slug": "existing", "status": "ok", "positions": 1},
    ])
    ats.write_rows(ats_dir / "positions" / f"{day}.jsonl.gz", [
        {"day": day, "board": "teamtailor/existing", "title": "Old Job", "url": "https://existing.teamtailor.com/jobs/1"},
    ])
    # Add a brand-new board discovered by Tavily web_discovery
    (ats_dir / "web_candidates.json").write_text(json.dumps({
        "day": day,
        "candidates": [{"board": "teamtailor/brandnew", "system": "teamtailor", "slug": "brandnew", "url": "https://brandnew.teamtailor.com/jobs/1"}],
    }), encoding="utf-8")

    polled: list[tuple[str, str]] = []

    def _fake_read(http, system, slug, prev_state=None):
        polled.append((system, slug))
        return ([{"title": "Data Engineer", "url": f"https://{slug}.teamtailor.com/jobs/99", "in_sweden": True, "is_data_it": True}], False, False, None, None)

    monkeypatch.setattr(ats, "read_board_conditional", _fake_read)
    out = ats.run(http=object(), day=day, max_boards=100)
    assert polled == [("teamtailor", "brandnew")]  # existing board NOT re-polled
    assert out["boards"] == 2 and out["failed"] == 0 and out["new_boards_polled"] == 1 and out["positions"] == 2
    # Running again immediately skips cleanly because brandnew is now in today's snapshot
    assert ats.run(http=object(), day=day, max_boards=100)["skipped"] == "already read today"


def test_runs_metrics_annual_backlog_and_bolagsverket_diagnostics(tmp_path, monkeypatch, capsys):
    """Sprint 2.7 gap closure: normal annual-report backlog stays healthy, failed ingestion degrades
    with reason, Tavily/ATS metrics appear in runs + summary, and Bolagsverket handles missing/invalid creds."""
    import sys
    from bronze.job_assistant import companies
    from helpers.observability import runs
    from orchestration import pipeline_quality

    # 1. runs.collect() distinguishes normal annual-report backlog from genuine failure + exposes Tavily/ATS metrics
    monkeypatch.setattr(runs, "RAW", tmp_path)
    steps_file = tmp_path / "steps.jsonl"
    monkeypatch.setenv("PLATFORM_STEPS", str(steps_file))
    monkeypatch.setenv("PLATFORM_STARTED", "2026-12-17T10:00:00+00:00")
    monkeypatch.setenv("GITHUB_RUN_ID", "999")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("GITHUB_SHA", "a" * 40)
    monkeypatch.setenv("SUBJECTS", "job_enrichment")
    monkeypatch.setenv("DATA_RESULT", "success")

    events = [
        {"run_id": "999", "step": "web_discovery.py", "status": "success", "started_at": "2026-12-17T10:00:01+00:00", "completed_at": "2026-12-17T10:00:20+00:00", "duration_seconds": 19.0},
        {"run_id": "999", "step": "ats.py --max-boards", "status": "success", "started_at": "2026-12-17T10:00:21+00:00", "completed_at": "2026-12-17T10:00:50+00:00", "duration_seconds": 29.0},
        {"run_id": "999", "step": "annual_reports.py", "status": "success", "started_at": "2026-12-17T10:00:51+00:00", "completed_at": "2026-12-17T10:01:10+00:00", "duration_seconds": 19.0},
    ]
    steps_file.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
    (tmp_path / "_state").mkdir()
    (tmp_path / "_state/source_runs.jsonl").write_text("\n".join(json.dumps(r) for r in [
        {"source_id": "web_discovery", "finished_at": "2026-12-17T10:00:19+00:00", "outcome": "succeeded", "records_fetched": 13},
        {"source_id": "ats_boards", "finished_at": "2026-12-17T10:00:49+00:00", "outcome": "succeeded", "records_fetched": 500},
    ]) + "\n", encoding="utf-8")
    (tmp_path / "web_discovery").mkdir()
    (tmp_path / "web_discovery/status.json").write_text(json.dumps(
        {"day": "2026-12-17", "queries": 13, "new_candidates": 25, "new_boards": 12, "total_candidates": 97, "remaining_budget": 387}
    ), encoding="utf-8")
    (tmp_path / "job_ats").mkdir()
    (tmp_path / "job_ats/status.json").write_text(json.dumps(
        {"boards": 580, "verified_boards": 510, "failed": 70, "new_boards_polled": 12, "positions": 12900}
    ), encoding="utf-8")
    (tmp_path / "job_assistant").mkdir()
    (tmp_path / "job_assistant/annual_reports_status.json").write_text(json.dumps(
        {"status": "partial_success", "files_attempted": 2, "files_read": 2, "files_remaining": 444, "error_category": None, "started_at": "2026-12-17T10:00:52+00:00"}
    ), encoding="utf-8")

    collected = runs.collect(None, None)
    assert collected["status"] == "success"  # normal backlog does NOT degrade enrichment!
    wd, ats_stage, ar_stage = collected["stages"]
    assert wd["metrics"]["queries"] == 13 and wd["metrics"]["remaining_budget"] == 387 and wd["metrics"]["new_boards"] == 12
    assert ats_stage["metrics"]["verified_boards"] == 510 and ats_stage["metrics"]["new_boards_polled"] == 12
    assert ar_stage["status"] == "success" and ar_stage["metrics"]["files_remaining"] == 444

    # Summary includes the rich metrics
    summary = pipeline_quality.format_run_summary(collected["stages"], workflow="job_enrichment", status=collected["status"])
    assert "queries=13" in summary and "remaining_budget=387" in summary and "verified_boards=510" in summary and "files_remaining=444" in summary

    # Now simulate a genuine annual_reports timeout failure -> stage & run degrade with failure_reason
    (tmp_path / "job_assistant/annual_reports_status.json").write_text(json.dumps(
        {"status": "degraded", "files_attempted": 1, "files_read": 0, "files_remaining": 444, "error_category": "timeout", "started_at": "2026-12-17T10:00:52+00:00"}
    ), encoding="utf-8")
    degraded = runs.collect(None, None)
    assert degraded["status"] == "degraded"
    assert degraded["stages"][2]["status"] == "degraded" and degraded["stages"][2]["failure_reason"] == "timeout"

    # 2. Bolagsverket: BOLAGSVERKET_ENABLED=false or missing credentials -> skipped_disabled (exit 0);
    #    enabled + invalid 401 -> degraded + clear diagnostic
    recorded_runs: list[dict] = []
    monkeypatch.setattr(companies.ingest_run, "record_source_run", lambda **kw: recorded_runs.append(kw))
    monkeypatch.setattr(companies, "load_env", lambda: None)
    monkeypatch.setattr(sys, "argv", ["companies.py"])

    # Explicitly disabled via BOLAGSVERKET_ENABLED=false even when credentials exist -> zero HTTP calls, skipped_disabled
    monkeypatch.setenv("BOLAGSVERKET_ENABLED", "false")
    monkeypatch.setenv("BOLAGSVERKET_CLIENT_ID", "stale-id")
    monkeypatch.setenv("BOLAGSVERKET_CLIENT_SECRET", "stale-secret")
    companies.main()
    assert "skipped_disabled" in capsys.readouterr().out
    assert recorded_runs[-1]["outcome"] == "skipped_disabled"

    # Unset flag + missing credentials -> skipped_disabled
    monkeypatch.delenv("BOLAGSVERKET_ENABLED", raising=False)
    monkeypatch.delenv("BOLAGSVERKET_CLIENT_ID", raising=False)
    monkeypatch.delenv("BOLAGSVERKET_CLIENT_SECRET", raising=False)
    companies.main()
    assert "no Bolagsverket credentials" in capsys.readouterr().out
    assert recorded_runs[-1]["outcome"] == "skipped_disabled"

    from bronze.job_assistant import history
    monkeypatch.setenv("BOLAGSVERKET_ENABLED", "true")
    monkeypatch.setenv("BOLAGSVERKET_CLIENT_ID", "bad-id")
    monkeypatch.setenv("BOLAGSVERKET_CLIENT_SECRET", "bad-secret")
    monkeypatch.setattr(companies, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(history, "employers", lambda *a, **kw: {"5560360793"})

    class _401Err(OSError):
        def __init__(self):
            super().__init__("401 Unauthorized")
            self.response = type("Resp", (), {"status_code": 401})()

    class _401Client:
        def __init__(self, env="prod"):
            self.calls = 0

    monkeypatch.setattr(companies, "Client", _401Client)
    monkeypatch.setattr(companies, "organisation", lambda *a, **kw: (_ for _ in ()).throw(_401Err()))
    with pytest.raises(SystemExit) as exc:
        companies.main()
    assert exc.value.code == companies.ingest_run.DEGRADED
    assert "HTTP 401" in capsys.readouterr().out
    assert recorded_runs[-1]["outcome"] == "degraded" and recorded_runs[-1]["error_code"] == "HTTP_401"
