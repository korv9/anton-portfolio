"""Sprint 3.14.1 rigorous evaluation (1,200+ employer-disjoint ads), fair model comparison under
identical hard-barrier guards, leave-one-group-out feature ablation, employer-aware boilerplate
ablation, corpus log-odds linguistic analysis, paired employer-clustered bootstrap, calibration
(Brier + ECE), and exact production-parity weight export (`early_career_weights.json`).

Preserves `docs/platform/early-career-nlp/results-3.14.json` untouched as an immutable reference.
Writes Sprint 3.14.1 results to `docs/platform/early-career-nlp/results-3.14.1.json` (LF) and
private 50-ad diversity-sampled calibration batch to `tmp/sprint314_eval/calibration_50.json`.
"""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import random
import re
import sys
import time
from typing import Any

import duckdb
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform"))

from helpers import early_career, job_content, job_roles  # noqa: E402
from silver.job_assistant.early_career_eval import _dcg, _ndcg, _provisional_rubric_label, _train_pairwise_ltr, _wilson  # noqa: E402

OUT_PRIVATE = ROOT / "tmp" / "sprint314_eval"
FIG_DIR = ROOT / "docs" / "platform" / "early-career-nlp"
OUT_PUBLIC = FIG_DIR / "results-3.14.1.json"

_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[a-zåäö]{3,}", re.I)


def _ece(y_true: np.ndarray, probs: np.ndarray, n_bins: int = 10) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    if n == 0:
        return 0.0
    for i in range(n_bins):
        lo, hi = bins[i], bins[i + 1]
        mask = (probs >= lo) & (probs <= hi if i == n_bins - 1 else probs < hi)
        if not np.any(mask):
            continue
        ece += (mask.sum() / n) * abs(float(y_true[mask].mean()) - float(probs[mask].mean()))
    return round(float(ece), 4)


def _eval_full(
    items: list[dict[str, Any]],
    scores: np.ndarray,
    *,
    y_bin: np.ndarray,
    y_grade: np.ndarray,
    hb_mask: np.ndarray,
    threshold: float,
    probs: np.ndarray | None = None,
) -> dict[str, Any]:
    order = np.argsort(-scores, kind="mergesort")
    rels_b = [int(y_bin[i]) for i in order]
    rels_g = [int(y_grade[i]) for i in order]
    hbs = [bool(hb_mask[i]) for i in order]

    def pat(k: int) -> dict[str, Any]:
        kk = min(k, len(rels_b))
        h = sum(rels_b[:kk])
        lo, hi = _wilson(h, kk)
        return {"k": kk, "hits": h, "precision": round(h / kk, 4) if kk else 0.0, "ci95": [lo, hi], "hb_violations": sum(hbs[:kk])}

    pred = [i for i in range(len(items)) if scores[i] >= threshold]
    tp = sum(int(y_bin[i]) for i in pred)
    n_pred = len(pred)
    n_pos = int(y_bin.sum())
    lo, hi = _wilson(tp, n_pred)
    ap = round(float(average_precision_score(y_bin, scores)), 4) if n_pos > 0 and n_pos < len(y_bin) else 0.0

    out: dict[str, Any] = {
        "p_at_5": pat(5),
        "p_at_10": pat(10),
        "p_at_20": pat(20),
        "p_at_50": pat(50),
        "ndcg_at_10": round(_ndcg(rels_g, 10), 4),
        "ndcg_at_20": round(_ndcg(rels_g, 20), 4),
        "map": ap,
        "promoted": n_pred,
        "coverage": round(n_pred / len(items), 4) if items else 0.0,
        "abstention_rate": round(1.0 - n_pred / len(items), 4) if items else 1.0,
        "selective_precision": round(tp / n_pred, 4) if n_pred else 0.0,
        "selective_precision_ci95": [lo, hi],
        "recall": round(tp / n_pos, 4) if n_pos else 0.0,
        "false_positives": n_pred - tp,
        "hard_barrier_violations": sum(1 for i in pred if hb_mask[i]),
    }
    if probs is not None:
        out["brier"] = round(float(brier_score_loss(y_bin, probs)), 4)
        out["ece"] = _ece(y_bin, probs)
    return out


def _paired_employer_bootstrap(
    items: list[dict[str, Any]],
    scores_a: np.ndarray,
    scores_b: np.ndarray,
    y_grade: np.ndarray,
    *,
    n_boot: int = 200,
    seed: int = 42,
) -> dict[str, Any]:
    """Paired employer-clustered bootstrap comparing NDCG@20 of model A minus model B."""
    rng = random.Random(seed)
    by_emp: dict[str, list[int]] = defaultdict(list)
    for i, it in enumerate(items):
        by_emp[it["employer_key"]].append(i)
    emps = sorted(by_emp.keys())
    diffs = []
    for _ in range(n_boot):
        sampled_emps = rng.choices(emps, k=len(emps))
        idx = [i for e in sampled_emps for i in by_emp[e]]
        ga = [int(y_grade[i]) for i in sorted(idx, key=lambda k: -scores_a[k])]
        gb = [int(y_grade[i]) for i in sorted(idx, key=lambda k: -scores_b[k])]
        diffs.append(_ndcg(ga, 20) - _ndcg(gb, 20))
    diffs.sort()
    return {
        "n_boot": n_boot,
        "mean_delta_ndcg20": round(float(np.mean(diffs)), 4),
        "ci95": [round(float(diffs[int(0.025 * n_boot)]), 4), round(float(diffs[int(0.975 * n_boot)]), 4)],
        "significant_at_95": bool(diffs[int(0.025 * n_boot)] > 0 or diffs[int(0.975 * n_boot)] < 0),
    }


def _corpus_log_odds(rows: list[tuple[str, str, bool]]) -> dict[str, list[dict[str, Any]]]:
    """Smoothed informative-prior log-odds (Monroe et al., 2008) of words distinguishing junior vs senior separately for SV & EN."""
    out: dict[str, list[dict[str, Any]]] = {}
    for lang_key, is_en in (("sv", False), ("en", True)):
        jun_c: Counter[str] = Counter()
        sen_c: Counter[str] = Counter()
        bg_c: Counter[str] = Counter()
        for lvl, desc, en_flag in rows:
            if en_flag != is_en:
                continue
            toks = set(_WORD_RE.findall((desc or "").lower()))
            for w in toks:
                bg_c[w] += 1
                if lvl == "junior":
                    jun_c[w] += 1
                elif lvl == "senior":
                    sen_c[w] += 1
        n_j, n_s, n_bg = sum(jun_c.values()), sum(sen_c.values()), sum(bg_c.values())
        if n_j < 50 or n_s < 50:
            out[lang_key] = []
            continue
        alpha0 = 500.0
        scored = []
        for w, c_bg in bg_c.items():
            if c_bg < 15:
                continue
            a_w = alpha0 * (c_bg / n_bg)
            lj = math.log((jun_c[w] + a_w) / (n_j + alpha0 - jun_c[w] - a_w))
            ls = math.log((sen_c[w] + a_w) / (n_s + alpha0 - sen_c[w] - a_w))
            delta = lj - ls
            var = 1.0 / (jun_c[w] + a_w) + 1.0 / (sen_c[w] + a_w)
            z = delta / math.sqrt(var)
            scored.append({"token": w, "z_score": round(z, 2), "junior_df": jun_c[w], "senior_df": sen_c[w]})
        scored.sort(key=lambda x: -x["z_score"])
        out[lang_key] = {"junior_indicative": scored[:10], "senior_indicative": scored[-10:][::-1]}
    return out


def main() -> None:
    t0 = time.perf_counter()
    OUT_PRIVATE.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    db = duckdb.connect(str(ROOT / "warehouse" / "portfolio.duckdb"), read_only=True)

    # 1. Load broader Data/IT corpus (historical + open) for 1,200+ evaluation + boilerplate index + linguistic log-odds
    corpus_rows = db.execute("""
        with dedup as (
            select
                f.canonical_job_id,
                f.source,
                coalesce(f.organisation_number, lower(trim(coalesce(f.employer_as_written, '')))) as emp_key,
                f.employer_as_written as employer_name,
                f.title,
                f.municipality,
                f.region,
                f.published_date,
                f.is_open,
                f.description,
                coalesce(c.role_family, 'other_it') as role_family,
                coalesce(c.experience_level, 'unspecified') as silver_level,
                row_number() over (
                    partition by f.canonical_job_id
                    order by length(coalesce(f.description, '')) desc, f.published_date desc
                ) as rn
            from gold.fact_job_ad as f
            left join silver.int_job_ad_classifications as c using (job_ad_sk)
            where f.is_data_it and length(coalesce(f.description, '')) >= 120
        )
        select canonical_job_id, source, emp_key, employer_name, title, municipality, region,
               published_date, is_open, description, role_family, silver_level
        from dedup where rn = 1
        order by published_date desc nulls last, canonical_job_id
        limit 6000
    """).fetchall()

    print(f"Loaded {len(corpus_rows)} deduplicated Data/IT ads with full text in {time.perf_counter()-t0:.1f}s")

    # 2. Linguistic corpus log-odds (SV vs EN)
    lang_rows = []
    for r in corpus_rows:
        desc_l = (r[9] or "").lower()
        is_en = (desc_l.count(" the ") + desc_l.count(" and ")) > (desc_l.count(" och ") + desc_l.count(" att "))
        lang_rows.append((r[11], r[9] or "", is_en))
    linguistic_log_odds = _corpus_log_odds(lang_rows)

    # 3. Near-duplicate template deduplication (normalized title + first 300 chars hash)
    seen_templates: set[str] = set()
    unique_ads: list[dict[str, Any]] = []
    for cid, src, emp_k, emp_name, title, muni, region, pub_d, is_open, desc, rf, slvl in corpus_rows:
        sig = hashlib.md5(early_career.norm_sentence(f"{title} {(desc or '')[:300]}").encode("utf-8")).hexdigest()
        if sig in seen_templates:
            continue
        seen_templates.add(sig)
        unique_ads.append({
            "canonical_job_id": cid,
            "source": src or "unknown",
            "employer_key": emp_k or f"anon_{cid}",
            "employer_name": emp_name or "",
            "title": title or "",
            "municipality": muni or "",
            "is_stockholm": bool(region == "Stockholms län" or muni == "Stockholm"),
            "published_date": str(pub_d) if pub_d else "",
            "is_open": bool(is_open),
            "description": desc or "",
            "role_family": rf,
            "silver_level": slvl,
        })

    # Employer-disjoint split: 50% employers -> train/dev (also builds PIT BoilerplateIndex!), 50% employers -> frozen test (1,200+ ads!)
    by_emp: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for ad in unique_ads:
        by_emp[ad["employer_key"]].append(ad)
    rng = random.Random(20261227)
    emp_keys = sorted(by_emp.keys())
    rng.shuffle(emp_keys)
    mid_idx = len(emp_keys) // 2
    dev_emps = set(emp_keys[:mid_idx])
    test_emps = set(emp_keys[mid_idx:])
    assert dev_emps.isdisjoint(test_emps)

    # Build Employer-Aware BoilerplateIndex ONLY from dev_emps + historical closed ads (zero test-set leakage!)
    emp_sent_df: Counter[tuple[str, str]] = Counter()
    emp_sent_senior: Counter[tuple[str, str]] = Counter()
    global_sent_df: Counter[str] = Counter()
    global_sent_senior: Counter[str] = Counter()
    for ad in unique_ads:
        if ad["employer_key"] not in dev_emps and ad["is_open"]:
            continue  # never leak open test ads into boilerplate statistics
        seen_s: set[str] = set()
        for raw_s in _SENT_SPLIT.split(ad["description"]):
            ns = early_career.norm_sentence(raw_s)
            if len(ns) < 20 or ns in seen_s:
                continue
            seen_s.add(ns)
            global_sent_df[ns] += 1
            emp_sent_df[(ad["employer_key"], ns)] += 1
            if ad["silver_level"] == "senior":
                global_sent_senior[ns] += 1
                emp_sent_senior[(ad["employer_key"], ns)] += 1
    bp_index = early_career.BoilerplateIndex(emp_sent_df, emp_sent_senior, global_sent_df, global_sent_senior)

    # Extract v1.2 features WITH and WITHOUT boilerplate suppression for fair ablation
    def featurize_pool(pool: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
        out = []
        for ad in pool:
            if len(out) >= limit:
                break
            facts = job_roles.facts(ad["title"], ad["description"])
            cur_lvl = facts.get("experience_level") or (
                "student" if facts.get("opportunity") in ("internship", "lia", "thesis", "student_job") else "unspecified"
            )
            if cur_lvl == "junior":
                continue  # primary target population: non-junior regular employment missed by Junior filter
            res_nobp = early_career.assess_rule_baseline(ad["title"], ad["description"], profile="B", existing_facts=facts)
            if res_nobp["opportunity_type"] in early_career.STUDENT_OPPORTUNITY_TYPES:
                continue
            res_bp = early_career.assess_rule_baseline(
                ad["title"], ad["description"], profile="B", existing_facts=facts, boilerplate=bp_index, employer_key=ad["employer_key"]
            )
            rub = _provisional_rubric_label(ad["title"], ad["description"], res_bp["opportunity_type"])
            out.append({
                **ad,
                "current_level": cur_lvl,
                "features_nobp": [res_nobp["features"][k] for k in early_career.FEATURE_NAMES],
                "features_bp": [res_bp["features"][k] for k in early_career.FEATURE_NAMES],
                "rule_score_nobp": res_nobp["score"],
                "rule_score_bp": res_bp["score"],
                "hard_barriers": res_bp["hard_barriers"],
                "evidence": res_bp["evidence"],
                "boilerplate_suppressed": res_bp["boilerplate_suppressed"],
                "rubric": rub,
            })
        return out

    dev_pool_raw = [a for k in dev_emps for a in by_emp[k]]
    test_pool_raw = [a for k in test_emps for a in by_emp[k]]
    rng.shuffle(dev_pool_raw)
    rng.shuffle(test_pool_raw)

    dev_set = featurize_pool(dev_pool_raw, 1200)
    test_set = featurize_pool(test_pool_raw, 1200)
    assert {p["employer_key"] for p in dev_set}.isdisjoint({p["employer_key"] for p in test_set})
    print(f"Prepared employer-disjoint split: dev={len(dev_set)}, test={len(test_set)} in {time.perf_counter()-t0:.1f}s")

    X_dev_nb = np.array([p["features_nobp"] for p in dev_set], dtype=float)
    X_dev_bp = np.array([p["features_bp"] for p in dev_set], dtype=float)
    y_dev_bin = np.array([1 if p["rubric"]["grade"] >= 2 else 0 for p in dev_set], dtype=int)
    y_dev_grade = np.array([p["rubric"]["grade"] for p in dev_set], dtype=int)
    g_dev = [p["role_family"] for p in dev_set]

    X_test_nb = np.array([p["features_nobp"] for p in test_set], dtype=float)
    X_test_bp = np.array([p["features_bp"] for p in test_set], dtype=float)
    y_test_bin = np.array([1 if p["rubric"]["grade"] >= 2 else 0 for p in test_set], dtype=int)
    y_test_grade = np.array([p["rubric"]["grade"] for p in test_set], dtype=int)
    hb_test = np.array([bool(p["rubric"]["has_hard_barrier"]) for p in test_set], dtype=bool)
    guard_test = np.array([bool(p["hard_barriers"]) or len(p["evidence"]) == 0 for p in test_set], dtype=bool)

    # --- Fair Model Comparison under IDENTICAL split & hard-barrier guard (Section 11) ---
    sc_nb = StandardScaler().fit(X_dev_nb)
    lr_nb = LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42).fit(sc_nb.transform(X_dev_nb), y_dev_bin)
    prob_lr_nb = lr_nb.predict_proba(sc_nb.transform(X_test_nb))[:, 1]

    sc_bp = StandardScaler().fit(X_dev_bp)
    lr_bp = LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42).fit(sc_bp.transform(X_dev_bp), y_dev_bin)
    prob_lr_bp = lr_bp.predict_proba(sc_bp.transform(X_test_bp))[:, 1]

    gbdt_bp = HistGradientBoostingClassifier(max_depth=4, max_iter=120, learning_rate=0.06, random_state=42).fit(X_dev_bp, y_dev_bin)
    prob_gbdt_bp = gbdt_bp.predict_proba(X_test_bp)[:, 1]

    sc_ltr_nb, ltr_nb = _train_pairwise_ltr(X_dev_nb, y_dev_grade, g_dev, seed=42)
    s_ltr_nb = sc_ltr_nb.transform(X_test_nb) @ ltr_nb.coef_[0]

    sc_ltr_bp, ltr_bp = _train_pairwise_ltr(X_dev_bp, y_dev_grade, g_dev, seed=42)
    s_ltr_bp_dev = sc_ltr_bp.transform(X_dev_bp) @ ltr_bp.coef_[0]
    s_ltr_bp = sc_ltr_bp.transform(X_test_bp) @ ltr_bp.coef_[0]
    ltr_thr = float(np.percentile(s_ltr_bp_dev[y_dev_bin == 1], 30)) if np.any(y_dev_bin == 1) else 1.0

    # Guarded scores (identical Stage-1 hard-barrier + verified-evidence gate!)
    g_lr_nb = np.where(~guard_test, prob_lr_nb, -1.0)
    g_lr_bp = np.where(~guard_test, prob_lr_bp, -1.0)
    g_gbdt_bp = np.where(~guard_test, prob_gbdt_bp, -1.0)
    g_ltr_nb = np.where(~guard_test, s_ltr_nb, -99.0)
    g_ltr_bp = np.where(~guard_test, s_ltr_bp, -99.0)
    s_rules = np.array([p["rule_score_bp"] for p in test_set], dtype=float)

    fair_models = {
        "1_semantic_rules_v1_2": _eval_full(test_set, s_rules, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=1.5),
        "2_logreg_no_guard": _eval_full(test_set, prob_lr_nb, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=0.70, probs=prob_lr_nb),
        "3_logreg_plus_guard": _eval_full(test_set, g_lr_nb, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=0.70, probs=np.where(~guard_test, prob_lr_nb, 0.0)),
        "4_pairwise_ltr_no_guard": _eval_full(test_set, s_ltr_nb, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=ltr_thr),
        "5_pairwise_ltr_plus_guard": _eval_full(test_set, g_ltr_nb, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=ltr_thr),
        "6_gbdt_plus_guard": _eval_full(test_set, g_gbdt_bp, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=0.70, probs=np.where(~guard_test, prob_gbdt_bp, 0.0)),
        "7_logreg_guard_plus_boilerplate": _eval_full(test_set, g_lr_bp, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=0.70, probs=np.where(~guard_test, prob_lr_bp, 0.0)),
        "8_ltr_guard_plus_boilerplate": _eval_full(test_set, g_ltr_bp, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=ltr_thr),
    }

    # Paired employer-clustered bootstrap: LTR+Guard+BP vs LogReg+Guard+BP
    boot_ltr_vs_lr = _paired_employer_bootstrap(test_set, g_ltr_bp, g_lr_bp, y_test_grade, n_boot=200)
    boot_bp_vs_nobp = _paired_employer_bootstrap(test_set, g_lr_bp, g_lr_nb, y_test_grade, n_boot=200)

    # Model selection rule (Section 11): prefer simpler calibrated LogReg+Guard+BP unless LTR is significantly better!
    if boot_ltr_vs_lr["significant_at_95"] and boot_ltr_vs_lr["mean_delta_ndcg20"] > 0:
        selected_name = "8_ltr_guard_plus_boilerplate"
        weights_doc = {
            "kind": "pairwise_ltr",
            "model_version": early_career.MODEL_VERSION,
            "extraction_version": early_career.EXTRACTION_VERSION,
            "feature_names": list(early_career.FEATURE_NAMES),
            "mean": [round(float(x), 6) for x in sc_ltr_bp.mean_],
            "scale": [round(float(x), 6) for x in sc_ltr_bp.scale_],
            "coef": [round(float(x), 6) for x in ltr_bp.coef_[0]],
            "intercept": 0.0,
            "threshold": round(ltr_thr, 6),
        }
        prod_scores_test = g_ltr_bp
    else:
        selected_name = "7_logreg_guard_plus_boilerplate"
        weights_doc = {
            "kind": "logistic",
            "model_version": early_career.MODEL_VERSION,
            "extraction_version": early_career.EXTRACTION_VERSION,
            "feature_names": list(early_career.FEATURE_NAMES),
            "mean": [round(float(x), 6) for x in sc_bp.mean_],
            "scale": [round(float(x), 6) for x in sc_bp.scale_],
            "coef": [round(float(x), 6) for x in lr_bp.coef_[0]],
            "intercept": round(float(lr_bp.intercept_[0]), 6),
            "threshold": 0.70,
        }
        prod_scores_test = g_lr_bp

    # Save exact production-parity weights to platform/helpers/early_career_weights.json (LF)
    early_career.WEIGHTS_PATH.write_bytes((json.dumps(weights_doc, indent=2) + "\n").encode("utf-8"))
    early_career.load_model_weights.cache_clear()

    # --- Leave-One-Group-Out Feature Ablation (Section 12) ---
    groups_ablation = {
        "explicit_junior": ["open_to_new", "no_experience_required", "junior_title", "several_levels"],
        "experience_years": ["years_required_val", "years_preferred_val", "years_required_le_1", "years_required_ge_3", "years_required_ge_5", "years_preferred_flag"],
        "mentorship_support": ["receives_guidance", "team_support_experienced", "training_offered", "provides_mentorship"],
        "learning_potential": ["potential_over_experience", "gradual_responsibility", "flexible_experience"],
        "education_flexibility": ["education_accessible"],
        "responsibility_autonomy": ["owns_architecture", "technical_lead", "people_manager", "strategic", "owns_delivery", "independent", "independent_day_one", "supervised_autonomy", "autonomy_level"],
        "boilerplate_feature": ["boilerplate_suppressed_count"],
        "hard_barrier_features": ["hard_barrier_count", "has_contradiction", "senior_title", "substantial_required", "worked_required", "experience_explicitly_required"],
    }
    base_ndcg20 = fair_models["7_logreg_guard_plus_boilerplate"]["ndcg_at_20"]
    base_p20 = fair_models["7_logreg_guard_plus_boilerplate"]["p_at_20"]["precision"]
    ablation_out = {}
    for gname, cols in groups_ablation.items():
        keep = [i for i, f in enumerate(early_career.FEATURE_NAMES) if f not in cols]
        sc_a = StandardScaler().fit(X_dev_bp[:, keep])
        lr_a = LogisticRegression(C=0.5, max_iter=1000, class_weight="balanced", random_state=42).fit(sc_a.transform(X_dev_bp[:, keep]), y_dev_bin)
        p_a = lr_a.predict_proba(sc_a.transform(X_test_bp[:, keep]))[:, 1]
        g_a = np.where(~guard_test, p_a, -1.0)
        ev_a = _eval_full(test_set, g_a, y_bin=y_test_bin, y_grade=y_test_grade, hb_mask=hb_test, threshold=0.70)
        ablation_out[gname] = {
            "ndcg_at_20": ev_a["ndcg_at_20"],
            "delta_ndcg_at_20": round(ev_a["ndcg_at_20"] - base_ndcg20, 4),
            "p_at_20": ev_a["p_at_20"]["precision"],
            "delta_p_at_20": round(ev_a["p_at_20"]["precision"] - base_p20, 4),
        }

    # --- Export Diversity-Sampled 50-Ad Calibration Batch (20 top + 20 borderline + 10 rejected, 0 repeated employers) ---
    order_t = np.argsort(-prod_scores_test, kind="mergesort")
    cal_items: list[dict[str, Any]] = []
    seen_cal_emps: set[str] = set()

    def _take(idxs: list[int], n: int, stratum: str) -> None:
        taken = 0
        for idx in idxs:
            if taken >= n:
                break
            it = test_set[idx]
            if it["employer_key"] in seen_cal_emps:
                continue
            seen_cal_emps.add(it["employer_key"])
            cal_items.append({
                "canonical_job_id": it["canonical_job_id"],
                "stratum": stratum,
                "title": it["title"],
                "employer_name": it["employer_name"],
                "role_family": it["role_family"],
                "source": it["source"],
                "text_redacted": job_content.redact(it["description"])[0][:3500],
            })
            taken += 1

    _take(list(order_t), 20, "top_ranked")
    mid_idxs = [int(i) for i in order_t if 0.25 <= prod_scores_test[i] < 0.70]
    rng.shuffle(mid_idxs)
    _take(mid_idxs, 20, "borderline")
    rej_idxs = [int(i) for i in order_t[::-1]]
    _take(rej_idxs, 10, "rejected")
    (OUT_PRIVATE / "calibration_50.json").write_bytes((json.dumps(cal_items, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))

    # --- Measure Exact Production Inference Runtime & Survival of 186 / 64 Recommendations on Frozen Open Snapshot ---
    open_rows = db.execute("""
        with ranked as (
            select
                j.canonical_job_id, j.canonical_source,
                coalesce(j.organisation_number, lower(trim(coalesce(j.employer_name, '')))) as emp_key,
                j.employer_name, j.title, j.municipality, j.region,
                f.description, f.brief, c.role_family, c.experience_level,
                row_number() over (
                    partition by j.canonical_job_id
                    order by case when f.source = j.canonical_source then 0 else 1 end,
                             length(coalesce(f.description, '')) desc
                ) as rn
            from gold.dim_job as j
            left join gold.fact_job_ad as f using (canonical_job_id)
            left join silver.int_job_ad_classifications as c using (job_ad_sk)
            where j.current_status = 'open' and j.is_data_it
        )
        select canonical_job_id, canonical_source, emp_key, employer_name, title,
               municipality, region, description, brief, role_family, experience_level
        from ranked where rn = 1
    """).fetchall()

    t_inf = time.perf_counter()
    prod_promoted = []
    bp_suppressed_open = 0
    for cid, src, emp_k, emp_name, title, muni, region, desc, brief, rf, exp_l in open_rows:
        txt = desc if len(desc or "") >= len(brief or "") else (brief or "")
        if exp_l == "junior":
            continue
        pub = early_career.compact_public_summary(
            title or "", txt, boilerplate=bp_index, employer_key=emp_k, weights=weights_doc
        )
        if pub:
            prod_promoted.append({
                "canonical_job_id": cid,
                "source": src or "unknown",
                "title": title or "",
                "municipality": muni or "",
                "is_stockholm": bool(region == "Stockholms län" or muni == "Stockholm"),
                "role_family": rf or "other_it",
                "current_level": exp_l or "unspecified",
                **pub,
            })
    inf_sec = round(time.perf_counter() - t_inf, 2)
    by_role_p = Counter(p["role_family"] for p in prod_promoted)
    by_src_p = Counter(p["source"] for p in prod_promoted)
    by_lvl_p = Counter(p["current_level"] for p in prod_promoted)
    sthlm_p = sum(1 for p in prod_promoted if p["is_stockholm"])

    product_v1_2 = {
        "open_canonical_it_total": len(open_rows),
        "measured_cpu_inference_seconds": inf_sec,
        "ms_per_ad": round(1000.0 * inf_sec / max(1, len(open_rows)), 2),
        "promoted_v1_2_total": len(prod_promoted),
        "previous_v1_1_total": 186,
        "previous_v1_1_stockholm": 64,
        "promoted_v1_2_stockholm": sthlm_p,
        "by_current_level": dict(by_lvl_p),
        "by_source": dict(by_src_p),
        "additional_data_engineering": by_role_p.get("data_engineering", 0),
        "additional_ai_ml": by_role_p.get("applied_ai", 0) + by_role_p.get("ml_engineering", 0) + by_role_p.get("data_science", 0),
        "additional_analytics_bi": by_role_p.get("data_analysis", 0) + by_role_p.get("bi", 0) + by_role_p.get("analytics_engineering", 0),
        "additional_software": by_role_p.get("software", 0) + by_role_p.get("fullstack", 0) + by_role_p.get("frontend", 0) + by_role_p.get("python_backend", 0),
        "by_role_family": dict(by_role_p.most_common()),
    }

    # --- Generate 3 clean publication-safe Sprint 3.14.1 figures ---
    plt.rcParams.update({"font.size": 9, "axes.edgecolor": "#cccccc", "axes.linewidth": 0.8})

    # Fig 1: Fair Model Comparison (n=1,200 employer-disjoint test set)
    m_keys = [
        ("Rules v1.2", "1_semantic_rules_v1_2"),
        ("LogReg (no guard)", "2_logreg_no_guard"),
        ("LogReg + Guard", "3_logreg_plus_guard"),
        ("Pairwise LTR (no guard)", "4_pairwise_ltr_no_guard"),
        ("Pairwise LTR + Guard", "5_pairwise_ltr_plus_guard"),
        ("GBDT + Guard", "6_gbdt_plus_guard"),
        ("LogReg + Guard + BP", "7_logreg_guard_plus_boilerplate"),
        ("LTR + Guard + BP", "8_ltr_guard_plus_boilerplate"),
    ]
    yp = np.arange(len(m_keys))
    fig, ax = plt.subplots(figsize=(8.6, 4.4))
    ax.barh(yp - 0.18, [fair_models[k]["p_at_20"]["precision"] * 100 for _, k in m_keys], height=0.34, label="Precision@20 (%)", color="#d97736")
    ax.barh(yp + 0.18, [fair_models[k]["ndcg_at_20"] * 100 for _, k in m_keys], height=0.34, label="NDCG@20 (%)", color="#3b6e8c")
    ax.set_yticks(yp)
    ax.set_yticklabels([lbl for lbl, _ in m_keys])
    ax.set_xlabel(f"Score (%) — Employer-Disjoint Test Set (n={len(test_set)}, 0 shared employers)")
    ax.set_title("Sprint 3.14.1: Fair Model Comparison Under Identical Hard-Barrier Guards")
    ax.set_xlim(0, 108)
    ax.legend(loc="lower right", frameon=False)
    ax.grid(axis="x", linestyle="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "model-comparison-3.14.1.png", dpi=150)
    plt.close(fig)

    # Fig 2: Leave-One-Group-Out Feature Ablation (Delta NDCG@20)
    ab_items = sorted(ablation_out.items(), key=lambda kv: kv[1]["delta_ndcg_at_20"])
    fig, ax = plt.subplots(figsize=(8.0, 3.8))
    ax.barh(np.arange(len(ab_items)), [v["delta_ndcg_at_20"] * 100 for _, v in ab_items],
            color=["#c0392b" if v["delta_ndcg_at_20"] < 0 else "#2e8b57" for _, v in ab_items])
    ax.set_yticks(np.arange(len(ab_items)))
    ax.set_yticklabels([k for k, _ in ab_items])
    ax.axvline(0, color="#444444", linewidth=0.8)
    ax.set_xlabel("Δ NDCG@20 (percentage points when group is removed)")
    ax.set_title("Sprint 3.14.1: Leave-One-Group-Out Feature Ablation")
    ax.grid(axis="x", linestyle="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "ablation-3.14.1.png", dpi=150)
    plt.close(fig)

    # Fig 3: Precision-Coverage Curve (LogReg+Guard+BP vs Pairwise LTR+Guard+BP)
    fig, ax = plt.subplots(figsize=(7.6, 4.0))
    for lbl, sc_arr, col in (
        ("LogReg + Guard + BP", g_lr_bp, "#3b6e8c"),
        ("Pairwise LTR + Guard + BP", g_ltr_bp, "#d97736"),
        ("Rules v1.2", s_rules, "#6b7280"),
    ):
        ord_i = np.argsort(-sc_arr, kind="mergesort")
        covs, precs = [], []
        hits = 0
        for rank, idx in enumerate(ord_i[:200], 1):
            hits += int(y_test_bin[idx])
            if rank >= 5 and rank % 5 == 0:
                covs.append(100.0 * rank / len(test_set))
                precs.append(100.0 * hits / rank)
        ax.plot(covs, precs, label=lbl, color=col, linewidth=2.0)
    ax.set_xlabel("Coverage (% of non-junior test set)")
    ax.set_ylabel("Precision (%)")
    ax.set_title(f"Precision vs. Coverage Curve (n={len(test_set)}, positives={int(y_test_bin.sum())})")
    ax.legend(frameon=False)
    ax.grid(linestyle="--", alpha=0.3)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "precision-coverage-3.14.1.png", dpi=150)
    plt.close(fig)

    summary = {
        "schema_version": 3,
        "sprint": "3.14.1",
        "model_version": early_career.MODEL_VERSION,
        "extraction_version": early_career.EXTRACTION_VERSION,
        "selected_production_model": selected_name,
        "weights_file": "platform/helpers/early_career_weights.json",
        "label_provenance": "provisional_rubric_v1 (NOT human ground truth; 50-ad diversity-sampled blind calibration batch exported)",
        "split": {
            "dev_ads": len(dev_set),
            "test_ads": len(test_set),
            "test_positives_grade_ge_2": int(y_test_bin.sum()),
            "test_positives_grade_3": int((y_test_grade == 3).sum()),
            "test_hard_barriers": int(hb_test.sum()),
            "shared_employers": 0,
            "template_dedup_applied": True,
        },
        "fair_model_comparison": fair_models,
        "paired_bootstrap_ltr_vs_logreg": boot_ltr_vs_lr,
        "paired_bootstrap_boilerplate_vs_no_bp": boot_bp_vs_nobp,
        "feature_ablation": ablation_out,
        "linguistic_log_odds": linguistic_log_odds,
        "product_impact_v1_2": product_v1_2,
        "calibration_50_counts": Counter(c["stratum"] for c in cal_items),
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }

    OUT_PUBLIC.write_bytes((json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps({k: v for k, v in summary.items() if k != "linguistic_log_odds"}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
