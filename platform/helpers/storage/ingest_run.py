"""Shared Bronze ingestion helpers: status tracking, daily cadence gates, and safe soft failures.

Optional Bronze sources exit with DEGRADED (3) after recording their error in `status.json`,
preserving previously stored raw files so downstream dbt builds and releases keep working.
"""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from helpers.core.io import write_json
from helpers.storage import checkpoints, rawstore

DEGRADED = 3
new_run_id = checkpoints.new_run_id
get_checkpoint = checkpoints.get_checkpoint
commit_checkpoint = checkpoints.commit_checkpoint
record_checkpoint_failure = checkpoints.record_checkpoint_failure
record_source_run = checkpoints.record_source_run


def utc_now() -> str:
    """Current UTC timestamp in ISO-8601 seconds precision."""
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_status(path: Path) -> dict[str, Any]:
    """Read a JSON status/state file, returning {} if absent or corrupted."""
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def already_ran_today(path: Path, *, day_key: str = "day", today: str | None = None) -> bool:
    """Return True if `path` already recorded today's date, unless PORTFOLIO_FULL_REFRESH is set."""
    if rawstore.full_refresh():
        return False
    today = today or date.today().isoformat()
    return read_status(path).get(day_key) == today


def record_ok(path: Path, extra: dict[str, Any] | None = None, *,
              stamp: str | None = None) -> dict[str, Any]:
    """Atomically write a successful run status (disallowing NaN/Infinity)."""
    payload: dict[str, Any] = {"last_ok": stamp or utc_now(), **(extra or {})}
    write_json(path, payload, indent=1, sort_keys=True, allow_nan=False, atomic=True)
    return payload


def record_error(path: Path, error: Exception, *, stamp: str | None = None,
                 preserve_previous: bool = True) -> dict[str, Any]:
    """Atomically record a failed run in status.json without clobbering prior metadata."""
    base = read_status(path) if preserve_previous else {}
    payload: dict[str, Any] = {
        **base,
        "last_error": stamp or utc_now(),
        "error": type(error).__name__,
        "http_status": getattr(getattr(error, "response", None), "status_code", None),
    }
    write_json(path, payload, indent=1, sort_keys=True, allow_nan=False, atomic=True)
    return payload
