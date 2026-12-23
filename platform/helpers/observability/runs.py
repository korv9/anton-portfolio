"""Bounded public run history. Never copy CLI arguments, messages, credentials, rows or test SQL."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from helpers.core.config import PLATFORM, RAW
from helpers.publish import release
from helpers.storage.ingest_run import read_status

KEY = "status/platform-runs.json"
# Each command has a stable public label. Unknown argv must never become public.
SOURCES = {
    "ads.py --stream-only": "job_assistant", "ads.py --reconcile-only": "job_search",
    "ats.py --max-boards": "job_ats", "ats.py --discover-only": "ats_discovery",
    "links.py": "job_links", "jsearch.py": "job_jsearch",
    **{f"{name}.py": name for name in (
        "ted", "ted_results", "register", "annual_reports", "varsel", "companies", "web_discovery",
        "history", "industry", "seniority", "ted_nlp",
    )},
}
STEPS = {
    "helpers.storage.warehouse_store pull": "restore", "helpers.storage.warehouse_store push": "store",
    "dbt.cli.main build": "dbt", "helpers.publish.release publish": "validate_publish",
    **{f"{name}.py": name for name in ("names", "export", "features", "signals", "organisations")},
    **SOURCES,
}
LOG_IDS = {
    "jobtech_jobstream": "job_assistant", "jobtech_jobsearch": "job_search", "ats_boards": "job_ats",
    "jobtech_links": "job_links", "jsearch": "job_jsearch", "ted_awards": "ted",
    "web_discovery": "web_discovery", "ats_discovery": "ats_discovery",
    "bolagsverket_companies": "companies",
}
OUTCOMES = {"success", "failed", "degraded", "warning", "time_budget_exceeded", "skipped_budget", "skipped_disabled"}
IDENTIFIER = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]{0,255}")


def stamp(value, *, stockholm=False):
    """Only emit timezone-aware ISO timestamps. JobStream cursors use local civil time."""
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            if not stockholm:
                return None
            dt = dt.replace(tzinfo=ZoneInfo("Europe/Stockholm"))
        return dt.astimezone(UTC).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError):
        return None


def tail(path: Path):
    if path.is_file():
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 256_000))
            for line in f:
                try:
                    row = json.loads(line)
                    if isinstance(row, dict):
                        yield row
                except ValueError:
                    continue  # torn last line or partial first line at the seek boundary


def counts(data, *keys):
    return {k: data[k] for k in keys if type(data.get(k)) is int and data[k] >= 0}


def source_metrics(run, stage, history):
    source = stage["source"]
    metrics = {}
    for row in reversed(history):
        if LOG_IDS.get(row.get("source_id")) != source:
            continue
        finished = stamp(row.get("finished_at"))
        if not finished:
            continue
        cached = row.get("outcome") == "skipped_cached"
        if row.get("outcome") == "succeeded" and finished <= stage["completed_at"]:
            stage.setdefault("last_success_at", finished)
        if row.get("outcome") in {"succeeded", "partial_success"} and finished <= stage["completed_at"]:
            stage.setdefault("last_collection_at", finished)
        if not (stage["started_at"] <= finished <= stage["completed_at"]):
            if "last_success_at" in stage and "last_collection_at" in stage:
                break
            continue
        if source == "job_assistant":
            for key, name in (("cursor_before", "previous_cursor"), ("cursor_after", "cursor")):
                if value := stamp(row.get(key), stockholm=True):
                    run[name] = value
        if row.get("outcome") == "skipped_disabled":
            if stage["status"] == "success":
                stage["status"] = "skipped_disabled"
            continue
        if cached:
            if stage["status"] == "success":
                stage["status"] = "cached"
            if IDENTIFIER.fullmatch(str(row.get("cache_reason") or "")):
                stage["cache_reason"] = str(row["cache_reason"])
            continue
        if stage["status"] == "success" and row.get("outcome") in {"partial_success", "degraded", "failed"}:
            stage["status"] = "degraded"
        if row.get("outcome") in {"degraded", "failed"} and IDENTIFIER.fullmatch(str(row.get("error_code") or "")):
            stage["failure_reason"] = str(row["error_code"])
        if row.get("outcome") in {"partial_success", "succeeded"}:
            if source == "job_links" and "records_fetched" in counts(row, "records_fetched"):
                metrics["days_fetched"] = row["records_fetched"]
            elif source != "ats_discovery":
                metrics.update(counts(row, "records_fetched"))
                if source == "job_assistant":
                    metrics.update(counts(row, "records_new", "records_updated", "records_closed", "records_unchanged"))
            if source == "job_ats":
                data = read_status(RAW / "job_ats/status.json")
                metrics.update(counts(
                    data, "boards", "failed", "not_modified",
                    "positions", "carried_forward", "new_boards_polled",
                ))
                if "boards" in metrics and "failed" in metrics:
                    metrics["verified_boards"] = max(0, metrics["boards"] - metrics["failed"])
            if source == "web_discovery":
                data = read_status(RAW / "web_discovery/status.json")
                metrics.update(counts(
                    data, "queries", "new_candidates", "new_boards", "total_candidates", "remaining_budget",
                ))
    if source == "register" and stage["status"] != "success":
        # A paused or failed step keeps the time the stored register was really downloaded.
        if value := stamp(read_status(RAW / "job_assistant/register.json").get("fetched_at")):
            stage["last_success_at"] = stage["last_collection_at"] = value
    if source == "annual_reports":
        data = read_status(RAW / "job_assistant/annual_reports_status.json")
        if value := stamp(data.get("last_success_at")):
            stage["last_success_at"] = value
        if value := (stamp(data.get("source_updated_at")) or (stamp(data.get("last_checked_at")) if int(data.get("files_read") or 0) > 0 else None)):
            stage["last_collection_at"] = value
        if stage["started_at"] <= (stamp(data.get("started_at")) or "") <= stage["completed_at"]:
            metrics.update(counts(
                data, "files_attempted", "files_read", "files_remaining",
                "bytes_received", "retry_count", "estimated_runs_remaining",
            ))
            err_cat = data.get("error_category")
            if IDENTIFIER.fullmatch(str(err_cat or "")):
                stage["failure_reason"] = str(err_cat)
            # Normal bounded historical backlog: partial_success with files_read > 0 and no error_category.
            normal_backlog = (
                data.get("status") == "partial_success"
                and not err_cat
                and int(data.get("files_read") or 0) > 0
            )
            if normal_backlog:
                stage["cache_reason"] = "backlog_in_progress"
            if data.get("status") != "succeeded" and not normal_backlog and stage["status"] == "success":
                stage["status"] = "degraded"
    if metrics:
        stage["metrics"] = metrics


def quality(run, target):
    """Use only the current dbt invocation. Test names are identifiers, never error text."""
    result = read_status(target / "run_results.json")
    executed = stamp(result.get("metadata", {}).get("generated_at"))
    if not executed or not run["started_at"] <= executed <= run["completed_at"]:
        return
    nodes = read_status(target / "manifest.json").get("nodes", {})
    for row in result.get("results", []):
        uid, status = row["unique_id"], row["status"]
        if not uid.startswith(("test.", "unit_test.")) or status not in {"pass", "fail", "error", "skipped", "warn"}:
            continue
        run["tests"][status] += 1
        if status in {"pass", "skipped"} or len(run["failures"]) >= 20:
            continue
        node = nodes.get(uid, {})
        table = nodes.get(node.get("attached_node"), {})
        issue = {"name": "dbt", "status": status, **counts(row, "failures")}
        for key, value in (("name", node.get("name")), ("table", table.get("name")), ("column", node.get("column_name"))):
            if IDENTIFIER.fullmatch(value or ""):
                issue[key] = value
        run["failures"].append(issue)


def publication(s3, bucket, run):
    data, _ = release.read(s3, bucket, release.CURRENT)
    pointer = json.loads(data)["groups"]["job-assistant"]
    manifest = release.group_manifest(s3, bucket, pointer)
    if manifest["group"] != "job-assistant" or not re.fullmatch("[a-f0-9]{64}", manifest["release"]):
        raise ValueError("Invalid job release")
    run["release"] = manifest["release"]
    run["published_at"] = stamp(manifest["published_at"])
    rows = manifest["reconcile"]["rows"]
    for key in ("ads", "links", "employers", "organisations"):
        path = f"job-assistant/{key}.json"
        if path in counts(rows, path):
            run["metrics"][key] = rows[path]


def collect(s3, bucket):
    workflow, status = os.environ["SUBJECTS"], os.environ["DATA_RESULT"]
    if workflow not in {"job_assistant", "job_enrichment"} or status not in {"success", "failure", "cancelled"}:
        raise ValueError("Unknown workflow or status")
    start = datetime.fromisoformat(os.environ["PLATFORM_STARTED"])
    end = datetime.now(UTC)
    run = dict(id=os.environ["GITHUB_RUN_ID"], attempt=int(os.environ["GITHUB_RUN_ATTEMPT"]),
               workflow=workflow, status=status, trigger=os.environ["GITHUB_EVENT_NAME"],
               sha=os.environ["GITHUB_SHA"], started_at=stamp(start.isoformat()), completed_at=stamp(end.isoformat()),
               duration_seconds=round((end - start).total_seconds(), 2), metrics={}, stages=[], tests=Counter(), failures=[])
    if os.environ.get("SETUP_RESULT") == "failure":
        run["stages"].append(dict(step="setup_restore", status="failed", started_at=run["started_at"],
                                  completed_at=run["completed_at"], duration_seconds=run["duration_seconds"]))
        return run
    history = list(tail(RAW / "_state/source_runs.jsonl"))
    for event in tail(Path(os.environ["PLATFORM_STEPS"])):
        step = event.get("step")
        if step not in STEPS or event.get("status") not in OUTCOMES or event.get("run_id") != run["id"]:
            continue
        stage = {"step": STEPS[step], "status": event["status"], "started_at": stamp(event["started_at"]),
                 "completed_at": stamp(event["completed_at"]), "duration_seconds": float(event["duration_seconds"])}
        if step in SOURCES:
            stage["source"] = SOURCES[step]
            if event["status"] == "skipped_disabled" and IDENTIFIER.fullmatch(str(event.get("reason") or "")):
                stage["cache_reason"] = event["reason"]
            source_metrics(run, stage, history)
            if not stage.get("last_success_at") and stage["status"] == "success":
                stage["last_success_at"] = stage["completed_at"]
        if stage["status"] in {"degraded", "failed", "time_budget_exceeded", "skipped_budget", "warning"} and status == "success":
            run["status"] = "degraded"
        run["stages"].append(stage)
    if workflow == "job_assistant":
        quality(run, PLATFORM / "target/job_assistant")
        if os.environ.get("PUBLICATION_RESULT") == "success":
            try:
                publication(s3, bucket, run)
            except Exception:
                # The command timeline remains valuable if verification is unavailable.
                print("::warning::Could not verify the active release for this run")
    return run


def merge(body, run):
    """A replay of the same GitHub attempt replaces its snapshot, never a later attempt."""
    doc = json.loads(body) if body else {"version": 1, "runs": []}
    if doc["version"] != 1:
        raise ValueError("Unsupported run history")
    previous = [r for r in doc["runs"] if (r["id"], r["attempt"]) != (run["id"], run["attempt"])]
    rows = sorted([run, *previous], key=lambda r: r["started_at"], reverse=True)
    return {"version": 1, "runs": rows[:60]}


def publish():
    """The workflow holds the warehouse writer lock. Reject unexpected concurrent changes."""
    s3, bucket = release.client()
    run = collect(s3, bucket)
    previous, etag = release.read(s3, bucket, KEY)
    condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
    body = json.dumps(merge(previous, run), allow_nan=False, separators=(",", ":")).encode()
    s3.put_object(Bucket=bucket, Key=KEY, Body=body, ContentType="application/json",
                  CacheControl=release.SHORT, **condition)
    from orchestration import pipeline_quality
    pipeline_quality.write_summary(
        "\n" + pipeline_quality.format_run_summary(
            run.get("stages", []),
            workflow=run.get("workflow", ""),
            status=run.get("status", ""),
            duration_seconds=run.get("duration_seconds"),
            tests=dict(run.get("tests") or {}),
        )
    )
