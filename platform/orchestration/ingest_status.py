"""Record how a subject's ingestion went, for the tech panel: status/ingestion.json.

platform/orchestration/pipeline.py calls record() after a subject's ingest steps, whether they succeeded or
failed. The file holds one entry per subject: when it ran, the outcome and its error, the
GitHub run, and per raw source what the fetch log (raw/<source>/_manifest.jsonl) says, with the
fetches, changes and failed requests of this run. The sources are the first segment of the
subject's `raw` paths in pipeline.yml.

The file is written to frontend/public/data/status/ (git-ignored, read by the dev server) and,
in GitHub Actions with R2 credentials, merged into the uncached copy in object storage, outside
any release, so a run that publishes nothing still shows that it ran.
"""
from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from helpers.core.config import PUBLIC
from helpers.storage import ingest_run, rawstore
from orchestration.heartbeat import last_success

KEY = "status/ingestion.json"
LOCAL = PUBLIC / KEY
CREDENTIALS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")


def sources(subject: dict) -> list[str]:
    return list(dict.fromkeys([p.split("/")[0] for p in subject.get("raw", [])]
                              + subject.get("sources", [])))


def entry(
    subject: dict,
    started: str,
    error: str | None,
    warnings: list[str] | None = None,
    *,
    step_outcomes: list[dict] | None = None,
) -> dict:
    server, repository, run = (os.environ.get(k) for k in
                               ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"))
    now = datetime.now(UTC)
    required = any("ingest" in step and not step.get("optional") for step in subject.get("steps", []))
    warn_list = warnings or []
    outcomes = step_outcomes or []
    if outcomes:
        steps_succeeded = sum(1 for s in outcomes if s.get("status") in ("success", "warning"))
        steps_degraded = sum(1 for s in outcomes if s.get("status") in ("degraded", "time_budget_exceeded", "skipped_budget"))
        steps_failed = sum(1 for s in outcomes if s.get("status") == "failed")
    else:
        steps_degraded = sum(1 for w in warn_list if w.startswith(("exit 3:", "time_budget_exceeded", "skipped_budget")))
        steps_failed = sum(1 for w in warn_list if w.startswith("exit ") and not w.startswith("exit 3:"))
        steps_succeeded = 0
    all_optional_failed = (not required) and bool(outcomes) and steps_succeeded == 0
    outcome = (
        "failure"
        if error or all_optional_failed
        else "degraded"
        if warn_list and not required
        else "success"
    )
    recorded_at = now.isoformat(timespec="seconds")
    value = {
        "recorded_at": recorded_at,
        "started_at": started,
        "duration_seconds": round((now - datetime.fromisoformat(started)).total_seconds(), 2),
        "outcome": outcome,
        "error": error,
        "warnings": warn_list,
        "github_run": f"{server}/{repository}/actions/runs/{run}" if run else None,
        "sources": [rawstore.fetch_summary(s, since=started) for s in sources(subject)],
    }
    if outcomes:
        value["steps_succeeded"] = steps_succeeded
        value["steps_degraded"] = steps_degraded
        value["steps_failed"] = steps_failed
        value["steps_disabled"] = sum(1 for s in outcomes if s.get("status") == "skipped_disabled")
    if outcome == "success" or (outcome == "degraded" and steps_succeeded > 0 and steps_failed == 0):
        value["last_completed_at"] = recorded_at
    if any("/annual_reports.py" in step.get("ingest", "") for step in subject.get("steps", [])):
        # Keep the source's own timestamps. An interrupted run may leave an older report.
        report = ingest_run.read_status(rawstore.RAW / "job_assistant/annual_reports_status.json")
        public = ("status", "started_at", "last_checked_at", "last_success_at", "source_updated_at",
                  "files_attempted", "files_read", "files_remaining", "duration_seconds", "bytes_received",
                  "retry_count", "error_category", "latest_available_file", "latest_committed_file")
        value["annual_reports"] = {key: report[key] for key in public if key in report
                                   and isinstance(report[key], (str, int, float, type(None)))}
    return value


def merged(current: bytes | None, name: str, value: dict) -> dict:
    try:
        status = json.loads(current) if current else {}
    except ValueError:
        status = {}
    subjects = status.get("subjects", {})
    # A failed run keeps the time of the last success, which data-heartbeat.yml compares with the SLA.
    previous = subjects.get(name) if isinstance(subjects.get(name), dict) else {}
    if since := last_success(value) or last_success(previous):
        value = {**value, "last_success_at": since}
    if completed := value.get("last_completed_at") or previous.get("last_completed_at"):
        value = {**value, "last_completed_at": completed}
    return {"subjects": {**subjects, name: value}}


def write_merged(s3, bucket: str, name: str, value: dict, attempts: int = 5) -> None:
    """Merge one subject into the stored file with a conditional write. The build's parallel ingest
    lanes record at the same time; a write that lost the race (412) reads the new file and retries."""
    from botocore.exceptions import ClientError
    for attempt in range(attempts):
        try:
            current = s3.get_object(Bucket=bucket, Key=KEY)
            body, condition = current["Body"].read(), {"IfMatch": current["ETag"]}
        except s3.exceptions.NoSuchKey:
            body, condition = None, {"IfNoneMatch": "*"}
        try:
            s3.put_object(Bucket=bucket, Key=KEY,
                          Body=json.dumps(merged(body, name, value), indent=1).encode(),
                          ContentType="application/json", CacheControl="no-cache, max-age=0",
                          **condition)
            return
        except ClientError as error:
            code = error.response.get("Error", {}).get("Code")
            lost_race = code in ("PreconditionFailed", "412", "ConditionalRequestConflict")
            if not lost_race or attempt == attempts - 1:
                raise
            time.sleep(1 + attempt)


def record(
    name: str,
    subject: dict,
    started: str,
    error: str | None,
    warnings: list[str] | None = None,
    *,
    step_outcomes: list[dict] | None = None,
) -> None:
    value = entry(subject, started, error, warnings, step_outcomes=step_outcomes)
    LOCAL.parent.mkdir(parents=True, exist_ok=True)
    local = merged(LOCAL.read_bytes() if LOCAL.is_file() else None, name, value)
    LOCAL.write_text(json.dumps(local, indent=1) + "\n", encoding="utf-8")
    if os.environ.get("GITHUB_ACTIONS") != "true" or not all(os.environ.get(k) for k in CREDENTIALS):
        return
    from helpers.storage.upload import client
    s3, bucket = client()
    write_merged(s3, bucket, name, value)
    print(f"  recorded ingestion of {name} in {KEY}")


if __name__ == "__main__":
    # Self-check: a store line, a feed line with an error, a checkpoint and a torn final line.
    import tempfile
    with tempfile.TemporaryDirectory() as temp:
        rawstore.RAW = Path(temp)
        (rawstore.RAW / "a").mkdir()
        (rawstore.RAW / "a/_manifest.jsonl").write_text("\n".join(json.dumps(r) for r in [
            {"path": "x.json", "fetched_at": "2026-01-01T00:00:00+00:00", "bytes": 5, "changed": True},
            {"path": "x.json", "fetched_at": "2026-02-01T00:00:00+00:00", "bytes": 6, "changed": False},
            {"path": "_checkpoints/g.json", "fetched_at": "2026-03-01T00:00:00+00:00", "bytes": 1},
            {"source": "feed", "fetched_at": "2026-02-01T00:00:00+00:00", "error": "HTTP 503"},
        ]) + '\n{"path": "y')
        got = entry({"raw": ["a/sub", "a/_manifest.jsonl"], "sources": ["missing"]},
                    "2026-01-15T00:00:00+00:00", None)["sources"]
        assert got[0] == {"source_key": "a", "fetched_at": "2026-02-01T00:00:00+00:00",
                          "last_attempt_at": "2026-02-01T00:00:00+00:00",
                          "content_changed_at": "2026-01-01T00:00:00+00:00", "files": 1,
                          "bytes": 6, "fetched": 1, "changed": 0, "errors": 1}, got[0]
        assert got[1] == {"source_key": "missing", "fetched_at": None}
        assert merged(b'{"subjects": {"b": 1}}', "a", {"n": 2}) == {"subjects": {"b": 1, "a": {"n": 2}}}
        assert merged(b"torn", "a", {}) == {"subjects": {"a": {}}}
        ok = {"outcome": "success", "recorded_at": "2026-01-01T00:00:00+00:00"}
        failed = merged(json.dumps(merged(None, "a", ok)).encode(), "a", {"outcome": "failure"})
        assert failed["subjects"]["a"]["last_success_at"] == ok["recorded_at"], failed
    print("ok")
