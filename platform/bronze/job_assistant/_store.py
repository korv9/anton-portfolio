"""Shared raw-store helpers for job_assistant Bronze ingestors.

Single source of truth for `store_dir`, `write_atomic`, `load_ads`, and `save_ads`,
preventing Bronze ingestors from cross-importing each other.
"""
from __future__ import annotations

import json
from pathlib import Path

from helpers.core.io import write_json
from helpers.storage import rawstore

SOURCE = "job_assistant"


def store_dir() -> Path:
    return rawstore.RAW / SOURCE


def write_atomic(path: Path, value: object) -> None:
    write_json(path, value, indent=1, sort_keys=True, allow_nan=False, atomic=True)


def load_ads(path: Path) -> dict:
    """The store by ad id; on disk it is a JSON array sorted by id, so dbt reads one row per ad."""
    return {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}


def save_ads(path: Path, ads: dict) -> None:
    write_atomic(path, [ads[k] for k in sorted(ads)])
