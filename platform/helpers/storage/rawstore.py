"""Fetch source files into the bronze store and record where every byte came from.

Bronze is `warehouse/raw/<source>/`, exactly as fetched. Each source directory carries a
`_manifest.jsonl` with one line per fetch: URL, method, request body, fetch time, SHA-256
and size of the payload as received. Models should read only files that have a line here; this is
a convention, not enforced (bronze reads globs), except where a model tests the manifest hash.
A refetch that returns identical bytes does not rewrite the file.

Large payloads are stored gzip-compressed (`.gz` suffix); the recorded hash is always of the
uncompressed bytes the server sent, so it can be checked against a fresh download.

Lineage per line: `fetched_at` is when it was ingested; `content_changed_at` when its bytes last
differed; `source_modified_at` and `etag` what the server said about its own copy; `run_id`
(GITHUB_RUN_ID or local) and `subject` (PORTFOLIO_SUBJECT, set by platform/orchestration/pipeline.py) say which
run and subject fetched it. A refetch of a file the server tagged asks whether it changed
(If-None-Match / If-Modified-Since); a 304 is logged with `not_modified` and downloads nothing.
Answers are checked before they are stored (rawstore_validate.py), and every stored payload
against the bronze reader of its path (raw_contract.py).
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import time
import zlib
from datetime import datetime, timezone
from email.utils import format_datetime, parsedate_to_datetime
from pathlib import Path
from typing import Callable

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from helpers.core.config import WAREHOUSE
from helpers.core.io import write_bytes_retrying
from helpers.validation import raw_contract
from helpers.validation import rawstore_validate as checks

# Read here rather than taken from config, so a test that sets the variable and reloads sees it.
RAW = Path(os.environ.get("PORTFOLIO_RAW", WAREHOUSE / "raw"))
USER_AGENT = "anton-portfolio-ingest/1.0 (+https://github.com/korv9/anton-portfolio)"


def session(*, retries: int = 5) -> requests.Session:
    """Retry transient failures unless the caller owns the retry and time budget."""
    http = requests.Session()
    retry = Retry(total=retries, backoff_factor=2, backoff_jitter=0.5,
                  status_forcelist=[429, 500, 502, 503, 504], raise_on_status=bool(retries),
                  allowed_methods=["GET", "POST"])
    http.mount("https://", HTTPAdapter(max_retries=retry))
    http.headers["User-Agent"] = USER_AGENT
    return http


def sha256(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def stored_sha(path: Path) -> str | None:
    """Hash of the uncompressed bytes currently on disk, or None if absent."""
    if not path.exists():
        return None
    data = path.read_bytes()
    return sha256(gzip.decompress(data) if path.suffix == ".gz" else data)


def full_refresh() -> bool:
    return os.environ.get("PORTFOLIO_FULL_REFRESH", "").lower() in {"1", "true", "yes"}


# One index per source. Re-parsing the whole log after every board append was quadratic.
_indexes: dict[Path, tuple[tuple[int, int, int], dict[str, dict]]] = {}


def _stamp(path: Path) -> tuple[int, int, int]:
    stat = path.stat()
    return stat.st_ino, stat.st_size, stat.st_mtime_ns


def _records(path: Path) -> dict[str, dict]:
    stamp = _stamp(path)
    if path in _indexes and _indexes[path][0] == stamp:
        return _indexes[path][1]
    records = {}
    with path.open("rb") as lines:
        for line in lines:
            try:
                record = json.loads(line)
                if isinstance(record, dict) and "error" not in record:
                    records[record["path"]] = record
            except (ValueError, KeyError, TypeError):
                continue  # An interrupted final manifest line is not provenance.
    _indexes[path] = stamp, records
    return records


def latest_record(source: str, relative: str) -> dict | None:
    """The last fetch-log line for a path, or for a logical path kept as versions."""
    manifest = RAW / source / "_manifest.jsonl"
    if not manifest.is_file():
        return None
    records = _records(manifest)
    if relative in records:
        return records[relative]
    versions = [r for r in records.values() if r.get("logical_path") == relative and r.get("sha256")]
    return max(versions, key=lambda r: r.get("fetched_at") or "", default=None)


def verified_record(source: str, relative: str) -> dict | None:
    """Require provenance and the actual payload hash, including after an R2 restore."""
    manifest = RAW / source / "_manifest.jsonl"
    if not manifest.is_file():
        return None
    record = _records(manifest).get(relative)
    try:
        if record and stored_sha(RAW / source / relative) == record["sha256"]:
            return record
    except (OSError, EOFError, ValueError, KeyError, zlib.error):
        pass
    return None


def fresh(record: dict, max_age_days: float) -> bool:
    if full_refresh() or max_age_days <= 0:
        return False
    try:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(record["fetched_at"])
        return 0 <= age.total_seconds() < max_age_days * 86400
    except (KeyError, ValueError, TypeError):
        return False


def reusable(source: str, relative: str, url: str, *, method: str = "GET",
             body: object | None = None, headers: dict | None = None,
             max_age_days: float = 90) -> bool:
    if full_refresh() or max_age_days <= 0:
        return False
    record = verified_record(source, relative)
    return bool(record and fresh(record, max_age_days) and record.get("url") == url
                and record.get("method") == method and record.get("body") == body
                and record.get("headers") == headers)


def store(source: str, relative: str, payload: bytes, *, url: str, method: str = "GET",
          body: object | None = None, headers: dict | None = None,
          logical_path: str | None = None, served: dict | None = None) -> Path:
    """Write a payload under raw/<source>/<relative> and append its provenance line.

    The file is replaced only when its content changed. The manifest line is appended on
    every fetch, so the manifest is also the fetch log. The payload is first read with the bronze
    reader of its path (raw_contract.py); a payload that reader rejects raises ValueError and the
    stored copy is kept. The line names the bronze tables that read the file (`contract`).
    """
    path = RAW / source / relative
    prev_bytes = path.stat().st_size if path.exists() else None
    try:
        tables = raw_contract.check(source, relative, payload)
    except ValueError as exc:
        from helpers.validation import quarantine

        quarantine.record(
            source_id=source,
            reason_code=raw_contract._reason_from_error(exc),
            severity="error",
            relative_path=f"{source}/{relative}",
            payload_bytes=len(payload),
            previous_bytes=prev_bytes,
            payload_sample=payload[:4096],
            kept_previous=prev_bytes is not None,
            raw_root=RAW,
        )
        raise
    path.parent.mkdir(parents=True, exist_ok=True)
    digest = sha256(payload)
    try:
        changed = stored_sha(path) != digest
    except (OSError, EOFError, ValueError, zlib.error):
        changed = True
    previous = latest_record(source, logical_path or relative) or {}
    # An interrupted writer must not push an unlogged replacement, even on an always() step.
    pending = path.with_name(path.name + ".pending.tmp")
    if changed:
        if not relative.startswith(("raw/", "stream/raw/")):  # local-only JobTech payloads
            pending.touch()
        data = gzip.compress(payload, mtime=0) if path.suffix == ".gz" else payload
        write_bytes_retrying(path, data)
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record = {
        "path": relative,
        "url": url,
        "method": method,
        "body": body,
        "fetched_at": now,
        "sha256": digest,
        "bytes": len(payload),
        "changed": changed,
        "content_changed_at": now if changed or previous.get("sha256") != digest
        else previous.get("content_changed_at") or previous.get("fetched_at"),
    } | lineage(served)
    if headers:
        record["headers"] = headers
    if tables:
        record["contract"] = tables
    if logical_path:
        record["logical_path"] = logical_path
    append_manifest(source, record)
    pending.unlink(missing_ok=True)
    return path


def lineage(served: dict | None) -> dict:
    """The run, the subject, and what the server said about its copy (HTTP headers)."""
    found = {"run_id": os.environ.get("GITHUB_RUN_ID") or "local"}
    if subject := os.environ.get("PORTFOLIO_SUBJECT"):
        found["subject"] = subject
    served = {k.lower(): v for k, v in (served or {}).items()}
    if served.get("etag"):
        found["etag"] = served["etag"]
    if served.get("last-modified"):
        try:
            found["source_modified_at"] = parsedate_to_datetime(served["last-modified"]) \
                .astimezone(timezone.utc).isoformat(timespec="seconds")
        except (TypeError, ValueError):
            pass
    return found


def not_modified(source: str, previous: dict, served: dict | None) -> Path:
    """Log a 304: the stored copy stands, checked again at this time."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    record = {k: v for k, v in previous.items() if k not in ("run_id", "subject")}
    record |= {"fetched_at": now, "changed": False, "not_modified": True} | lineage(served)
    for key in ("etag", "source_modified_at"):  # a 304 may omit them; the copy still has them
        record.setdefault(key, previous.get(key))
    record = {k: v for k, v in record.items() if v is not None or k == "body"}
    append_manifest(source, record)
    print(f"Unchanged {source}/{record['path']} (304)", flush=True)
    return RAW / source / record["path"]


def mismatched(paths: list[str], since: float = 0) -> list[str]:
    """Files under raw/<path> written after `since` (epoch seconds) whose bytes differ from their
    own fetch-log line. A file without a line is not counted: some ingests keep their own log."""
    bad = []
    for entry in paths:
        source = entry.split("/")[0]
        base = RAW / entry
        files = [base] if base.is_file() else sorted(base.rglob("*")) if base.is_dir() else []
        for path in files:
            relative = path.relative_to(RAW / source).as_posix()
            if relative.endswith(".pending.tmp"):
                bad.append(f"{source}/{relative}")
                continue
            if (not path.is_file() or path.stat().st_mtime < since or relative == "_manifest.jsonl"
                    or relative.endswith(".tmp")):
                continue
            record = latest_record(source, relative)
            if not record or record.get("path") != relative or not record.get("sha256"):
                continue
            try:
                same = stored_sha(path) == record["sha256"]
            except (OSError, EOFError, ValueError, zlib.error):
                same = False
            if not same:
                bad.append(f"{source}/{relative}")
    return bad


def record_error(source: str, relative: str, url: str, error: object) -> None:
    """Keep the request URL and exception text out of the public failure log."""
    status = getattr(getattr(error, "response", None), "status_code", None)
    append_manifest(source, {"path": relative, "http_status": status,
                             "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                             "error": type(error).__name__, **lineage(None)})


def append_jsonl(path: Path, row: dict) -> None:
    """Append one complete line under the pipeline's single-writer lock. Repair a torn tail."""
    data = json.dumps(row, ensure_ascii=False, allow_nan=False).encode("utf-8") + b"\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if handle.seek(0, 2):
            handle.seek(-1, 2)
            if handle.read(1) != b"\n":
                handle.seek(0)
                tail = handle.read().rsplit(b"\n", 1)[-1]
                try:
                    json.loads(tail)
                except ValueError:
                    handle.truncate(handle.tell() - len(tail))
                else:
                    handle.write(b"\n")
        handle.write(data)


def append_manifest(source: str, record: dict) -> None:
    path = RAW / source / "_manifest.jsonl"
    cached = _indexes.get(path)
    update = cached and path.is_file() and cached[0] == _stamp(path)
    append_jsonl(path, record)
    if update:
        records = cached[1]
        if "path" in record and "error" not in record:
            records[record["path"]] = record
        _indexes[path] = _stamp(path), records


def fetch(http: requests.Session, source: str, relative: str, url: str, *, method: str = "GET",
          body: object | None = None, pause: float = 0.0, timeout: float | tuple[float, float] = 300,
          headers: dict | None = None, versioned: bool = False,
          max_age_days: float = 0, validate: Callable[[bytes], None] | None = None) -> Path:
    """Fetch a URL and store it. `pause` spaces requests out for rate-limited APIs.

    `headers` are sent and recorded (content negotiation: format, language). With `versioned`
    every distinct payload is kept (see store_version) instead of replacing the file.
    `validate` checks the payload before it is stored, and a reusable stored copy (refetched
    when it fails). Without one the suffix decides (rawstore_validate.default): an answer that is
    not one JSON document, not a CSV, not a zip, an HTML error page, or a fraction of the stored
    copy's size raises here and never replaces the last good file.
    """
    if validate is None:
        validate = checks.default(relative)
    if not versioned and reusable(source, relative, url, method=method, body=body,
                                 headers=headers, max_age_days=max_age_days):
        path = RAW / source / relative
        try:
            if validate:
                payload = path.read_bytes()
                validate(gzip.decompress(payload) if path.suffix == ".gz" else payload)
        except (ValueError, KeyError, TypeError):
            pass
        else:
            print(f"Reuse {source}/{relative}", flush=True)
            return path
    previous = latest_record(source, relative) if not full_refresh() else None
    if previous and not verified_record(source, previous["path"]):
        previous = None
    if method == "POST":
        response = http.post(url, json=body, timeout=timeout, headers=headers)
    else:
        ask = {}
        # A validator only applies to the same request. Keep the prior size for truncation checks.
        if (previous and previous.get("url") == url and previous.get("method") == method
                and previous.get("headers") == headers and previous.get("body") == body):
            if previous.get("etag"):
                ask["If-None-Match"] = previous["etag"]
            if previous.get("source_modified_at"):
                ask["If-Modified-Since"] = format_datetime(
                    datetime.fromisoformat(previous["source_modified_at"]), usegmt=True)
        response = http.get(url, timeout=timeout, headers={**(headers or {}), **ask} or None)
        if getattr(response, "status_code", 200) == 304:
            if not ask or not verified_record(source, previous["path"]):
                raise ValueError(f"{source}/{relative}: 304 without a verified matching response")
            if pause:
                time.sleep(pause)
            return not_modified(source, previous, getattr(response, "headers", None))
    response.raise_for_status()
    if getattr(response, "status_code", 200) in (206, 304) or not response.content:
        raise ValueError(f"{source}/{relative}: incomplete response; stored copy kept")
    if pause:
        time.sleep(pause)
    try:
        checks.not_an_error_page(relative, response.content)
        if not full_refresh():
            checks.not_truncated(response.content, (previous or {}).get("bytes"))
        if validate:
            validate(response.content)
    except (ValueError, KeyError, TypeError) as error:
        from helpers.validation import quarantine

        msg = str(error).lower()
        if "html page" in msg:
            reason = "html_error_page"
        elif "stored copy has" in msg:
            reason = "shrink_guard"
        else:
            reason = raw_contract._reason_from_error(error)
        quarantine.record(
            source_id=source,
            reason_code=reason,
            severity="error",
            relative_path=f"{source}/{relative}",
            http_status=getattr(response, "status_code", None),
            payload_bytes=len(response.content),
            previous_bytes=(previous or {}).get("bytes"),
            payload_sample=response.content[:4096],
            kept_previous=previous is not None,
            raw_root=RAW,
        )
        raise ValueError(
            f"{source}/{relative}: rejected the answer "
            f"(HTTP {getattr(response, 'status_code', '?')}, "
            f"{len(response.content)} bytes, {type(error).__name__}); the stored copy is kept") from None
    save = store_version if versioned else store
    return save(source, relative, response.content, url=url, method=method, body=body,
                headers=headers, served=getattr(response, "headers", None))


def fetch_summary(source: str, since: str | None = None) -> dict:
    """What the fetch log of raw/<source> says: the latest fetch, when content last changed,
    files and bytes as last fetched, and with `since` (an ISO time) how many fetches, changes
    and failed requests came after it. Reads lines keyed by `path` (store) or `source` (feeds)."""
    manifest = RAW / source / "_manifest.jsonl"
    latest = {}
    attempted = changed = None
    fetched = updates = errors = 0
    if not manifest.is_file():
        return {"source_key": source, "fetched_at": None}
    with manifest.open("rb") as lines:
        for line in lines:
            try:
                record = json.loads(line)
                key = record.get("path") or record["source"]
                stamp = record["fetched_at"]
                if key.startswith("_checkpoints/") or not isinstance(stamp, str) or not stamp:
                    continue
            except (ValueError, KeyError, TypeError, AttributeError):
                continue  # An interrupted final line is not a fetch.
            attempted = max(attempted or stamp, stamp)
            recent = bool(since and stamp >= since)
            if record.get("error"):
                errors += recent
                continue
            latest[key] = record
            fetched += recent
            if record.get("changed"):
                updates += recent
                changed = max(changed or stamp, stamp)
    if not attempted:
        return {"source_key": source, "fetched_at": None}
    summary = {
        "source_key": source,
        "last_attempt_at": attempted,
        "fetched_at": max((r["fetched_at"] for r in latest.values()), default=None),
        "content_changed_at": changed,
        "files": len(latest),
        "bytes": sum(r.get("bytes") or 0 for r in latest.values()),
    }
    # What the servers say about their own copies, where they say it (Last-Modified).
    if served := [r["source_modified_at"] for r in latest.values() if r.get("source_modified_at")]:
        summary["source_modified_at"] = max(served)
    if since:
        summary |= {"fetched": fetched, "changed": updates, "errors": errors}
    return summary


def version_path(relative: str, digest: str) -> str:
    """`guidance/page.html` and a hash -> `guidance/page@<first 12 hex>.html`."""
    path = Path(relative)
    return str(path.with_name(f"{path.stem}@{digest[:12]}{path.suffix}")).replace("\\", "/")


def store_version(source: str, relative: str, payload: bytes, *, url: str, method: str = "GET",
                  body: object | None = None, headers: dict | None = None,
                  served: dict | None = None) -> Path:
    """Keep every distinct version of a payload: stored as `<stem>@<sha12><suffix>`.

    For sources that change in place (web pages, query answers), where the history is the
    point: a refetch with the same bytes writes nothing new, a change adds a file and never
    replaces an older one. The manifest line names the versioned path and the logical one.
    """
    digest = sha256(payload)
    relative_version = version_path(relative, digest)
    return store(source, relative_version, payload, url=url, method=method, body=body,
                 headers=headers, logical_path=relative, served=served)
