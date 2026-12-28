"""Offline shadow occupational classification using `BAAI/bge-m3` (Sprint 3.14.6.1 Section 16).

Targets only unresolved, conflicting, or low-confidence advertisements (selective inference)
using a reproducible L2-regularized LogisticRegression head trained on high-confidence
deterministic labels. Never overwrites original occupational labels and never ships weights
to browser clients.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedKFold

from helpers.ml_cache import (
    CacheConfig,
    ContentAddressedMLCache,
    IncrementalRunStats,
    make_content_key,
    write_run_telemetry,
)
from helpers.model_registry import assert_model_allowed

BGE_M3_MODEL_ID = "BAAI/bge-m3"
SHADOW_VERSION = "3.14.6.1-bge-m3-shadow-v1"
PREPROCESSING_VERSION = "bge-m3-occ-v1"


@dataclass(frozen=True)
class ShadowOccupationPrediction:
    canonical_job_id: str
    primary_role: str
    secondary_roles: list[str]
    role_family: str
    classification_method: str
    classification_version: str
    confidence: float
    confidence_band: str
    evidence_reference: str
    ambiguity_reason: str | None

    def to_dict(self) -> dict[str, object]:
        return {
            "canonical_job_id": self.canonical_job_id,
            "primary_role": self.primary_role,
            "secondary_roles": self.secondary_roles,
            "role_family": self.role_family,
            "classification_method": self.classification_method,
            "classification_version": self.classification_version,
            "confidence": round(self.confidence, 4),
            "confidence_band": self.confidence_band,
            "evidence_reference": self.evidence_reference,
            "ambiguity_reason": self.ambiguity_reason,
        }


def _confidence_band(prob: float, margin: float) -> tuple[str, str | None]:
    if prob >= 0.75 and margin >= 0.25:
        return "high", None
    if prob >= 0.55 and margin >= 0.12:
        return "medium", None
    return "low", f"low_margin_or_prob(p={prob:.2f},margin={margin:.2f})"


def train_and_predict_shadow(
    train_embeddings: np.ndarray,
    train_labels: Sequence[str],
    target_ids: Sequence[str],
    target_embeddings: np.ndarray,
    *,
    min_confidence: float = 0.55,
    model_revision: str = "pinned-via-hf-hub",
    random_state: int = 42,
) -> tuple[list[ShadowOccupationPrediction], dict[str, object]]:
    """Train reproducible linear head on frozen BGE-M3 embeddings and predict shadow labels."""
    assert_model_allowed(BGE_M3_MODEL_ID)
    X_tr = np.asarray(train_embeddings, dtype=np.float32)
    y_tr = np.asarray(list(train_labels))
    X_tg = np.asarray(target_embeddings, dtype=np.float32)

    classes = sorted(set(y_tr.tolist()))
    clf = LogisticRegression(
        C=2.0,
        max_iter=1000,
        class_weight="balanced",
        random_state=random_state,
    )

    # Reproducible stratified CV Macro-F1 on training set
    min_class_count = min(int(np.sum(y_tr == c)) for c in classes)
    cv_macro_f1 = 0.0
    if len(classes) >= 2 and min_class_count >= 3:
        n_splits = min(5, min_class_count)
        skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
        oof = np.empty_like(y_tr)
        for tr_idx, va_idx in skf.split(X_tr, y_tr):
            fold_clf = LogisticRegression(
                C=2.0,
                max_iter=1000,
                class_weight="balanced",
                random_state=random_state,
            )
            fold_clf.fit(X_tr[tr_idx], y_tr[tr_idx])
            oof[va_idx] = fold_clf.predict(X_tr[va_idx])
        cv_macro_f1 = float(f1_score(y_tr, oof, average="macro"))

    clf.fit(X_tr, y_tr)
    probs = clf.predict_proba(X_tg) if len(target_ids) else np.zeros((0, len(clf.classes_)))
    class_names = [str(c) for c in clf.classes_]

    preds: list[ShadowOccupationPrediction] = []
    assigned = 0
    kept_unknown = 0
    for i, cid in enumerate(target_ids):
        row_p = probs[i]
        order = np.argsort(-row_p)
        top1_p = float(row_p[order[0]])
        top2_p = float(row_p[order[1]]) if len(order) > 1 else 0.0
        margin = top1_p - top2_p
        band, reason = _confidence_band(top1_p, margin)
        if top1_p >= min_confidence and band != "low":
            fam = class_names[int(order[0])]
            sec = [class_names[int(order[j])] for j in range(1, min(3, len(order))) if float(row_p[order[j]]) >= 0.15]
            assigned += 1
        else:
            fam = "unknown"
            sec = []
            kept_unknown += 1
            reason = reason or "below_threshold_abstain"

        preds.append(
            ShadowOccupationPrediction(
                canonical_job_id=str(cid),
                primary_role=fam,
                secondary_roles=sec,
                role_family=fam,
                classification_method="bge_m3_linear_shadow",
                classification_version=SHADOW_VERSION,
                confidence=top1_p,
                confidence_band=band,
                evidence_reference=f"{BGE_M3_MODEL_ID}@{model_revision}",
                ambiguity_reason=reason,
            )
        )

    summary = {
        "model_id": BGE_M3_MODEL_ID,
        "model_revision": model_revision,
        "classification_version": SHADOW_VERSION,
        "train_count": int(len(y_tr)),
        "classes": class_names,
        "cv_macro_f1": round(cv_macro_f1, 4),
        "target_count": len(target_ids),
        "newly_assigned": assigned,
        "abstained_unknown": kept_unknown,
        "min_confidence": min_confidence,
    }
    return preds, summary


def run_cached_bge_m3_shadow(
    records: Sequence[tuple[str, str]],
    *,
    cache_path: Path,
    model_revision: str,
    predict_fn,
    telemetry_path: Path | None = None,
) -> tuple[dict[str, dict], IncrementalRunStats]:
    """Run incremental cached BGE-M3 shadow classification and persist telemetry."""
    cfg = CacheConfig(
        task="bge_m3_occupation_shadow",
        model_id=BGE_M3_MODEL_ID,
        model_revision=model_revision,
        preprocessing_version=PREPROCESSING_VERSION,
        embedding_dim=1024,
        quantisation="float32",
    )
    cache = ContentAddressedMLCache(cache_path, cfg)
    results, stats = cache.run_incremental(records, predict_fn, prune_removed=True)
    if telemetry_path is not None:
        write_run_telemetry(
            telemetry_path,
            task="bge_m3_occupation_shadow",
            model_id=BGE_M3_MODEL_ID,
            model_revision=model_revision,
            stats=stats,
            status="ok" if stats.records_failed == 0 else "degraded",
            mode="offline_shadow",
        )
    return results, stats
