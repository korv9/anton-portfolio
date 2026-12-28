"""Sprint 3.14.3 — Post-Modal Artifact Builder, c-TF-IDF Cluster Discovery & Research Figures.

Consumes:
- `tmp/sprint314_eval/sprint314_3_audit.json`
- `tmp/sprint314_eval/modal_discovery_input.json`
- `tmp/sprint314_eval/modal_discovery_results.json`

Produces:
1. `frontend/public/data/platform/occupation-embeddings.json` (compact versioned v1 UI artifact)
2. `docs/platform/early-career-nlp/results-3.14.3.json` (strictly publication-safe aggregates, LF)
3. 6 publication-safe PNG figures in `docs/platform/early-career-nlp/figures/3.14.3-*.png`
"""
from __future__ import annotations

import gzip
import json
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"
DOCS_DIR = REPO_ROOT / "docs" / "platform" / "early-career-nlp"
FIG_DIR = DOCS_DIR / "figures"
PLAT_PUBLIC = REPO_ROOT / "frontend" / "public" / "data" / "platform"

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

FAM_COLORS = {
    "software_engineering": BLUE,
    "data_analytics": TEAL,
    "ai_ml": GREEN,
    "cloud_devops": GOLD,
    "it_operations_support": RED,
    "it_management_design": PURPLE,
    "security": ACCENT,
    "qa_testing": "#e082a9",
    "unknown": GRAY,
}


def _style_ax(ax: plt.Axes) -> None:
    ax.set_facecolor(PANEL)
    ax.tick_params(colors=FG, labelsize=8.5)
    ax.xaxis.label.set_color(FG)
    ax.yaxis.label.set_color(FG)
    ax.title.set_color(FG)
    for spine in ax.spines.values():
        spine.set_color("#302a24")


def main() -> None:
    audit = json.loads((EVAL_DIR / "sprint314_3_audit.json").read_text(encoding="utf-8"))
    inp = json.loads((EVAL_DIR / "modal_discovery_input.json").read_text(encoding="utf-8"))
    mod = json.loads((EVAL_DIR / "modal_discovery_results.json").read_text(encoding="utf-8"))

    corpus = inp["corpus"]
    points = mod["points"]
    assert len(corpus) == len(points), "Corpus and Modal points length mismatch!"

    # 1. Analyze E5 fallback predictions on the 350 unclassified Platsbanken ads
    unk_preds = mod.get("unclassified_predictions") or []
    unk_high_conf = [u for u in unk_preds if u["pred_prob"] >= 0.70]
    unk_med_conf = [u for u in unk_preds if 0.50 <= u["pred_prob"] < 0.70]
    unk_pred_fam_dist = Counter(u["pred_family"] for u in unk_high_conf)

    # c-TF-IDF distinctive terms per discovered unclassified cluster
    unk_by_cl: dict[int, list[int]] = defaultdict(list)
    for u in unk_preds:
        unk_by_cl[int(u["unk_cluster"])].append(int(u["idx"]))

    discovered_clusters: list[dict[str, object]] = []
    if unk_by_cl:
        sv_en_stop = [
            "och", "att", "med", "till", "för", "som", "inom", "ett", "den", "det", "har", "kan",
            "ska", "vill", "söker", "hos", "vår", "vårt", "våra", "dig", "din", "dina", "från",
            "inte", "även", "eller", "samt", "genom", "över", "under", "efter", "före", "bara",
            "the", "and", "for", "with", "you", "our", "are", "that", "this", "from", "will",
            "have", "your", "about", "into", "role", "work", "team", "experience", "working",
            "arbeta", "arbetar", "rollen", "roll", "erfarenhet", "utveckla", "tillsammans",
        ]
        cl_ids = sorted(unk_by_cl.keys())
        cl_docs = [" ".join(corpus[i]["text_clean"][:400] for i in unk_by_cl[cid]) for cid in cl_ids]
        vec = TfidfVectorizer(
            max_features=500,
            stop_words=sv_en_stop,
            token_pattern=r"(?u)\b[a-zA-ZåäöÅÄÖ]{3,}\b",
            sublinear_tf=True,
        )
        tfidf = vec.fit_transform(cl_docs)
        vocab = np.array(vec.get_feature_names_out())
        for row_i, cid in enumerate(cl_ids):
            idxs = unk_by_cl[cid]
            scores = tfidf[row_i].toarray()[0]
            top_terms = [str(vocab[j]) for j in np.argsort(-scores)[:6] if scores[j] > 0]
            n_emps = len({corpus[i]["org_group"] for i in idxs})
            pred_fams = Counter(
                u["pred_family"] for u in unk_preds if int(u["unk_cluster"]) == cid
            ).most_common(2)
            discovered_clusters.append({
                "cluster_id": cid,
                "n_ads": len(idxs),
                "n_employers": n_emps,
                "top_terms": top_terms,
                "top_e5_predicted_families": pred_fams,
            })
        discovered_clusters.sort(key=lambda d: -int(d["n_ads"]))

    # 2. Build compact versioned frontend artifact (`occupation-embeddings.json`)
    families = sorted({str(c["role_family"]) for c in corpus})
    roles = sorted({str(c["primary_role"]) for c in corpus})
    methods = sorted({str(c["classification_method"]) for c in corpus})
    levels = sorted({str(c["experience_level"]) for c in corpus})
    sources = sorted({str(c["source"]) for c in corpus})

    fam_i = {k: i for i, k in enumerate(families)}
    role_i = {k: i for i, k in enumerate(roles)}
    meth_i = {k: i for i, k in enumerate(methods)}
    lvl_i = {k: i for i, k in enumerate(levels)}
    src_i = {k: i for i, k in enumerate(sources)}

    km16_row = next((r for r in mod["kmeans_sweep"] if r["k"] == 16), None)
    best_hdb = min(mod["hdbscan_sweep"], key=lambda r: r["noise_fraction"]) if mod["hdbscan_sweep"] else None

    jobs_tuples = []
    for c, p in zip(corpus, points):
        jobs_tuples.append([
            c["canonical_job_id"],
            p["x"],
            p["y"],
            fam_i[str(c["role_family"])],
            role_i[str(c["primary_role"])],
            meth_i[str(c["classification_method"])],
            lvl_i[str(c["experience_level"])],
            src_i[str(c["source"])],
            p["hdb_cluster"],
            p["km16_cluster"],
            str(c["title_safe"])[:90],
            str(c["employer_safe"])[:50],
            str(c["location_safe"])[:35],
            p["neighbors"][:5],
        ])

    ab = mod["representation_ablation"]
    artifact = {
        "schema_version": 1,
        "model_id": mod["model_id"],
        "projection": "umap_2d_cosine_n15",
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_jobs": len(jobs_tuples),
        "families": families,
        "roles": roles,
        "methods": methods,
        "levels": levels,
        "sources": sources,
        "metrics": {
            "e5_macro_f1_full": ab["title_plus_clean_body"]["linear_probe"]["macro_f1"],
            "e5_macro_f1_body": ab["boilerplate_reduced"]["linear_probe"]["macro_f1"],
            "tfidf_macro_f1_full": 0.7414,
            "umap_n_neighbors": 15,
            "kmeans_k16_purity": km16_row["purity_known_families"] if km16_row else None,
            "hdbscan_noise_pct": round(100.0 * best_hdb["noise_fraction"], 1) if best_hdb else None,
        },
        "jobs": jobs_tuples,
    }
    PLAT_PUBLIC.mkdir(parents=True, exist_ok=True)
    art_path = PLAT_PUBLIC / "occupation-embeddings.json"
    raw_bytes = json.dumps(artifact, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    art_path.write_bytes(raw_bytes)
    gz_bytes = gzip.compress(raw_bytes, compresslevel=9)

    # 3. Generate 6 Publication-Safe Figures
    FIG_DIR.mkdir(parents=True, exist_ok=True)

    # Fig 1: 2D UMAP Semantic Space (2,741 jobs)
    fig, ax = plt.subplots(figsize=(9.2, 5.8), facecolor=BG)
    for fam in families:
        xs = [p["x"] for c, p in zip(corpus, points) if c["role_family"] == fam]
        ys = [p["y"] for c, p in zip(corpus, points) if c["role_family"] == fam]
        ax.scatter(xs, ys, s=11, alpha=0.72, color=FAM_COLORS.get(fam, GRAY), label=f"{fam} ({len(xs)})")
    ax.set_title(f"Occupational Embedding Space (UMAP 2D · {mod['model_id']} · n={len(corpus):,})")
    ax.set_xlabel("UMAP-1 (visual projection only; neighbours computed in 768D cosine space)")
    ax.set_ylabel("UMAP-2")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=7.8, loc="best", markerscale=1.8)
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-umap-semantic-space.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 2: HDBSCAN vs KMeans (32D PCA space)
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.2, 4.3), facecolor=BG)
    ks = [r["k"] for r in mod["kmeans_sweep"]]
    ax1.plot(ks, [r["purity_known_families"] for r in mod["kmeans_sweep"]], marker="o", color=TEAL, label="Purity (known)")
    ax1.plot(ks, [r["nmi_vs_known_families"] for r in mod["kmeans_sweep"]], marker="s", color=BLUE, label="NMI")
    ax1.plot(ks, [r["silhouette"] for r in mod["kmeans_sweep"]], marker="^", color=GOLD, label="Silhouette (32D)")
    ax1.set_xlabel("KMeans k (32D PCA space)")
    ax1.set_ylabel("Score")
    ax1.set_ylim(0, 1.0)
    ax1.set_title("KMeans Resolution Sweep (k=8..32)")
    ax1.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=8)
    _style_ax(ax1)

    h_lbls = [f"mcs={r['min_cluster_size']}\nms={r['min_samples']}" for r in mod["hdbscan_sweep"]]
    xh = np.arange(len(h_lbls))
    ax2.bar(xh - 0.18, [r["purity_non_noise"] for r in mod["hdbscan_sweep"]], width=0.35, color=GREEN, label="Non-noise Purity")
    ax2.bar(xh + 0.18, [r["noise_fraction"] for r in mod["hdbscan_sweep"]], width=0.35, color=RED, label="Noise Fraction")
    ax2.set_xticks(xh)
    ax2.set_xticklabels(h_lbls, fontsize=7.5)
    ax2.set_ylim(0, 1.05)
    ax2.set_title("HDBSCAN (32D PCA): Purity vs Noise")
    ax2.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, fontsize=8)
    _style_ax(ax2)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-hdbscan-vs-kmeans.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 3: 5-Representation Ablation (Linear Probe vs Prototype vs kNN)
    rep_order = ["title_only", "full_description", "boilerplate_reduced", "responsibilities_skills", "title_plus_clean_body"]
    rep_labels = ["Title only", "Full desc", "Boilerplate\nreduced", "Resp +\nskills", "Title +\nclean body"]
    xr = np.arange(len(rep_order))
    fig, ax = plt.subplots(figsize=(9.5, 4.4), facecolor=BG)
    ax.bar(xr - 0.25, [ab[r]["linear_probe"]["macro_f1"] for r in rep_order], width=0.25, color=GREEN, label="Linear Probe")
    ax.bar(xr, [ab[r]["knn_9"]["macro_f1"] for r in rep_order], width=0.25, color=BLUE, label="kNN (k=9)")
    ax.bar(xr + 0.25, [ab[r]["prototype"]["macro_f1"] for r in rep_order], width=0.25, color=ACCENT, label="Centroid Prototype")
    ax.set_xticks(xr)
    ax.set_xticklabels(rep_labels)
    ax.set_ylim(0, 1.0)
    ax.set_ylabel("Macro-F1 (Employer-Disjoint Test, n=306)")
    ax.set_title("Text Representation Ablation (intfloat/multilingual-e5-base)")
    ax.legend(facecolor=PANEL, edgecolor="#302a24", labelcolor=FG, loc="lower right")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-representation-ablation.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 4: Unclassified Breakdown (1,520 listings)
    reasons = list(audit["unclassified_audit_listing_grain"]["by_primary_reason"].items())[:10]
    fig, ax = plt.subplots(figsize=(9.8, 4.5), facecolor=BG)
    r_n = [k.replace("missing_taxonomy_category:", "missing_cat: ") for k, _ in reasons][::-1]
    r_v = [v for _, v in reasons][::-1]
    ax.barh(r_n, r_v, color=[ACCENT if "missing_cat" in k else BLUE for k in r_n])
    ax.set_xlabel("Unclassified Open Data/IT Source Listings (n=1,520)")
    ax.set_title("Primary Failure Reasons Among Unclassified Advertisements")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-unclassified-breakdown.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 5: Cross-Source Conflict Causes & Resolution
    causes = list(audit["cross_source_conflict_audit"]["conflict_causes"].items())
    fig, ax = plt.subplots(figsize=(9.2, 4.0), facecolor=BG)
    c_n = [k.replace("_", " ") for k, _ in causes][::-1]
    c_v = [v for _, v in causes][::-1]
    ax.barh(c_n, c_v, color=TEAL)
    ax.set_xlabel("Conflicting Multi-Source Canonical Jobs (n=517)")
    ax.set_title("Root Causes of Cross-Source Occupational Conflicts (100% Resolved by Canonical Aggregation)")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-cross-source-conflicts.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # Fig 6: Population Reconciliation Funnel
    rec = audit["reconciliation"]
    auth = audit["authoritative_canonical_open_data_it"]
    stages = [
        "Silver int_job_ad\n(all time)",
        "Open non-dup\nData/IT listings",
        "Gold dim_job\ncanonical open IT",
        "Classified\n(Canonical Agg)",
        "Remaining\nUnknown",
    ]
    vals = [
        rec["silver_int_job_ad_total"],
        rec["silver_open_non_dup_data_it_listings"],
        rec["gold_dim_job_open_data_it"],
        auth["n_canonical_jobs"] - auth["unclassified_after_canonical_agg"],
        auth["unclassified_after_canonical_agg"],
    ]
    fig, ax = plt.subplots(figsize=(9.2, 4.2), facecolor=BG)
    ax.bar(stages, vals, color=[GRAY, BLUE, TEAL, GREEN, ACCENT], width=0.55)
    ax.set_yscale("log")
    for idx_b, v in enumerate(vals):
        ax.text(idx_b, v * 1.15, f"{v:,}", ha="center", color=FG, fontsize=8.5)
    ax.set_ylabel("Count (log scale)")
    ax.set_title("Authoritative Job Population Reconciliation (Silver -> Gold -> Canonical Occupation)")
    _style_ax(ax)
    fig.tight_layout()
    fig.savefig(FIG_DIR / "3.14.3-population-reconciliation.png", dpi=150, facecolor=BG)
    plt.close(fig)

    # 4. Write Publication-Safe Aggregate Results JSON (LF, zero raw ad text, zero PII!)
    pub = {
        "sprint": "3.14.3",
        "reconciliation": audit["reconciliation"],
        "authoritative_canonical_open_data_it": audit["authoritative_canonical_open_data_it"],
        "unclassified_audit_summary": {
            "n_unclassified": audit["unclassified_audit_listing_grain"]["n_unclassified"],
            "by_primary_reason": audit["unclassified_audit_listing_grain"]["by_primary_reason"],
            "by_source": audit["unclassified_audit_listing_grain"]["by_source"],
            "by_description_completeness": audit["unclassified_audit_listing_grain"]["by_description_completeness"],
            "by_language": audit["unclassified_audit_listing_grain"]["by_language"],
            "missing_taxonomy_secondary_hints": audit["unclassified_audit_listing_grain"]["missing_taxonomy_secondary_hints"],
        },
        "cross_source_conflict_summary": audit["cross_source_conflict_audit"],
        "modal_discovery": {
            "model_id": mod["model_id"],
            "gpu": mod["gpu"],
            "n_corpus": mod["n_corpus"],
            "n_known": mod["n_known"],
            "n_unknown": mod["n_unknown"],
            "timings_seconds": mod["timings_seconds"],
            "estimated_cost_usd": mod["estimated_cost_usd"],
            "cost_per_1000_ads_usd": mod["cost_per_1000_ads_usd"],
            "representation_ablation": mod["representation_ablation"],
            "best_representation": mod["best_representation"],
            "kmeans_sweep": mod["kmeans_sweep"],
            "hdbscan_sweep": mod["hdbscan_sweep"],
            "unclassified_e5_recovery": {
                "total_unknown_in_corpus": len(unk_preds),
                "high_conf_ge_070": len(unk_high_conf),
                "med_conf_050_070": len(unk_med_conf),
                "abstain_lt_050": len(unk_preds) - len(unk_high_conf) - len(unk_med_conf),
                "high_conf_predicted_families": dict(unk_pred_fam_dist.most_common()),
            },
            "discovered_unclassified_clusters": discovered_clusters,
        },
        "visualization_artifact": {
            "path": "frontend/public/data/platform/occupation-embeddings.json",
            "schema_version": 1,
            "n_jobs": len(jobs_tuples),
            "raw_bytes": len(raw_bytes),
            "raw_kb": round(len(raw_bytes) / 1024.0, 1),
            "gzip_bytes": len(gz_bytes),
            "gzip_kb": round(len(gz_bytes) / 1024.0, 1),
        },
    }
    (DOCS_DIR / "results-3.14.3.json").write_text(
        json.dumps(pub, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps({
        "artifact_raw_kb": pub["visualization_artifact"]["raw_kb"],
        "artifact_gzip_kb": pub["visualization_artifact"]["gzip_kb"],
        "unk_high_conf_recovered": len(unk_high_conf),
        "discovered_clusters": discovered_clusters[:5],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
