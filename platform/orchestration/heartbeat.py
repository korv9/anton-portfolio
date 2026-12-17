"""Check ingestion, active publication and the delivered JobStream cursor against the SLA.

    PYTHONPATH=platform python platform/orchestration/heartbeat.py    # public files
    python platform/orchestration/heartbeat.py --status status.json  # a local copy, ingestion only
    python platform/orchestration/heartbeat.py --status status.json --current current.json --job-status jobs.json

The public check verifies the release manifest and status bytes against the same active pointer.
Local copies are trusted and only the supplied files are checked. Print Markdown for the freshness
issue and exit 1 if any checked timestamp is stale, missing, invalid or in the future.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path

from helpers.validation.freshness import duration as duration, problem

ROOT = Path(__file__).resolve().parents[2]
KEY = "status/ingestion.json"
CURRENT = "manifests/current.json"
JOB_STATUS = "job-assistant/status.json"


def last_success(entry: dict) -> str | None:
    """When the subject last ingested successfully; older status files carry only the last run."""
    if entry.get("outcome") == "success":
        return entry.get("recorded_at")
    return entry.get("last_success_at")


def stale(subjects: dict, status: dict, now: datetime, current: dict | None = None,
          job_status: dict | None = None) -> dict[str, str]:
    """Report each clock independently. A new release may still carry an old cursor."""
    recorded = status.get("subjects", {})
    groups = current.get("groups", {}) if current is not None else {}
    found = {}
    for name, subject in subjects.items():
        within = subject["sla"]["fresh_within"]
        if within == "none":
            continue
        reasons = []
        if any("ingest" in step for step in subject["steps"]):
            entry = recorded.get(name) if isinstance(recorded, dict) else None
            has_required = any("ingest" in step and not step.get("optional") for step in subject["steps"])
            if has_required or not isinstance(entry, dict):
                since = last_success(entry) if isinstance(entry, dict) else None
                reasons.append(problem("last successful ingestion", since, now, within))
            else:
                # All-optional enrichment subject: never hide hard failures (exit 1) or total failure,
                # but allow soft exit-3 degradations with verified progress to satisfy freshness via
                # last_completed_at so a bounded backfill or optional credential gap does not mask staleness.
                if entry.get("steps_failed", 0) > 0:
                    reasons.append(f"enrichment step failure ({entry['steps_failed']} step(s) failed)")
                if entry.get("outcome") == "failure":
                    since = last_success(entry) or entry.get("last_completed_at")
                    reasons.append(problem("last successful ingestion", since, now, within))
                else:
                    since = last_success(entry) or entry.get("last_completed_at")
                    reasons.append(problem("last completed ingestion", since, now, within))
        group = subject.get("group")
        if group and current is not None:
            pointer = groups.get(group) if isinstance(groups, dict) else None
            since = pointer.get("published_at") if isinstance(pointer, dict) else None
            reasons.append(problem(f"{group} active release published_at", since, now, within))
        if group == "job-assistant" and job_status is not None:
            reasons.append(problem("JobStream fetched_until", job_status.get("fetched_until"), now, within,
                                   stockholm=True))
        if any(reasons):
            found[name] = ". ".join(filter(None, reasons))
    return found


def published(key: str, current: dict | None = None) -> bytes:
    from helpers.publish import restore
    if key in (KEY, CURRENT):
        return restore.fetch(key, fresh=True)
    pointer = current["groups"]["job-assistant"]
    release = pointer["release"]
    prefix = f"releases/job-assistant/{release}/"
    if (current.get("schema_version") != 2 or not restore.RELEASE.fullmatch(release)
            or pointer["key"] != prefix + "manifest.json"):
        raise ValueError("Invalid active pointer")
    manifest = json.loads(restore.checked(restore.fetch(pointer["key"]), pointer, "job-assistant"))
    if (manifest["schema_version"] != 2 or manifest["group"] != "job-assistant"
            or manifest["release"] != release or manifest["published_at"] != pointer["published_at"]):
        raise ValueError("Manifest differs from active pointer")
    entry = manifest["files"][JOB_STATUS]
    if entry["key"] != prefix + "files/" + JOB_STATUS:
        raise ValueError("Status outside active release")
    return restore.checked(restore.fetch(entry["key"]), entry, JOB_STATUS)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--status", type=Path, help="A local status file instead of the published one")
    parser.add_argument("--current", type=Path, help="A local manifests/current.json, with --status")
    parser.add_argument("--job-status", type=Path, help="A local job-assistant/status.json, with --status")
    args = parser.parse_args()
    if not args.status and (args.current or args.job_status):
        parser.error("local files require --status")
    import yaml
    subjects = yaml.safe_load((ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8"))["subjects"]

    def read(key: str, path: Path | None, current=None) -> dict:
        try:
            value = json.loads(path.read_bytes() if path else published(key, current))
            if not isinstance(value, dict):
                raise TypeError
            return value
        except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
            print(f"- Cannot read or verify `{key}` ({type(error).__name__})")
            return {}

    status = read(KEY, args.status)
    current = read(CURRENT, args.current) if args.current or not args.status else None
    jobs = read(JOB_STATUS, args.job_status, current) if args.job_status or not args.status else None
    issues = stale(subjects, status, datetime.now(UTC), current, jobs)
    for name, reason in issues.items():
        print(f"- `{name}`: {reason}")
    return int(bool(issues))


if __name__ == "__main__":
    sys.exit(main())
