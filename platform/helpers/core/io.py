"""Reading, writing and hashing files the way every export and validator expects.

The site's JSON is compact and, by default, ends in a newline; exporters can pass newline=False
to omit it.
"""
import gzip
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any, Iterable


def read_json(path) -> Any:
    """Parse JSON from a path. utf-8-sig tolerates a byte-order mark; plain utf-8 decodes the same."""
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def dumps(payload, *, indent: int | None = None, newline: bool = True, ensure_ascii: bool = False,
          allow_nan: bool = True, sort_keys: bool = False) -> str:
    """The site's JSON text: compact unless indented, non-ASCII kept as is unless asked to escape.

    allow_nan=False raises on NaN or infinity instead of writing tokens browsers cannot parse.
    """
    options = {"ensure_ascii": ensure_ascii, "allow_nan": allow_nan, "sort_keys": sort_keys}
    text = (json.dumps(payload, indent=indent, **options) if indent
            else json.dumps(payload, separators=(",", ":"), **options))
    return text + "\n" if newline else text


def write_json(path, payload, *, indent: int | None = None, newline: bool = True,
               ensure_ascii: bool = False, allow_nan: bool = True, sort_keys: bool = False,
               atomic: bool = False) -> Path:
    """Write JSON, creating the folder, and return the path.

    Always LF: text mode on Windows would write CRLF, so a local run differed from CI's bytes
    (some exporters passed newline="\\n" for this, most did not). On Linux nothing changes.
    atomic=True writes beside the target and renames over it (write_bytes_retrying), for state
    files a crash must never leave half-written.
    """
    text = dumps(payload, indent=indent, newline=newline, ensure_ascii=ensure_ascii,
                 allow_nan=allow_nan, sort_keys=sort_keys)
    return write_bytes_retrying(path, text.encode("utf-8")) if atomic else write_text(path, text)


def write_text(path, text: str) -> Path:
    """Write UTF-8 text with LF line endings, creating the folder, and return the path."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def write_bytes_retrying(path, payload: bytes, attempts: int = 5) -> Path:
    """Write bytes atomically, retrying briefly on transient Windows open failures.

    An indexer, virus scanner or file watcher holding a fresh file makes open() fail with
    EINVAL or EACCES on Windows; writing beside the target and renaming over it avoids
    truncating an open file and never leaves a half-written table behind.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    for attempt in range(attempts):
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        try:
            temporary.write_bytes(payload)
            os.replace(temporary, path)
            return path
        except OSError:
            temporary.unlink(missing_ok=True)
            if attempt == attempts - 1:
                raise
            time.sleep(0.2 * (attempt + 1))
    return path


def write_jsonl_gz(path, rows: Iterable[Any], *, sort_keys: bool = True,
                   ensure_ascii: bool = False, allow_nan: bool = False,
                   atomic: bool = True) -> Path:
    """Write rows as deterministic UTF-8 LF JSONL compressed with gzip (mtime=0).

    atomic=True writes to a sibling temp file and replaces the target so an interrupted run
    never leaves a truncated archive on disk.
    """
    lines = "".join(
        dumps(row, ensure_ascii=ensure_ascii, allow_nan=allow_nan, sort_keys=sort_keys)
        for row in rows
    ).encode("utf-8")
    compressed = gzip.compress(lines, mtime=0)
    if atomic:
        return write_bytes_retrying(path, compressed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(compressed)
    return path


def sha256_file(path: Path | str, *, chunk_bytes: int = 1 << 20) -> str:
    """Stream-compute SHA-256 hex digest for a file without loading it all into RAM."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(chunk_bytes), b""):
            digest.update(chunk)
    return digest.hexdigest()


