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
