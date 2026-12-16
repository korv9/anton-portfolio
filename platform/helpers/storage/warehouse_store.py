"""Keep the DuckDB warehouse and its raw source files in R2, and fetch them back.

The warehouse (warehouse/portfolio.duckdb) and the raw files it is built from
(warehouse/raw/, each source's files with their URL, time and SHA-256) used to live only on
the machine that ran the pipeline. This stores both in the R2 bucket, so the warehouse survives
the machine and can be rebuilt exactly, even if an agency later changes or removes a file.

In the bucket, under warehouse/:

    portfolio.duckdb.gz   the warehouse, gzip-compressed
    manifest.json         when and from which commit it was built, its SHA-256 and size, the
                          row count per schema and how many raw files were stored with it
    raw/<source>/...      every raw file, as on disk; each carries its SHA-256 as metadata so a
                          rerun uploads only files that changed
    features/<stage>/...  derived files stored the same way

    python -m helpers.storage.warehouse_store push            # warehouse and raw files
    python -m helpers.storage.warehouse_store push --only db  # or --only raw, features
    python -m helpers.storage.warehouse_store pull            # fetch both back
    python -m helpers.storage.warehouse_store status          # what the bucket holds
    python -m helpers.storage.warehouse_store pull --only raw --path jobtech/stream
                                                               # one folder (daily refreshes)

The bucket is the site's public one, so everything stored here can be downloaded by anyone
from the r2.dev address. It holds only open data. Credentials as for upload.py: R2_ACCOUNT_ID,
R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET, from the environment or a local .env.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path

from helpers.core.config import ROOT, WAREHOUSE
from helpers.core.io import write_json

# Read here rather than taken from config, so a test that sets a variable and reloads sees it.
DATABASE = Path(os.environ.get("PORTFOLIO_DB", WAREHOUSE / "portfolio.duckdb"))
RAW = Path(os.environ.get("PORTFOLIO_RAW", WAREHOUSE / "raw"))
FEATURES = Path(os.environ.get("PORTFOLIO_FEATURES", WAREHOUSE / "features"))
PREFIX = "warehouse/"
DB_KEY = PREFIX + "portfolio.duckdb.gz"
MANIFEST_KEY = PREFIX + "manifest.json"
RAW_PREFIX = PREFIX + "raw/"
FEATURES_PREFIX = PREFIX + "features/"
TREES = ("raw", "features")
# Folders that never leave the machine: the bucket is public. JobStream and JobSearch answers as
# served (job_assistant/raw, jobtech/stream/raw) carry recruiters' e-mails and phone numbers; nothing
# reads them back, runs resume from the redacted ads.json and the counted stream/ads.
LOCAL_ONLY = {"raw": ("job_assistant/raw", "jobtech/stream/raw", "job_ats/raw"), "features": ()}
# A prune deletes stored files that are absent locally; more than this share of a folder's stored
# files is taken as an incomplete local tree, not a cleanup. Raise it (--max-delete-pct or
# PRUNE_MAX_DELETE_PCT) only for an intentional cleanup.
MAX_DELETE_PCT = float(os.environ.get("PRUNE_MAX_DELETE_PCT") or 5)


def tree(name: str) -> tuple[Path, str]:
    """A file tree stored next to the warehouse: (local directory, key prefix)."""
    return {"raw": (RAW, RAW_PREFIX), "features": (FEATURES, FEATURES_PREFIX)}[name]
CHUNK = 8 * 1024 * 1024


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def remote_meta(s3, bucket: str, key: str) -> dict | None:
    try:
        head = s3.head_object(Bucket=bucket, Key=key)
    except s3.exceptions.ClientError as error:
        if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
            return None
        raise
    return {"size": head["ContentLength"], "sha256": head.get("Metadata", {}).get("sha256"),
            "etag": head.get("ETag")}


def row_counts(path: Path) -> dict[str, int]:
    import duckdb

    con = duckdb.connect(str(path), read_only=True)
    try:
        tables = con.execute(
            "select table_schema, table_name from information_schema.tables "
            "where table_type = 'BASE TABLE'").fetchall()
        counts: dict[str, int] = {}
        for schema, name in tables:
            n = con.execute(f'select count(*) from "{schema}"."{name}"').fetchone()[0]
            counts[schema] = counts.get(schema, 0) + n
        return counts
    finally:
        con.close()


def git_commit() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def pulled_path(root: Path) -> Path:
    """Beside the tree, never in it: what each stored key's SHA-256 was when this machine last
    pulled or pushed it. A push compares it with the bucket so it never overwrites a newer copy."""
    return root.parent / f".{root.name}-pulled.json"


def read_pulled(root: Path) -> dict[str, str]:
    path = pulled_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        if isinstance(data, dict):
            return data
    except ValueError:
        pass
    print(f"warning: unreadable pull ledger {path}; pull before replacing stored files", file=sys.stderr)
    return {}


def write_pulled(root: Path, seen: dict[str, str]) -> None:
    if seen:
        write_json(pulled_path(root), {**read_pulled(root), **seen}, sort_keys=True, atomic=True)


def _order(item: str | Path) -> int:
    """Keep manifests and cursors behind the data they describe on push and restore."""
    path = Path(item)
    if path.name == "checkpoints.json":
        return 3
    if ("_state" in path.parts or "_checkpoints" in path.parts or path.name in {"state.json", "status.json"}
            or path.name.endswith(("_state.json", "_status.json"))):
        return 2
    if path.name == "_manifest.jsonl" or path.name.startswith("manifest_"):
        return 1
    return 0


def _transfer(items, one, conflicts=None) -> list[int]:
    results = []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for _, batch in groupby(sorted(items, key=_order), key=_order):
            results.extend(pool.map(one, batch))
            if conflicts:
                break
    return results


def tree_files(root: Path) -> list[Path]:
    if root.is_file():
        return [] if root.name.endswith(".tmp") else [root]
    if not root.is_dir():
        return []
    files = []
    for path in root.rglob("*"):
        if path.name.endswith(".pending.tmp"):
            raise ValueError(f"Interrupted raw write: {path.name}. Rerun the source before pushing.")
        if path.is_file() and not path.name.endswith(".tmp"):
            files.append(path)
    return sorted(files)


def prune_refusal(name: str, sub: str, local: int, stored: int, stale: int, max_pct: float) -> str | None:
    """Why deleting `stale` of a folder's `stored` files would be unsafe, or None."""
    if not stale:
        return None
    if not local:
        return "the local folder is empty"
    if name == "raw" and not (RAW / sub.strip("/").split("/")[0] / "_manifest.jsonl").is_file():
        return "its local fetch log (_manifest.jsonl) is missing, so the restore was incomplete"
    share = 100 * stale / stored
    if share > max_pct:
        return f"{stale} of {stored} stored files ({share:.1f} %) is more than {max_pct:g} %"
    return None


def push_tree(s3, bucket: str, name: str, sub: str | list[str] = "", prune: bool = False,
              max_delete_pct: float = MAX_DELETE_PCT) -> tuple[int, int, int, list[str]]:
    """Upload a tree's files whose SHA-256 differs from the stored copy. Returns (files, sent, bytes,
    conflicts): the keys left alone because the bucket holds a newer copy than this machine pulled.

    `sub` limits it to one folder of the tree (jobtech/stream), for the daily refreshes.
    """
    root, prefix = tree(name)
    root = resolved_path(root)
    if prune and not isinstance(sub, str):
        raise ValueError("Pruning needs a single explicit path")
    folders = [resolved_path(root / path) for path in ([sub] if isinstance(sub, str) else sub)]
    if not all(folder.is_relative_to(root) for folder in folders):
        raise ValueError(f"Invalid path outside the {name} tree: {sub}")
    # Sort all selected files together. A manifest can describe data in a sibling folder.
    files = [path for folder in folders for path in tree_files(folder)]
    kept = LOCAL_ONLY.get(name, ())
    files = [p for p in files
             if not any(f"{p.relative_to(root).as_posix()}/".startswith(f"{k}/") for k in kept)]

    pulled, seen, conflicts = read_pulled(root), {}, []
    # Some sources never use a fetch log. A log restored with this scope cannot disappear.
    for key in pulled:
        path = root / key[len(prefix):]
        if (key.endswith("/_manifest.jsonl") and any(path.is_relative_to(f) for f in folders)
                and not path.is_file()):
            conflicts.append(key)
    if conflicts:
        return len(files), 0, 0, sorted(conflicts)

    def one(path: Path) -> int:
        key = prefix + path.relative_to(root).as_posix()
        if path.is_symlink():
            raise ValueError(f"Refusing to upload symlink: {key}")
        digest = sha256(path)
        meta = remote_meta(s3, bucket, key)
        if meta and meta["sha256"] == digest:
            if meta["size"] != path.stat().st_size:
                raise ValueError(f"Stored object size disagrees with SHA-256 metadata: {key}")
            seen[key] = digest
            return 0
        # Refuse unknown or stale baselines, even if a different writer created the key
        # after our pull. The conditional PUT also covers changes after this HEAD.
        if (not meta and key in pulled) or (meta and (not meta["sha256"] or meta["sha256"] != pulled.get(key))):
            conflicts.append(key)
            return 0
        if name == "raw":
            from helpers.storage import rawstore
            if rawstore.mismatched([path.relative_to(root).as_posix()]):
                raise ValueError(f"Raw file differs from its fetch log: {key}")
        if meta and not meta["etag"]:
            raise ValueError(f"Stored object has no ETag; cannot replace safely: {key}")
        condition = {"IfMatch": meta["etag"]} if meta else {"IfNoneMatch": "*"}
        # Hash and upload one copy: a step that outlives its cancelled job may still append to
        # the file (a fetch log), and the stored bytes must be the ones the metadata names.
        with tempfile.TemporaryDirectory() as tmp:
            snapshot = Path(tmp) / path.name
            shutil.copyfile(path, snapshot)
            if sha256(snapshot) != digest:
                raise ValueError(f"File changed while preparing upload: {key}")
            try:
                with snapshot.open("rb") as body:
                    s3.put_object(Bucket=bucket, Key=key, Body=body,
                                  Metadata={"sha256": digest}, **condition)
            except s3.exceptions.ClientError as error:
                if error.response["Error"]["Code"] not in ("412", "PreconditionFailed", "ConditionalRequestConflict"):
                    raise
                conflicts.append(key)
                return 0
            size = snapshot.stat().st_size
        seen[key] = digest
        return size

    try:
        sent = _transfer(files, one, conflicts)
    finally:
        write_pulled(root, seen)
    if prune and not conflicts:
        wanted = prefix + sub.strip("/")
        local = {prefix + p.relative_to(root).as_posix() for p in files}
        stored = [obj["Key"] for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=wanted)
                  for obj in page.get("Contents", [])
                  if obj["Key"] == wanted or obj["Key"].startswith(wanted + "/")]
        stale = [key for key in stored if key not in local]
        refusal = prune_refusal(name, sub, len(files), len(stored), len(stale), max_delete_pct)
        if refusal:
            sys.exit(f"Refusing to prune {wanted}: {refusal}. Nothing was deleted; uploads are kept.")
        versions = {}
        for key in stale:
            meta = remote_meta(s3, bucket, key)
            if not meta or not meta["etag"] or not pulled.get(key) or pulled[key] != meta["sha256"]:
                return len(files), sum(1 for b in sent if b), sum(sent), [key]
            versions[key] = meta["etag"]
        for key, etag in versions.items():
            s3.delete_object(Bucket=bucket, Key=key, IfMatch=etag)
    return len(files), sum(1 for b in sent if b), sum(sent), sorted(conflicts)


def push_db(s3, bucket: str, counts: dict[str, int | None]) -> dict:
    if not DATABASE.is_file():
        sys.exit(f"No warehouse at {DATABASE}")
    before = DATABASE.stat()
    rows = row_counts(DATABASE)
    digest = hashlib.sha256()
    with tempfile.TemporaryDirectory() as tmp:
        packed = Path(tmp) / "portfolio.duckdb.gz"
        with DATABASE.open("rb") as source, gzip.open(packed, "wb", compresslevel=6) as target:
            for block in iter(lambda: source.read(CHUNK), b""):
                target.write(block)
                digest.update(block)
        if DATABASE.stat().st_mtime_ns != before.st_mtime_ns:
            raise ValueError("Warehouse changed during backup; run again after the build stops")
        s3.upload_file(str(packed), bucket, DB_KEY, ExtraArgs={
            "Metadata": {"sha256": digest.hexdigest()}, "ContentType": "application/gzip"})
        packed_bytes = packed.stat().st_size
    manifest = {
        "built_at": datetime.fromtimestamp(before.st_mtime, timezone.utc).isoformat(timespec="seconds"),
        "stored_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "git_commit": git_commit(),
        "github_run_id": os.environ.get("GITHUB_RUN_ID"),
        "key": DB_KEY,
        "sha256": digest.hexdigest(),
        "bytes": before.st_size,
        "gzip_bytes": packed_bytes,
        "rows_per_schema": rows,
        "raw_files": counts.get("raw"),
        "feature_files": counts.get("features"),
    }
    s3.put_object(Bucket=bucket, Key=MANIFEST_KEY, ContentType="application/json",
                  Body=json.dumps(manifest, indent=2).encode())
    return manifest


def pull_db(s3, bucket: str) -> bool:
    try:
        got = s3.get_object(Bucket=bucket, Key=DB_KEY)
    except s3.exceptions.ClientError as error:
        if error.response.get("Error", {}).get("Code") not in ("404", "NoSuchKey", "NotFound"):
            raise
        print("No stored warehouse yet; nothing to fetch.")
        return False
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with closing(got["Body"]) as body, tempfile.TemporaryDirectory(dir=DATABASE.parent) as tmp:
        unpacked = Path(tmp) / "portfolio.duckdb"
        digest = hashlib.sha256()
        with gzip.GzipFile(fileobj=body, mode="rb") as source, unpacked.open("wb") as target:
            for block in iter(lambda: source.read(CHUNK), b""):
                target.write(block)
                digest.update(block)
        if digest.hexdigest() != got.get("Metadata", {}).get("sha256"):
            sys.exit("The fetched warehouse does not match its stored SHA-256; keeping the local one.")
        os.replace(unpacked, DATABASE)
    print(f"Fetched the warehouse to {DATABASE} ({DATABASE.stat().st_size / 1e6:.0f} MB)")
    return True


def resolved_path(path: Path) -> Path:
    # Windows can return the extended-length prefix while a parent is being created.
    return Path(path.resolve().as_posix().replace("//?/UNC/", "//", 1).removeprefix("//?/"))


# Large folders that a whole-tree pull skips; fetch them by name with --path.
ON_DEMAND: tuple[str, ...] = ()


def pull_tree(s3, bucket: str, name: str, sub: str = "") -> int:
    root, prefix = tree(name)
    root.mkdir(parents=True, exist_ok=True)
    root = resolved_path(root)
    keys = []
    # A folder (jobtech/stream) or a single file (jobtech/_manifest.jsonl).
    wanted = prefix + sub.strip("/")
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=wanted):
        keys += [(o["Key"], o["Size"]) for o in page.get("Contents", [])
                 if (sub and (o["Key"] == wanted or o["Key"].startswith(wanted + "/")))
                 or (not sub and not any(o["Key"].startswith(prefix + p + "/") for p in ON_DEMAND))]
    # Stored before they were kept local; a pull does not bring them back onto a runner.
    sizes = {k: n for k, n in keys
             if not any(f"{k[len(prefix):]}/".startswith(f"{p}/") for p in LOCAL_ONLY.get(name, ()))}

    def one(key: str) -> int:
        target = root / key[len(prefix):]
        resolved = resolved_path(target)
        if not resolved.is_relative_to(root) or resolved != target:
            raise ValueError(f"Invalid stored path: {key}")
        if target.name.endswith(".tmp"):
            return 0
        # A fresh runner needs no HEAD. LIST is only a hint to check for a local hit.
        if target.is_file() and target.stat().st_size == sizes[key]:
            meta = remote_meta(s3, bucket, key)
            if meta and meta["size"] == sizes[key] and meta["sha256"] == sha256(target):
                seen[key] = meta["sha256"]
                return 0
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
        try:
            # One GET: its body, length and SHA-256 metadata belong to the same stored version,
            # even when the object was replaced after the listing or the HEAD above.
            got = s3.get_object(Bucket=bucket, Key=key)
            expected = got.get("Metadata", {}).get("sha256")
            digest = hashlib.sha256()
            with closing(got["Body"]) as body, temporary.open("wb") as handle:
                if not expected:
                    raise ValueError(f"Stored {name} file has no SHA-256 metadata; local copy kept: {key}")
                for block in body.iter_chunks(CHUNK):
                    handle.write(block)
                    digest.update(block)
            received = temporary.stat().st_size
            if received != got["ContentLength"]:
                raise ValueError(f"Stored {name} file failed integrity check (size mismatch: "
                                 f"{received} bytes received, {got['ContentLength']} stored; "
                                 f"local copy kept): {key}")
            if digest.hexdigest() != expected:
                raise ValueError(f"Stored {name} file failed integrity check (SHA-256 mismatch: "
                                 f"content {digest.hexdigest()}, metadata {expected}; "
                                 f"local copy kept): {key}")
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        # Only once the local copy is the stored one: a failed download must not vouch for it.
        seen[key] = expected
        return 1

    seen: dict[str, str] = {}
    try:
        fetched = sum(_transfer(sizes, one))
    finally:
        write_pulled(root, seen)
    print(f"{name.capitalize()} files{' in ' + sub if sub else ''}: {len(sizes)} stored, "
          f"{fetched} fetched to {root}")
    return fetched


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["push", "pull", "status"])
    parser.add_argument("--only", choices=["db", *TREES],
                        help="Only the warehouse, the raw files or the derived files")
    parser.add_argument("--path", action="append", default=[],
                        help="With --only raw or features: only this folder or file of the tree "
                             "(repeatable), e.g. --path jobtech/stream")
    parser.add_argument("--prune", action="store_true",
                        help="Delete remote files absent locally in the fully restored --path folders")
    parser.add_argument("--max-delete-pct", type=float, default=MAX_DELETE_PCT,
                        help="With --prune: refuse when more than this share of a folder's stored "
                             "files would be deleted (default %(default)g, or PRUNE_MAX_DELETE_PCT)")
    args = parser.parse_args()
    if args.path and args.only not in TREES:
        parser.error("--path needs --only raw or features")
    if args.prune and (args.action != "push" or args.only not in TREES or not args.path):
        parser.error("--prune needs push --only raw/features with explicit --path folders")
    # A parent scope already includes every nested scope. Sync each object only once.
    scopes = dict.fromkeys(args.path or [""])
    subs = sorted((p for p in scopes if not any(p.startswith(other + "/") for other in scopes)), key=_order)

    from helpers.storage.upload import client

    s3, bucket = client()
    if args.action == "status":
        try:
            body = s3.get_object(Bucket=bucket, Key=MANIFEST_KEY)["Body"].read()
            print(body.decode())
        except s3.exceptions.ClientError:
            print("No stored warehouse yet.")
        return 0
    if args.action == "pull":
        for name in TREES:
            if args.only in (None, name):
                for sub in subs:
                    pull_tree(s3, bucket, name, sub)
        if args.only in (None, "db"):
            pull_db(s3, bucket)
        return 0
    counts: dict[str, int | None] = {}
    for name in TREES:
        if args.only in (None, name):
            for sub in (subs if args.prune else [subs]):
                counts[name], sent, sent_bytes, conflicts = push_tree(s3, bucket, name, sub, args.prune,
                                                                      args.max_delete_pct)
                print(f"{name.capitalize()} files in {sub}: {counts[name]} "
                      f"on disk, {sent} uploaded ({sent_bytes / 1e6:.0f} MB)")
                if conflicts:
                    sys.exit(f"Refused to overwrite {len(conflicts)} files with unknown or changed versions: "
                             f"{', '.join(conflicts[:10])}. Pull them, redo the change, push.")
    if args.only in (None, "db"):
        manifest = push_db(s3, bucket, counts)
        print(f"Warehouse stored: {manifest['bytes'] / 1e6:.0f} MB, "
              f"{manifest['gzip_bytes'] / 1e6:.0f} MB compressed, sha256 {manifest['sha256'][:12]}…")
    return 0


if __name__ == "__main__":
    sys.exit(main())
