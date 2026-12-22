"""Privacy-safe quarantine log for rejected raw payloads, contract violations, and corrupt state.

Writes strictly allowlisted diagnostic metadata (never raw payloads, URLs, query strings,
stack traces, or PII) to `warehouse/raw/_state/quarantine.jsonl` using the existing append-only
JSONL store. Public observability (`intelligence.json`) reads only aggregate counts via `summarize()`.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any

from helpers.core.config import RAW

SAFE_TOKEN_RE = re.compile(r"^[a-z0-9_.-]{1,64}$")
SAFE_REL_RE = re.compile(r"^[a-zA-Z0-9_./-]{1,160}$")

REASON_CODES = frozenset({
    "html_error_page",
    "invalid_json",
    "invalid_jsonl",
    "invalid_gzip",
    "invalid_zip",
    "invalid_xml",
    "type_swap",
    "schema_mismatch",
    "empty_payload",
    "shrink_guard",
    "contract_failed",
    "corrupt_existing_state",
})

SEVERITIES = frozenset({"info", "warn", "error", "critical"})


def quarantine_path(raw_root: Path = RAW) -> Path:
    return raw_root / "_state" / "quarantine.jsonl"


def _clean_token(value: object, allowed: frozenset[str], default: str) -> str:
    s = str(value or "").strip().lower()
    return s if s in allowed else default


def _clean_source(value: object) -> str:
    s = str(value or "").strip().lower()
    return s if SAFE_TOKEN_RE.match(s) else "unknown"


def _clean_relative(value: object) -> str | None:
    s = str(value or "").replace("\\", "/").strip()
    if not s or "://" in s or "@" in s or ".." in s:
        return None
    return s if SAFE_REL_RE.match(s) else None


def record(
    *,
    source_id: str,
    reason_code: str,
    severity: str = "error",
    relative_path: str | None = None,
    layer: str = "raw",
    payload_bytes: int | None = None,
    previous_bytes: int | None = None,
    affected_records: int | None = None,
    payload_sample: bytes | None = None,
    http_status: int | None = None,
    kept_previous: bool = True,
    raw_root: Path = RAW,
) -> dict[str, Any]:
    """Append one privacy-safe quarantine event to `_state/quarantine.jsonl`."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sha16 = hashlib.sha256(payload_sample).hexdigest()[:16] if payload_sample is not None else None
    entry: dict[str, Any] = {
        "quarantined_at": now,
        "run_id": os.environ.get("GITHUB_RUN_ID") or "local",
        "layer": _clean_source(layer),
        "source_id": _clean_source(source_id),
        "relative_path": _clean_relative(relative_path),
        "reason_code": _clean_token(reason_code, REASON_CODES, "contract_failed"),
        "severity": _clean_token(severity, SEVERITIES, "error"),
        "http_status": int(http_status) if isinstance(http_status, int) and not isinstance(http_status, bool) else None,
        "payload_bytes": int(payload_bytes) if isinstance(payload_bytes, int) and not isinstance(payload_bytes, bool) and payload_bytes >= 0 else None,
        "previous_bytes": int(previous_bytes) if isinstance(previous_bytes, int) and not isinstance(previous_bytes, bool) and previous_bytes >= 0 else None,
        "affected_records": int(affected_records) if isinstance(affected_records, int) and not isinstance(affected_records, bool) and affected_records >= 0 else None,
        "payload_sha256": sha16,
        "kept_previous": bool(kept_previous),
    }
    try:
        qpath = quarantine_path(raw_root)
        qpath.parent.mkdir(parents=True, exist_ok=True)
        with qpath.open("a", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(entry, separators=(",", ":"), ensure_ascii=False) + "\n")
    except OSError:
        pass
    return entry


def summarize(raw_root: Path = RAW, *, now: datetime | None = None) -> dict[str, Any]:
    """Aggregate quarantine counts safely for public `intelligence.json` (zero raw payloads/PII)."""
    path = quarantine_path(raw_root)
    if not path.exists():
        return {
            "availability": "not_initialized",
            "total_quarantined": 0,
            "last_24h": 0,
            "last_7d": 0,
            "latest_at": None,
            "by_source": {},
            "by_severity": {},
            "by_category": {},
        }
    ref_now = now or datetime.now(timezone.utc)
    cut_24h = ref_now - timedelta(hours=24)
    cut_7d = ref_now - timedelta(days=7)
    total = 0
    last_24h = 0
    last_7d = 0
    latest_at: str | None = None
    latest_dt: datetime | None = None
    by_source: Counter[str] = Counter()
    by_severity: Counter[str] = Counter()
    by_category: Counter[str] = Counter()

    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        total += 1
        src = _clean_source(rec.get("source_id"))
        sev = _clean_token(rec.get("severity"), SEVERITIES, "error")
        cat = _clean_token(rec.get("reason_code"), REASON_CODES, "contract_failed")
        by_source[src] += 1
        by_severity[sev] += 1
        by_category[cat] += 1
        ts_raw = rec.get("quarantined_at")
        if isinstance(ts_raw, str):
            try:
                ts = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= cut_24h:
                    last_24h += 1
                if ts >= cut_7d:
                    last_7d += 1
                if latest_dt is None or ts > latest_dt:
                    latest_dt = ts
                    latest_at = ts_raw
            except ValueError:
                pass

    return {
        "availability": "available" if total > 0 else "empty",
        "total_quarantined": total,
        "last_24h": last_24h,
        "last_7d": last_7d,
        "latest_at": latest_at,
        "by_source": dict(by_source.most_common(20)),
        "by_severity": dict(by_severity),
        "by_category": dict(by_category.most_common(20)),
    }
