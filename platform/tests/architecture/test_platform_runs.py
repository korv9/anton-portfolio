"""An unsuccessful publication must still leave a bounded, public-safe timeline."""

import json
from pathlib import Path

import pytest
import yaml

from helpers.observability import runs
from orchestration import pipeline_quality


@pytest.fixture
def job(tmp_path, monkeypatch):
    for key, value in {
        "PLATFORM_STARTED": "2026-01-01T10:00:00Z", "GITHUB_RUN_ID": "42", "GITHUB_RUN_ATTEMPT": "1",
        "SUBJECTS": "job_assistant", "DATA_RESULT": "failure", "GITHUB_SHA": "a" * 40,
        "SETUP_RESULT": "success", "PUBLICATION_RESULT": "skipped", "GITHUB_EVENT_NAME": "schedule",
        "PLATFORM_STEPS": str(tmp_path / "events.jsonl"),
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr(runs, "RAW", tmp_path)
    monkeypatch.setattr(runs, "PLATFORM", tmp_path)
    (tmp_path / "_state").mkdir()
    return tmp_path


def stage(job, step="ads.py --stream-only", status="success"):
    event = dict(run_id="42", started_at="2026-01-01T10:00:00+00:00", completed_at="2026-01-01T10:00:15+00:00",
                 duration_seconds=15, step=step, status=status, unsafe="secret")
    with (job / "events.jsonl").open("a") as out:
        out.write(json.dumps(event) + "\n")


def test_failed_build_with_source_provenance_no_raw_text_or_non_tests(job):
    stage(job)
    stage(job, "secret.py")
    stage(job, "dbt.cli.main build", "failed")
    record = dict(source_id="jobtech_jobstream", finished_at="2026-01-01T10:00:08Z", records_new=25,
                  records_fetched=57, cursor_before="2026-01-01T10:00:00", cursor_after="2026-01-01T10:55:00",
                  outcome="succeeded", error_message="secret")
    (job / "_state/source_runs.jsonl").write_text(json.dumps(record) + "\n{")
    target = job / "target/job_assistant"
    target.mkdir(parents=True)
    (target / "manifest.json").write_text(json.dumps({"nodes": {
        "test.p.key": dict(name="unique_id", column_name="ad_id", attached_node="model.p.ads", raw_code="secret"),
        "model.p.ads": dict(name="ads"),
    }}))
    (target / "run_results.json").write_text(json.dumps({
        "metadata": {"generated_at": "2026-01-01T10:01:00Z"},
        "results": [dict(unique_id="model.p.ads", status="success"),
                    dict(unique_id="test.p.key", status="fail", failures=12, message="secret"),
                    dict(unique_id="test.p.other", status="pass"), dict(unique_id="test.p.skip", status="skipped")],
    }))
    result = runs.collect(None, None)
    assert result["status"] == "failure" and "release" not in result
    assert result["tests"] == {"fail": 1, "pass": 1, "skipped": 1}
    assert result["failures"] == [dict(name="unique_id", table="ads", column="ad_id", status="fail", failures=12)]
    assert result["cursor"] == "2026-01-01T09:55:00+00:00"
    assert result["previous_cursor"] == "2026-01-01T09:00:00+00:00"
    assert [s["step"] for s in result["stages"]] == ["job_assistant", "dbt"]
    assert result["stages"][0]["metrics"] == {"records_fetched": 57, "records_new": 25}
    assert "secret" not in json.dumps(result)


def test_partial_snapshots_and_cached_sources_do_not_claim_fresh_data(job, monkeypatch):
    monkeypatch.setenv("DATA_RESULT", "success")
    monkeypatch.setenv("SUBJECTS", "job_enrichment")
    stage(job, "annual_reports.py")
    stage(job, "jsearch.py")
    (job / "job_assistant").mkdir()
    (job / "job_assistant/annual_reports_status.json").write_text(json.dumps(
        dict(status="partial_success", bytes_received=110, retry_count=1, files_read=0, failed_files={"secret": 1},
             started_at="2026-01-01T10:00:05Z", last_success_at="2025-12-01T00:00:00Z")))
    (job / "_state/source_runs.jsonl").write_text("\n".join(json.dumps(r) for r in [
        dict(source_id="jsearch", finished_at="2025-12-31T23:59:55Z", records_fetched=12, outcome="succeeded"),
        dict(source_id="jsearch", finished_at="2026-01-01T10:00:08Z", records_fetched=0, outcome="skipped_cached"),
    ]))
    result = runs.collect(None, None)
    assert result["status"] == "degraded"
    annual, cached = result["stages"]
    assert annual["last_success_at"] == "2025-12-01T00:00:00+00:00"
    assert annual["metrics"] == {"bytes_received": 110, "retry_count": 1, "files_read": 0}
    assert cached["status"] == "cached" and "metrics" not in cached
    assert cached["last_success_at"] == "2025-12-31T23:59:55+00:00"
    assert "secret" not in json.dumps(result)


def test_timing_recorded_and_release_verified(job, monkeypatch):
    pipeline_quality.report_step(["python", "-m", "helpers.publish.release", "publish", "--group", "secret"],
                                 "success", 3.25)
    monkeypatch.setenv("DATA_RESULT", "success")
    monkeypatch.setenv("PUBLICATION_RESULT", "success")
    monkeypatch.setattr(runs.release, "read", lambda *args: (b'{"groups":{"job-assistant":{}}}', None))
    manifest = dict(group="job-assistant", release="b" * 64, published_at="2026-01-01T10:03:00Z",
                    reconcile={"rows": {"job-assistant/ads.json": 12, "secret": 42}})
    monkeypatch.setattr(runs.release, "group_manifest", lambda *args: manifest)
    result = runs.collect(None, None)
    assert result["release"] == "b" * 64
    assert result["metrics"] == {"ads": 12}
    assert result["stages"][0]["duration_seconds"] == 3.25
    assert "secret" not in json.dumps(result)


def test_history_retries_are_idempotent_and_bounded():
    data = None
    for i in range(75):
        value = dict(id=str(i), attempt=1, started_at=f"{i:03d}")
        data = json.dumps(runs.merge(data, value))
    replay = runs.merge(data, {**value, "status": "failure"})
    assert len(replay["runs"]) == 60 and replay["runs"][0]["status"] == "failure"
    assert replay["runs"][-1]["id"] == "15"
    with pytest.raises(ValueError):
        runs.merge(b'{"version":2}', value)


def test_recording_is_independent_of_publication_and_owner_storage_is_isolated():
    workflow = Path(__file__).resolve().parents[3] / ".github/workflows/data-subject.yml"
    steps = yaml.safe_load(workflow.read_text())["jobs"]["refresh"]["steps"]
    runs_step, catalog, owner = steps[-3:]
    assert "always()" in runs_step["if"] and "orchestration.pipeline_quality" in runs_step["run"]
    assert "steps.publication.outcome == 'success'" in catalog["if"]
    assert all(step["continue-on-error"] and step["timeout-minutes"] <= 3 for step in steps[-3:])
    assert "vars.PLATFORM_OWNER_DIAGNOSTICS == 'true'" in owner["if"]
    assert owner["env"]["R2_BUCKET"] == "anton-portfolio-warehouse"
    assert all("PLATFORM_OWNER_R2_" in owner["env"][k] for k in ("R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY"))


def test_publish_failed_setup_then_successful_retry(job, monkeypatch):
    from unittest.mock import Mock

    s3 = Mock()
    monkeypatch.setattr(runs.release, "client", lambda: (s3, "public"))
    monkeypatch.setattr(runs.release, "read", lambda *args: (None, None))
    monkeypatch.setenv("SETUP_RESULT", "failure")
    runs.publish()
    first = s3.put_object.call_args.kwargs
    assert first["Key"] == "status/platform-runs.json" and first["IfNoneMatch"] == "*"
    failure, = json.loads(first["Body"])["runs"]
    assert failure["status"] == "failure" and failure["stages"][0]["step"] == "setup_restore"

    monkeypatch.setattr(runs.release, "read", lambda *args: (first["Body"], "old"))
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    monkeypatch.setenv("SETUP_RESULT", "success")
    monkeypatch.setenv("DATA_RESULT", "success")
    stage(job)
    runs.publish()
    retry = s3.put_object.call_args.kwargs
    assert retry["IfMatch"] == "old"
    assert b"secret" not in retry["Body"]
    assert [(r["attempt"], r["status"]) for r in json.loads(retry["Body"])["runs"]] == [
        (2, "success"), (1, "failure")]
