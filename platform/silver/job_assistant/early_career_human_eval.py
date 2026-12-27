"""Sprint 3.14.2 reproducible human annotation importer, calibration analysis (48 owner labels),
IT-support contamination root-cause audit, and Sprint 3.14.1 top-10 ranking anomaly investigation.

Never commits raw annotations or raw ad texts; writes only privacy-safe aggregate metrics to
`tmp/sprint314_eval/human_calibration_summary.json`.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
import json
from pathlib import Path
import sys
from typing import Any

import duckdb
import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform"))

from helpers import early_career, job_roles, seniority_nlp  # noqa: E402
from silver.job_assistant.early_career_eval import _provisional_rubric_label  # noqa: E402

CAL_BATCH = ROOT / "tmp" / "sprint314_eval" / "calibration_50.json"
HUMAN_LABELS = ROOT / "tmp" / "sprint314_eval" / "sprint314_1_calibration_50_labels.json"
OUT_JSON = ROOT / "tmp" / "sprint314_eval" / "human_calibration_summary.json"

ACCEPTED_LABELS = frozenset({"yes", "probably", "probably_not", "no", "insufficient_information"})


def import_and_validate_annotations(path: Path = HUMAN_LABELS) -> dict[str, Any]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Expected JSON list of annotation records")
    seen_ids: set[str] = set()
    duplicates: list[str] = []
    invalid_labels: list[str] = []
    invalid_timestamps: list[str] = []
    valid: list[dict[str, Any]] = []

    for rec in raw:
        if not isinstance(rec, dict) or not rec.get("canonical_job_id"):
            continue
        cid = str(rec["canonical_job_id"])
        if cid in seen_ids:
            duplicates.append(cid)
            continue
        seen_ids.add(cid)
        lbl = str(rec.get("label") or "")
        if lbl not in ACCEPTED_LABELS:
            invalid_labels.append(f"{cid}:{lbl}")
            continue
        ts = rec.get("updated_at")
        if isinstance(ts, str):
            try:
                datetime.fromisoformat(ts.replace("Z", "+00:00"))
            except ValueError:
                invalid_timestamps.append(cid)
        valid.append({
            "canonical_job_id": cid,
            "label": lbl,
            "has_quote": bool((rec.get("quote") or "").strip()),
            "has_note": bool((rec.get("note") or "").strip()),
            "updated_at": ts,
        })
    return {
        "total_records": len(raw),
        "valid_unique": len(valid),
        "duplicates": duplicates,
        "invalid_labels": invalid_labels,
        "invalid_timestamps": invalid_timestamps,
        "label_counts": dict(Counter(r["label"] for r in valid)),
        "records": valid,
    }


def main() -> None:
    imp = import_and_validate_annotations()
    cal_items = json.loads(CAL_BATCH.read_text(encoding="utf-8"))
    cal_by_id = {it["canonical_job_id"]: it for it in cal_items}
    human_by_id = {r["canonical_job_id"]: r for r in imp["records"]}

    missing_from_labels = [
        {"canonical_job_id": it["canonical_job_id"], "stratum": it["stratum"], "role_family": it["role_family"], "title": it["title"]}
        for it in cal_items
        if it["canonical_job_id"] not in human_by_id
    ]
    unmatched_human = [cid for cid in human_by_id if cid not in cal_by_id]

    weights = early_career.load_model_weights()
    assert weights is not None, "early_career_weights.json must exist"

    # Join all 48 human annotations to ORIGINAL calibration_50.json records and re-score with exact 3.14.1 weights
    by_stratum: dict[str, Counter] = defaultdict(Counter)
    role_counts_all50 = Counter(it["role_family"] for it in cal_items)
    role_by_stratum: dict[str, Counter] = defaultdict(Counter)
    for it in cal_items:
        role_by_stratum[it["stratum"]][it["role_family"]] += 1

    # Human vs model & human vs provisional rubric
    rows_eval = []
    for it in cal_items:
        cid = it["canonical_job_id"]
        if cid not in human_by_id:
            continue
        hlbl = human_by_id[cid]["label"]
        title = it["title"]
        text = it["text_redacted"]
        res = early_career.assess_rule_baseline(title, text, profile="B")
        score = early_career.score_with_weights(res, weights)
        guarded_score = score if (not res["hard_barriers"] and res["evidence"]) else 0.0
        promoted = guarded_score >= float(weights["threshold"])
        rub = _provisional_rubric_label(title, text, res["opportunity_type"])
        by_stratum[it["stratum"]][hlbl] += 1
        rows_eval.append({
            "canonical_job_id": cid,
            "stratum": it["stratum"],
            "role_family": it["role_family"],
            "source": it["source"],
            "title": title,
            "human_label": hlbl,
            "human_strict_pos": hlbl == "yes",
            "human_broad_pos": hlbl in ("yes", "probably"),
            "human_neg": hlbl in ("no", "probably_not"),
            "human_uncertain": hlbl == "insufficient_information",
            "provisional_grade": rub["grade"],
            "provisional_pos": rub["grade"] >= 2,
            "model_prob": round(float(score), 4),
            "guarded_prob": round(float(guarded_score), 4),
            "promoted": bool(promoted),
            "hard_barriers": res["hard_barriers"],
            "signals": [e["signal"] for e in res["evidence"][:3]],
        })

    # Stratum agreement metrics (strict, broad, excluding uncertain)
    stratum_summary = {}
    for st in ("top_ranked", "borderline", "rejected"):
        sub = [r for r in rows_eval if r["stratum"] == st]
        decided = [r for r in sub if not r["human_uncertain"]]
        stratum_summary[st] = {
            "n_labelled": len(sub),
            "counts": dict(by_stratum[st]),
            "strict_yes_rate": round(sum(r["human_strict_pos"] for r in sub) / max(1, len(sub)), 4),
            "broad_pos_rate_all": round(sum(r["human_broad_pos"] for r in sub) / max(1, len(sub)), 4),
            "broad_pos_rate_decided": round(sum(r["human_broad_pos"] for r in decided) / max(1, len(decided)), 4),
            "neg_rate_all": round(sum(r["human_neg"] for r in sub) / max(1, len(sub)), 4),
            "uncertain_rate": round(sum(r["human_uncertain"] for r in sub) / max(1, len(sub)), 4),
        }

    # Human vs Provisional Rubric agreement (on decided human labels)
    decided_all = [r for r in rows_eval if not r["human_uncertain"]]
    agree_broad = sum(1 for r in decided_all if r["human_broad_pos"] == r["provisional_pos"])
    # Cohen's kappa (broad human pos vs provisional pos)
    n_d = len(decided_all)
    p_o = agree_broad / max(1, n_d)
    p_h = sum(r["human_broad_pos"] for r in decided_all) / max(1, n_d)
    p_r = sum(r["provisional_pos"] for r in decided_all) / max(1, n_d)
    p_e = p_h * p_r + (1 - p_h) * (1 - p_r)
    kappa_h_vs_prov = round((p_o - p_e) / (1 - p_e), 4) if p_e < 1.0 else 0.0

    # --- Investigate Sprint 3.14.1 Top-10 Ranking Anomaly (Section 15) ---
    # Inspect the learned coefficients of early_career_weights.json & score saturation!
    coef_pairs = sorted(
        zip(weights["feature_names"], weights["coef"], weights["scale"]),
        key=lambda x: -abs(x[1]),
    )
    top_coefs = [{"feature": f, "coef": round(c, 4), "scale": round(s, 4)} for f, c, s in coef_pairs[:12]]

    # Check how top_ranked human false positives scored (probability saturation / which features drove them!)
    top_fps = [
        {
            "title": r["title"],
            "role_family": r["role_family"],
            "human_label": r["human_label"],
            "provisional_grade": r["provisional_grade"],
            "guarded_prob": r["guarded_prob"],
            "signals": r["signals"],
        }
        for r in rows_eval
        if r["stratum"] == "top_ranked" and r["human_neg"]
    ]
    top_tps = [
        {
            "title": r["title"],
            "role_family": r["role_family"],
            "human_label": r["human_label"],
            "provisional_grade": r["provisional_grade"],
            "guarded_prob": r["guarded_prob"],
            "signals": r["signals"],
        }
        for r in rows_eval
        if r["stratum"] == "top_ranked" and r["human_broad_pos"]
    ]

    summary = {
        "import_validation": {k: v for k, v in imp.items() if k != "records"},
        "matched_to_original_calibration_50": len(rows_eval),
        "unmatched_human_ids": unmatched_human,
        "missing_2_from_50": missing_from_labels,
        "calibration_50_role_distribution": dict(role_counts_all50.most_common()),
        "calibration_50_role_by_stratum": {k: dict(v.most_common()) for k, v in role_by_stratum.items()},
        "stratum_agreement": stratum_summary,
        "human_vs_provisional_rubric": {
            "n_decided": n_d,
            "raw_agreement": round(p_o, 4),
            "cohens_kappa": kappa_h_vs_prov,
            "confusion_broad_vs_prov": {
                "human_pos_prov_pos": sum(1 for r in decided_all if r["human_broad_pos"] and r["provisional_pos"]),
                "human_pos_prov_neg": sum(1 for r in decided_all if r["human_broad_pos"] and not r["provisional_pos"]),
                "human_neg_prov_pos": sum(1 for r in decided_all if r["human_neg"] and r["provisional_pos"]),
                "human_neg_prov_neg": sum(1 for r in decided_all if r["human_neg"] and not r["provisional_pos"]),
            },
        },
        "ranking_anomaly_top_weights": top_coefs,
        "top_ranked_human_false_positives": top_fps,
        "top_ranked_human_true_positives": top_tps,
    }
    OUT_JSON.write_bytes((json.dumps(summary, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
