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
