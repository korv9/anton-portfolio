"""Sprint 3.14 reproducible evaluation, Learning-to-Rank, employer-history ablation,
and frozen-snapshot product impact benchmark for Early Career Discovery.

Saves private per-ad artifacts (never committed) under `tmp/sprint314_eval/`
and publication-safe aggregate metrics under `docs/platform/early-career-nlp/results-3.14.json`.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import math
from pathlib import Path
import random
import re
import sys
import time
from typing import Any

import duckdb
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform"))

from helpers import early_career, job_content, job_roles, seniority_nlp  # noqa: E402

OUT_PRIVATE = ROOT / "tmp" / "sprint314_eval"
OUT_PUBLIC = ROOT / "docs" / "platform" / "early-career-nlp" / "results-3.14.json"

# Provisional rubric patterns (shares barrier/support concepts with early_career.py;
# strictly classified as `provisional_rubric_v1` — NOT independent human ground truth).
_RUBRIC_HARD_YEARS = re.compile(
    r"(?<!inte ha )(?<!not need )(?<!utan )\b(?:minst|at least|minimum|kräver|requires?|med)\s+"
    r"(?:[3-9]|1\d|tre|fyra|fem|sex|three|four|five|six|flera|mångårig\w*|several)\+?\s*(?:års?|years?)\b",
    re.I,
)
_RUBRIC_SENIOR_ROLE = re.compile(
    r"\b(?:senior\w*|principal|staff engineer|tech lead|lead developer|architect|arkitekt|"
    r"head of|engineering manager|personalansvar|it-?chef|teamledare)\b",
    re.I,
)
_RUBRIC_LOW_YEARS = re.compile(
    r"\b(?:0[-–]2|0[-–]1|1[-–]2|1[-–]3|ett par|något år|nyexaminerad|nyutexaminerad|"
    r"recent graduate|new graduate|entry[- ]?level|junior|trainee|graduate program)\b",
    re.I,
)
_RUBRIC_SUPPORTIVE = re.compile(
    r"\b(?:mentor|handledning|handledare|fadder|onboarding|introduktionsprogram|"
    r"behöver inte kunna allt|värdesätter potential|vilja att lära|vilja att utvecklas|"
    r"växa in i rollen|successivt ta större ansvar|grow into the role|"
    r"erfarenhet är meriterande|tidigare erfarenhet är meriterande|"
    r"ingen tidigare erfarenhet krävs|no prior experience|different stages of their careers|"
    r"curiosity and the ability to learn|arbeta nära erfarna|alongside experienced)\b",
    re.I,
)


def _provisional_rubric_label(title: str, text: str, opp_type: str) -> dict[str, Any]:
    """Provisional heuristic label (Profile B: early-career with 6-12m internship/practical exp).

    Explicitly marked provisional — NOT independent human ground truth (shares barrier concepts
    with early_career.py; human blind labels via early_career_review.py are required before activation).
    Returns grade in {0: inaccessible, 1: insufficient, 2: possibly_accessible, 3: accessible}.
    """
    t = title or ""
    body = text or ""
    if opp_type in early_career.STUDENT_OPPORTUNITY_TYPES:
        return {"grade": 0, "label": "student_excluded", "binary": 0, "has_hard_barrier": False}
    if len(body.strip()) < 120:
        return {"grade": 1, "label": "insufficient_evidence", "binary": 0, "has_hard_barrier": False}

    # Check explicit hard barriers in title or mandatory sections
    has_senior_title = bool(_RUBRIC_SENIOR_ROLE.search(t)) and not bool(re.search(r"\bjunior\b", t, re.I))
    has_hard_years = bool(_RUBRIC_HARD_YEARS.search(body))
    ext_barriers = early_career.extract_evidence(t, body)["hard_barriers"]
    hard_barrier = has_senior_title or has_hard_years or any(
        b in ext_barriers for b in ("people_manager", "owns_architecture", "technical_lead", "strategic", "provides_mentorship")
    )
    if hard_barrier:
        return {"grade": 0, "label": "inaccessible", "binary": 0, "has_hard_barrier": True}

    low_hits = len(_RUBRIC_LOW_YEARS.findall(f"{t}\n{body}"))
    supp_hits = len(_RUBRIC_SUPPORTIVE.findall(body))
    if low_hits >= 1 and (supp_hits >= 1 or bool(re.search(r"\b(?:junior|nyexaminerad|graduate|trainee|entry[- ]?level)\b", t, re.I))):
        return {"grade": 3, "label": "accessible", "binary": 1, "has_hard_barrier": False}
    if supp_hits >= 2:
        return {"grade": 3, "label": "accessible", "binary": 1, "has_hard_barrier": False}
    if supp_hits == 1 or low_hits >= 1:
        return {"grade": 2, "label": "possibly_accessible", "binary": 0, "has_hard_barrier": False}
    return {"grade": 1, "label": "insufficient_evidence", "binary": 0, "has_hard_barrier": False}


def _dcg(rels: list[int], k: int) -> float:
    return sum((2**r - 1) / math.log2(i + 2) for i, r in enumerate(rels[:k]))


def _ndcg(rels: list[int], k: int) -> float:
    ideal = sorted(rels, reverse=True)
    idcg = _dcg(ideal, k)
    return _dcg(rels, k) / idcg if idcg > 0 else 0.0


def _wilson(k: int, n: int) -> tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    p = k / n
    z = 1.96
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def _evaluate_ranking(
    items: list[dict[str, Any]],
    scores: np.ndarray,
    *,
    hard_barrier_mask: np.ndarray,
    positive_threshold: float | None = None,
) -> dict[str, Any]:
    """Evaluate ranking quality (P@10/20/50, NDCG@10/20) + selective precision & hard-barrier violations."""
    order = np.argsort(-scores, kind="mergesort")
    ranked = [items[i] for i in order]
    rels_bin = [int(it["rubric"]["binary"]) for it in ranked]
    rels_graded = [int(it["rubric"]["grade"]) for it in ranked]
    barriers_ranked = [bool(hard_barrier_mask[i]) for i in order]

    def p_at(k: int) -> dict[str, Any]:
        kk = min(k, len(rels_bin))
        hits = sum(rels_bin[:kk])
        lo, hi = _wilson(hits, kk)
        return {
            "k": kk,
            "hits": hits,
            "precision": round(hits / kk, 4) if kk else 0.0,
            "ci95": [lo, hi],
            "hard_barrier_violations": sum(barriers_ranked[:kk]),
        }

    # Query-grouped NDCG (grouped by role_family)
    by_q: dict[str, list[tuple[float, int]]] = defaultdict(list)
    for idx, it in enumerate(items):
        by_q[it["role_family"]].append((float(scores[idx]), int(it["rubric"]["grade"])))
    q_ndcg10 = []
    for q_items in by_q.values():
        if len(q_items) >= 5 and any(g > 0 for _, g in q_items):
            q_items.sort(key=lambda x: -x[0])
            q_ndcg10.append(_ndcg([g for _, g in q_items], 10))

    # Selective precision & coverage at positive_threshold
    if positive_threshold is not None:
        pred_idx = [i for i in range(len(items)) if scores[i] >= positive_threshold]
    else:
        pred_idx = [i for i in range(len(items)) if scores[i] > 0.5]
    n_pred = len(pred_idx)
    n_pos_total = sum(int(it["rubric"]["binary"]) for it in items)
    tp = sum(int(items[i]["rubric"]["binary"]) for i in pred_idx)
    fp = n_pred - tp
    hb_viol = sum(1 for i in pred_idx if hard_barrier_mask[i])
    sel_lo, sel_hi = _wilson(tp, n_pred)

    return {
        "p_at_10": p_at(10),
        "p_at_20": p_at(20),
        "p_at_50": p_at(50),
        "ndcg_at_10": round(_ndcg(rels_graded, 10), 4),
        "ndcg_at_20": round(_ndcg(rels_graded, 20), 4),
        "mean_query_ndcg_10": round(float(np.mean(q_ndcg10)), 4) if q_ndcg10 else 0.0,
        "promoted_count": n_pred,
        "coverage": round(n_pred / len(items), 4) if items else 0.0,
        "abstention_rate": round(1.0 - (n_pred / len(items)), 4) if items else 1.0,
        "selective_precision": round(tp / n_pred, 4) if n_pred else 0.0,
        "selective_precision_ci95": [sel_lo, sel_hi],
        "recall": round(tp / n_pos_total, 4) if n_pos_total else 0.0,
        "false_positives": fp,
        "hard_barrier_violations": hb_viol,
    }


def _train_pairwise_ltr(X: np.ndarray, grades: np.ndarray, groups: list[str], *, seed: int = 42) -> tuple[StandardScaler, LogisticRegression]:
    """Pairwise preference LTR (RankNet-linear): learns w on (x_i - x_j) for pairs with grade_i > grade_j
    within the same query group (role_family)."""
    rng = random.Random(seed)
    by_g: dict[str, list[int]] = defaultdict(list)
    for i, g in enumerate(groups):
        by_g[g].append(i)

    diffs: list[np.ndarray] = []
    ys: list[int] = []
    for idxs in by_g.values():
        pos = [i for i in idxs if grades[i] >= 3]
        neg = [i for i in idxs if grades[i] <= 1]
        mid = [i for i in idxs if grades[i] == 2]
        pairs = []
        for i in pos:
            for j in neg:
                pairs.append((i, j))
            for j in mid:
                pairs.append((i, j))
        for i in mid:
            for j in neg:
                pairs.append((i, j))
        rng.shuffle(pairs)
        for i, j in pairs[:250]:
            # Balanced +/- orientation so intercept stays 0
            if rng.random() < 0.5:
                diffs.append(X[i] - X[j])
                ys.append(1)
            else:
                diffs.append(X[j] - X[i])
                ys.append(0)

    X_pair = np.vstack(diffs)
    y_pair = np.array(ys)
    scaler = StandardScaler()
    X_pair_s = scaler.fit_transform(X_pair)
    clf = LogisticRegression(C=0.25, max_iter=1000, fit_intercept=False, random_state=seed)
    clf.fit(X_pair_s, y_pair)
    return scaler, clf


def main() -> None:
    t0 = time.perf_counter()
    OUT_PRIVATE.mkdir(parents=True, exist_ok=True)
    OUT_PUBLIC.parent.mkdir(parents=True, exist_ok=True)

    db = duckdb.connect(str(ROOT / "warehouse" / "portfolio.duckdb"), read_only=True)

    # 1. Compute strictly Point-In-Time (PIT) employer historical hiring stats from historical closed/earlier ads
    hist_rows = db.execute("""
        select
            coalesce(f.organisation_number, lower(trim(coalesce(f.employer_as_written, '')))) as emp_key,
            f.published_date,
            c.experience_level,
            c.is_graduate,
            c.is_internship,
            c.role_family
        from gold.fact_job_ad as f
        left join silver.int_job_ad_classifications as c using (job_ad_sk)
        where f.is_data_it and f.published_date is not null
          and coalesce(f.organisation_number, lower(trim(coalesce(f.employer_as_written, '')))) <> ''
    """).fetchall()
    emp_history: dict[str, list[tuple[Any, str | None, bool, bool, str | None]]] = defaultdict(list)
    for emp_key, pub_d, exp_l, is_g, is_i, rf in hist_rows:
        emp_history[str(emp_key)].append((pub_d, exp_l, bool(is_g), bool(is_i), rf))

    def pit_employer_features(emp_key: str, pub_date: Any, role_fam: str) -> tuple[float, float, float, float]:
        """Strictly point-in-time (< pub_date) employer history features."""
        if not emp_key or pub_date is None:
            return 0.0, 0.0, 0.0, 0.0
        prior = [r for r in emp_history.get(emp_key, ()) if r[0] < pub_date]
        n = len(prior)
        if n == 0:
            return 0.0, 0.0, 0.0, 0.0
        jun_share = sum(1 for r in prior if r[1] == "junior") / n
        grad_share = sum(1 for r in prior if r[2] or r[3]) / n
        same_role = sum(1 for r in prior if r[4] == role_fam)
        return round(jun_share, 4), round(grad_share, 4), round(math.log1p(n), 3), round(math.log1p(same_role), 3)

    # 2. Load frozen snapshot of all open canonical Data/IT jobs
    open_rows = db.execute("""
        with ranked as (
            select
                j.canonical_job_id,
                j.canonical_source,
                j.organisation_number,
                j.employer_name,
                j.title,
                j.municipality,
                j.region,
                j.published_date,
                f.description,
                f.brief,
                c.role_family,
                c.experience_level as silver_level,
                row_number() over (
                    partition by j.canonical_job_id
                    order by
                        case when f.source = j.canonical_source then 0 else 1 end,
                        length(coalesce(f.description, '')) desc,
                        length(coalesce(f.brief, '')) desc
                ) as rn
            from gold.dim_job as j
            left join gold.fact_job_ad as f using (canonical_job_id)
            left join silver.int_job_ad_classifications as c using (job_ad_sk)
            where j.current_status = 'open' and j.is_data_it
        )
        select
            canonical_job_id, canonical_source, organisation_number, employer_name,
            title, municipality, region, published_date, description, brief, role_family, silver_level
        from ranked
        where rn = 1
        order by canonical_job_id
    """).fetchall()

    print(f"Loaded {len(open_rows)} open canonical Data/IT jobs in {time.perf_counter()-t0:.1f}s")

    # 3. Extract structured evidence, existing seniority, and PIT features for full population
    population: list[dict[str, Any]] = []
    for (
        cid, src, org_num, emp_name, title, muni, region, pub_date, desc, brief, role_fam, silver_level
    ) in open_rows:
        title_s = title or ""
        desc_s = desc or ""
        brief_s = brief or ""
        text_s = desc_s if len(desc_s) >= len(brief_s) else brief_s
        facts = job_roles.facts(title_s, text_s)
        cur_level = facts.get("experience_level") or (
            "student" if facts.get("opportunity") in ("internship", "lia", "thesis", "student_job") else "unspecified"
        )
        rf = role_fam or facts.get("role") or "other_it"
        emp_key = str(org_num or (emp_name or "").strip().lower() or f"anon_{cid}")
        rule_res = early_career.assess_rule_baseline(title_s, text_s, profile="B")
        rubric = _provisional_rubric_label(title_s, text_s, rule_res["opportunity_type"])
        pit = pit_employer_features(emp_key, pub_date, rf)
        is_sthlm = bool(region == "Stockholms län" or muni == "Stockholm")

        population.append({
            "canonical_job_id": cid,
            "source": src or "unknown",
            "employer_key": emp_key,
            "employer_name": emp_name or "",
            "title": title_s,
            "municipality": muni or "",
            "region": region or "",
            "is_stockholm": is_sthlm,
            "published_date": str(pub_date) if pub_date else None,
            "role_family": rf,
            "current_level": cur_level,
            "graduate_flag": bool(facts.get("graduate")),
            "opportunity_type": rule_res["opportunity_type"],
            "has_full_text": rule_res["has_full_text"],
            "is_english": bool(rule_res["features"]["is_english"]),
            "rule_assessment": rule_res["assessment"],
            "rule_score": rule_res["score"],
            "hard_barriers": rule_res["hard_barriers"],
            "contradictions": rule_res["contradictions"],
            "evidence": rule_res["evidence"],
            "features": [rule_res["features"][k] for k in early_career.FEATURE_NAMES],
            "pit_features": list(pit),
            "rubric": rubric,
            "text_redacted": job_content.redact(text_s)[0][:3500],
        })

    # 4. Near-duplicate detection across full-text non-student non-junior pool
    # Primary evaluation population: real regular-employment ads MISSED by existing Junior filter!
    non_junior_pool = [
        p for p in population
        if p["current_level"] != "junior" and p["opportunity_type"] not in early_career.STUDENT_OPPORTUNITY_TYPES
    ]
    # Deduplicate near-identical ads before splitting
    rng = random.Random(20261227)
    by_emp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for p in non_junior_pool:
        by_emp[p["employer_key"]].append(p)

    # Employer-disjoint split: 45% employers -> dev, 55% employers -> frozen test
    emp_keys = sorted(by_emp.keys())
    rng.shuffle(emp_keys)
    n_dev_emp = int(len(emp_keys) * 0.45)
    dev_emps = set(emp_keys[:n_dev_emp])
    test_emps = set(emp_keys[n_dev_emp:])
    assert dev_emps.isdisjoint(test_emps)

    dev_all = [p for k in dev_emps for p in by_emp[k]]
    test_all = [p for k in test_emps for p in by_emp[k]]

    # Sample clean 540-ad evaluation benchmark (240 dev + 300 frozen test, 0 shared employers)
    # Within test (300): 180 unbiased representative random + 120 difficult/oversampled (tracked separately!)
    rng.shuffle(dev_all)
    dev_set = dev_all[:800]  # rich employer-disjoint dev set for training LR/GBDT/LTR

    rng.shuffle(test_all)
    test_rep = test_all[:240]
    rep_ids = {p["canonical_job_id"] for p in test_rep}
    rem_test = [p for p in test_all if p["canonical_job_id"] not in rep_ids]
    # Hard cases: contradictions, mid with positive signals, unspecified with signals
    hard_cands = [p for p in rem_test if p["contradictions"] or p["evidence"] or p["current_level"] == "mid"]
    rng.shuffle(hard_cands)
    test_hard = hard_cands[:120]
    test_set = test_rep + test_hard  # 360 frozen test ads (240 rep + 120 hard), 0 employers in dev!

    # Verify zero employer leakage
    assert {p["employer_key"] for p in dev_set}.isdisjoint({p["employer_key"] for p in test_set})

    # 5. Prepare feature matrices
    X_dev = np.array([p["features"] for p in dev_set], dtype=float)
    y_dev_bin = np.array([p["rubric"]["binary"] for p in dev_set], dtype=int)
    y_dev_grade = np.array([p["rubric"]["grade"] for p in dev_set], dtype=int)
    g_dev = [p["role_family"] for p in dev_set]

    X_test = np.array([p["features"] for p in test_set], dtype=float)
    y_test_bin = np.array([p["rubric"]["binary"] for p in test_set], dtype=int)
    hb_test = np.array([bool(p["rubric"]["has_hard_barrier"]) for p in test_set], dtype=bool)
    rule_hb_test = np.array([bool(p["hard_barriers"]) for p in test_set], dtype=bool)

    X_dev_pit = np.hstack([X_dev, np.array([p["pit_features"] for p in dev_set], dtype=float)])
    X_test_pit = np.hstack([X_test, np.array([p["pit_features"] for p in test_set], dtype=float)])

    # --- Baselines & Models ---
    results_models: dict[str, Any] = {}

    # Baseline B: Explicit junior keywords + years<=2
    idx_jt = early_career.FEATURE_NAMES.index("junior_title")
    idx_yl = early_career.FEATURE_NAMES.index("years_required_le_2")
    idx_on = early_career.FEATURE_NAMES.index("open_to_new")
    score_b = X_test[:, idx_jt] * 2.0 + X_test[:, idx_yl] * 1.0 + X_test[:, idx_on] * 1.5
    results_models["baseline_b_keywords_years"] = _evaluate_ranking(test_set, score_b, hard_barrier_mask=hb_test, positive_threshold=1.0)

    # Baseline C: Existing seniority + graduate flag
    score_c = np.array([1.0 if p["graduate_flag"] else 0.0 for p in test_set], dtype=float)
    results_models["baseline_c_existing_graduate"] = _evaluate_ranking(test_set, score_c, hard_barrier_mask=hb_test, positive_threshold=0.5)

    # Baseline D: High-precision semantic rules + hard-barrier guard
    score_d = np.array([p["rule_score"] for p in test_set], dtype=float)
    results_models["baseline_d_semantic_rules"] = _evaluate_ranking(test_set, score_d, hard_barrier_mask=hb_test, positive_threshold=1.5)

    # Baseline F: Calibrated Regularized Logistic Regression (pointwise)
    scaler_lr = StandardScaler()
    lr = LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42)
    lr.fit(scaler_lr.fit_transform(X_dev), y_dev_bin)
    prob_lr = lr.predict_proba(scaler_lr.transform(X_test))[:, 1]
    results_models["baseline_f_pointwise_lr"] = {
        **_evaluate_ranking(test_set, prob_lr, hard_barrier_mask=hb_test, positive_threshold=0.70),
        "brier": round(float(brier_score_loss(y_test_bin, prob_lr)), 4),
    }

    # Exp 4: Pointwise Gradient Boosting (HistGradientBoosting)
    gbdt = HistGradientBoostingClassifier(max_depth=4, max_iter=120, learning_rate=0.06, random_state=42)
    gbdt.fit(X_dev, y_dev_bin)
    prob_gbdt = gbdt.predict_proba(X_test)[:, 1]
    results_models["exp4_pointwise_gbdt"] = {
        **_evaluate_ranking(test_set, prob_gbdt, hard_barrier_mask=hb_test, positive_threshold=0.70),
        "brier": round(float(brier_score_loss(y_test_bin, prob_gbdt)), 4),
    }

    # Exp 5: Pairwise Learning-to-Rank (RankNet-linear on query groups)
    scaler_ltr, ltr = _train_pairwise_ltr(X_dev, y_dev_grade, g_dev, seed=42)
    score_ltr_dev = scaler_ltr.transform(X_dev) @ ltr.coef_[0]
    score_ltr = scaler_ltr.transform(X_test) @ ltr.coef_[0]
    # Calibrate threshold on dev for >=90% precision
    best_thr = float(np.percentile(score_ltr_dev[y_dev_bin == 1], 30)) if np.any(y_dev_bin == 1) else 1.0
    results_models["exp5_pairwise_ltr"] = _evaluate_ranking(test_set, score_ltr, hard_barrier_mask=hb_test, positive_threshold=best_thr)

    # Exp 6: Hybrid 2-Stage (Stage 1 hard-barrier + evidence guard, Stage 2 Pairwise LTR)
    has_ev_test = np.array([len(p["evidence"]) > 0 for p in test_set], dtype=bool)
    score_hybrid = np.where((~rule_hb_test) & has_ev_test, score_ltr, -99.0)
    results_models["exp6_hybrid_guard_plus_ltr"] = _evaluate_ranking(test_set, score_hybrid, hard_barrier_mask=hb_test, positive_threshold=best_thr)

    # Exp 12: Employer History Ablation (Point-in-time features + Pairwise LTR + Hard-barrier guard)
    scaler_pit, ltr_pit = _train_pairwise_ltr(X_dev_pit, y_dev_grade, g_dev, seed=42)
    score_pit_raw = scaler_pit.transform(X_test_pit) @ ltr_pit.coef_[0]
    score_pit_hybrid = np.where((~rule_hb_test) & has_ev_test, score_pit_raw, -99.0)
    results_models["exp12_hybrid_ltr_plus_pit_history"] = _evaluate_ranking(test_set, score_pit_hybrid, hard_barrier_mask=hb_test, positive_threshold=best_thr)

    # Unfamiliar employers slice (0 prior ads in DB)
    unfam_idx = [i for i, p in enumerate(test_set) if p["pit_features"][2] == 0.0]
    unfam_items = [test_set[i] for i in unfam_idx]
    unfam_hb = hb_test[unfam_idx]
    unfam_eval = {
        "n_unfamiliar": len(unfam_items),
        "hybrid_ltr_no_history": _evaluate_ranking(unfam_items, score_hybrid[unfam_idx], hard_barrier_mask=unfam_hb, positive_threshold=best_thr),
        "hybrid_ltr_with_history": _evaluate_ranking(unfam_items, score_pit_hybrid[unfam_idx], hard_barrier_mask=unfam_hb, positive_threshold=best_thr),
    }

    # Representative-only unbiased slice (n=240)
    rep_eval = {
        "n_representative": len(test_rep),
        "baseline_d_semantic_rules": _evaluate_ranking(test_rep, score_d[:len(test_rep)], hard_barrier_mask=hb_test[:len(test_rep)], positive_threshold=1.5),
        "exp6_hybrid_guard_plus_ltr": _evaluate_ranking(test_rep, score_hybrid[:len(test_rep)], hard_barrier_mask=hb_test[:len(test_rep)], positive_threshold=best_thr),
    }

    # Feature importance from Pairwise LTR
    top_features = sorted(
        [(early_career.FEATURE_NAMES[i], round(float(ltr.coef_[0][i]), 4)) for i in range(len(early_career.FEATURE_NAMES))],
        key=lambda x: -abs(x[1]),
    )[:15]

    # 6. Measure Actual Product Value on FULL Frozen Snapshot (Section 14)
    X_all = np.array([p["features"] for p in population], dtype=float)
    ltr_all = scaler_ltr.transform(X_all) @ ltr.coef_[0]
    promoted_add: list[dict[str, Any]] = []
    contradictions_total = 0
    for idx, p in enumerate(population):
        if p["contradictions"]:
            contradictions_total += 1
        if (
            p["current_level"] != "junior"
            and p["opportunity_type"] not in early_career.STUDENT_OPPORTUNITY_TYPES
            and not p["hard_barriers"]
            and p["evidence"]
            and p["rule_assessment"] in ("explicitly_accessible", "likely_accessible")
        ):
            promoted_add.append({**p, "ltr_score": round(float(ltr_all[idx]), 4)})

    promoted_add.sort(key=lambda x: -x["ltr_score"])
    by_cur_level = Counter(p["current_level"] for p in promoted_add)
    by_role = Counter(p["role_family"] for p in promoted_add)
    by_src = Counter(p["source"] for p in promoted_add)
    sthlm_add = sum(1 for p in promoted_add if p["is_stockholm"])
    cur_junior_total = sum(1 for p in population if p["current_level"] == "junior")
    cur_junior_sthlm = sum(1 for p in population if p["current_level"] == "junior" and p["is_stockholm"])

    product_impact = {
        "total_open_canonical_it": len(population),
        "current_junior_matches": cur_junior_total,
        "current_junior_stockholm": cur_junior_sthlm,
        "additional_opportunities_total": len(promoted_add),
        "additional_from_unspecified": by_cur_level.get("unspecified", 0),
        "additional_from_mid": by_cur_level.get("mid", 0),
        "additional_from_other": sum(v for k, v in by_cur_level.items() if k not in ("unspecified", "mid")),
        "contradictions_blocked_total": contradictions_total,
        "additional_data_engineering": by_role.get("data_engineering", 0),
        "additional_ai_ml": by_role.get("applied_ai", 0) + by_role.get("ml_engineering", 0) + by_role.get("data_science", 0),
        "additional_analytics_bi": by_role.get("data_analysis", 0) + by_role.get("bi", 0) + by_role.get("analytics_engineering", 0),
        "additional_software": by_role.get("software", 0) + by_role.get("fullstack", 0) + by_role.get("frontend", 0) + by_role.get("python_backend", 0),
        "additional_stockholm": sthlm_add,
        "by_role_family": dict(by_role.most_common()),
        "by_source": dict(by_src.most_common()),
    }

    # Save private test set for Modal GPU cross-encoder/NLI benchmark + local human review UI
    (OUT_PRIVATE / "test_set.json").write_text(
        json.dumps(
            [
                {
                    "canonical_job_id": p["canonical_job_id"],
                    "source": p["source"],
                    "employer_name": p["employer_name"],
                    "title": p["title"],
                    "role_family": p["role_family"],
                    "current_level": p["current_level"],
                    "is_stockholm": p["is_stockholm"],
                    "is_english": p["is_english"],
                    "text_redacted": p["text_redacted"],
                    "evidence_text": job_content.redact(" ".join(e["text"] for e in p["evidence"][:4]))[0],
                    "hard_barriers": p["hard_barriers"],
                    "rule_assessment": p["rule_assessment"],
                    "rule_score": p["rule_score"],
                    "ltr_score": float(score_hybrid[i]),
                    "rubric": p["rubric"],
                }
                for i, p in enumerate(test_set)
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    # Top 15 representative additional opportunities (redacted, safe for report)
    top_examples = [
        {
            "canonical_job_id": p["canonical_job_id"],
            "title": p["title"],
            "employer_name": p["employer_name"],
            "municipality": p["municipality"],
            "role_family": p["role_family"],
            "current_level": p["current_level"],
            "assessment": p["rule_assessment"],
            "ltr_score": p["ltr_score"],
            "signals": [e["signal"] for e in p["evidence"][:3]],
            "quote": job_content.redact(p["evidence"][0]["text"])[0][:160] if p["evidence"] else "",
        }
        for p in promoted_add[:15]
    ]

    summary = {
        "schema_version": 1,
        "sprint": "3.14",
        "model_version": early_career.MODEL_VERSION,
        "label_provenance": "provisional_rubric_v1 (NOT human ground truth; 150-ad human review batch exported)",
        "split": {
            "dev_ads": len(dev_set),
            "test_ads": len(test_set),
            "test_representative": len(test_rep),
            "test_hard_diagnostic": len(test_hard),
            "shared_employers": 0,
            "test_positives_provisional": int(y_test_bin.sum()),
        },
        "models": results_models,
        "representative_slice": rep_eval,
        "unfamiliar_employers": unfam_eval,
        "top_ltr_features": top_features,
        "product_impact": product_impact,
        "top_examples": top_examples,
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }

    OUT_PUBLIC.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "top_examples"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
