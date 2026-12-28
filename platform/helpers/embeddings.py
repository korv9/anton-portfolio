"""Reusable production-compatible E5-small embedding & incremental index builder (Sprint 3.14.6.1).

Uses `intfloat/multilingual-e5-small` (384-dim, MIT licence, `trust_remote_code=False`) registered
in `platform/helpers/model_registry.py`. Supports:
- Local CPU / CUDA inference via `transformers` (mean pooling + L2 normalization + E5 prefixes)
- Batched incremental inference via `ContentAddressedMLCache` + persistent `CacheStorageAdapter`
- Versioned Int8 search artifact output via `platform/helpers/search_artifact.py`
- Execution telemetry recording for `platform/helpers/observability/intelligence.py`
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from typing import Callable, Sequence

import numpy as np

from helpers.ml_cache import (
    CacheConfig,
    CacheStorageAdapter,
    ContentAddressedMLCache,
    IncrementalRunStats,
    LocalFileCacheStore,
    R2CacheStore,
    make_content_key,
    write_run_telemetry,
)
from helpers.model_registry import assert_model_allowed
from helpers.search_artifact import write_search_artifact
from helpers.semantic_retrieval import quantize_int8

MODEL_ID = "intfloat/multilingual-e5-small"
PREPROCESSING_VERSION = "e5-passage-v1"
EMBEDDING_DIM = 384
MAX_LENGTH = 512
DEFAULT_LOCAL_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"


def format_passage(title: str, description: str, occupation: str = "") -> str:
    """Canonical E5 passage text (excludes location/deadline so location edits preserve cache)."""
    parts = [p.strip() for p in (title, occupation, description) if p and p.strip()]
    body = " | ".join(parts[:2]) + ("\n" + parts[2] if len(parts) > 2 else "") if len(parts) >= 2 else (parts[0] if parts else "")
    body = " ".join(body.split())[:2400]
    return f"passage: {body}"


def format_query(query: str) -> str:
    """Canonical E5 query text."""
    return f"query: {' '.join((query or '').split()).strip()}"


class E5SmallEncoder:
    """Production-compatible `intfloat/multilingual-e5-small` encoder (`trust_remote_code=False`)."""

    def __init__(
        self,
        *,
        revision: str | None = None,
        device: str = "auto",
        local_files_only: bool = False,
    ) -> None:
        entry = assert_model_allowed(MODEL_ID)
        self.model_id = entry.model_id
        self.revision = revision or os.environ.get("JOBBRICKS_E5_REVISION") or entry.revision
        self.device_pref = device
        self.local_files_only = local_files_only
        self._tokenizer = None
        self._model = None
        self._device = "cpu"
        self.load_ms: float = 0.0
        self.resolved_revision: str = self.revision

    def _ensure_loaded(self) -> None:
        if self._model is not None:
            return
        t0 = time.perf_counter()
        import torch
        from transformers import AutoModel, AutoTokenizer

        if self.device_pref == "auto":
            self._device = "cuda" if torch.cuda.is_available() else "cpu"
        else:
            self._device = self.device_pref

        # Try requested revision; if offline and default local snapshot exists, allow explicit local fallback only when requested
        kwargs = {
            "revision": self.revision,
            "trust_remote_code": False,
            "local_files_only": self.local_files_only,
        }
        self._tokenizer = AutoTokenizer.from_pretrained(self.model_id, **kwargs)
        self._model = AutoModel.from_pretrained(self.model_id, **kwargs)
        self._model.to(self._device)
        self._model.eval()
        self.load_ms = (time.perf_counter() - t0) * 1000.0

    def encode(self, texts: Sequence[str], *, batch_size: int = 32) -> np.ndarray:
        """Encode already-prefixed texts into L2-normalized `(N, 384)` float32 embeddings."""
        if not texts:
            return np.zeros((0, EMBEDDING_DIM), dtype=np.float32)
        self._ensure_loaded()
        import torch

        out_chunks: list[np.ndarray] = []
        with torch.no_grad():
            for i in range(0, len(texts), batch_size):
                batch = list(texts[i : i + batch_size])
                encoded = self._tokenizer(
                    batch,
                    padding=True,
                    truncation=True,
                    max_length=MAX_LENGTH,
                    return_tensors="pt",
                )
                encoded = {k: v.to(self._device) for k, v in encoded.items()}
                model_out = self._model(**encoded)
                mask = encoded["attention_mask"].unsqueeze(-1).expand(model_out.last_hidden_state.size()).float()
                summed = torch.sum(model_out.last_hidden_state * mask, dim=1)
                counts = torch.clamp(mask.sum(dim=1), min=1e-9)
                pooled = summed / counts
                normed = torch.nn.functional.normalize(pooled, p=2, dim=1)
                out_chunks.append(normed.detach().cpu().numpy().astype(np.float32))
        mat = np.vstack(out_chunks)
        if mat.shape != (len(texts), EMBEDDING_DIM):
            raise ValueError(f"Unexpected embedding shape {mat.shape}, expected ({len(texts)}, {EMBEDDING_DIM})")
        if not np.all(np.isfinite(mat)):
            raise ValueError("Non-finite values detected in E5-small embeddings")
        return mat

    def encode_documents(self, passages: Sequence[str], *, batch_size: int = 32) -> np.ndarray:
        prefixed = [p if p.startswith("passage: ") else f"passage: {p}" for p in passages]
        return self.encode(prefixed, batch_size=batch_size)

    def encode_queries(self, queries: Sequence[str], *, batch_size: int = 16) -> np.ndarray:
        prefixed = [q if q.startswith("query: ") else format_query(q) for q in queries]
        return self.encode(prefixed, batch_size=batch_size)


def _encode_int8_cache_entry(q_row: np.ndarray, scale: float) -> dict[str, object]:
    return {
        "q_b64": base64.b64encode(q_row.astype(np.int8).tobytes()).decode("ascii"),
        "s": float(scale),
    }


def _decode_int8_cache_entry(entry: dict[str, object]) -> tuple[np.ndarray, float]:
    raw = base64.b64decode(str(entry["q_b64"]))
    q = np.frombuffer(raw, dtype=np.int8).copy()
    if q.shape != (EMBEDDING_DIM,):
        raise ValueError(f"Cached vector dim mismatch: {q.shape}")
    s = float(entry["s"])
    if not np.isfinite(s) or s <= 0:
        raise ValueError(f"Invalid cached scale: {s}")
    return q, s


def embed_documents_incremental(
    records: Sequence[tuple[str, str]],
    *,
    cache_dir: Path,
    model_revision: str,
    encode_fn: Callable[[Sequence[str]], np.ndarray],
    store: CacheStorageAdapter | None = None,
    cache_name: str = "e5_small_doc_embeddings.jsonl",
    batch_size: int = 64,
    prune_removed: bool = True,
) -> tuple[list[str], np.ndarray, np.ndarray, IncrementalRunStats]:
    """Run persistent incremental E5-small document embedding over `(canonical_id, passage_text)`."""
    t0 = time.perf_counter()
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    local_cache_path = cache_dir / cache_name
    if store is not None:
        store.restore(cache_name, local_cache_path)

    cfg = CacheConfig(
        task="doc_embedding",
        model_id=MODEL_ID,
        model_revision=model_revision,
        preprocessing_version=PREPROCESSING_VERSION,
        representation="title_occupation_description",
        embedding_dim=EMBEDDING_DIM,
        quantisation="int8",
    )
    cache = ContentAddressedMLCache(local_cache_path, cfg)

    active_keys: set[str] = set()
    ordered_ids: list[str] = []
    cached_vecs: dict[str, tuple[np.ndarray, float]] = {}
    misses: list[tuple[str, str, str]] = []  # (cid, key, text)
    hits = 0
    failed = 0

    for cid, text in records:
        if not text or not text.strip():
            failed += 1
            continue
        key = make_content_key(cfg, text)
        active_keys.add(key)
        entry = cache.get(key)
        if entry is not None:
            try:
                cached_vecs[cid] = _decode_int8_cache_entry(entry)
                hits += 1
                ordered_ids.append(cid)
                continue
            except (KeyError, ValueError, TypeError):
                cache.corrupt_lines_skipped += 1
        misses.append((cid, key, text))
        ordered_ids.append(cid)

    recomputed = 0
    if misses:
        for i in range(0, len(misses), batch_size):
            chunk = misses[i : i + batch_size]
            texts = [t for _, _, t in chunk]
            try:
                vecs = encode_fn(texts)
                q_mat, scales_f16 = quantize_int8(vecs)
                scales_f32 = scales_f16.astype(np.float32)
                for row_idx, (cid, key, _) in enumerate(chunk):
                    cache.put(key, _encode_int8_cache_entry(q_mat[row_idx], float(scales_f32[row_idx])))
                    cached_vecs[cid] = (q_mat[row_idx], float(scales_f32[row_idx]))
                    recomputed += 1
            except Exception:
                failed += len(chunk)

    pruned = cache.flush(active_keys=active_keys if prune_removed else None)
    if store is not None:
        store.persist(cache_name, local_cache_path)

    valid_ids = [cid for cid in ordered_ids if cid in cached_vecs]
    if valid_ids:
        q_out = np.vstack([cached_vecs[cid][0] for cid in valid_ids]).astype(np.int8)
        s_out = np.array([cached_vecs[cid][1] for cid in valid_ids], dtype=np.float32)
    else:
        q_out = np.zeros((0, EMBEDDING_DIM), dtype=np.int8)
        s_out = np.zeros((0,), dtype=np.float32)

    size_b = local_cache_path.stat().st_size if local_cache_path.is_file() else 0
    stats = IncrementalRunStats(
        records_considered=len(records),
        cache_hits=hits,
        cache_misses=len(misses),
        records_recomputed=recomputed,
        records_failed=failed,
        records_pruned=pruned,
        corrupt_lines_skipped=cache.corrupt_lines_skipped,
        runtime_ms=(time.perf_counter() - t0) * 1000.0,
        cache_bytes=size_b,
    )
    return valid_ids, q_out, s_out, stats


def fetch_eligible_platsbanken_ads(warehouse_path: Path, limit: int | None = None) -> list[tuple[str, str]]:
    """Query open CC0 Platsbanken Data/IT canonical jobs from DuckDB for embedding."""
    import duckdb

    con = duckdb.connect(str(warehouse_path), read_only=True)
    try:
        sql = """
            SELECT
                d.canonical_job_id,
                COALESCE(f.title, d.title, '') AS title,
                COALESCE(f.occupation, '') AS occupation,
                COALESCE(f.description, f.brief, '') AS description
            FROM gold.dim_job d
            JOIN gold.fact_job_ad f
              ON f.canonical_job_id = d.canonical_job_id
             AND f.source = 'platsbanken'
             AND f.is_open = TRUE
             AND COALESCE(f.is_duplicate, FALSE) = FALSE
            WHERE d.is_data_it = TRUE
              AND d.current_status = 'open'
            ORDER BY d.canonical_job_id
        """
        if limit:
            sql += f" LIMIT {int(limit)}"
        rows = con.execute(sql).fetchall()
    finally:
        con.close()

    dedup: dict[str, str] = {}
    for cid, title, occ, desc in rows:
        if cid not in dedup:
            dedup[str(cid)] = format_passage(str(title), str(desc), str(occ))
    return list(dedup.items())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build incremental E5-small search artifact.")
    parser.add_argument("--warehouse", type=Path, default=Path("warehouse/portfolio.duckdb"))
    parser.add_argument("--cache-dir", type=Path, default=Path("tmp/sprint31461/artifacts/ml_cache"))
    parser.add_argument("--store-dir", type=Path, default=None, help="Optional persistent local cache store dir")
    parser.add_argument("--r2-cache-prefix", type=str, default=None, help="Optional R2 cache prefix (uses R2CacheStore when credentials exist)")
    parser.add_argument("--output-dir", type=Path, default=Path("tmp/sprint31461/artifacts/search_release"))
    parser.add_argument("--telemetry-path", type=Path, default=None)
    parser.add_argument("--revision", type=str, default=DEFAULT_LOCAL_REVISION)
    parser.add_argument("--device", type=str, default="auto", choices=("auto", "cpu", "cuda"))
    parser.add_argument("--local-files-only", action="store_true")
    parser.add_argument("--batch-size", type=int, default=64)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--release-id", type=str, default="local-dev")
    parser.add_argument("--catalog-version", type=str, default="local-catalog")
    args = parser.parse_args(argv)

    records = fetch_eligible_platsbanken_ads(args.warehouse, limit=args.limit)
    encoder = E5SmallEncoder(
        revision=args.revision,
        device=args.device,
        local_files_only=args.local_files_only,
    )
    store: CacheStorageAdapter | None = None
    if args.store_dir:
        store = LocalFileCacheStore(args.store_dir)
    elif args.r2_cache_prefix:
        r2_store = R2CacheStore(prefix=args.r2_cache_prefix)
        if r2_store.is_configured():
            store = r2_store
    t_inf0 = time.perf_counter()
    ids, q_mat, scales, stats = embed_documents_incremental(
        records,
        cache_dir=args.cache_dir,
        model_revision=args.revision,
        encode_fn=lambda batch: encoder.encode_documents(batch, batch_size=args.batch_size),
        store=store,
        batch_size=args.batch_size,
    )
    t_idx0 = time.perf_counter()
    manifest = write_search_artifact(
        args.output_dir,
        canonical_ids=ids,
        q_int8=q_mat,
        scales_f32=scales,
        model_id=MODEL_ID,
        model_revision=args.revision,
        preprocessing_version=PREPROCESSING_VERSION,
        release_id=args.release_id,
        catalog_version=args.catalog_version,
    )
    idx_ms = (time.perf_counter() - t_idx0) * 1000.0
    total_ms = (time.perf_counter() - t_inf0) * 1000.0

    telemetry_path = args.telemetry_path or (args.output_dir / "ml-telemetry-e5-small.json")
    write_run_telemetry(
        telemetry_path,
        task="doc_embedding",
        model_id=MODEL_ID,
        model_revision=args.revision,
        stats=stats,
        status="ok" if stats.records_failed == 0 else "degraded",
        mode=f"local_{encoder._device}",
        extra={
            "model_load_ms": round(encoder.load_ms, 2),
            "index_generation_ms": round(idx_ms, 2),
            "total_elapsed_ms": round(total_ms, 2),
            "document_count": len(ids),
            "artifact_checksum": manifest["checksum"],
            "vectors_bytes": manifest["vectors_bytes"],
        },
    )
    print(json.dumps({"manifest": manifest, "stats": stats.to_dict(), "model_load_ms": round(encoder.load_ms, 2), "index_ms": round(idx_ms, 2)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
