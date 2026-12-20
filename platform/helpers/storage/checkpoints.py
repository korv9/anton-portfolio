"""Unified incremental checkpoints and append-only source run logging under warehouse/raw/_state/.

All Bronze ingests share one atomic checkpoint registry (`_state/checkpoints.json`) and one
append-only run log (`_state/source_runs.jsonl`). A checkpoint value is committed only *after*
raw data and store files have been written idempotently to disk; failures record status without
advancing the cursor.
"""
from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from helpers.core.io import write_json
from helpers.storage import rawstore

CHECKPOINT_TYPES = frozenset({"stream_date", "cursor", "etag", "last_modified", "last_successful_run"})
CHECKPOINT_STATUSES = frozenset({"ok", "degraded", "failed"})
RUN_OUTCOMES = frozenset({"succeeded", "partial_success", "degraded", "failed", "skipped_cached", "skipped_disabled"})


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_run_id() -> str:
    return str(uuid.uuid4())


def state_dir() -> Path:
    return rawstore.RAW / "_state"


def checkpoints_path() -> Path:
    return state_dir() / "checkpoints.json"


def source_runs_path() -> Path:
    return state_dir() / "source_runs.jsonl"


def _key(source_id: str, partition_key: str) -> str:
    return f"{source_id}::{partition_key}"


def _read_all() -> dict[str, dict[str, Any]]:
    path = checkpoints_path()
    if not path.exists():
        return {}
    # Never replace unreadable shared state with one source's fresh checkpoint.
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not all(isinstance(v, dict) for v in data.values()):
        raise ValueError(f"Invalid checkpoint registry: {path}")
    return data


def get_checkpoint(
    source_id: str,
    partition_key: str = "default",
    *,
    legacy_value: str | None = None,
    checkpoint_type: str = "cursor",
) -> dict[str, Any] | None:
    """Return the stored checkpoint for (source_id, partition_key), or a migrated legacy view."""
    entry = _read_all().get(_key(source_id, partition_key))
    if isinstance(entry, dict):
        if entry.get("checkpoint_value") is None and legacy_value is not None:
            return {**entry, "checkpoint_value": legacy_value, "migrated_from_legacy": True}
        return entry
    if legacy_value is not None:
        return {
            "source_id": source_id,
            "partition_key": partition_key,
            "checkpoint_type": checkpoint_type,
            "checkpoint_value": legacy_value,
            "last_seen_external_id": None,
            "last_run_id": None,
            "status": "ok",
            "updated_at": None,
            "migrated_from_legacy": True,
        }
    return None


def commit_checkpoint(
    source_id: str,
    *,
    checkpoint_type: str,
    checkpoint_value: str | None,
    partition_key: str = "default",
    last_seen_external_id: str | None = None,
    last_run_id: str | None = None,
    status: str = "ok",
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Atomically commit a checkpoint after data writes have succeeded."""
    if checkpoint_type not in CHECKPOINT_TYPES:
        raise ValueError(f"Unsupported checkpoint_type: {checkpoint_type!r}")
    if status not in CHECKPOINT_STATUSES:
        raise ValueError(f"Unsupported checkpoint status: {status!r}")
    all_cp = _read_all()
    entry: dict[str, Any] = {
        "source_id": source_id,
        "partition_key": partition_key,
        "checkpoint_type": checkpoint_type,
        "checkpoint_value": checkpoint_value,
        "last_seen_external_id": last_seen_external_id,
        "last_run_id": last_run_id,
        "status": status,
        "updated_at": updated_at or utc_now(),
    }
    all_cp[_key(source_id, partition_key)] = entry
    write_json(checkpoints_path(), all_cp, indent=1, sort_keys=True, allow_nan=False, atomic=True)
    return entry


def record_checkpoint_failure(
    source_id: str,
    *,
    partition_key: str = "default",
    checkpoint_type: str = "cursor",
    fallback_value: str | None = None,
    last_run_id: str | None = None,
    status: str = "failed",
    updated_at: str | None = None,
) -> dict[str, Any]:
    """Record a failed/degraded run on the checkpoint WITHOUT advancing checkpoint_value."""
    if status not in ("degraded", "failed"):
        raise ValueError(f"Failure status must be 'degraded' or 'failed', got {status!r}")
    prev = get_checkpoint(source_id, partition_key, legacy_value=fallback_value, checkpoint_type=checkpoint_type) or {}
    return commit_checkpoint(
        source_id,
        partition_key=partition_key,
        checkpoint_type=prev.get("checkpoint_type") or checkpoint_type,
        checkpoint_value=prev.get("checkpoint_value"),
        last_seen_external_id=prev.get("last_seen_external_id"),
        last_run_id=last_run_id,
        status=status,
        updated_at=updated_at,
    )


def record_source_run(
    *,
    source_id: str,
    outcome: str,
    started_at: str,
    finished_at: str | None = None,
    run_id: str | None = None,
    github_run_id: str | None = None,
    partition_key: str = "default",
    records_fetched: int = 0,
    records_new: int = 0,
    records_updated: int = 0,
    records_closed: int = 0,
    records_unchanged: int = 0,
    cursor_before: str | None = None,
    cursor_after: str | None = None,
    http_status: int | None = None,
    error_code: str | None = None,
    error_message: str | None = None,
    cache_reason: str | None = None,
) -> dict[str, Any]:
    """Append one structured source run record to warehouse/raw/_state/source_runs.jsonl."""
    if outcome not in RUN_OUTCOMES:
        raise ValueError(f"Unsupported run outcome: {outcome!r}")
    row: dict[str, Any] = {
        "run_id": run_id or new_run_id(),
        "github_run_id": github_run_id if github_run_id is not None else (os.environ.get("GITHUB_RUN_ID") or None),
        "source_id": source_id,
        "partition_key": partition_key,
        "started_at": started_at,
        "finished_at": finished_at or utc_now(),
        "outcome": outcome,
        "records_fetched": max(0, int(records_fetched)),
        "records_new": max(0, int(records_new)),
        "records_updated": max(0, int(records_updated)),
        "records_closed": max(0, int(records_closed)),
        "records_unchanged": max(0, int(records_unchanged)),
        "cursor_before": cursor_before,
        "cursor_after": cursor_after,
        "http_status": int(http_status) if http_status is not None else None,
        "error_code": error_code[:80] if error_code else None,
        # This log is public. Exceptions can contain request credentials or source payloads.
        "error_message": None,
        "cache_reason": cache_reason[:64] if cache_reason else None,
    }
    rawstore.append_jsonl(source_runs_path(), row)
    return row
