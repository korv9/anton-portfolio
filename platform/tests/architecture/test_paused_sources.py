"""A paused source says so, keeps the time it was really collected, and hides no other failure."""
import json
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import pytest
import yaml

from helpers.observability import intelligence, runs
from helpers.storage import rawstore
from orchestration import heartbeat, ingest_status, pipeline, pipeline_quality

ROOT = Path(__file__).resolve().parents[3]
SUBJECT = yaml.safe_load((ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8"))["subjects"]["job_enrichment"]
PAUSED = {"register.py", "annual_reports.py"}
COLLECTED = "2026-12-21T16:20:33+00:00"


@pytest.fixture
def enrich(tmp_path, monkeypatch):
    """Run the real job_enrichment registry with fake commands; `failing` names scripts that exit 1."""
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(runs, "RAW", tmp_path)
    for step in SUBJECT["steps"]:
        if step.get("when_env"):
            monkeypatch.setenv(step["when_env"], "set")
    monkeypatch.delenv("BOLAGSVERKET_BULK_ENABLED", raising=False)
    for key, value in {"PLATFORM_STEPS": str(tmp_path / "events.jsonl"), "GITHUB_RUN_ID": "42",
                       "PLATFORM_STARTED": "2026-01-01T10:00:00Z", "GITHUB_RUN_ATTEMPT": "1", "GITHUB_SHA": "a" * 40,
                       "SUBJECTS": "job_enrichment", "DATA_RESULT": "success", "SETUP_RESULT": "success",
                       "GITHUB_EVENT_NAME": "schedule"}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    (tmp_path / "job_assistant").mkdir()
    (tmp_path / "job_assistant/register.json").write_text(json.dumps({"fetched_at": COLLECTED}), encoding="utf-8")
    (tmp_path / "job_assistant/annual_reports_status.json").write_text(json.dumps(
        {"status": "degraded", "error_category": "schema_error", "source_updated_at": COLLECTED,
         "started_at": COLLECTED, "files_read": 0}), encoding="utf-8")

    def go(failing=()):
        ran = []

        class Fake(pipeline.Runner):
            def __call__(self, argv, **_):
                step = pipeline_quality.step_name(argv)
                ran.append(step.split()[0])
                self.last_outcome = "failed" if ran[-1] in failing else "success"
                pipeline_quality.report_step(argv, self.last_outcome, 0.0)
                if ran[-1] in failing:
                    raise RuntimeError(f"exit 1: {step}")

        run = Fake(False)
        pipeline.run_subject("job_enrichment", SUBJECT, {"ingest"}, run)
        entry = ingest_status.entry(SUBJECT, datetime.now(UTC).isoformat(), None, run.warnings.get("job_enrichment"),
                                    step_outcomes=run.step_outcomes["job_enrichment"])
        late = heartbeat.stale({"job_enrichment": SUBJECT}, {"subjects": {"job_enrichment": entry}}, datetime.now(UTC))
        return ran, entry, late

    return go


def health(tmp_path):
    return intelligence._source_health(
        duckdb.connect(":memory:"), tmp_path, source_intel={}, ats_health={},
        annual_reports={"progress": {"status": "degraded", "source_updated_at": COLLECTED}})


def test_only_the_two_bulk_readers_are_paused_and_every_other_step_runs(enrich, tmp_path):
    ran, entry, late = enrich()
    scripts = [s["ingest"].split("/")[-1].split()[0] for s in SUBJECT["steps"]]
    assert ran == [s for s in scripts if s not in PAUSED]
    assert entry["outcome"] == "success" and entry["steps_disabled"] == 2 and entry["steps_failed"] == 0
    assert late == {}

    result = runs.collect(None, None)
    paused = {s["step"]: s for s in result["stages"] if s["status"] == "skipped_disabled"}
    assert set(paused) == {"register", "annual_reports"} and result["status"] == "success"
    for stage in paused.values():
        assert stage["cache_reason"] == "upstream_incident" and stage["last_collection_at"] == COLLECTED
    assert "last_success_at" not in paused["annual_reports"]  # it never completed a full scan
    assert "reason=upstream_incident" in pipeline_quality.format_run_summary(result["stages"])


def test_a_paused_source_shows_its_real_age(enrich, tmp_path):
    enrich()
    for source in ("register", "annual_reports"):
        row = health(tmp_path)[source]
        assert (row["execution_outcome"], row["health"], row["reason_code"]) == (
            "skipped_disabled", "disabled", "upstream_incident")
        assert row["last_collection_at"] == COLLECTED
        assert row["freshness"] == intelligence._freshness_state(COLLECTED, row["cadence_hours"], datetime.now(UTC))


def test_an_unrelated_failure_still_reaches_the_heartbeat(enrich):
    _, entry, late = enrich(failing={"varsel.py"})
    assert entry["steps_failed"] == 1 and "1 step(s) failed" in late["job_enrichment"]


def test_reactivation_ends_the_disabled_state_even_when_the_source_still_fails(enrich, tmp_path, monkeypatch):
    enrich()
    monkeypatch.setenv("BOLAGSVERKET_BULK_ENABLED", "true")
    ran, entry, late = enrich(failing={"register.py"})
    assert PAUSED <= set(ran) and entry["steps_disabled"] == 0 and late
    assert health(tmp_path)["register"]["health"] == "failed"
    assert health(tmp_path)["register"]["last_collection_at"] == COLLECTED
    assert health(tmp_path)["annual_reports"]["health"] == "degraded"  # its own status file speaks again
