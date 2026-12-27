"""Sprint 3.14.2 — Occupational Coverage Audit, Employer-Disjoint ML Benchmark & Modal Payload Builder.

Produces:
- `tmp/sprint314_eval/occupation_benchmark_summary.json`: full coverage before/after, cross-source
  disagreement before/after, calibration_50 reclassification, employer-disjoint benchmark (full text
  and title-removed body-only ablation), and confusion matrix.
- `tmp/sprint314_eval/modal_occ_input.json`: strictly CC0 Platsbanken-only redacted subset (n=1,200)
  for the Modal L4 GPU multilingual-e5-base embedding & clustering study.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, f1_score
from sklearn.model_selection import GroupShuffleSplit
from sklearn.pipeline import Pipeline

from helpers.job_roles import facts
from helpers.occupation_nlp import (
    JOBTECH_OCCUPATION_PRIOR,
    ROLE_TO_FAMILY,
    classify_occupation,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"


def _org_group(org_nr: str | None, emp: str | None, sk: str) -> str:
    raw = (org_nr or "").strip() or (emp or "").strip().casefold() or sk
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def run_occupation_benchmark() -> dict[str, object]:
    t0 = time.perf_counter()
    con = duckdb.connect(str(DB_PATH), read_only=True)

    rows = con.execute(
        """
        SELECT
            a.job_ad_sk,
            a.source,
            a.canonical_job_id,
            a.organisation_number,
            a.employer_as_written,
            a.title,
            coalesce(a.description, a.brief, '') AS body,
            a.occupation,
            c.role_family AS silver_role,
            c.role_source AS silver_role_source,
            a.is_open,
            a.is_duplicate
        FROM silver.int_job_ad a
        LEFT JOIN silver.int_job_ad_classifications c ON a.job_ad_sk = c.job_ad_sk
        WHERE a.is_data_it AND a.is_open
        """
    ).fetchall()
    con.close()

    # 1. Coverage & Cross-source disagreement on all open Data/IT ads
    non_dup = [r for r in rows if not r[11]]
    src_before: dict[str, Counter[str]] = defaultdict(Counter)
    src_after: dict[str, Counter[str]] = defaultdict(Counter)
    fam_after: Counter[str] = Counter()
    primary_after: Counter[str] = Counter()
    method_counts: Counter[str] = Counter()

    # Track cross-source duplicates (including duplicates)
    multi_before: dict[str, set[str]] = defaultdict(set)
    multi_after: dict[str, set[str]] = defaultdict(set)
    multi_sources: dict[str, set[str]] = defaultdict(set)

    classified_non_dup: list[dict[str, object]] = []

    t_cls0 = time.perf_counter()
    for r in rows:
        sk, src, canon_id, org_nr, emp, title, body, occ, silver_role, silver_src, _, is_dup = r
        res = classify_occupation(title or "", body or "", occupation=occ)
        if canon_id:
            multi_sources[canon_id].add(src)
            multi_before[canon_id].add(silver_role or "UNCLASSIFIED")
            multi_after[canon_id].add(res.primary_role)
        if is_dup:
            continue
        legacy_f = facts(title or "", body or "").get("role")
        src_before[src]["total"] += 1
        src_before[src]["silver_classified" if silver_role else "silver_unclassified"] += 1
        src_before[src]["delivery_classified" if legacy_f else "delivery_unclassified"] += 1

        src_after[src]["total"] += 1
        src_after[src]["classified" if res.primary_role != "unknown" else "unclassified"] += 1
        fam_after[res.role_family] += 1
        primary_after[res.primary_role] += 1
        method_counts[res.classification_method] += 1

        classified_non_dup.append(
            {
                "job_ad_sk": sk,
                "source": src,
                "canonical_job_id": canon_id,
                "org_group": _org_group(org_nr, emp, sk),
                "title": title or "",
                "body": body or "",
                "occupation": occ or "",
                "silver_role": silver_role or "unknown",
                "delivery_role": legacy_f or "unknown",
                "new_role": res.primary_role,
                "new_family": res.role_family,
                "new_method": res.classification_method,
                "new_conf": res.confidence,
            }
        )
    cls_elapsed = time.perf_counter() - t_cls0

    multi_ids = [cid for cid, srcs in multi_sources.items() if len(srcs) > 1]
    disagree_before = sum(1 for cid in multi_ids if len(multi_before[cid]) > 1)
    disagree_after = sum(1 for cid in multi_ids if len(multi_after[cid]) > 1)

    # 2. Reclassify the 50 calibration_50 ads to show before vs after role distribution
    cal50_path = OUT_DIR / "calibration_50.json"
    cal50_reclass: dict[str, object] = {}
    if cal50_path.exists():
        cal50 = json.loads(cal50_path.read_text(encoding="utf-8"))
        before_c = Counter()
        after_role_c = Counter()
        after_fam_c = Counter()
        examples = []
        for ad in cal50:
            old_r = ad.get("role_family") or "other_it"
            before_c[old_r] += 1
            res = classify_occupation(ad.get("title", ""), ad.get("description", ""))
            after_role_c[res.primary_role] += 1
            after_fam_c[res.role_family] += 1
            if old_r != res.primary_role:
                examples.append(
                    {
                        "title": ad.get("title", ""),
                        "old_role": old_r,
                        "new_role": res.primary_role,
                        "new_family": res.role_family,
                        "method": res.classification_method,
                    }
                )
        cal50_reclass = {
            "before_roles": dict(before_c.most_common()),
            "after_primary_roles": dict(after_role_c.most_common()),
            "after_role_families": dict(after_fam_c.most_common()),
            "n_changed": len(examples),
            "sample_changes": examples[:15],
        }

    # 3. Employer-Disjoint ML Benchmark (Full Text AND Title-Removed Body-Only Ablation!)
    # Ground-truth proxy for benchmark: Platsbanken ads where JobTech occupation maps cleanly
    # to a role_family OR high-confidence title_responsibility consensus (excluding body-only).
    # We evaluate on the 8 role_family domains so SSYK granularity differences don't distort metrics.
    bench_pool = []
    for item in classified_non_dup:
        occ_key = str(item["occupation"]).strip().casefold()
        occ_role = JOBTECH_OCCUPATION_PRIOR.get(occ_key)
        # Use Platsbanken ads with substantial body text (>= 200 chars) and a clear family proxy
        if item["source"] == "platsbanken" and len(str(item["body"])) >= 200:
            # Consensus family: if new_method == 'title_responsibility', use new_family;
            # else if JobTech prior exists, use its family.
            if item["new_method"] == "title_responsibility" and item["new_family"] != "unknown":
                y_fam = str(item["new_family"])
                y_src = "title_resp_consensus"
            elif occ_role:
                y_fam = ROLE_TO_FAMILY[occ_role]
                y_src = "jobtech_proxy"
            else:
                continue
            bench_pool.append({**item, "y_family": y_fam, "y_source": y_src})

    # Keep classes with >= 15 examples
    fam_counts = Counter(x["y_family"] for x in bench_pool)
    valid_fams = {f for f, c in fam_counts.items() if c >= 15}
    bench_pool = [x for x in bench_pool if x["y_family"] in valid_fams]

    groups = np.array([x["org_group"] for x in bench_pool])
    y_all = np.array([x["y_family"] for x in bench_pool])

    gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    train_idx, test_idx = next(gss.split(bench_pool, y_all, groups=groups))

    # Verify zero employer overlap
    train_orgs = {bench_pool[i]["org_group"] for i in train_idx}
    test_orgs = {bench_pool[i]["org_group"] for i in test_idx}
    assert len(train_orgs & test_orgs) == 0, "Employer leakage detected!"

    y_test = [bench_pool[i]["y_family"] for i in test_idx]

    # Model A: Legacy `job_roles.py` (delivery title-only) mapped to role_family
    pred_legacy = [ROLE_TO_FAMILY.get(str(bench_pool[i]["delivery_role"]), "unknown") for i in test_idx]

    # Model B: JobTech occupation prior only
    pred_jobtech = [
        ROLE_TO_FAMILY.get(JOBTECH_OCCUPATION_PRIOR.get(str(bench_pool[i]["occupation"]).strip().casefold(), "unknown"), "unknown")
        for i in test_idx
    ]

    # Model C: `occupation_nlp.py` (title + responsibility, NO JobTech prior to test generalization to ATS!)
    pred_occ_nlp_no_jt = [
        classify_occupation(str(bench_pool[i]["title"]), str(bench_pool[i]["body"]), occupation=None).role_family
        for i in test_idx
    ]

    # Model C2: `occupation_nlp.py` (BODY-ONLY, title stripped — tests true description understanding!)
    pred_occ_nlp_body_only = [
        classify_occupation("", str(bench_pool[i]["body"]), occupation=None).role_family
        for i in test_idx
    ]

    # Model D: TF-IDF (1-2gr) + LogisticRegression (Title + Body)
    X_train_full = [f"{bench_pool[i]['title']} {bench_pool[i]['title']} {str(bench_pool[i]['body'])[:1500]}" for i in train_idx]
    X_test_full = [f"{bench_pool[i]['title']} {bench_pool[i]['title']} {str(bench_pool[i]['body'])[:1500]}" for i in test_idx]
    y_train = [bench_pool[i]["y_family"] for i in train_idx]

    clf_full = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=12000, min_df=2, sublinear_tf=True)),
        ("lr", LogisticRegression(max_iter=500, class_weight="balanced", C=1.5, random_state=42)),
    ])
    clf_full.fit(X_train_full, y_train)
    pred_tfidf_full = list(clf_full.predict(X_test_full))
    prob_tfidf_full = clf_full.predict_proba(X_test_full).max(axis=1)

    # Model D2: TF-IDF + LogReg (BODY-ONLY, title stripped!)
    X_train_body = [str(bench_pool[i]["body"])[:1500] for i in train_idx]
    X_test_body = [str(bench_pool[i]["body"])[:1500] for i in test_idx]
    clf_body = Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), max_features=12000, min_df=2, sublinear_tf=True)),
        ("lr", LogisticRegression(max_iter=500, class_weight="balanced", C=1.5, random_state=42)),
    ])
    clf_body.fit(X_train_body, y_train)
    pred_tfidf_body = list(clf_body.predict(X_test_body))

    # Model E: Hybrid (`occupation_nlp.py` primary, confidence-gated TF-IDF fallback when abstain/low)
    pred_hybrid = []
    for idx_pos, i in enumerate(test_idx):
        res = classify_occupation(str(bench_pool[i]["title"]), str(bench_pool[i]["body"]), occupation=None)
        if res.role_family != "unknown" and res.confidence >= 0.60:
            pred_hybrid.append(res.role_family)
        elif prob_tfidf_full[idx_pos] >= 0.45:
            pred_hybrid.append(str(pred_tfidf_full[idx_pos]))
        else:
            pred_hybrid.append("unknown")

    def _metrics(y_true: list[str], y_pred: list[str]) -> dict[str, float]:
        covered = sum(1 for p in y_pred if p != "unknown")
        acc = accuracy_score(y_true, y_pred)
        macro_f1 = f1_score(y_true, y_pred, labels=sorted(valid_fams), average="macro", zero_division=0)
        weighted_f1 = f1_score(y_true, y_pred, labels=sorted(valid_fams), average="weighted", zero_division=0)
        # IT support leakage: fraction of true non-support ads misclassified as it_operations_support
        # and fraction of true it_operations_support ads misclassified into data/ai/software
        support_leak_into_dev = sum(
            1 for t, p in zip(y_true, y_pred)
            if t == "it_operations_support" and p in ("data_analytics", "ai_ml", "software_engineering")
        )
        n_true_support = max(1, sum(1 for t in y_true if t == "it_operations_support"))
        return {
            "accuracy": round(float(acc), 4),
            "macro_f1": round(float(macro_f1), 4),
            "weighted_f1": round(float(weighted_f1), 4),
            "coverage": round(covered / max(1, len(y_pred)), 4),
            "support_leak_into_dev_rate": round(support_leak_into_dev / n_true_support, 4),
            "support_leak_count": support_leak_into_dev,
        }

    # Build confusion matrix for Model E (Hybrid)
    cm_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for t, p in zip(y_test, pred_hybrid):
        cm_counts[t][p] += 1

    # 4. Export CC0 Platsbanken-only redacted subset for Modal L4 GPU embedding benchmark
    # Preserve exact train/test split indices so Modal embedding metrics are 100% comparable!
    modal_payload = {
        "train": [
            {
                "id": bench_pool[i]["job_ad_sk"],
                "org_group": bench_pool[i]["org_group"],
                "title": str(bench_pool[i]["title"])[:200],
                "body": str(bench_pool[i]["body"])[:1200],
                "y_family": bench_pool[i]["y_family"],
                "primary_role": bench_pool[i]["new_role"],
            }
            for i in train_idx
        ],
        "test": [
            {
                "id": bench_pool[i]["job_ad_sk"],
                "org_group": bench_pool[i]["org_group"],
                "title": str(bench_pool[i]["title"])[:200],
                "body": str(bench_pool[i]["body"])[:1200],
                "y_family": bench_pool[i]["y_family"],
                "primary_role": bench_pool[i]["new_role"],
            }
            for i in test_idx
        ],
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "modal_occ_input.json").write_text(
        json.dumps(modal_payload, ensure_ascii=False), encoding="utf-8"
    )

    summary = {
        "n_open_non_dup": len(non_dup),
        "classify_all_seconds": round(cls_elapsed, 3),
        "ms_per_ad": round(1000.0 * cls_elapsed / max(1, len(rows)), 3),
        "coverage_by_source_before": {k: dict(v) for k, v in src_before.items()},
        "coverage_by_source_after": {k: dict(v) for k, v in src_after.items()},
        "total_unclassified_before_silver": sum(v["silver_unclassified"] for v in src_before.values()),
        "total_unclassified_before_delivery": sum(v["delivery_unclassified"] for v in src_before.values()),
        "total_unclassified_after": sum(v["unclassified"] for v in src_after.values()),
        "cross_source_multi_jobs": len(multi_ids),
        "cross_source_disagree_before": disagree_before,
        "cross_source_disagree_after": disagree_after,
        "role_family_distribution_after": dict(fam_after.most_common()),
        "primary_role_distribution_after": dict(primary_after.most_common()),
        "classification_methods_after": dict(method_counts.most_common()),
        "calibration_50_reclassification": cal50_reclass,
        "employer_disjoint_benchmark": {
            "n_total": len(bench_pool),
            "n_train": len(train_idx),
            "n_test": len(test_idx),
            "n_train_employers": len(train_orgs),
            "n_test_employers": len(test_orgs),
            "employer_overlap": 0,
            "valid_families": sorted(valid_fams),
            "models": {
                "A_legacy_title_rules": _metrics(y_test, pred_legacy),
                "B_jobtech_occupation_prior": _metrics(y_test, pred_jobtech),
                "C_occupation_nlp_no_jobtech": _metrics(y_test, pred_occ_nlp_no_jt),
                "C2_occupation_nlp_body_only": _metrics(y_test, pred_occ_nlp_body_only),
                "D_tfidf_logreg_full": _metrics(y_test, pred_tfidf_full),
                "D2_tfidf_logreg_body_only": _metrics(y_test, pred_tfidf_body),
                "E_hybrid_occ_nlp_plus_tfidf": _metrics(y_test, pred_hybrid),
            },
            "hybrid_confusion_matrix": {k: dict(v) for k, v in cm_counts.items()},
        },
        "total_runtime_seconds": round(time.perf_counter() - t0, 2),
    }

    (OUT_DIR / "occupation_benchmark_summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    return summary


if __name__ == "__main__":
    run_occupation_benchmark()
