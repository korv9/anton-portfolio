"""Versioned, schema-validated Int8 search & embedding artifact contract (Sprint 3.14.6.1).

Layout inside an artifact directory:
- `search-index-manifest.json`: compact metadata + SHA-256 checksums + compatibility contract.
- `search-vectors-int8.bin`: raw binary payload = `[N * D int8 bytes][N float32 little-endian row scales]`.
  Directly consumable in both Python (numpy) and browser JavaScript (`ArrayBuffer` + `Int8Array` + `Float32Array`).
- `search-ids.json`: ordered list of `N` canonical_job_ids aligned 1:1 with vector rows.

Supports atomic staging, last-known-good preservation, compatibility verification, and rollback.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Sequence

import numpy as np

ARTIFACT_SCHEMA_VERSION = "1.0.0"
MANIFEST_FILENAME = "search-index-manifest.json"
VECTORS_FILENAME = "search-vectors-int8.bin"
IDS_FILENAME = "search-ids.json"


@dataclass
class ValidationReport:
    compatible: bool
    errors: list[str]
    warnings: list[str]
    document_count: int = 0
    stale_ids: list[str] | None = None
    missing_ids: list[str] | None = None
    manifest: dict[str, object] | None = None

    def to_dict(self) -> dict[str, object]:
        return {
            "compatible": self.compatible,
            "errors": self.errors,
            "warnings": self.warnings,
            "document_count": self.document_count,
            "stale_id_count": len(self.stale_ids or []),
            "missing_id_count": len(self.missing_ids or []),
            "manifest": self.manifest,
        }


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pack_int8_binary(q_int8: np.ndarray, scales_f32: np.ndarray) -> bytes:
    """Pack `(N, D)` int8 matrix and `(N,)` float32 scales into little-endian bytes."""
    q = np.ascontiguousarray(q_int8, dtype=np.int8)
    s = np.ascontiguousarray(scales_f32, dtype="<f4")
    if q.ndim != 2:
        raise ValueError(f"Expected 2D int8 matrix, got shape {q.shape}")
    if s.ndim != 1 or s.shape[0] != q.shape[0]:
        raise ValueError(f"Scales shape {s.shape} does not match rows {q.shape[0]}")
    return q.tobytes() + s.tobytes()


def unpack_int8_binary(raw: bytes, n_docs: int, dim: int) -> tuple[np.ndarray, np.ndarray]:
    """Unpack raw bytes back into `(N, D)` int8 matrix and `(N,)` float32 scales."""
    vec_bytes = n_docs * dim
    scale_bytes = n_docs * 4
    expected = vec_bytes + scale_bytes
    if len(raw) != expected:
        raise ValueError(f"Binary payload size mismatch: got {len(raw)}, expected {expected}")
    q = np.frombuffer(raw[:vec_bytes], dtype=np.int8).reshape((n_docs, dim)).copy()
    scales = np.frombuffer(raw[vec_bytes:], dtype="<f4").copy()
    return q, scales


def write_search_artifact(
    output_dir: Path,
    *,
    canonical_ids: Sequence[str],
    q_int8: np.ndarray,
    scales_f32: np.ndarray,
    model_id: str,
    model_revision: str,
    preprocessing_version: str,
    release_id: str,
    catalog_version: str,
    preserve_lkg: bool = True,
) -> dict[str, object]:
    """Atomically write validated search artifact, preserving previous last-known-good snapshot."""
    ids = list(canonical_ids)
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate canonical_job_id detected in search artifact")
    q = np.asarray(q_int8, dtype=np.int8)
    scales = np.asarray(scales_f32, dtype=np.float32)
    if q.ndim != 2 or q.shape[0] != len(ids):
        raise ValueError(f"Vector rows {q.shape} do not match canonical_ids count {len(ids)}")
    if not np.all(np.isfinite(scales)) or np.any(scales <= 0):
        raise ValueError("Invalid non-finite or non-positive quantization scales")

    n_docs, dim = int(q.shape[0]), int(q.shape[1])
    raw_bin = pack_int8_binary(q, scales)
    ids_bytes = (json.dumps(ids, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    bin_sha = _sha256_bytes(raw_bin)
    ids_sha = _sha256_bytes(ids_bytes)

    manifest: dict[str, object] = {
        "release_id": release_id,
        "catalog_version": catalog_version,
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "model_id": model_id,
        "model_revision": model_revision,
        "preprocessing_version": preprocessing_version,
        "embedding_dimensions": dim,
        "quantization": "int8",
        "document_count": n_docs,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "checksum": bin_sha,
        "ids_checksum": ids_sha,
        "vectors_file": VECTORS_FILENAME,
        "ids_file": IDS_FILENAME,
        "vectors_bytes": len(raw_bin),
        "ids_bytes": len(ids_bytes),
    }
    manifest_bytes = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")

    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    stage_dir = output_dir / f".staging.{os.getpid()}"
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    stage_dir.mkdir(parents=True, exist_ok=True)

    try:
        (stage_dir / VECTORS_FILENAME).write_bytes(raw_bin)
        (stage_dir / IDS_FILENAME).write_bytes(ids_bytes)
        (stage_dir / MANIFEST_FILENAME).write_bytes(manifest_bytes)

        # Preserve last-known-good before swapping
        if preserve_lkg and (output_dir / MANIFEST_FILENAME).is_file():
            lkg_dir = output_dir / "last-known-good"
            lkg_tmp = output_dir / f".lkg.{os.getpid()}"
            if lkg_tmp.exists():
                shutil.rmtree(lkg_tmp)
            lkg_tmp.mkdir(parents=True, exist_ok=True)
            for fname in (MANIFEST_FILENAME, VECTORS_FILENAME, IDS_FILENAME):
                src = output_dir / fname
                if src.is_file():
                    shutil.copy2(src, lkg_tmp / fname)
            if lkg_dir.exists():
                shutil.rmtree(lkg_dir)
            os.replace(lkg_tmp, lkg_dir)

        for fname in (VECTORS_FILENAME, IDS_FILENAME, MANIFEST_FILENAME):
            os.replace(stage_dir / fname, output_dir / fname)
    finally:
        if stage_dir.exists():
            shutil.rmtree(stage_dir, ignore_errors=True)

    return manifest


def rollback_search_artifact(output_dir: Path) -> bool:
    """Restore previous last-known-good search artifact atomically."""
    output_dir = Path(output_dir)
    lkg_dir = output_dir / "last-known-good"
    if not (lkg_dir / MANIFEST_FILENAME).is_file():
        return False
    for fname in (VECTORS_FILENAME, IDS_FILENAME, MANIFEST_FILENAME):
        src = lkg_dir / fname
        if not src.is_file():
            return False
        tmp = output_dir / f".rollback.{fname}.{os.getpid()}"
        shutil.copy2(src, tmp)
        os.replace(tmp, output_dir / fname)
    return True


def validate_search_artifact(
    artifact_dir: Path,
    *,
    expected_model_id: str | None = None,
    expected_revision: str | None = None,
    expected_dim: int | None = None,
    expected_preprocessing: str | None = None,
    expected_catalog_version: str | None = None,
    active_catalog_ids: set[str] | None = None,
) -> ValidationReport:
    """Validate manifest, checksums, dimensions, vector integrity and catalog compatibility."""
    artifact_dir = Path(artifact_dir)
    errors: list[str] = []
    warnings: list[str] = []
    manifest_path = artifact_dir / MANIFEST_FILENAME
    if not manifest_path.is_file():
        return ValidationReport(compatible=False, errors=["Missing search-index-manifest.json"], warnings=[])

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return ValidationReport(compatible=False, errors=[f"Corrupted manifest JSON: {exc}"], warnings=[])

    if not isinstance(manifest, dict):
        return ValidationReport(compatible=False, errors=["Manifest is not a JSON object"], warnings=[])

    required_keys = (
        "release_id",
        "catalog_version",
        "schema_version",
        "model_id",
        "model_revision",
        "preprocessing_version",
        "embedding_dimensions",
        "quantization",
        "document_count",
        "checksum",
    )
    for k in required_keys:
        if k not in manifest:
            errors.append(f"Missing required manifest field: {k}")

    if manifest.get("schema_version") != ARTIFACT_SCHEMA_VERSION:
        errors.append(f"Unsupported schema_version: {manifest.get('schema_version')}")
    if expected_model_id and manifest.get("model_id") != expected_model_id:
        errors.append(f"Model mismatch: got {manifest.get('model_id')}, expected {expected_model_id}")
    if expected_revision and manifest.get("model_revision") != expected_revision:
        errors.append(f"Revision mismatch: got {manifest.get('model_revision')}, expected {expected_revision}")
    if expected_dim and manifest.get("embedding_dimensions") != expected_dim:
        errors.append(f"Dimension mismatch: got {manifest.get('embedding_dimensions')}, expected {expected_dim}")
    if expected_preprocessing and manifest.get("preprocessing_version") != expected_preprocessing:
        errors.append(
            f"Preprocessing mismatch: got {manifest.get('preprocessing_version')}, expected {expected_preprocessing}"
        )
    if expected_catalog_version and manifest.get("catalog_version") != expected_catalog_version:
        errors.append(
            f"Catalog version mismatch: got {manifest.get('catalog_version')}, expected {expected_catalog_version}"
        )

    vec_path = artifact_dir / str(manifest.get("vectors_file", VECTORS_FILENAME))
    ids_path = artifact_dir / str(manifest.get("ids_file", IDS_FILENAME))
    if not vec_path.is_file():
        errors.append(f"Missing vectors file: {vec_path.name}")
    if not ids_path.is_file():
        errors.append(f"Missing ids file: {ids_path.name}")
    if errors:
        return ValidationReport(compatible=False, errors=errors, warnings=warnings, manifest=manifest)

    raw_bin = vec_path.read_bytes()
    if _sha256_bytes(raw_bin) != manifest.get("checksum"):
        errors.append("Vectors binary SHA-256 checksum mismatch (corrupted or partial download)")

    raw_ids = ids_path.read_bytes()
    if manifest.get("ids_checksum") and _sha256_bytes(raw_ids) != manifest.get("ids_checksum"):
        errors.append("IDs file SHA-256 checksum mismatch")

    try:
        ids = json.loads(raw_ids.decode("utf-8"))
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            errors.append("IDs file must be a JSON array of strings")
            ids = []
    except (UnicodeDecodeError, ValueError) as exc:
        errors.append(f"Corrupted IDs JSON: {exc}")
        ids = []

    n_docs = int(manifest.get("document_count", -1))
    dim = int(manifest.get("embedding_dimensions", 0))
    if len(ids) != n_docs:
        errors.append(f"ID count {len(ids)} does not match manifest document_count {n_docs}")
    if len(ids) != len(set(ids)):
        errors.append("Duplicate canonical IDs in search-ids.json")

    if not errors:
        try:
            q, scales = unpack_int8_binary(raw_bin, n_docs, dim)
            if not np.all(np.isfinite(scales)) or np.any(scales <= 0):
                errors.append("Non-finite or non-positive scales in binary payload")
            if n_docs > 0 and int(np.sum(np.abs(q))) == 0:
                errors.append("All-zero quantized vectors detected")
        except ValueError as exc:
            errors.append(str(exc))

    stale_ids: list[str] = []
    missing_ids: list[str] = []
    if active_catalog_ids is not None and ids:
        id_set = set(ids)
        stale_ids = sorted(id_set - active_catalog_ids)
        missing_ids = sorted(active_catalog_ids - id_set)
        if stale_ids:
            warnings.append(f"{len(stale_ids)} stale/removed job IDs present in embedding artifact")
        if missing_ids:
            warnings.append(f"{len(missing_ids)} active catalog jobs missing embeddings (lexical-only fallback)")

    return ValidationReport(
        compatible=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        document_count=n_docs,
        stale_ids=stale_ids,
        missing_ids=missing_ids,
        manifest=manifest,
    )


def load_search_artifact(artifact_dir: Path) -> tuple[dict[str, object], list[str], np.ndarray, np.ndarray]:
    """Load and unpack a validated search artifact into `(manifest, ids, q_int8, scales_f32)`."""
    report = validate_search_artifact(artifact_dir)
    if not report.compatible or report.manifest is None:
        raise ValueError(f"Incompatible search artifact: {'; '.join(report.errors)}")
    manifest = report.manifest
    ids = json.loads((Path(artifact_dir) / str(manifest.get("ids_file", IDS_FILENAME))).read_text(encoding="utf-8"))
    raw_bin = (Path(artifact_dir) / str(manifest.get("vectors_file", VECTORS_FILENAME))).read_bytes()
    q, scales = unpack_int8_binary(raw_bin, int(manifest["document_count"]), int(manifest["embedding_dimensions"]))
    return manifest, ids, q, scales
