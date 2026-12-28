"""Sprint 3.14.6 — Consolidate Production ML Benchmarks, Cost Projections & Research Figures.

Consumes:
- `tmp/sprint314_eval/incremental_cache_bench.json`
- `tmp/sprint314_eval/e5_small_quant_results.json`

Produces:
- `docs/platform/early-career-nlp/results-3.14.6.json` (LF, publication-safe aggregates)
- 3 publication-safe figures in `docs/platform/early-career-nlp/figures/3.14.6-*.png`
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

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
GREEN = "#62b56e"
GRAY = "#7a7268"


def _style_ax(ax: plt.Axes) -> None:
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=8.5)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)
    for spine in ax.spines.values():
        spine.set_color("#302a24")


def main() -> None:
    inc = json.loads((EVAL_DIR / "incremental_cache_bench.json").read_text(encoding="utf-8"))
    e5s = json.loads((EVAL_DIR / "e5_small_quant_results.json").read_text(encoding="utf-8"))

    # Pareto consolidation table (combining verified 3.14.5 & 3.14.6 measurements)
    consolidation = [
        {"arch": "A. BM25F + Rules Only", "n_models": 0, "occ_f1": 0.895, "ret_ndcg10": 0.6672, "cv_p10": 0.0, "int8_mb": 0.0, "monthly_usd": 0.0},
        {"arch": "B. BM25F + E5-small (Selected)", "n_models": 1, "occ_f1": 0.8452, "ret_ndcg10": 0.6826, "cv_p10": 0.80, "int8_mb": e5s["int8_mb"], "monthly_usd": 0.08},
        {"arch": "C. BM25F + BGE-M3", "n_models": 1, "occ_f1": 0.8903, "ret_ndcg10": 0.6025, "cv_p10": 0.84, "int8_mb": 2.68, "monthly_usd": 0.25},
        {"arch": "D. BM25F + JobBERT-v3", "n_models": 1, "occ_f1": 0.8532, "ret_ndcg10": 0.6404, "cv_p10": 0.88, "int8_mb": 2.01, "monthly_usd": 0.12},
        {"arch": "E. BM25F + BGE-M3 + E5-small", "n_models": 2, "occ_f1": 0.8903, "ret_ndcg10": 0.6826, "cv_p10": 0.80, "int8_mb": 3.68, "monthly_usd": 0.33},
        {"arch": "F. BM25F + BGE-M3 + E5-small + JobBERT-v3", "n_models": 3, "occ_f1": 0.8903, "ret_ndcg10": 0.6826, "cv_p10": 0.88, "int8_mb": 5.69, "monthly_usd": 0.45},
    ]

    # Projected monthly cost across 4 scale scenarios (based on measured E5-small L4 throughput)
    cost_per_1k = (e5s["estimated_cost_usd"] / max(1, e5s["n_docs"])) * 1000.0
    cost_scenarios = []
    for name, n_jobs in [
        ("A_current_4686", 4686),
        ("B_10k_vacancies", 10000),
        ("C_50k_vacancies", 50000),
        ("D_100k_vacancies", 100000),
    ]:
        # Assume 15% churn/day => ~4.5x corpus new/changed per month, incremental cache avoids 85%+ recompute
        full_rebuild = round((n_jobs / 1000.0) * cost_per_1k, 4)
        inc_monthly = round(((n_jobs * 1.5) / 1000.0) * cost_per_1k, 4)
        int8_mb = round((n_jobs * 384) / (1024 * 1024), 2)
        cost_scenarios.append({
            "scenario": name,
            "n_canonical_vacancies": n_jobs,
            "full_rebuild_gpu_usd": full_rebuild,
            "incremental_monthly_gpu_usd": inc_monthly,
            "int8_embedding_storage_mb": int8_mb,
            "cpu_bm25f_monthly_usd": 0.0,
        })

    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # Fig 1: Incremental Cache Speedup (Empty vs Warm vs +1/+10/+100/1%/10% changed)
    sc = inc["incremental_cache_benchmarks"]
    order = [
        ("Empty\n(1,000)", "A_empty_cache_1000", RED),
        ("Rev Bump\n(Inval.)", "H_model_revision_bump", ACCENT),
        ("+100 New", "E_plus_100_new_ads", GOLD),
        ("10% Chg", "G_10pct_changed", GOLD),
        ("+10 New", "D_plus_10_new_ads", TEAL),
        ("1% Chg", "F_1pct_changed", TEAL),
        ("+1 New", "C_plus_1_new_ad", GREEN),
        ("Warm\n(100% hit)", "B_warm_cache_1000", GREEN),
    ]
    fig, ax = plt.subplots(figsize=(10.2, 4.3), facecolor=BG)
    ax.bar([n for n, _, _ in order], [sc[k]["runtime_ms"] for _, k, _ in order], color=[c for _, _, c in order], width=0.55)
    ax.set_yscale("log")
    for idx_b, (_, k, _) in enumerate(order):
        v = sc[k]["runtime_ms"]
        ax.text(idx_b, v * 1.18, f"{v:.0f}ms", ha="center", color=FG, fontsize=8)
    ax.set_ylabel("Runtime (ms, log scale)")
    ax.set_title("Content-Addressed Incremental ML Cache Speedup (118x Faster Warm vs Cold)")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.6-incremental-cache-speedup.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 2: Source Embedding Eligibility vs Lexical-Only Coverage (4,686 canonical jobs)
    fig, ax = plt.subplots(figsize=(8.8, 4.1), facecolor=BG)
    srcs = ["platsbanken", "ats", "job_links", "jsearch"]
    emb_v = [inc["source_coverage"][s]["remote_embed_eligible"] for s in srcs]
    lex_v = [inc["source_coverage"][s]["lexical_only"] for s in srcs]
    x = np.arange(len(srcs))
    ax.bar(x, emb_v, label="CC0 Remote Embed Eligible (E5-small + BM25F)", color=GREEN, width=0.52)
    ax.bar(x, lex_v, bottom=emb_v, label="Lexical-Only (BM25F + Local Rules, Preserved in Search)", color=BLUE, width=0.52)
    ax.set_xticks(x)
    ax.set_xticklabels(["Platsbanken\n(CC0)", "Direct ATS", "JobAd Links", "JSearch"])
    ax.set_ylabel("Canonical Open Data/IT Vacancies (n=4,686)")
    ax.set_title("Multi-Source Coverage Governance: Zero Silent Exclusion of Lexical-Only Sources")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=8)
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.6-source-coverage-governance.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 3: E5-small Quantization & Storage (Float32 vs Float16 vs Int8)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9.6, 3.9), facecolor=BG)
    ax1.bar(["Float32", "Float16", "Int8"], [e5s["float32_mb"], e5s["float16_mb"], e5s["int8_mb"]], color=[GRAY, BLUE, GREEN], width=0.48)
    ax1.set_ylabel("Index Size (MB, 2,741 × 384)")
    ax1.set_title("E5-small Embedding Storage (4x Smaller Int8)")
    _style_ax(ax1)
    ax2.bar(["Float32 (ref)", "Float16", "Int8"], [1.0, e5s["float16_top20_overlap"], e5s["int8_top20_overlap"]], color=[GRAY, BLUE, GREEN], width=0.48)
    ax2.set_ylim(0.9, 1.01)
    ax2.set_ylabel("Top-20 Overlap vs Float32")
    ax2.set_title("E5-small Int8 Retrieval Fidelity")
    _style_ax(ax2)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.6-e5small-quantization.png", dpi=150, facecolor=BG)
    plt.close(fig)

    pub = {
        "sprint": "3.14.6",
        "selected_architecture": "Architecture B (BM25F + single shared intfloat/multilingual-e5-small 384-dim + deterministic occupation_nlp/SKILLS/early_career)",
        "model_consolidation_pareto": consolidation,
        "source_coverage_4686": inc["source_coverage"],
        "incremental_cache_benchmarks": sc,
        "e5_small_quantization_and_truncation": e5s,
        "projected_operating_costs": cost_scenarios,
    }
    (DOCS_DIR / "results-3.14.6.json").write_text(
        json.dumps(pub, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({
        "e5_small_int8_mb": e5s["int8_mb"],
        "e5_small_int8_top20_overlap": e5s["int8_top20_overlap"],
        "e5_small_truncation_pct": e5s["truncation_pct"],
        "e5_small_modal_cost_usd": e5s["estimated_cost_usd"],
        "warm_cache_ms": sc["B_warm_cache_1000"]["runtime_ms"],
        "empty_cache_ms": sc["A_empty_cache_1000"]["runtime_ms"],
        "cost_scenarios": cost_scenarios,
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
