"""Generate publication-safe Sprint 3.14.2 aggregate results JSON and figures.

Reads local experiment summaries from `tmp/sprint314_eval/` and writes ONLY aggregate,
non-PII, non-raw-ad outputs to `docs/platform/early-career-nlp/`.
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
MUTED = "#a79e93"
ACCENT = "#d97736"
TEAL = "#2da89a"
BLUE = "#4f86c6"
RED = "#d65a5a"
GOLD = "#d4a843"
PURPLE = "#9b72cf"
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
    human = json.loads((EVAL_DIR / "human_calibration_summary.json").read_text(encoding="utf-8"))
    occ = json.loads((EVAL_DIR / "occupation_benchmark_summary.json").read_text(encoding="utf-8"))
    recal = json.loads((EVAL_DIR / "recalibration_summary.json").read_text(encoding="utf-8"))
    modal_path = EVAL_DIR / "modal_occ_results.json"
    modal = json.loads(modal_path.read_text(encoding="utf-8")) if modal_path.exists() else None

    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Human calibration strata + calibration_50 role composition
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4), facecolor=BG)
    strata = ["top_ranked", "borderline", "rejected"]
    lbls = ["yes", "probably", "probably_not", "no", "insufficient_information"]
    colors = [GREEN, TEAL, GOLD, RED, GRAY]
    x = np.arange(len(strata))
    bottom = np.zeros(len(strata))
    for lbl, col in zip(lbls, colors):
        vals = [human["stratum_agreement"][s]["counts"].get(lbl, 0) for s in strata]
        ax1.bar(x, vals, bottom=bottom, label=lbl.replace("_", " "), color=col, width=0.55)
        bottom += np.array(vals)
    ax1.set_xticks(x)
    ax1.set_xticklabels(["Top ranked (n=20)", "Borderline (n=18)", "Rejected (n=10)"])
    ax1.set_ylabel("Human-labelled ads")
    ax1.set_title("Human Calibration (n=48) by Sprint 3.14.1 Stratum")
    ax1.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=7.5, loc="upper right")
    _style_ax(ax1)

    roles = list(human["calibration_50_role_distribution"].items())
    r_names = [k for k, _ in roles][::-1]
    r_vals = [v for _, v in roles][::-1]
    r_cols = [RED if k in ("other_it", "it_support") else BLUE for k in r_names]
    ax2.barh(r_names, r_vals, color=r_cols)
    ax2.set_xlabel("Ads in calibration_50 (n=50)")
    ax2.set_title("Why IT Support & Unclassified Dominated calibration_50")
    _style_ax(ax2)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.2-human-calibration-strata.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # 2. Employer-disjoint occupation model comparison (CPU + Modal E5)
    m_cpu = occ["employer_disjoint_benchmark"]["models"]
    entries = [
        ("A. Legacy Title Rules", m_cpu["A_legacy_title_rules"]["macro_f1"], m_cpu["A_legacy_title_rules"]["accuracy"], GRAY),
        ("B. JobTech SSYK Prior", m_cpu["B_jobtech_occupation_prior"]["macro_f1"], m_cpu["B_jobtech_occupation_prior"]["accuracy"], GRAY),
        ("C2. OccNLP (Body-Only)", m_cpu["C2_occupation_nlp_body_only"]["macro_f1"], m_cpu["C2_occupation_nlp_body_only"]["accuracy"], TEAL),
        ("D2. TF-IDF (Body-Only)", m_cpu["D2_tfidf_logreg_body_only"]["macro_f1"], m_cpu["D2_tfidf_logreg_body_only"]["accuracy"], BLUE),
        ("D. TF-IDF (Full)", m_cpu["D_tfidf_logreg_full"]["macro_f1"], m_cpu["D_tfidf_logreg_full"]["accuracy"], BLUE),
        ("E. Hybrid OccNLP+TF-IDF", m_cpu["E_hybrid_occ_nlp_plus_tfidf"]["macro_f1"], m_cpu["E_hybrid_occ_nlp_plus_tfidf"]["accuracy"], ACCENT),
    ]
    if modal:
        mm = modal["models"]
        entries.extend([
            ("F2. E5-base Proto (Body)", mm["F2_e5_prototype_body_only"]["macro_f1"], mm["F2_e5_prototype_body_only"]["accuracy"], PURPLE),
            ("F6. E5-base Linear (Body)", mm["F6_e5_linear_probe_body_only"]["macro_f1"], mm["F6_e5_linear_probe_body_only"]["accuracy"], PURPLE),
            ("F5. E5-base Linear (Full)", mm["F5_e5_linear_probe_full"]["macro_f1"], mm["F5_e5_linear_probe_full"]["accuracy"], GREEN),
        ])

    fig, ax = plt.subplots(figsize=(10.2, 4.8), facecolor=BG)
    y_pos = np.arange(len(entries))
    h = 0.36
    ax.barh(y_pos + h / 2, [e[1] for e in entries], height=h, label="Macro-F1", color=[e[3] for e in entries])
    ax.barh(y_pos - h / 2, [e[2] for e in entries], height=h, label="Accuracy", color=GOLD, alpha=0.8)
    ax.set_yticks(y_pos)
    ax.set_yticklabels([e[0] for e in entries])
    ax.set_xlim(0, 1.05)
    ax.set_xlabel("Score (Employer-Disjoint Test Set, n=279 ads, 109 unseen employers)")
    ax.set_title("Occupational Classification Benchmark: Rules vs TF-IDF vs Multilingual-E5 (Modal L4)")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.2-occupation-model-comparison.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # 3. Modal E5-base 2D PCA Cluster Projection (publication-safe, zero text)
    if modal and modal.get("pca_points"):
        pts = modal["pca_points"]
        fam_colors = {
            "software_engineering": BLUE,
            "data_analytics": TEAL,
            "ai_ml": GREEN,
            "cloud_devops": GOLD,
            "it_operations_support": RED,
            "it_management_design": PURPLE,
            "security": ACCENT,
            "qa_testing": "#e58fb1",
        }
        fig, ax = plt.subplots(figsize=(8.6, 5.4), facecolor=BG)
        for fam, col in fam_colors.items():
            sub = [p for p in pts if p["role_family"] == fam]
            if not sub:
                continue
            ax.scatter(
                [p["x"] for p in sub],
                [p["y"] for p in sub],
                s=26,
                alpha=0.82,
                color=col,
                label=f"{fam} (n={len(sub)})",
            )
        cl = modal["clustering"]["title_plus_body"]
        ax.set_title(
            f"Multilingual-E5-base Occupational Embedding Space (2D PCA · Purity={cl['purity']:.2f}, NMI={cl['nmi']:.2f})"
        )
        ax.set_xlabel(f"PC1 ({modal['pca_explained_variance'][0]*100:.1f}% var)")
        ax.set_ylabel(f"PC2 ({modal['pca_explained_variance'][1]*100:.1f}% var)")
        ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=8, loc="best")
        _style_ax(ax)
        fig.tight_layout()
        fig.savefig(FIG_DIR / "3.14.2-e5-cluster-pca.png", dpi=150, facecolor=BG)
        plt.close(fig)

    # 4. IT-Support Leakage & Held-out Human-48 Calibration Sensitivity
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.5, 4.2), facecolor=BG)
    oc = recal["occupation_conditioning_top20"]
    ax1.bar(
        ["Unconditioned\n(All IT)", "Occupation-Conditioned\n(Data / AI / Software)"],
        [oc["unconditioned_it_support_in_top20"], oc["conditioned_it_support_in_top20"]],
        color=[RED, GREEN],
        width=0.48,
    )
    ax1.set_ylabel("IT Support / Infra ads in Top-20")
    ax1.set_ylim(0, 8)
    ax1.set_title("IT-Support Leakage in Early-Career Top-20")
    _style_ax(ax1)

    hs = recal["heldout_human_48_sensitivity"]
    metrics_k = ["ROC-AUC", "Avg Precision", "P@10", "P@20"]
    v12 = [hs["v1_2_old"]["roc_auc"], hs["v1_2_old"]["avg_precision"], hs["v1_2_old"]["p_at_10"], hs["v1_2_old"]["p_at_20"]]
    v13 = [hs["v1_3_calibrated"]["roc_auc"], hs["v1_3_calibrated"]["avg_precision"], hs["v1_3_calibrated"]["p_at_10"], hs["v1_3_calibrated"]["p_at_20"]]
    xp = np.arange(len(metrics_k))
    ax2.bar(xp - 0.18, v12, width=0.35, label="v1.2 (Sprint 3.14.1)", color=GRAY)
    ax2.bar(xp + 0.18, v13, width=0.35, label="v1.3 (Calibrated + Monotonic)", color=TEAL)
    ax2.axhline(0.85, color=ACCENT, linestyle="--", linewidth=1, label="Product gate (0.85)")
    ax2.set_xticks(xp)
    ax2.set_xticklabels(metrics_k)
    ax2.set_ylim(0, 1.05)
    ax2.set_title("Held-Out Human Calibration (n=39 decided): Still Below Gate")
    ax2.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=7.5, loc="lower right")
    _style_ax(ax2)

    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.2-it-support-leakage-and-calibration.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Save publication-safe aggregate JSON (zero raw ad text, zero PII, zero titles!)
    pub_json = {
        "sprint": "3.14.2",
        "human_calibration_48": {
            "import_validation": human["import_validation"],
            "matched_to_original_calibration_50": human["matched_to_original_calibration_50"],
            "calibration_50_role_distribution": human["calibration_50_role_distribution"],
            "stratum_agreement": human["stratum_agreement"],
            "human_vs_provisional_rubric": human["human_vs_provisional_rubric"],
        },
        "occupational_coverage": {
            "n_open_non_dup": occ["n_open_non_dup"],
            "total_unclassified_before_delivery": occ["total_unclassified_before_delivery"],
            "total_unclassified_before_silver": occ["total_unclassified_before_silver"],
            "total_unclassified_after": occ["total_unclassified_after"],
            "cross_source_multi_jobs": occ["cross_source_multi_jobs"],
            "cross_source_disagree_before": occ["cross_source_disagree_before"],
            "cross_source_disagree_after": occ["cross_source_disagree_after"],
            "classification_methods_after": occ["classification_methods_after"],
            "role_family_distribution_after": occ["role_family_distribution_after"],
        },
        "employer_disjoint_occupation_benchmark": occ["employer_disjoint_benchmark"],
        "modal_e5_benchmark": (
            {k: v for k, v in modal.items() if k != "pca_points"} if modal else None
        ),
        "early_career_recalibration": recal,
    }
    (DOCS_DIR / "results-3.14.2.json").write_text(
        json.dumps(pub_json, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print("Generated publication-safe results-3.14.2.json and 4 figures.")


if __name__ == "__main__":
    main()
