"""Content-addressed incremental ML inference cache for jobBricks (Sprint 3.14.6).

Design guarantees:
- Task-specific cache keys: `sha256(task | model_id | revision | prep_ver | dim | quant | text_hash)`.
  Changing non-semantic fields (e.g. municipality, deadline, UI metadata) NEVER invalidates cached
  embeddings or occupational predictions.
- Atomic write (`tmp` + `os.replace`) prevents corrupted cache files on interrupted runs.
- Corrupted cache lines are quarantined/skipped safely rather than crashing ingestion.
- Deterministic incremental diffing: unchanged inputs achieve 100% cache hit rate; model revision
  or preprocessing version bumps automatically invalidate stale keys.
- Prunes removed canonical jobs on compaction so cache size stays bounded.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Protocol, Sequence


class CacheStorageAdapter(Protocol):
    """Persistence boundary allowing caches to survive independent workflow runs."""

    def restore(self, logical_name: str, local_path: Path) -> bool: ...

    def persist(self, logical_name: str, local_path: Path) -> int: ...


class LocalFileCacheStore:
    """Filesystem-backed persistent store (simulates remote object store across processes)."""

    def __init__(self, store_dir: Path) -> None:
        self.store_dir = Path(store_dir)

    def _remote_path(self, logical_name: str) -> Path:
        safe = logical_name.replace("\\", "/").lstrip("/")
        return self.store_dir / safe

    def restore(self, logical_name: str, local_path: Path) -> bool:
        src = self._remote_path(logical_name)
        if not src.is_file():
            return False
        local_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = local_path.with_suffix(local_path.suffix + f".restore.{os.getpid()}")
        tmp.write_bytes(src.read_bytes())
        os.replace(tmp, local_path)
        return True

    def persist(self, logical_name: str, local_path: Path) -> int:
        if not local_path.is_file():
            return 0
        dst = self._remote_path(logical_name)
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = local_path.read_bytes()
        tmp = dst.with_suffix(dst.suffix + f".persist.{os.getpid()}")
        tmp.write_bytes(data)
        os.replace(tmp, dst)
        return len(data)


class R2CacheStore:
    """Production-compatible R2 object store adapter (lazy boto3/r2 import; no-op when unconfigured)."""

    def __init__(self, prefix: str = "ml-cache") -> None:
        self.prefix = prefix.strip("/")

    def _key(self, logical_name: str) -> str:
        return f"{self.prefix}/{logical_name.lstrip('/')}"

    def is_configured(self) -> bool:
        return bool(os.environ.get("R2_BUCKET") and os.environ.get("R2_ACCESS_KEY_ID"))

    def restore(self, logical_name: str, local_path: Path) -> bool:
        if not self.is_configured():
            return False
        from helpers.storage import r2  # lazy import to avoid network/credential coupling

        return bool(r2.download_if_exists(self._key(logical_name), local_path))

    def persist(self, logical_name: str, local_path: Path) -> int:
        if not self.is_configured() or not local_path.is_file():
            return 0
        from helpers.storage import r2

        r2.upload_file(local_path, self._key(logical_name))
        return local_path.stat().st_size


def write_run_telemetry(
    telemetry_path: Path,
    *,
    task: str,
    model_id: str,
    model_revision: str,
    stats: "IncrementalRunStats",
    status: str = "ok",
    mode: str = "local_cpu",
    fallback_active: bool = False,
    error: str | None = None,
    extra: dict[str, object] | None = None,
) -> dict[str, object]:
    """Atomically record executed ML inference telemetry for Data Platform observability."""
    payload: dict[str, object] = {
        "task": task,
        "model_id": model_id,
        "model_revision": model_revision,
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "status": status,
        "mode": mode,
        "fallback_active": fallback_active,
        "error": error,
        **stats.to_dict(),
    }
    if extra:
        payload.update(extra)
    telemetry_path = Path(telemetry_path)
    telemetry_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = telemetry_path.with_suffix(telemetry_path.suffix + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, telemetry_path)
    return payload


def load_run_telemetry(telemetry_path: Path) -> dict[str, object] | None:
    """Safely load latest executed ML telemetry; returns None if missing or corrupted."""
    p = Path(telemetry_path)
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


@dataclass(frozen=True)
class CacheConfig:
    task: str
    model_id: str
    model_revision: str
    preprocessing_version: str
    representation: str = "title_plus_clean_body"
    embedding_dim: int = 0
    quantisation: str = "none"

    def namespace_hash(self) -> str:
        raw = "|".join([
            self.task,
            self.model_id,
            self.model_revision,
            self.preprocessing_version,
            self.representation,
            str(self.embedding_dim),
            self.quantisation,
        ])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


@dataclass
class IncrementalRunStats:
    records_considered: int
    cache_hits: int
    cache_misses: int
    records_recomputed: int
    records_failed: int
    records_pruned: int
    corrupt_lines_skipped: int
    runtime_ms: float
    cache_bytes: int

    @property
    def hit_rate(self) -> float:
        return round(self.cache_hits / max(1, self.records_considered), 4)

    def to_dict(self) -> dict[str, object]:
        return {
            "records_considered": self.records_considered,
            "cache_hits": self.cache_hits,
            "cache_misses": self.cache_misses,
            "records_recomputed": self.records_recomputed,
            "records_failed": self.records_failed,
            "records_pruned": self.records_pruned,
            "corrupt_lines_skipped": self.corrupt_lines_skipped,
            "hit_rate": self.hit_rate,
            "runtime_ms": round(self.runtime_ms, 2),
            "cache_bytes": self.cache_bytes,
        }


def make_content_key(config: CacheConfig, canonical_text: str) -> str:
    """Compute deterministic content-addressed cache key for one normalised text input."""
    norm = " ".join((canonical_text or "").split()).strip()
    text_hash = hashlib.sha256(norm.encode("utf-8")).hexdigest()[:24]
    return f"{config.namespace_hash()}:{text_hash}"


class ContentAddressedMLCache:
    """Persistent JSONL content-addressed cache with atomic writes and safe corruption recovery."""

    def __init__(self, cache_path: Path, config: CacheConfig) -> None:
        self.cache_path = Path(cache_path)
        self.config = config
        self._store: dict[str, dict] = {}
        self.corrupt_lines_skipped: int = 0
        self._load()

    def _load(self) -> None:
        self._store.clear()
        self.corrupt_lines_skipped = 0
        if not self.cache_path.is_file():
            return
        try:
            text = self.cache_path.read_text(encoding="utf-8")
        except OSError:
            return
        for line in text.splitlines():
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
                if isinstance(obj, dict) and isinstance(obj.get("k"), str) and "v" in obj:
                    self._store[obj["k"]] = obj["v"]
                else:
                    self.corrupt_lines_skipped += 1
            except ValueError:
                self.corrupt_lines_skipped += 1

    def get(self, key: str) -> dict | None:
        return self._store.get(key)

    def put(self, key: str, value: dict) -> None:
        self._store[key] = value

    def flush(self, active_keys: set[str] | None = None) -> int:
        """Atomically persist cache to disk. Optionally prune keys not in `active_keys`."""
        pruned = 0
        if active_keys is not None:
            stale = [k for k in self._store.keys() if k not in active_keys]
            for k in stale:
                del self._store[k]
            pruned = len(stale)

        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.cache_path.with_suffix(self.cache_path.suffix + f".tmp.{os.getpid()}")
        lines = [
            json.dumps({"k": k, "v": v}, ensure_ascii=False, separators=(",", ":"))
            for k, v in sorted(self._store.items())
        ]
        tmp_path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8", newline="\n")
        os.replace(tmp_path, self.cache_path)
        return pruned

    def run_incremental(
        self,
        items: Iterable[tuple[str, str]],
        compute_fn: Callable[[str, str], dict],
        *,
        prune_removed: bool = True,
    ) -> tuple[dict[str, dict], IncrementalRunStats]:
        """Execute incremental inference over `(canonical_id, normalised_text)` items.

        Reuses cached outputs for unchanged content + model keys, computes only misses,
        handles per-item failures gracefully without losing completed work, and flushes atomically.
        """
        t0 = time.perf_counter()
        item_list = list(items)
        results: dict[str, dict] = {}
        active_keys: set[str] = set()
        hits = 0
        misses = 0
        recomputed = 0
        failed = 0

        for cid, text in item_list:
            key = make_content_key(self.config, text)
            active_keys.add(key)
            cached = self.get(key)
            if cached is not None:
                hits += 1
                results[cid] = cached
                continue
            misses += 1
            try:
                val = compute_fn(cid, text)
                self.put(key, val)
                results[cid] = val
                recomputed += 1
            except Exception:
                failed += 1

        pruned = self.flush(active_keys=active_keys if prune_removed else None)
        size_b = self.cache_path.stat().st_size if self.cache_path.is_file() else 0
        stats = IncrementalRunStats(
            records_considered=len(item_list),
            cache_hits=hits,
            cache_misses=misses,
            records_recomputed=recomputed,
            records_failed=failed,
            records_pruned=pruned,
            corrupt_lines_skipped=self.corrupt_lines_skipped,
            runtime_ms=(time.perf_counter() - t0) * 1000.0,
            cache_bytes=size_b,
        )
        return results, stats
