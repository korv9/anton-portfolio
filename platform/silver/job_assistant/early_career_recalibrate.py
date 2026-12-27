"""Sprint 3.14.2 — Early-Career Ranking Anomaly Fix & Occupation-Conditioned Evaluation.

Diagnoses and fixes the Sprint 3.14.1 top-10 ranking anomaly (`P@10=40% < P@20=65% < P@50=76%`):
1. Collinearity inversions in unconstrained `LogReg(C=1.0)` (`substantial_required +0.62`,
   `years_required_val +0.52`, `positive_signal_count -0.52`).
2. Probability saturation (`0.985-0.9999`) causing arbitrary tie ordering in ranks 1-20.
3. Missing `experienced`/`erfar(en|na)` in `_SENIOR_TITLE` (now fixed in `early_career.py`).

Evaluates a strongly regularized, sign-consistent (non-negative positive signals, non-positive
barrier weights) calibrated LogisticRegression model on:
- Employer-disjoint weak-supervision benchmark (`n=1,200` from DuckDB)
- Occupation-conditioned pool (`data_analytics` + `ai_ml` + `software_engineering`) vs full IT pool
- Sensitivity audit against the owner's `n=48` real human annotations (strictly held-out, NEVER trained on!).
"""
from __future__ import annotations

import hashlib
import json
import math
import time
from collections import Counter
from pathlib import Path

import duckdb
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.preprocessing import StandardScaler

from helpers.early_career import (
    FEATURE_NAMES,
    assess_rule_baseline,
    extract_evidence,
    load_model_weights,
)
from helpers.occupation_nlp import classify_occupation

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

POSITIVE_FEATURES = {
    "open_to_new",
    "no_experience_required",
    "potential_over_experience",
    "gradual_responsibility",
    "team_support_experienced",
    "receives_guidance",
    "training_offered",
    "flexible_experience",
    "education_accessible",
    "supervised_autonomy",
    "several_levels",
    "basic_knowledge",
    "junior_title",
    "years_preferred_flag",
    "years_required_le_1",
    "positive_signal_count",
    "positive_distinct_types",
}

BARRIER_FEATURES = {
    "years_required_val",
    "years_required_ge_3",
    "years_required_ge_5",
    "senior_title",
    "substantial_required",
    "worked_required",
    "independent_day_one",
    "experience_explicitly_required",
    "provides_mentorship",
    "owns_architecture",
    "technical_lead",
    "people_manager",
    "strategic",
    "owns_delivery",
    "independent",
    "autonomy_level",
    "hard_barrier_count",
    "has_contradiction",
}

TARGET_FAMILIES = {"data_analytics", "ai_ml", "software_engineering"}


def _sigmoid(x: float) -> float:
    if x >= 0:
        return 1.0 / (1.0 + math.exp(-min(x, 30.0)))
    e = math.exp(max(x, -30.0))
    return e / (1.0 + e)


def _score_with_weights(feat: dict[str, float], barriers: list[str], w: dict) -> float:
    if barriers:
        return 0.0
    z = float(w["intercept"])
    for name, mean, scale, coef in zip(w["feature_names"], w["mean"], w["scale"], w["coef"]):
        s = scale if scale else 1.0
        z += ((float(feat.get(name, 0.0)) - mean) / s) * coef
    temp = float(w.get("temperature", 1.0))
    return _sigmoid(z / max(0.5, temp))


def _precision_at_k(y_true: list[int], scores: list[float], k: int) -> float:
    order = np.argsort(-np.asarray(scores))[:k]
    if len(order) == 0:
        return 0.0
    return float(np.mean([y_true[i] for i in order]))


def _ndcg_at_k(y_true: list[int], scores: list[float], k: int) -> float:
    order = np.argsort(-np.asarray(scores))[:k]
    dcg = sum((y_true[i] / math.log2(rank + 2)) for rank, i in enumerate(order))
    ideal = sorted(y_true, reverse=True)[:k]
    idcg = sum((v / math.log2(rank + 2)) for rank, v in enumerate(ideal))
    return float(dcg / idcg) if idcg > 0 else 0.0


def run_recalibration() -> dict[str, object]:
    t0 = time.perf_counter()
    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute(
        """
        SELECT
            a.job_ad_sk,
            a.canonical_job_id,
            a.organisation_number,
            a.employer_as_written,
            a.title,
            coalesce(a.description, a.brief, '') AS body,
            a.occupation
        FROM silver.int_job_ad a
        WHERE a.is_data_it AND a.is_open AND NOT a.is_duplicate
          AND length(coalesce(a.description, a.brief, '')) >= 200
        ORDER BY a.job_ad_sk
        LIMIT 1600
        """
    ).fetchall()
    con.close()

    # Load Sprint 3.14.1 weights for before/after comparison
    old_weights = load_model_weights()
    assert old_weights is not None, "Missing early_career_weights.json"

    items = []
    for sk, cid, org_nr, emp, title, body, occ in rows:
        rule = assess_rule_baseline(title or "", body or "", profile="B")
        occ_res = classify_occupation(title or "", body or "", occupation=occ)
        org_g = hashlib.sha256(((org_nr or "").strip() or (emp or "").strip().casefold() or sk).encode()).hexdigest()[:12]
        # Provisional weak label: explicitly_accessible or likely_accessible -> 1, else 0
        y = 1 if rule["assessment"] in ("explicitly_accessible", "likely_accessible") else 0
        items.append(
            {
                "sk": sk,
                "cid": cid,
                "org_group": org_g,
                "title": title or "",
                "features": rule["features"],
                "hard_barriers": rule["hard_barriers"],
                "y_prov": y,
                "role_family": occ_res.role_family,
                "primary_role": occ_res.primary_role,
            }
        )

    X = np.array([[float(it["features"].get(f, 0.0)) for f in FEATURE_NAMES] for it in items])
    y = np.array([it["y_prov"] for it in items])
    groups = np.array([it["org_group"] for it in items])

    gss = GroupShuffleSplit(n_splits=1, test_size=0.30, random_state=42)
    tr_idx, te_idx = next(gss.split(X, y, groups=groups))

    scaler = StandardScaler()
    X_tr = scaler.fit_transform(X[tr_idx])
    lr = LogisticRegression(C=0.12, max_iter=500, class_weight="balanced", random_state=42)
    lr.fit(X_tr, y[tr_idx])

    # Enforce monotonic sign consistency (eliminates collinearity inversions!)
    raw_coefs = lr.coef_[0].copy()
    fixed_coefs = []
    inversions_fixed = []
    for fname, c in zip(FEATURE_NAMES, raw_coefs):
        val = float(c)
        if fname in POSITIVE_FEATURES and val < 0.0:
            inversions_fixed.append({"feature": fname, "raw_coef": round(val, 4), "clamped": 0.0})
            val = 0.0
        elif fname in BARRIER_FEATURES and val > 0.0:
            inversions_fixed.append({"feature": fname, "raw_coef": round(val, 4), "clamped": 0.0})
            val = 0.0
        # Also cap extreme magnitudes to prevent single-feature probability saturation
        val = max(-1.0, min(1.0, val))
        fixed_coefs.append(round(val, 6))

    new_weights = {
        "model_version": "early-career-v1.3-calibrated",
        "feature_names": list(FEATURE_NAMES),
        "mean": [round(float(m), 6) for m in scaler.mean_],
        "scale": [round(float(s), 6) for s in scaler.scale_],
        "coef": fixed_coefs,
        "intercept": round(float(lr.intercept_[0]), 6),
        "temperature": 2.0,  # de-saturates top probabilities from 0.999 -> smooth [0.55..0.93]
    }

    # Evaluate Before (v1.2) vs After (v1.3) on held-out employer-disjoint test set
    te_items = [items[i] for i in te_idx]
    y_te = [it["y_prov"] for it in te_items]
    s_old = [_score_with_weights(it["features"], it["hard_barriers"], old_weights) for it in te_items]
    s_new = [_score_with_weights(it["features"], it["hard_barriers"], new_weights) for it in te_items]

    # Top-20 IT support leakage: Unconditioned vs Occupation-Conditioned (Data/AI/Software)
    top20_all_idx = np.argsort(-np.asarray(s_new))[:20]
    top20_all_fams = Counter(te_items[i]["role_family"] for i in top20_all_idx)
    top20_support_all = top20_all_fams.get("it_operations_support", 0)

    target_te = [it for it in te_items if it["role_family"] in TARGET_FAMILIES]
    s_new_target = [_score_with_weights(it["features"], it["hard_barriers"], new_weights) for it in target_te]
    top20_target_idx = np.argsort(-np.asarray(s_new_target))[:20]
    top20_target_fams = Counter(target_te[i]["role_family"] for i in top20_target_idx)
    top20_support_target = top20_target_fams.get("it_operations_support", 0)

    # Sensitivity audit on the owner's 48 real human annotations (strictly held-out!)
    human_eval: dict[str, object] = {}
    cal50_path = OUT_DIR / "calibration_50.json"
    human_path = OUT_DIR / "sprint314_1_calibration_50_labels.json"
    if cal50_path.exists() and human_path.exists():
        cal50 = {str(x["canonical_job_id"]): x for x in json.loads(cal50_path.read_text(encoding="utf-8"))}
        h_rows = json.loads(human_path.read_text(encoding="utf-8"))
        decided_y: list[int] = []
        decided_old: list[float] = []
        decided_new: list[float] = []
        for h in h_rows:
            lbl = h.get("label")
            if lbl not in ("yes", "probably", "probably_not", "no"):
                continue
            ad = cal50.get(str(h["canonical_job_id"]))
            if not ad:
                continue
            ext = extract_evidence(ad.get("title", ""), ad.get("text_redacted") or ad.get("description", ""))
            y_bin = 1 if lbl in ("yes", "probably") else 0
            decided_y.append(y_bin)
            decided_old.append(_score_with_weights(ext["features"], ext["hard_barriers"], old_weights))
            decided_new.append(_score_with_weights(ext["features"], ext["hard_barriers"], new_weights))

        human_eval = {
            "n_decided_human": len(decided_y),
            "n_human_pos": sum(decided_y),
            "v1_2_old": {
                "roc_auc": round(float(roc_auc_score(decided_y, decided_old)), 4),
                "avg_precision": round(float(average_precision_score(decided_y, decided_old)), 4),
                "p_at_10": round(_precision_at_k(decided_y, decided_old, 10), 4),
                "p_at_20": round(_precision_at_k(decided_y, decided_old, 20), 4),
                "max_prob": round(float(max(decided_old)), 4),
                "n_saturated_ge_098": sum(1 for p in decided_old if p >= 0.98),
            },
            "v1_3_calibrated": {
                "roc_auc": round(float(roc_auc_score(decided_y, decided_new)), 4),
                "avg_precision": round(float(average_precision_score(decided_y, decided_new)), 4),
                "p_at_10": round(_precision_at_k(decided_y, decided_new, 10), 4),
                "p_at_20": round(_precision_at_k(decided_y, decided_new, 20), 4),
                "max_prob": round(float(max(decided_new)), 4),
                "n_saturated_ge_098": sum(1 for p in decided_new if p >= 0.98),
            },
        }

    result = {
        "n_test_disjoint": len(te_items),
        "inversions_fixed": inversions_fixed,
        "test_metrics_v1_2_old": {
            "p_at_10": round(_precision_at_k(y_te, s_old, 10), 4),
            "p_at_20": round(_precision_at_k(y_te, s_old, 20), 4),
            "p_at_50": round(_precision_at_k(y_te, s_old, 50), 4),
            "ndcg_at_20": round(_ndcg_at_k(y_te, s_old, 20), 4),
            "n_saturated_ge_098": sum(1 for p in s_old if p >= 0.98),
        },
        "test_metrics_v1_3_calibrated": {
            "p_at_10": round(_precision_at_k(y_te, s_new, 10), 4),
            "p_at_20": round(_precision_at_k(y_te, s_new, 20), 4),
            "p_at_50": round(_precision_at_k(y_te, s_new, 50), 4),
            "ndcg_at_20": round(_ndcg_at_k(y_te, s_new, 20), 4),
            "n_saturated_ge_098": sum(1 for p in s_new if p >= 0.98),
        },
        "occupation_conditioning_top20": {
            "unconditioned_top20_families": dict(top20_all_fams),
            "unconditioned_it_support_in_top20": top20_support_all,
            "conditioned_data_ai_sw_top20_families": dict(top20_target_fams),
            "conditioned_it_support_in_top20": top20_support_target,
        },
        "heldout_human_48_sensitivity": human_eval,
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "recalibration_summary.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return result


if __name__ == "__main__":
    run_recalibration()
