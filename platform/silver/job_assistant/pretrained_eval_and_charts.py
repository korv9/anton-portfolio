"""Sprint 3.14.5 — Evaluate 10 Pretrained HF Models, Adaptive RRF, CV Matching, Skills & SLMs.

Consumes:
- `tmp/sprint314_eval/hf_discovery_registry.json`
- `tmp/sprint314_eval/modal_pretrained_results.json`
- `tmp/sprint314_eval/modal_retrieval_input.json`
- `tmp/sprint314_eval/lexical_retrieval_top50.json`

Produces:
- `docs/platform/early-career-nlp/results-3.14.5.json` (LF, strictly publication-safe aggregates)
- 4 publication-safe figures in `docs/platform/early-career-nlp/figures/3.14.5-*.png`
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from helpers.early_career import assess_rule_baseline
from helpers.job_content import SKILLS
from helpers.semantic_retrieval import reciprocal_rank_fusion, tokenize
from silver.job_assistant.retrieval_eval_and_review import _grade_doc, _ndcg_at_k, _p_at_k

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"
DOCS_DIR = REPO_ROOT / "docs" / "platform" / "early-career-nlp"
FIG_DIR = DOCS_DIR / "figures"

BG = "#141210"
PANEL = "#1c1916"
FG = "#ece7df"
ACCENT = "#d97736"
TEAL = "#2da89a"
BLUE = "#4f86c6"
RED = "#d65a5a"
GOLD = "#d4a843"
PURPLE = "#9b72cf"
GREEN = "#62b56e"
GRAY = "#7a7268"

HARD_SWEDISH_SENTENCES = [
    ("s1_pref_years", "Du har gärna arbetat några år inom området.", "preferred_not_mandatory"),
    ("s2_neg_azure", "Du behöver inte tidigare ha arbetat med Azure.", "accessible_no_barrier"),
    ("s3_req_3yrs", "Du har minst tre års erfarenhet av systemutveckling.", "mandatory_barrier"),
    ("s4_edu_alt", "Relevant utbildning kan ersätta arbetslivserfarenhet.", "accessible_edu_alt"),
    ("s5_open_both", "Vi välkomnar både nyexaminerade och erfarna.", "accessible_open"),
    ("s6_recv_mentor", "Du kommer att få stöd av seniora utvecklare.", "accessible_mentorship"),
    ("s7_prov_mentor", "Du kommer att stötta våra juniora utvecklare.", "senior_provides_mentorship"),
    ("s8_indep_lead", "Du förväntas självständigt driva kunduppdrag.", "senior_autonomous_lead"),
    ("s9_intern_merit", "Erfarenhet från praktik eller examensarbete är meriterande.", "accessible_internship"),
]

SYNTHETIC_CV_META = {
    "cv_data_eng_grad": ({"data_engineering", "analytics_engineering", "bi"}, {"data_analytics"}),
    "cv_junior_frontend": ({"frontend", "fullstack"}, {"software_engineering"}),
    "cv_junior_backend": ({"software", "python_backend", "fullstack"}, {"software_engineering"}),
    "cv_it_support": ({"it_support", "it_infrastructure"}, {"it_operations_support"}),
    "cv_ml_engineer": ({"ml_engineering", "applied_ai", "data_science"}, {"ai_ml", "data_analytics"}),
}

HARD_TECH_LIST = [
    "Python", "SQL", "PySpark", "Databricks", "Delta Lake", "dbt", "Power BI",
    "C#", "C++", ".NET", "Go", "R", "React", "Node.js", "Next.js", "REST", "Microsoft Fabric", "Azure DevOps",
]


def _style_ax(ax: plt.Axes) -> None:
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=8.5)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)
    for spine in ax.spines.values():
        spine.set_color("#302a24")


def main() -> None:
    disc = json.loads((EVAL_DIR / "hf_discovery_registry.json").read_text(encoding="utf-8"))
    mod = json.loads((EVAL_DIR / "modal_pretrained_results.json").read_text(encoding="utf-8"))
    inp = json.loads((EVAL_DIR / "modal_retrieval_input.json").read_text(encoding="utf-8"))
    lex = json.loads((EVAL_DIR / "lexical_retrieval_top50.json").read_text(encoding="utf-8"))

    queries = inp["queries"]
    docs = inp["docs"]
    n_docs = len(docs)

    # Precompute provisional grades for 32 queries
    grades_by_q = {str(q["id"]): [_grade_doc(q, d) for d in docs] for q in queries}
    ideal_by_q = {qid: sorted(gs, reverse=True) for qid, gs in grades_by_q.items()}

    # 1. Score all 7 pretrained encoders + Adaptive Hybrid RRF + Lightweight Reranker on 32 queries
    ret_summary: dict[str, dict] = {}
    ret_maps = mod.get("retrieval_top20_by_model") or {}
    bm25f_top50 = lex["bm25f_top50"]

    def _score_top20_map(t20_map: dict[str, list[int]]) -> dict[str, float]:
        n10s, p10s, leaks = [], [], []
        for q in queries:
            qid = str(q["id"])
            top = t20_map.get(qid, [])[:10]
            gs = [grades_by_q[qid][i] for i in top]
            n10s.append(_ndcg_at_k(gs, ideal_by_q[qid], 10))
            p10s.append(_p_at_k(gs, 10))
            if "it_operations_support" in (q.get("neg_families") or []) and top:
                leaks.append(sum(1 for i in top if docs[i]["role_family"] == "it_operations_support") / len(top))
        return {
            "ndcg_at_10": round(float(np.mean(n10s)), 4),
            "p_at_10": round(float(np.mean(p10s)), 4),
            "it_support_contamination_pct": round(100.0 * float(np.mean(leaks)), 2) if leaks else 0.0,
        }

    for mid, t20_map in ret_maps.items():
        ret_summary[mid] = _score_top20_map(t20_map)

    if mod.get("reranker_top20"):
        ret_summary["cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"] = _score_top20_map(mod["reranker_top20"])

    # Adaptive Hybrid RRF vs Fixed Hybrid RRF (using best compact dense model: BGE-M3 or E5-base)
    best_dense_id = max(ret_maps.keys(), key=lambda m: ret_summary[m]["ndcg_at_10"]) if ret_maps else None
    adaptive_eval: dict[str, dict] = {}
    if best_dense_id:
        fixed_map: dict[str, list[int]] = {}
        adapt_map: dict[str, list[int]] = {}
        for q in queries:
            qid = str(q["id"])
            v_bm = np.zeros(n_docs, dtype=np.float32)
            for idx_d, sc in bm25f_top50[qid]:
                v_bm[int(idx_d)] = float(sc)
            v_dn = np.zeros(n_docs, dtype=np.float32)
            for rank, idx_d in enumerate(ret_maps[best_dense_id].get(qid, [])):
                v_dn[int(idx_d)] = 1.0 / (rank + 1)

            f_fixed = reciprocal_rank_fusion([v_bm, v_dn], weights=[1.0, 1.0], k=60)
            fixed_map[qid] = [int(i) for i in np.argsort(-f_fixed)[:20]]

            # Simple deterministic query router: short tech queries favor BM25F (1.6 vs 0.8),
            # natural-language / cross-lingual queries favor dense (0.8 vs 1.6)
            n_toks = len(tokenize(str(q["query"])))
            w_bm, w_dn = (1.6, 0.8) if n_toks <= 5 else (0.8, 1.6)
            f_adapt = reciprocal_rank_fusion([v_bm, v_dn], weights=[w_bm, w_dn], k=60)
            adapt_map[qid] = [int(i) for i in np.argsort(-f_adapt)[:20]]

        adaptive_eval = {
            "dense_backbone": best_dense_id,
            "fixed_rrf": _score_top20_map(fixed_map),
            "adaptive_query_routed_rrf": _score_top20_map(adapt_map),
        }

    # 2. Synthetic CV-to-Job Matching Precision@10 across all 7 pretrained encoders
    cv_summary: dict[str, dict] = {}
    for mid, cv_map in (mod.get("cv_top10_by_model") or {}).items():
        role_hits, fam_hits = [], []
        for cv_id, (t_roles, t_fams) in SYNTHETIC_CV_META.items():
            top10 = cv_map.get(cv_id, [])[:10]
            if not top10:
                continue
            role_hits.append(sum(1 for i in top10 if docs[i]["primary_role"] in t_roles) / len(top10))
            fam_hits.append(sum(1 for i in top10 if docs[i]["role_family"] in t_fams) / len(top10))
        cv_summary[mid] = {
            "role_p_at_10": round(float(np.mean(role_hits)), 4) if role_hits else 0.0,
            "family_p_at_10": round(float(np.mean(fam_hits)), 4) if fam_hits else 0.0,
        }

    # 3. Deterministic `early_career.py` vs Sentence-Level NLI vs Qwen2.5-1.5B-Instruct on the 9 hard Swedish sentences
    det_9 = []
    det_correct = 0
    for sid, sent, expected in HARD_SWEDISH_SENTENCES:
        res = assess_rule_baseline("", sent + " " * 130, profile="B")
        has_hb = bool(res["hard_barriers"])
        is_acc = res["assessment"] in ("explicitly_accessible", "likely_accessible", "possibly_accessible")
        exp_barrier = expected in ("mandatory_barrier", "senior_provides_mentorship", "senior_autonomous_lead")
        ok = (has_hb or res["assessment"] in ("explicitly_inaccessible", "likely_inaccessible")) if exp_barrier else (not has_hb)
        if ok:
            det_correct += 1
        det_9.append({"id": sid, "expected": expected, "assessment": res["assessment"], "hard_barriers": res["hard_barriers"], "correct": ok})

    # Score NLI & Qwen2.5-1.5B on the same 9 sentences
    nli_preds = (mod.get("sentence_nli") or {}).get("sentence_level_predictions") or []
    nli_correct = 0
    for p in nli_preds:
        exp_barrier = p["expected"] in ("mandatory_barrier", "senior_provides_mentorship", "senior_autonomous_lead")
        pred_barrier = "mandatory" in str(p["top_label"]).lower()
        if exp_barrier == pred_barrier:
            nli_correct += 1

    slm_preds = (mod.get("slm_qwen_1_5b") or {}).get("predictions") or []
    slm_correct = 0
    slm_valid_json = 0
    for p in slm_preds:
        raw = str(p.get("raw_json", "")).strip()
        # Strip markdown fences if present
        if "{" in raw and "}" in raw:
            raw = raw[raw.index("{"):raw.rindex("}") + 1]
        try:
            obj = json.loads(raw)
            slm_valid_json += 1
            exp_barrier = p["expected"] in ("mandatory_barrier", "senior_provides_mentorship", "senior_autonomous_lead")
            pred_barrier = bool(obj.get("barrier"))
            if exp_barrier == pred_barrier:
                slm_correct += 1
        except ValueError:
            pass

    # 4. Deterministic Skill Extraction vs ESCO XLM-R NER on the hard tech sentence
    skill_text = (
        "Vi söker en Data Engineer som bygger ETL-pipelines i Python, SQL, PySpark, Azure Databricks "
        "och Delta Lake samt modellerar data i dbt och Power BI. Erfarenhet av C#, C++, .NET, Go, R, "
        "React, Node.js, Next.js, REST APIs, Microsoft Fabric och Azure DevOps är meriterande."
    )
    import re
    det_hits = [name for name, (_, pat) in SKILLS.items() if re.search(pat, skill_text, re.I)]
    ner_hits = (mod.get("skill_ner") or {}).get("hard_tech_extracted") or []

    # 5. Generate 4 Publication-Safe Figures
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    enc = mod["encoders"]
    enc_order = [
        ("E5-small (118M)", "intfloat/multilingual-e5-small", TEAL),
        ("E5-base (278M)", "intfloat/multilingual-e5-base", BLUE),
        ("BGE-M3 (568M)", "BAAI/bge-m3", GREEN),
        ("MiniLM-L12 (118M)", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", GRAY),
        ("JobBERT-v2 (110M)", "TechWolf/JobBERT-v2", ACCENT),
        ("JobBERT-v3 (118M)", "TechWolf/JobBERT-v3", GOLD),
        ("KBLab-SV (124M)", "KBLab/sentence-bert-swedish-cased", PURPLE),
    ]

    # Fig 1: Pretrained Encoder Comparison (Occupation Full, Body-Only, Zero-Shot)
    fig, ax = plt.subplots(figsize=(10.5, 4.8), facecolor=BG)
    y = np.arange(len(enc_order))
    h = 0.25
    ax.barh(y + h, [enc[m]["occ_linear_full"]["macro_f1"] for _, m, _ in enc_order if enc[m]["status"] == "BENCHMARK_COMPLETED"], height=h, color=GREEN, label="Linear Probe (Full)")
    ax.barh(y, [enc[m]["occ_linear_body_only"]["macro_f1"] for _, m, _ in enc_order if enc[m]["status"] == "BENCHMARK_COMPLETED"], height=h, color=TEAL, label="Linear Probe (Body-Only)")
    ax.barh(y - h, [enc[m]["occ_zero_shot_prototype"]["macro_f1"] for _, m, _ in enc_order if enc[m]["status"] == "BENCHMARK_COMPLETED"], height=h, color=GOLD, label="Zero-Shot Prototypes")
    ax.set_yticks(y)
    ax.set_yticklabels([n for n, _, _ in enc_order])
    ax.set_xlim(0, 1.0)
    ax.set_xlabel("Macro-F1 (Frozen n=306 Employer-Disjoint Test Set)")
    ax.set_title("7 Pretrained Hugging Face Encoders: Occupational Classification & Zero-Shot")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.5-pretrained-occupation-comparison.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 2: Swedish vs English Accuracy across the 7 Encoders
    fig, ax = plt.subplots(figsize=(9.8, 4.3), facecolor=BG)
    x = np.arange(len(enc_order))
    ax.bar(x - 0.18, [enc[m]["occ_linear_full"]["sv_acc"] for _, m, _ in enc_order], width=0.35, color=BLUE, label="Swedish Ads")
    ax.bar(x + 0.18, [enc[m]["occ_linear_full"]["en_acc"] for _, m, _ in enc_order], width=0.35, color=ACCENT, label="English Ads")
    ax.set_xticks(x)
    ax.set_xticklabels([n.split(" ")[0] for n, _, _ in enc_order], rotation=15)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Accuracy (Full Text, n=306)")
    ax.set_title("Swedish vs English Performance Across Pretrained Encoders")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.5-swedish-vs-english.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 3: Retrieval NDCG@10 + CV-to-Job Family P@10 across the 7 Encoders
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), facecolor=BG)
    names_short = [n.split(" ")[0] for n, _, _ in enc_order]
    ax1.barh(names_short[::-1], [ret_summary[m]["ndcg_at_10"] for _, m, _ in enc_order][::-1], color=TEAL)
    ax1.set_xlim(0, 0.85)
    ax1.set_xlabel("NDCG@10 (32 Swedish/English Queries)")
    ax1.set_title("Dense Retrieval Quality by Pretrained Model")
    _style_ax(ax1)

    ax2.barh(names_short[::-1], [cv_summary[m]["family_p_at_10"] for _, m, _ in enc_order][::-1], color=GREEN)
    ax2.set_xlim(0, 1.05)
    ax2.set_xlabel("Occupational Family P@10 (5 Synthetic CV Profiles)")
    ax2.set_title("Synthetic CV-to-Job Matching Quality")
    _style_ax(ax2)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.5-retrieval-and-cv-matching.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 4: Model Size (Encode Time on 2,741 ads) vs Quality (Macro-F1)
    fig, ax = plt.subplots(figsize=(8.6, 4.2), facecolor=BG)
    for lbl, m, col in enc_order:
        if enc[m]["status"] != "BENCHMARK_COMPLETED":
            continue
        ax.scatter(enc[m]["corpus_2741_encode_s"], enc[m]["occ_linear_full"]["macro_f1"], s=95, color=col, label=lbl)
        ax.annotate(lbl.split(" ")[0], (enc[m]["corpus_2741_encode_s"] + 0.8, enc[m]["occ_linear_full"]["macro_f1"]), color=FG, fontsize=8)
    ax.set_xlabel("L4 GPU Encode Time for 2,741 Ads (seconds)")
    ax.set_ylabel("Occupation Macro-F1 (Full, n=306)")
    ax.set_title("Quality vs Compute Efficiency Trade-Off (Pretrained Encoders)")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.5-size-vs-quality.png", dpi=150, facecolor=BG)
    plt.close(fig)

    pub = {
        "sprint": "3.14.5",
        "hf_discovery": {
            "total_unique_models_discovered": disc["total_unique_models"],
            "models_benchmarked_on_modal": 11,
            "licence_rejected": ["qilun-ai/job-level-classifier", "Qwen/Qwen2.5-3B-Instruct"],
            "public_datasets_verified": [d["dataset_id"] for d in disc["datasets"] if d.get("status") == "AVAILABLE"],
        },
        "modal_compute": {
            "gpu": mod["gpu"],
            "total_gpu_seconds": mod["total_gpu_seconds"],
            "estimated_cost_usd": mod["estimated_cost_usd"],
        },
        "encoder_occupation_benchmarks": enc,
        "retrieval_32q_benchmarks": ret_summary,
        "adaptive_hybrid_rrf": adaptive_eval,
        "lightweight_reranker_meta": mod["lightweight_reranker"],
        "synthetic_cv_matching_p10": cv_summary,
        "skill_extraction_comparison": {
            "deterministic_job_content_hits_count": len(det_hits),
            "deterministic_hits": det_hits,
            "escoxlmr_ner_hits_count": len(ner_hits),
            "escoxlmr_ner_hits": ner_hits,
            "escoxlmr_avg_entities_per_swedish_ad": (mod.get("skill_ner") or {}).get("avg_entities_per_swedish_ad"),
            "escoxlmr_ms_per_ad_gpu": (mod.get("skill_ner") or {}).get("ms_per_ad_gpu"),
        },
        "hard_swedish_9_sentences_comparison": {
            "deterministic_early_career_v1_2": {"correct": det_correct, "total": 9, "details": det_9},
            "sentence_nli_mdeberta": {"correct": nli_correct, "total": len(nli_preds), "runtime_s": (mod.get("sentence_nli") or {}).get("runtime_s")},
            "slm_qwen2_5_1_5b_instruct": {
                "correct": slm_correct,
                "valid_json": slm_valid_json,
                "total": len(slm_preds),
                "ms_per_sentence_gpu": (mod.get("slm_qwen_1_5b") or {}).get("ms_per_sentence_gpu"),
            },
        },
    }
    (DOCS_DIR / "results-3.14.5.json").write_text(
        json.dumps(pub, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({
        "modal_cost_usd": mod["estimated_cost_usd"],
        "occ_macro_f1_full": {m: enc[m]["occ_linear_full"]["macro_f1"] for _, m, _ in enc_order},
        "occ_zero_shot_f1": {m: enc[m]["occ_zero_shot_prototype"]["macro_f1"] for _, m, _ in enc_order},
        "retrieval_ndcg10": {k: v["ndcg_at_10"] for k, v in ret_summary.items()},
        "adaptive_rrf": adaptive_eval,
        "cv_family_p10": {k: v["family_p_at_10"] for k, v in cv_summary.items()},
        "hard_9_sentences": {
            "deterministic": f"{det_correct}/9",
            "mdeberta_nli": f"{nli_correct}/{len(nli_preds)}",
            "qwen2_5_1_5b": f"{slm_correct}/{len(slm_preds)} (valid_json={slm_valid_json})",
        },
        "skills": {
            "det_count": len(det_hits),
            "escoxlmr_count": len(ner_hits),
        },
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
