"""What each run changed and how its tests went, kept beside the warehouse.

Sensor: after the ingest, each subject's raw sources' fetch logs say what this run fetched. A line
names its run (`run_id`) and subject (rawstore.lineage), so the build counts, per subject, the
files whose bytes changed, the ones the server answered 304 for, the ones refetched unchanged,
and the failed requests, including the lanes' fetches, whose logs it pulls. The counts go to the
log and the step summary. Nothing is skipped on them: the build rebuilds the warehouse from the
raw files every run, and an unchanged release uploads nothing (helpers.publish.release).

DQ history: after every dbt step, its test results (run_results.json) are written as one JSON
line per test under features/quality/dq_results/<subject>/, one file per run and step. They are
stored with the feature files and read by the quality model stg_dq_results, so a test's history
across runs can be queried in the warehouse.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

from helpers.storage import rawstore

DQ = "quality/dq_results"


def run_id() -> str:
    return os.environ.get("GITHUB_RUN_ID") or "local"


def sensor(name: str, raw: list[str], run: str | None = None) -> dict[str, int]:
    """This run's fetches by `name` in the fetch logs of its raw sources."""
    run = run or run_id()
    counts = {"changed": 0, "not_modified": 0, "unchanged": 0, "failed": 0}
    for source in dict.fromkeys(path.split("/")[0] for path in raw):
        log = rawstore.RAW / source / "_manifest.jsonl"
        if not log.is_file():
            continue
        with log.open(encoding="utf-8") as lines:
            for line in lines:
                if f'"{run}"' not in line:  # cheap filter before parsing a long log
                    continue
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if record.get("run_id") != run or record.get("subject") != name:
                    continue
                key = ("failed" if record.get("error") else "not_modified" if record.get("not_modified")
                       else "changed" if record.get("changed") else "unchanged")
                counts[key] += 1
    return counts


def report(rows: dict[str, dict[str, int]]) -> str:
    """A Markdown table of sensor counts, for the log and $GITHUB_STEP_SUMMARY."""
    lines = ["| subject | changed | not modified (304) | refetched unchanged | failed |",
             "|---|---:|---:|---:|---:|"]
    lines += [f"| {name} | {c['changed']} | {c['not_modified']} | {c['unchanged']} | {c['failed']} |"
              for name, c in rows.items()]
    return "\n".join(lines)


def write_summary(text: str) -> None:
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as summary:
            summary.write(text + "\n")


def step_name(argv: list[str]) -> str:
    """Short, credential-free step label from an argv list."""
    if argv[1:2] == ["-m"]:
        return " ".join(argv[2:4]) if len(argv) > 3 and not argv[3].startswith("-") else argv[2]
    step = Path(argv[1]).name
    if step in {"ads.py", "ats.py"} and len(argv) > 2:
        step += " " + argv[2]
    return step


def _md_escape(value: object) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ").replace("\r", " ")


_SUMMARY_METRIC_KEYS = (
    "queries", "new_candidates", "new_boards", "total_candidates", "remaining_budget",
    "boards", "verified_boards", "failed", "new_boards_polled", "positions", "carried_forward",
    "records_fetched", "records_new", "records_updated", "records_closed",
    "days_fetched", "files_read", "files_remaining", "estimated_runs_remaining", "retry_count",
)


def _format_stage_details(stage: dict) -> str:
    parts: list[str] = []
    metrics = stage.get("metrics") or {}
    for key in _SUMMARY_METRIC_KEYS:
        val = metrics.get(key)
        if isinstance(val, int):
            parts.append(f"{key}={val}")
    if reason := stage.get("failure_reason") or (
            stage.get("cache_reason") if stage.get("status") == "skipped_disabled" else None):
        parts.append(f"reason={_md_escape(reason)}")
    return ", ".join(parts) if parts else "—"


def format_run_summary(
    stages: list[dict],
    *,
    workflow: str = "",
    status: str = "",
    duration_seconds: float | None = None,
    tests: dict[str, int] | None = None,
) -> str:
    """Format a compact Databricks-style Markdown execution summary for GITHUB_STEP_SUMMARY."""
    ok = sum(1 for s in stages if s.get("status") in ("success", "warning", "cached", "skipped_disabled"))
    deg = sum(1 for s in stages if s.get("status") in ("degraded", "time_budget_exceeded", "skipped_budget"))
    fail = sum(1 for s in stages if s.get("status") == "failed")
    header = f"### Execution summary — {_md_escape(workflow or 'pipeline')}"
    meta = f"**Status:** `{_md_escape(status or 'unknown')}` · **Stages:** {ok} ok, {deg} degraded/skipped, {fail} failed"
    if duration_seconds is not None:
        meta += f" · **Duration:** {duration_seconds:.1f}s"
    lines = [header, "", meta, ""]
    if stages:
        lines += ["| Stage | Status | Duration | Details |", "|---|---|---:|---|"]
        for s in stages:
            st = str(s.get("status") or "unknown")
            badge = f"**{st}**" if st not in ("success", "cached", "skipped_disabled") else st
            dur = s.get("duration_seconds")
            dur_str = f"{float(dur):.1f}s" if isinstance(dur, (int, float)) else "—"
            details = _format_stage_details(s)
            lines.append(f"| `{_md_escape(s.get('step', 'unknown'))}` | {badge} | {dur_str} | {details} |")
    if tests:
        t_pass = tests.get("pass", 0)
        t_fail = tests.get("fail", 0) + tests.get("error", 0)
        t_warn = tests.get("warn", 0)
        lines += ["", f"**dbt tests:** {t_pass} passed, {t_warn} warn, {t_fail} failed"]
    return "\n".join(lines)


def report_step(argv: list[str], status: str, duration: float, *, timeout_seconds: float | None = None,
                reason: str | None = None) -> None:
    """Keep arguments and environment values out of the metrics and job summary."""
    step = step_name(argv)
    completed = datetime.now(timezone.utc)
    event = {"run_id": run_id(), "workflow": os.environ.get("GITHUB_WORKFLOW"),
             "subject": os.environ.get("PORTFOLIO_SUBJECT"), "step": step, "status": status,
             "started_at": (completed - timedelta(seconds=duration)).isoformat(timespec="seconds"),
             "completed_at": completed.isoformat(timespec="seconds"), "duration_seconds": round(duration, 2)}
    if timeout_seconds is not None and timeout_seconds > 0:
        event["timeout_seconds"] = round(float(timeout_seconds), 1)
        event["remaining_budget_seconds"] = round(max(0.0, float(timeout_seconds) - duration), 1)
    if reason:
        event["reason"] = reason
    line = json.dumps(event)
    print("pipeline_step " + line, flush=True)
    if path := os.environ.get("PLATFORM_STEPS"):
        try:
            with open(path, "a", encoding="utf-8") as events:
                events.write(line + "\n")
        except OSError:
            print("::warning::Could not save pipeline timing")
    label = f"**{status}**" if status != "success" else status
    write_summary(f"- `{step}` {label} ({duration:.1f}s)")


def record_dq(features: Path, subject: str, target_dir: Path, step: int, since: float) -> Path | None:
    """Write the tests of the dbt step that just ran; None when it left no results of its own."""
    results = target_dir / "run_results.json"
    if not results.is_file() or results.stat().st_mtime < since:
        return None  # dbt stopped before writing, or the file is an earlier run's
    found = json.loads(results.read_text(encoding="utf-8"))
    executed = found.get("metadata", {}).get("generated_at")
    run = run_id()
    rows = [{"run_id": run, "subject": subject, "target": target_dir.name, "executed_at": executed,
             "unique_id": r["unique_id"], "status": r["status"], "failures": r.get("failures"),
             "execution_time": r.get("execution_time"), "message": (r.get("message") or "")[:500] or None}
            for r in found.get("results", []) if r.get("unique_id", "").startswith(("test.", "unit_test."))]
    attempt = os.environ.get("GITHUB_RUN_ATTEMPT") or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = features / DQ / subject / f"{run}-{attempt}-{step}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    # ponytail: one small file per run and step, kept forever; prune by date when the folder grows.
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows),
                    encoding="utf-8", newline="\n")
    return path


if __name__ == "__main__":
    from helpers.observability.runs import publish

    publish()
