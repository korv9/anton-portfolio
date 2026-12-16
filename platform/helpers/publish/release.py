"""Verify immutable public dataset groups, then conditionally activate one snapshot."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from helpers.core.io import write_bytes_retrying
from helpers.validation.dq_gate import gate
from helpers.storage.upload import CONTENT_TYPES, client
from helpers.storage.warehouse_store import git_commit, sha256

CURRENT = "manifests/current.json"
IMMUTABLE = "public, max-age=31536000, immutable"
SHORT = "no-cache, max-age=0, must-revalidate"
PRIVATE = {"private", "thesis", "raw", "warehouse", "features", "models", "embeddings"}
PRIVATE_ROOT = PRIVATE - {"warehouse"}  # warehouse/delivery is an approved staging location.
# .bin: raw bytes, published as they are.
EXTENSIONS = {".json", ".parquet", ".csv", ".svg", ".png", ".webp", ".bin", ".md"}
PUBLIC_TYPES = {**CONTENT_TYPES, ".svg": "image/svg+xml", ".png": "image/png", ".webp": "image/webp",
                ".md": "text/markdown; charset=utf-8"}


def encoded(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode()


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parallel(function, values):
    """Four independent object operations; cancel queued work on failure."""
    pool = ThreadPoolExecutor(max_workers=4)
    try:
        return list(pool.map(function, values))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


def name(value: str) -> str:
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", value) or value in PRIVATE:
        raise ValueError(f"Invalid public group: {value}")
    return value


def logical(value: str) -> str:
    path = PurePosixPath(value)
    if (not value or value != path.as_posix() or path.is_absolute()
            or any(p in (".", "..") or p.lower() in PRIVATE or p.startswith(".")
                   for p in path.parts) or "\\" in value or ":" in value
            or path.suffix not in EXTENSIONS
            or value in ("delivery.json", "catalog.json", "offloaded.json")):
        raise ValueError(f"Not an approved public logical path: {value}")
    return value


def read(s3, bucket: str, key: str):
    try:
        response = s3.get_object(Bucket=bucket, Key=key)
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") in (
                "404", "NoSuchKey", "NotFound"):
            return None, None
        raise
    body = response["Body"]
    try:
        return body.read(), response.get("ETag")
    finally:
        body.close()


def verified(s3, bucket: str, entry: dict) -> bytes:
    data, _ = read(s3, bucket, entry["key"])
    if data is None or len(data) != entry["bytes"] or digest(data) != entry["sha256"]:
        raise ValueError(f"Payload verification failed: {entry['key']}")
    return data


def immutable(s3, bucket: str, key: str, data: bytes, content_type: str):
    existing, _ = read(s3, bucket, key)
    if existing is None:
        s3.put_object(Bucket=bucket, Key=key, Body=data, ContentType=content_type,
                      CacheControl=IMMUTABLE, Metadata={"sha256": digest(data)},
                      IfNoneMatch="*")
    elif existing != data:
        raise ValueError(f"Immutable object differs: {key}")
    entry = {"key": key, "bytes": len(data), "sha256": digest(data)}
    verified(s3, bucket, entry)
    return entry


def strict_json(data: bytes):
    def reject(value):
        raise ValueError(f"Non-finite JSON number: {value}")
    return json.loads(data, parse_constant=reject)


def selected(root: Path, spec: dict, catalogue=None) -> list[str]:
    if catalogue is None and (root / "catalog.json").is_file():
        catalogue = json.loads((root / "catalog.json").read_text(encoding="utf-8"))
    known = {entry["path"] for entry in (catalogue or {}).get("files", [])}
    known.update(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())
    paths = set(spec.get("files", []))
    paths.update(p for p in spec.get("optional_files", []) if p in known)
    for pattern in spec.get("include", []):
        if pattern.startswith(("/", "\\")) or ".." in PurePosixPath(pattern).parts:
            raise ValueError(f"Invalid include: {pattern}")
        matches = {p for p in known if fnmatch(p, pattern)}
        if not matches:
            raise ValueError(f"Include matched no files: {pattern}")
        paths.update(matches)
    return sorted(p for p in paths if not any(fnmatch(p, pattern) for pattern in spec.get("exclude", [])))


def materialize(s3, bucket: str, root: Path, spec: dict, catalogue: dict, prefer_active=False):
    """Restore selected approved objects, with explicit version-1 hash compatibility."""
    root = root.resolve()
    if any(p.lower() in PRIVATE_ROOT for p in root.parts):
        raise ValueError("Staging root must contain public exports only")
    entries = {entry["path"]: entry for entry in catalogue["files"]}
    current_data, _ = read(s3, bucket, CURRENT)
    active = {}
    if current_data:
        for pointer in strict_json(current_data)["groups"].values():
            active.update(group_manifest(s3, bucket, pointer)["files"])
    known = {"files": [{"path": p} for p in entries.keys() | active.keys()]}
    paths = selected(root, spec, known)
    def restore_file(relative):
        logical(relative)
        path = root / relative
        if not path.resolve().is_relative_to(root):
            raise ValueError(f"Export escapes staging root: {relative}")
        if path.is_file() and not (prefer_active and relative in active):
            return
        if relative in active:
            data = verified(s3, bucket, active[relative])
        else:
            entry = entries.get(relative)
            if entry is None:
                raise ValueError(f"Missing uncatalogued export: {relative}")
            data, _ = read(s3, bucket, relative)
            if data is None:
                raise ValueError(f"Missing offloaded object: {relative}")
            # Historical catalogue v1 normalised every payload; new releases never do.
            historical = entry.get("schema_version", catalogue.get("schema_version", 1)) == 1
            checked = data.replace(b"\r\n", b"\n") if historical else data
            # V1 binary hashes were normalised, but their sizes counted the exact bytes.
            size = len(checked) if historical and path.suffix in (".json", ".csv", ".svg") else len(data)
            if size != entry["bytes"] or digest(checked) != entry["sha256"]:
                raise ValueError(f"Offloaded catalogue hash mismatch: {relative}")
        write_bytes_retrying(path, data)
    parallel(restore_file, paths)
    return {"files": paths, "schema_version": 2}


def check_references(source: str, value, paths: set[str]):
    """Indexed document paths are relative to the nearest containing product root."""
    if isinstance(value, list):
        for item in value:
            check_references(source, item, paths)
    elif isinstance(value, dict):
        for key, item in value.items():
            if key in ("path", "index_path", "shard_path") and isinstance(item, str):
                target = item.removeprefix("/data/").removeprefix("data/")
                logical(target)
                parents = PurePosixPath(source).parents
                candidates = {target, *(str(parent / target) for parent in parents)}
                if not candidates & paths:
                    raise ValueError(f"Unpublished index dependency: {source} -> {item}")
            else:
                check_references(source, item, paths)


def prepare(root: Path, spec: dict, group: str, others=frozenset()):
    """Freeze approved bytes before checks and any network writes."""
    if spec.get("schema_version") != 2:
        raise ValueError("Publication spec must have schema_version 2")
    root = root.resolve()
    if any(p.lower() in PRIVATE_ROOT for p in root.parts):
        raise ValueError("Staging root must contain public exports only")
    paths = set(selected(root, spec))
    if spec.get("remainder"):
        # The catch-all group (baseline) leaves every path another active group owns, so a
        # new group publishes without an exclude here. Other specs still refuse an overlap.
        paths -= others
    if not paths:
        raise ValueError("A publication group must have files")
    payloads = {}
    for relative in sorted(paths):
        logical(relative)
        path = root / relative
        if not path.resolve().is_relative_to(root) or path.is_symlink():
            raise ValueError(f"Export escapes staging root: {relative}")
        if any(p.is_symlink() for p in path.parents if p != root):
            raise ValueError(f"Symlink export directory: {relative}")
        data = path.read_bytes()
        if path.suffix == ".json":
            value = strict_json(data)
            if relative in spec.get("schemas", {}):
                import jsonschema
                schema = json.loads(Path(spec["schemas"][relative]).read_text(encoding="utf-8"))
                jsonschema.validators.validator_for(schema).check_schema(schema)
                try:
                    jsonschema.validate(value, schema)
                except jsonschema.ValidationError as error:
                    # The default message includes the failing record, possibly the whole export.
                    raise ValueError(f"{relative}: JSON Schema constraint failed ({error.validator})") from None
        elif path.suffix == ".parquet":
            import pyarrow.parquet as pq
            import pyarrow as pa
            pq.read_table(pa.BufferReader(data))
        payloads[relative] = data
    for command in spec.get("checks", []):
        if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
            raise ValueError("checks must contain argv arrays")
        argv = [sys.executable if i == 0 and arg == "python" else arg.replace("{root}", str(root))
                for i, arg in enumerate(command)]
        subprocess.run(argv, check=True)
    # Validators run on disk: refuse any race/change after freezing bytes.
    for relative, data in payloads.items():
        if sha256(root / relative) != digest(data):
            raise ValueError(f"Export changed during validation: {relative}")
    # Explicit dependencies for indexes, shards, dataset parts and downloads.
    for source, targets in spec.get("references", {}).items():
        if source not in payloads or not set(targets) <= paths:
            raise ValueError(f"Incomplete references: {source}")
    for path, data in payloads.items():
        if path.endswith("/index.json"):
            check_references(path, strict_json(data), paths)
    return payloads


def group_manifest(s3, bucket: str, pointer: dict) -> dict:
    manifest = strict_json(verified(s3, bucket, pointer))
    if manifest.get("schema_version") != 2:
        raise ValueError("Unsupported group manifest schema")
    if manifest.get("release") != pointer.get("release"):
        raise ValueError("Group pointer release differs")
    for path, entry in manifest["files"].items():
        logical(path)
        if entry["key"] != f"releases/{name(manifest['group'])}/{manifest['release']}/files/{path}":
            raise ValueError("Object outside group release")
    return manifest


def file_indexes(files: dict):
    """Sorted ranges keep both the current manifest and browser file indexes bounded."""
    paths = sorted(files)
    return {paths[start]: {p: files[p] for p in paths[start:start + 100]}
            for start in range(0, len(paths), 100)}


def _is_precondition_failed(error: Exception) -> bool:
    code = getattr(error, "response", {}).get("Error", {}).get("Code")
    if code in ("PreconditionFailed", "412", "ConditionalRequestConflict"):
        return True
    return type(error).__name__ == "PreconditionFailed"


def activate(s3, bucket: str, replacements: dict, expected=None, retired=(), attempts: int = 3):
    """Merge with current snapshot; CAS prevents another writer being lost.
    Groups in `retired` leave the snapshot; their immutable releases stay in the bucket."""
    expected = dict(expected or {})
    for attempt in range(attempts):
        data, etag = read(s3, bucket, CURRENT)
        current = strict_json(data) if data is not None else {"schema_version": 2, "groups": {}}
        if current.get("schema_version") != 2:
            raise ValueError("Unsupported active manifest schema")
        # A retry may merge a different group's update, never replace a new release of ours.
        for group in (*replacements, *retired):
            expected.setdefault(group, current["groups"].get(group, {}).get("release"))
        for group, release in expected.items():
            if current["groups"].get(group, {}).get("release") != release:
                raise ValueError(f"Concurrent writer changed group {group}; rebuild from current")
        for group in retired:
            if group not in current["groups"]:
                raise ValueError(f"Group {group} is not active")
        candidate = {g: p for g, p in {**current["groups"], **replacements}.items() if g not in retired}
        manifests = {g: group_manifest(s3, bucket, p) for g, p in candidate.items()}
        owners = {}
        routes = []
        for g, manifest in manifests.items():
            if manifest["group"] != g:
                raise ValueError("Group identity differs")
            for dep, release in manifest.get("dependencies", {}).items():
                if candidate.get(dep, {}).get("release") != release:
                    raise ValueError(f"Incompatible dependency: {g} requires {dep}@{release}")
            for path in manifest["files"]:
                if path in owners:
                    raise ValueError(f"Path owned by both {owners[path]} and {g}: {path}")
                owners[path] = g
            routes.extend({"first": first, "last": entry["last"], "group": g, "index": entry}
                          for first, entry in manifest["indexes"].items())
        if current["groups"] == candidate:
            return current
        snapshot = {"schema_version": 2, "groups": candidate,
                    "routes": routes,
                    "activated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        snapshot["snapshot"] = digest(encoded(candidate))
        condition = {"IfMatch": etag} if data is not None else {"IfNoneMatch": "*"}
        if data is not None and not etag:
            raise ValueError("Active manifest has no ETag; cannot activate safely")
        try:
            # Final write. All data and group manifests have already been read back.
            s3.put_object(Bucket=bucket, Key=CURRENT, Body=encoded(snapshot),
                          ContentType="application/json", CacheControl=SHORT, **condition)
            return snapshot
        except Exception as error:
            if not _is_precondition_failed(error) or attempt == attempts - 1:
                raise
            time.sleep(0.5 * (attempt + 1))


def publish(s3, bucket: str, group: str, root: Path, spec: dict, code_sha=None, stage_only=False):
    name(group)
    current_data, _ = read(s3, bucket, CURRENT)
    groups = strict_json(current_data)["groups"] if current_data is not None else {}
    expected = {group: groups.get(group, {}).get("release")}
    active_rows = {}
    others = set()
    if spec.get("remainder"):
        for other, pointer in groups.items():
            if other != group:
                others.update(group_manifest(s3, bucket, pointer)["files"])
    if group in groups:
        previous = group_manifest(s3, bucket, groups[group])
        for path in spec.get("optional_files", []):
            if path in previous["files"] and not (root / path).is_file():
                raise ValueError(f"Previously published optional file must be materialized: {path}")
        active_rows = previous.get("reconcile", {}).get("rows", {})
    payloads = prepare(root, spec, group, others)
    quality, counts = gate(group, payloads, active_rows, spec.get("count_rows"))  # Blocks before any upload.
    dependencies = spec.get("dependencies", {})
    for dependency, version in dependencies.items():
        name(dependency)
        if not isinstance(version, str) or not re.fullmatch(r"[a-f0-9]{64}", version):
            raise ValueError("Dependency versions must be full release SHA-256 ids")
    if code_sha and not re.fullmatch(r"[a-f0-9]{40}|[a-f0-9]{64}", code_sha):
        raise ValueError("code_sha must be a Git SHA")
    coverage = spec.get("coverage", {})
    for field, value in coverage.items():
        if field not in {"generated_at", "latest_complete_day", "last_month", "period_start", "period_end"}:
            raise ValueError(f"Unsupported public coverage field: {field}")
        if not isinstance(value, str) or not re.fullmatch(r"[0-9TZ:+.\-]+", value):
            raise ValueError(f"Coverage must contain dates only: {field}")
    identity = {"files": {p: digest(b) for p, b in payloads.items()},
                "dependencies": dependencies, "schema_version": 2,
                "references": spec.get("references", {}),
                "schemas": {p: digest(Path(s).read_bytes()) for p, s in spec.get("schemas", {}).items()},
                "checks": spec.get("checks", []), "coverage": spec.get("coverage", {})}
    release = digest(encoded(identity))
    prefix = f"releases/{group}/{release}/"
    key = prefix + "manifest.json"
    existing, _ = read(s3, bucket, key)
    if existing is not None:
        # A retry may find an unactivated release. Verify its files and indexes before reuse.
        pointer = {"key": key, "bytes": len(existing), "sha256": digest(existing), "release": release}
        previous = group_manifest(s3, bucket, pointer)
        if ({p: e["sha256"] for p, e in previous["files"].items()} != identity["files"]
                or previous["dependencies"] != dependencies or previous["group"] != group):
            raise ValueError("Existing group manifest differs")
        _verify_contents(s3, bucket, previous)
        pointer.update(published_at=previous["published_at"], dependencies=dependencies)
        return pointer if stage_only else activate(s3, bucket, {group: pointer}, expected)
    def upload_file(item):
        path, data = item
        return path, immutable(s3, bucket, prefix + "files/" + path, data,
                               PUBLIC_TYPES.get(Path(path).suffix, "application/octet-stream"))
    files = dict(parallel(upload_file, payloads.items()))
    indexes = {}
    for first, entries in file_indexes(files).items():
        data = encoded(entries)
        indexes[first] = immutable(s3, bucket, prefix + "indexes/" + digest(data) + ".json",
                                   data, "application/json")
        indexes[first]["last"] = max(entries)
    manifest = {"schema_version": 2, "group": group, "release": release, "files": files,
                "indexes": indexes,
                "dependencies": dependencies, "coverage": spec.get("coverage", {}),
                "dq": quality, "reconcile": counts,
                "published_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "code_sha": code_sha or git_commit(), "hash_algorithm": "sha256-exact-bytes"}
    pointer = immutable(s3, bucket, key, encoded(manifest), "application/json")
    pointer["release"] = release
    pointer["published_at"] = manifest["published_at"]
    pointer["dependencies"] = dependencies
    return pointer if stage_only else activate(s3, bucket, {group: pointer}, expected)


def _verify_contents(s3, bucket: str, manifest: dict) -> None:
    expected = file_indexes(manifest["files"])
    if expected.keys() != manifest["indexes"].keys():
        raise ValueError("Release indexes do not cover the published files")
    for first, entries in expected.items():
        index = manifest["indexes"][first]
        if index["last"] != max(entries) or index["sha256"] != digest(encoded(entries)):
            raise ValueError(f"Release index differs from its manifest: {first}")

    def verify_file(entry):
        verified(s3, bucket, entry)
    parallel(verify_file, [*manifest["files"].values(), *manifest["indexes"].values()])


def release_pointer(s3, bucket: str, group: str, release: str):
    name(group)
    if not re.fullmatch(r"[0-9a-f]{64}", release):
        raise ValueError("Release must be a full SHA-256 release id")
    key = f"releases/{group}/{release}/manifest.json"
    data, _ = read(s3, bucket, key)
    if data is None:
        raise ValueError("No previously verified release manifest")
    pointer = {"key": key, "sha256": digest(data), "bytes": len(data), "release": release}
    manifest = group_manifest(s3, bucket, pointer)
    pointer["published_at"] = manifest["published_at"]
    pointer["dependencies"] = manifest["dependencies"]
    _verify_contents(s3, bucket, manifest)
    return pointer


def _activate_releases(s3, bucket: str, choices: dict):
    # Pin before reading back potentially large releases. A newer publish takes precedence.
    data, _ = read(s3, bucket, CURRENT)
    groups = strict_json(data)["groups"] if data is not None else {}
    expected = {g: groups.get(g, {}).get("release") for g in choices}
    pointers = {g: release_pointer(s3, bucket, g, r) for g, r in choices.items()}
    return activate(s3, bucket, pointers, expected)


def rollback(s3, bucket: str, group: str, release: str):
    return _activate_releases(s3, bucket, {group: release})


def main():
    global CURRENT
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    put = commands.add_parser("publish")
    put.add_argument("--group", required=True)
    put.add_argument("--root", type=Path, required=True)
    put.add_argument("--spec", type=Path, required=True)
    put.add_argument("--code-sha")
    put.add_argument("--stage-only", action="store_true")
    restore = commands.add_parser("materialize")
    restore.add_argument("--root", type=Path, required=True)
    restore.add_argument("--spec", type=Path, required=True)
    restore.add_argument("--catalog", type=Path, required=True)
    restore.add_argument("--prefer-active", action="store_true",
                         help="restore active verified files over stale local exports before regeneration")
    bundle = commands.add_parser("activate")
    bundle.add_argument("--release", action="append", required=True, help="GROUP=SHA256, repeat for bundle")
    undo = commands.add_parser("rollback")
    undo.add_argument("--group", required=True)
    undo.add_argument("--release", required=True)
    current = commands.add_parser("current", help="read the approved group manifest without publishing")
    current.add_argument("--group", required=True)
    drop = commands.add_parser("retire", help="remove a group from the active manifest")
    drop.add_argument("--group", required=True)
    for command in (put, restore, bundle, undo, current, drop):
        command.add_argument("--manifest-key", default=CURRENT,
                             help="active manifest key; use a separate manifests/smoke-NAME.json for drift tests")
    args = parser.parse_args()
    try:
        if not re.fullmatch(r"manifests/[a-z0-9][a-z0-9-]*\.json", args.manifest_key):
            raise ValueError("Manifest key must be manifests/NAME.json")
        CURRENT = args.manifest_key
        s3, bucket = client()
        if args.command == "current":
            name(args.group)
            data, _ = read(s3, bucket, CURRENT)
            state = strict_json(data) if data else {"schema_version": 2, "groups": {}}
            if state.get("schema_version") != 2:
                raise ValueError("Unsupported active manifest schema")
            pointer = state["groups"].get(args.group)
            manifest = group_manifest(s3, bucket, pointer) if pointer else None
            if manifest and manifest["group"] != args.group:
                raise ValueError("Current group identity differs")
            result = {"release": manifest["release"] if manifest else None}
        elif args.command == "publish":
            spec = json.loads(args.spec.read_text(encoding="utf-8"))
            result = publish(s3, bucket, args.group, args.root, spec, args.code_sha, args.stage_only)
        elif args.command == "materialize":
            result = materialize(s3, bucket, args.root,
                                 json.loads(args.spec.read_text(encoding="utf-8")),
                                 # A restored root has no catalogue until helpers.publish.catalog writes
                                 # one; the active releases then name every file.
                                 json.loads(args.catalog.read_text(encoding="utf-8")) if args.catalog.is_file()
                                 else {"files": []}, args.prefer_active)
        elif args.command == "activate":
            choices = dict(item.split("=", 1) for item in args.release)
            result = _activate_releases(s3, bucket, choices)
        elif args.command == "retire":
            result = activate(s3, bucket, {}, retired=(name(args.group),))
        else:
            result = rollback(s3, bucket, args.group, args.release)
        print(json.dumps(result))
    except Exception as error:
        parser.exit(1, f"Publication failed; active manifest was not intentionally replaced: {error}\n")


if __name__ == "__main__":
    main()
