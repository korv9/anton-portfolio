"""Raw-file contracts: how bronze reads a raw file is how rawstore checks it before writing it.

The contract of a raw path is the bronze source table that reads it: its dbt-duckdb
`external_location` in platform/bronze/**/*.yml. rawstore.store runs that reader on the
payload before the file is replaced, so a payload bronze could not read never becomes the stored
copy. One definition serves both ends; nothing is inferred twice.

A reader is fixed when it does not guess a schema from the data: `read_json`/`read_csv` with
`columns =`, and the readers whose schema the format fixes (`read_json_objects`, `read_text`,
`read_blob`, `read_parquet`). A source table may keep its columns in `meta.columns` (a mapping of
column to DuckDB type) and write `columns = {columns}` in its location; dbt-duckdb formats the
location with the table's meta, and so does `contract()`. INFERRED lists the tables that still
guess; it may only shrink.
"""
from __future__ import annotations

import gzip
import json
import re
import tempfile
from dataclasses import dataclass
from fnmatch import fnmatchcase
from functools import lru_cache
from pathlib import Path
from typing import Any

from helpers.core.config import RAW, ROOT
from helpers.core.io import write_json
from helpers.validation import quarantine, rawstore_validate

BRONZE = ROOT / "platform" / "bronze"
RAW_VAR = re.compile(r"\{\{\s*env_var\('PORTFOLIO_RAW',\s*'[^']*'\)\s*\}\}")
RAW_LITERAL = re.compile(r"'@RAW@/([^']+)'")
READER = re.compile(r"\s*(\w+)\s*\(")
FIXED_BY_FORMAT = frozenset({"read_json_objects", "read_text", "read_blob", "read_parquet"})

# ponytail: the tables whose reader still infers its schema from the data. The build's
# raw_schemas.py report gives each one's current columns; a table leaves this list when its
# location takes `columns = {columns}` from meta.columns.
INFERRED = frozenset({
    "jobtech_market.manifests",
})


@dataclass(frozen=True)
class Contract:
    table: str          # <source>.<table> as dbt names it
    reader: str         # read_json, read_csv, ...
    expression: str     # the location, raw paths written '@RAW@/<glob>'
    globs: tuple[str, ...]

    @property
    def fixed(self) -> bool:
        return self.reader in FIXED_BY_FORMAT or re.search(r"\bcolumns\s*=", self.expression) is not None

    def matches(self, path: str) -> bool:
        return any(fnmatchcase(path, glob) for glob in self.globs)

    def on(self, file: Path) -> str:
        """The reader with every raw path replaced by one file."""
        return RAW_LITERAL.sub(f"'{file.as_posix()}'", self.expression)


def _meta(*levels: dict) -> dict:
    merged: dict = {}
    for level in levels:
        merged |= level.get("meta") or {}
        merged |= level.get("config") or {}
    return merged


@lru_cache(maxsize=1)
def contracts(bronze: Path = BRONZE) -> tuple[Contract, ...]:
    """Every bronze source table that reads raw files, in file order."""
    import yaml

    found = []
    for file in sorted(bronze.rglob("*.yml")):
        for source in (yaml.safe_load(file.read_text(encoding="utf-8")) or {}).get("sources") or []:
            for table in source.get("tables") or []:
                meta = _meta(source, table)
                location = meta.get("external_location")
                if not location or not RAW_VAR.search(location):
                    continue
                values = {"name": table["name"], "identifier": table.get("identifier", table["name"]),
                          "schema": source["name"], **meta}
                expression = RAW_VAR.sub("@RAW@", location).format_map(values)
                reader = READER.match(expression)
                found.append(Contract(f"{source['name']}.{table['name']}",
                                      reader.group(1) if reader else "path", expression,
                                      tuple(RAW_LITERAL.findall(expression))))
    return tuple(found)


@lru_cache(maxsize=1)
def _connection():
    import duckdb

    return duckdb.connect()


# Nested structural contracts per raw path glob (complements DuckDB read_json_objects syntax check).
# Tuple: (glob, format_kind, top_type_or_None, required_keys_on_object_or_row)
STRUCTURAL_CONTRACTS: tuple[tuple[str, str, type | None, tuple[str, ...]], ...] = (
    ("job_assistant/ads.json", "json", list, ("id",)),
    ("job_assistant/register.json", "json", dict, ("companies",)),
    ("job_assistant/annual_reports.json", "json", dict, ("employers",)),
    ("job_assistant/industry.json", "json", dict, ()),
    ("job_assistant/varsel.json", "json", dict, ("sections",)),
    ("job_links/data_it/*.jsonl.gz", "jsonl", dict, ("link_id", "headline")),
    ("job_ats/boards/*.jsonl.gz", "jsonl", dict, ("board",)),
    ("job_ats/positions/*.jsonl.gz", "jsonl", dict, ("board", "url")),
    ("job_jsearch/positions/*.jsonl.gz", "jsonl", dict, ("id",)),
    ("ted/awards/*.json", "json", list, ("publication-number",)),
    ("ted/results/*.json", "json", dict, ("publication_number",)),
    ("web_discovery/*/results.json", "json", dict, ()),
    ("job_ats/web_candidates.json", "json", dict, ("candidates",)),
)


def validate_payload_structure(source: str, relative: str, payload: bytes) -> None:
    """Validate structural & nested expectations before writing a raw payload.

    Rejects HTML error pages (even on HTTP 200), truncated/invalid JSON or JSONL,
    list-vs-dict swaps, and missing required nested keys. Raises ValueError with
    a machine-parseable `reason_code:` prefix for quarantine classification.
    """
    path = f"{source}/{relative}"
    if not payload or not payload.strip():
        raise ValueError(f"empty_payload: {path} is empty")
    try:
        rawstore_validate.not_an_error_page(relative, payload)
    except ValueError as exc:
        raise ValueError(f"html_error_page: {exc}") from exc

    matched = [spec for spec in STRUCTURAL_CONTRACTS if fnmatchcase(path, spec[0])]
    if not matched:
        return
    _, fmt, expected_top, req_keys = matched[0]
    if fmt == "json":
        try:
            doc = json.loads(payload)
        except ValueError as exc:
            raise ValueError(f"invalid_json: {path} is not valid JSON ({exc})") from exc
        if expected_top is not None and not isinstance(doc, expected_top):
            raise ValueError(
                f"type_swap: {path} expected {expected_top.__name__}, got {type(doc).__name__}"
            )
        if isinstance(doc, dict) and req_keys:
            missing = [k for k in req_keys if k not in doc]
            if missing:
                raise ValueError(f"schema_mismatch: {path} missing required keys {missing}")
        elif isinstance(doc, list) and doc and req_keys:
            sample = doc[0]
            if not isinstance(sample, dict):
                raise ValueError(f"type_swap: {path} array elements must be objects, got {type(sample).__name__}")
            missing = [k for k in req_keys if k not in sample]
            if missing:
                raise ValueError(f"schema_mismatch: {path} array element missing required keys {missing}")
    elif fmt == "jsonl":
        checked = 0
        for lineno, raw_line in enumerate(payload.splitlines(), 1):
            line = raw_line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError as exc:
                raise ValueError(f"invalid_jsonl: {path}:{lineno} invalid JSON ({exc})") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"type_swap: {path}:{lineno} expected object, got {type(obj).__name__}")
            if req_keys and checked < 5:
                missing = [k for k in req_keys if k not in obj]
                if missing:
                    raise ValueError(f"schema_mismatch: {path}:{lineno} missing required keys {missing}")
            checked += 1


def _reason_from_error(exc: Exception) -> str:
    msg = str(exc)
    prefix = msg.split(":", 1)[0].strip().lower()
    if prefix in quarantine.REASON_CODES:
        return prefix
    return "contract_failed"


def check(source: str, relative: str, payload: bytes) -> list[str]:
    """Read the payload with structural contracts and every bronze reader of raw/<source>/<relative>.

    Raises ValueError when structural validation or a bronze reader rejects it.
    """
    path = f"{source}/{relative}"
    validate_payload_structure(source, relative, payload)
    readers = [contract for contract in contracts() if contract.matches(path)]
    if not readers:
        return []
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / Path(relative).name
        file.write_bytes(gzip.compress(payload, mtime=0) if relative.endswith(".gz") else payload)
        for contract in readers:
            try:
                _connection().sql(f"select count(columns(*)) from {contract.on(file)}").fetchall()
            except Exception as error:  # duckdb raises its own error classes
                raise ValueError(f"contract_failed: {path} does not satisfy {contract.table}: "
                                 f"{str(error).splitlines()[0][:300]}") from error
    return [contract.table for contract in readers]


def load_persistent_json_strict(
    path: Path,
    *,
    source_id: str,
    relative_path: str | None = None,
    expected_type: type = dict,
    raw_root: Path = RAW,
) -> Any:
    """Load an existing persistent JSON cache strictly — never silently wipe on corrupt JSON.

    Returns an empty instance of `expected_type` ONLY when `path` does not exist yet.
    If `path` exists but is unreadable/corrupt or wrong type, quarantines the event and raises ValueError.
    """
    if not path.exists():
        return expected_type()
    raw_bytes = path.read_bytes()
    try:
        doc = json.loads(raw_bytes)
    except ValueError as exc:
        quarantine.record(
            source_id=source_id,
            reason_code="corrupt_existing_state",
            severity="critical",
            relative_path=relative_path,
            payload_bytes=len(raw_bytes),
            payload_sample=raw_bytes[:4096],
            kept_previous=True,
            raw_root=raw_root,
        )
        raise ValueError(f"corrupt_existing_state: {path.name} is corrupt JSON ({exc})") from exc
    if not isinstance(doc, expected_type):
        quarantine.record(
            source_id=source_id,
            reason_code="type_swap",
            severity="critical",
            relative_path=relative_path,
            payload_bytes=len(raw_bytes),
            payload_sample=raw_bytes[:4096],
            kept_previous=True,
            raw_root=raw_root,
        )
        raise ValueError(f"type_swap: {path.name} expected {expected_type.__name__}, got {type(doc).__name__}")
    return doc


def write_validated_json(
    path: Path,
    data: Any,
    *,
    source_id: str,
    relative_path: str,
    expected_type: type = dict,
    required_keys: tuple[str, ...] = (),
    min_shrink_ratio: float | None = None,
    min_previous_bytes: int = 1024,
    raw_root: Path = RAW,
) -> Path:
    """Validate serialized JSON (structure, bronze contract, optional shrink guard) before atomic replace.

    On rejection, records a privacy-safe quarantine entry and raises ValueError without modifying `path`.
    """
    prev_bytes = path.stat().st_size if path.exists() else None
    if not isinstance(data, expected_type):
        quarantine.record(
            source_id=source_id,
            reason_code="type_swap",
            severity="error",
            relative_path=relative_path,
            previous_bytes=prev_bytes,
            kept_previous=prev_bytes is not None,
            raw_root=raw_root,
        )
        raise ValueError(f"type_swap: {relative_path} expected {expected_type.__name__}, got {type(data).__name__}")
    if isinstance(data, dict) and required_keys:
        missing = [k for k in required_keys if k not in data]
        if missing:
            quarantine.record(
                source_id=source_id,
                reason_code="schema_mismatch",
                severity="error",
                relative_path=relative_path,
                previous_bytes=prev_bytes,
                kept_previous=prev_bytes is not None,
                raw_root=raw_root,
            )
            raise ValueError(f"schema_mismatch: {relative_path} missing required keys {missing}")
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    if (
        min_shrink_ratio is not None
        and prev_bytes is not None
        and prev_bytes >= min_previous_bytes
        and len(payload) < int(prev_bytes * min_shrink_ratio)
    ):
        quarantine.record(
            source_id=source_id,
            reason_code="shrink_guard",
            severity="error",
            relative_path=relative_path,
            payload_bytes=len(payload),
            previous_bytes=prev_bytes,
            payload_sample=payload[:4096],
            kept_previous=True,
            raw_root=raw_root,
        )
        raise ValueError(
            f"shrink_guard: {relative_path} shrank from {prev_bytes} to {len(payload)} bytes "
            f"(min ratio {min_shrink_ratio})"
        )
    src_prefix, _, rel_part = relative_path.partition("/")
    if src_prefix and rel_part:
        try:
            check(src_prefix, rel_part, payload)
        except ValueError as exc:
            quarantine.record(
                source_id=source_id,
                reason_code=_reason_from_error(exc),
                severity="error",
                relative_path=relative_path,
                payload_bytes=len(payload),
                previous_bytes=prev_bytes,
                payload_sample=payload[:4096],
                kept_previous=prev_bytes is not None,
                raw_root=raw_root,
            )
            raise
    write_json(path, data, atomic=True)
    return path


def report(raw: Path) -> dict:
    """What the stored raw files say: the columns each inferring reader finds now (the schema to
    fix in meta.columns), and the logged raw paths no bronze table reads."""
    import json

    found: dict = {"inferred": {}, "unread": []}
    for contract in contracts():
        if contract.fixed:
            continue
        expression = RAW_LITERAL.sub(lambda m: f"'{(raw / m.group(1)).as_posix()}'", contract.expression)
        try:
            rows = _connection().sql(f"describe select * from {expression}").fetchall()
            found["inferred"][contract.table] = {name: kind for name, kind, *_ in rows}
        except Exception as error:  # an absent or unreadable source is reported, not fatal
            found["inferred"][contract.table] = {"error": str(error).splitlines()[0][:300]}
    for log in sorted(raw.glob("*/_manifest.jsonl")):
        paths = set()
        for line in log.read_text(encoding="utf-8").splitlines():
            try:
                paths.add(json.loads(line)["path"])
            except (ValueError, KeyError, TypeError):
                continue
        source = log.parent.name
        found["unread"] += sorted(f"{source}/{p}" for p in paths
                                  if not any(c.matches(f"{source}/{p}") for c in contracts()))
    return found


if __name__ == "__main__":
    import json
    import os
    import sys

    from helpers.core.config import WAREHOUSE

    print(json.dumps(report(Path(sys.argv[1] if len(sys.argv) > 1 else
                                 os.environ.get("PORTFOLIO_RAW", WAREHOUSE / "raw"))), indent=1))
