"""Sprint 3.14.3 — Modal L4 GPU Semantic Embedding, Representation Ablation, Clustering & UMAP Study.

Isolated Modal app `jobbricks-occupation-discovery` (never touches `htr-tables`).
Receives ONLY redacted, permitted CC0 Platsbanken / public job text (zero PII, zero raw human
annotations, zero secrets).

Runs on Modal L4 ($0.80/hr list price; expected runtime ~45-90s => ~$0.01-$0.02, << $5 budget):
1. Representation ablation on the employer-disjoint benchmark (5 text representations).
2. Full eligible corpus `intfloat/multilingual-e5-base` embeddings (768-dim L2-normalized).
3. Staged clustering in 32-dim PCA space (NOT 2D): KMeans (k=8,12,16,21,25,32) with 5-seed
   stability + HDBSCAN (min_cluster_size=15,25,40) with noise/persistence analysis.
4. Separate 2D UMAP projection (`n_neighbors=15, min_dist=0.1, metric='cosine'`) + 2D PCA for
   interactive visualization, PLUS exact top-5 nearest neighbors computed in 768-dim cosine space.
5. Unclassified-only sub-clustering to discover candidate missing occupational categories.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

MODEL_ID = "intfloat/multilingual-e5-base"
L4_USD_PER_HOUR = 0.80

app = modal.App("jobbricks-occupation-discovery")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "sentence-transformers==3.3.1",
        "scikit-learn==1.6.1",
        "umap-learn==0.5.7",
        "numpy==1.26.4",
    )
)


@app.function(image=image, gpu="L4", timeout=600)
def run_discovery_suite(payload: dict) -> dict:
    import numpy as np
    from sentence_transformers import SentenceTransformer
    from sklearn.cluster import HDBSCAN, KMeans
    from sklearn.decomposition import PCA
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (
        accuracy_score,
        adjusted_rand_score,
        calinski_harabasz_score,
        davies_bouldin_score,
        f1_score,
        normalized_mutual_info_score,
        silhouette_score,
    )
    from sklearn.neighbors import KNeighborsClassifier
    import umap

    t0 = time.perf_counter()
    model = SentenceTransformer(MODEL_ID, device="cuda")
    t_load = time.perf_counter() - t0

    # ------------------------------------------------------------------
    # PART 1: Representation Ablation (Employer-Disjoint Benchmark)
    # ------------------------------------------------------------------
    ab_train = payload["ablation_train"]
    ab_test = payload["ablation_test"]
    y_tr = [x["y_family"] for x in ab_train]
    y_te = [x["y_family"] for x in ab_test]
    valid_fams = sorted(set(y_tr) | set(y_te))

    reps = [
        "title_only",
        "full_description",
        "boilerplate_reduced",
        "responsibilities_skills",
        "title_plus_clean_body",
    ]

    t_ab0 = time.perf_counter()
    ablation_results: dict[str, dict] = {}
    best_rep_name = "title_plus_clean_body"
    best_rep_f1 = -1.0
    best_te_preds: list[str] = []
    best_te_probs: list[float] = []

    for rep in reps:
        tr_txt = [f"passage: {x['reps'][rep]}" for x in ab_train]
        te_txt = [f"passage: {x['reps'][rep]}" for x in ab_test]
        E_tr = model.encode(tr_txt, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
        E_te = model.encode(te_txt, batch_size=64, normalize_embeddings=True, show_progress_bar=False)

        # Linear probe (balanced LogReg)
        lr = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42)
        lr.fit(E_tr, y_tr)
        p_lr = list(lr.predict(E_te))
        probs_lr = lr.predict_proba(E_te).max(axis=1)

        # Prototype (nearest class centroid)
        cents = []
        for f in valid_fams:
            idx = [i for i, y in enumerate(y_tr) if y == f]
            c = E_tr[idx].mean(axis=0)
            cents.append(c / (np.linalg.norm(c) + 1e-9))
        C_mat = np.stack(cents)
        p_proto = [valid_fams[int(i)] for i in np.argmax(E_te @ C_mat.T, axis=1)]

        # kNN (k=9, cosine)
        knn = KNeighborsClassifier(n_neighbors=9, metric="cosine", weights="distance")
        knn.fit(E_tr, y_tr)
        p_knn = list(knn.predict(E_te))

        def _m(y_true: list[str], y_pred: list[str]) -> dict:
            leak = sum(
                1 for t, p in zip(y_true, y_pred)
                if t == "it_operations_support" and p in ("data_analytics", "ai_ml", "software_engineering")
            )
            n_sup = max(1, sum(1 for t in y_true if t == "it_operations_support"))
            return {
                "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
                "macro_f1": round(float(f1_score(y_true, y_pred, labels=valid_fams, average="macro", zero_division=0)), 4),
                "weighted_f1": round(float(f1_score(y_true, y_pred, labels=valid_fams, average="weighted", zero_division=0)), 4),
                "support_leak_count": leak,
                "support_leak_rate": round(leak / n_sup, 4),
            }

        lr_m = _m(y_te, p_lr)
        ablation_results[rep] = {
            "linear_probe": lr_m,
            "prototype": _m(y_te, p_proto),
            "knn_9": _m(y_te, p_knn),
        }
        if lr_m["macro_f1"] > best_rep_f1:
            best_rep_f1 = lr_m["macro_f1"]
            best_rep_name = rep
            best_te_preds = p_lr
            best_te_probs = [round(float(v), 4) for v in probs_lr]

    t_ab = time.perf_counter() - t_ab0

    # ------------------------------------------------------------------
    # PART 2: Full Canonical Corpus Embeddings, Clustering & UMAP
    # ------------------------------------------------------------------
    corpus = payload["corpus"]
    t_corp0 = time.perf_counter()
    c_texts = [f"passage: {x['text_clean']}" for x in corpus]
    E_corp = model.encode(c_texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    t_corp_enc = time.perf_counter() - t_corp0

    c_fams = [x["role_family"] for x in corpus]
    c_orgs = [x["org_group"] for x in corpus]
    known_idx = [i for i, f in enumerate(c_fams) if f != "unknown"]
    unk_idx = [i for i, f in enumerate(c_fams) if f == "unknown"]

    # 32-dim PCA for clustering (strictly separate from 2D UMAP visualization!)
    n_pca = min(32, E_corp.shape[0] - 1, E_corp.shape[1])
    pca32 = PCA(n_components=n_pca, random_state=42)
    X32 = pca32.fit_transform(E_corp)

    # KMeans sweep across k=8,12,16,21,25,32 + 5-seed stability at k=16 and k=21
    kmeans_sweep: list[dict] = []
    for k in (8, 12, 16, 21, 25, 32):
        if k >= len(corpus):
            continue
        km = KMeans(n_clusters=k, n_init=10, random_state=42)
        cl = km.fit_predict(X32)
        sil = float(silhouette_score(X32, cl, metric="euclidean"))
        dbi = float(davies_bouldin_score(X32, cl))
        chi = float(calinski_harabasz_score(X32, cl))

        # Purity, NMI, ARI on known-family subset
        y_k = [c_fams[i] for i in known_idx]
        cl_k = [int(cl[i]) for i in known_idx]
        ari = float(adjusted_rand_score(y_k, cl_k))
        nmi = float(normalized_mutual_info_score(y_k, cl_k))
        pur_hits = 0
        for cid in set(cl_k):
            lbls = [y_k[j] for j in range(len(y_k)) if cl_k[j] == cid]
            if lbls:
                pur_hits += max(lbls.count(u) for u in set(lbls))
        purity = pur_hits / max(1, len(y_k))

        # Employer confounding check: max fraction of any cluster from a single employer
        max_single_emp_share = 0.0
        for cid in range(k):
            orgs_in_c = [c_orgs[i] for i in range(len(corpus)) if cl[i] == cid]
            if len(orgs_in_c) >= 5:
                top_emp = max(orgs_in_c.count(o) for o in set(orgs_in_c)) / len(orgs_in_c)
                max_single_emp_share = max(max_single_emp_share, top_emp)

        # Multi-seed stability (pairwise ARI across 5 seeds) for key resolutions
        seed_stab = None
        if k in (8, 16, 21):
            seed_labels = [KMeans(n_clusters=k, n_init=5, random_state=s).fit_predict(X32) for s in (1, 2, 3, 4, 5)]
            aris = [
                adjusted_rand_score(seed_labels[a], seed_labels[b])
                for a in range(len(seed_labels))
                for b in range(a + 1, len(seed_labels))
            ]
            seed_stab = round(float(np.mean(aris)), 4)

        kmeans_sweep.append({
            "k": k,
            "silhouette": round(sil, 4),
            "davies_bouldin": round(dbi, 4),
            "calinski_harabasz": round(chi, 2),
            "ari_vs_known_families": round(ari, 4),
            "nmi_vs_known_families": round(nmi, 4),
            "purity_known_families": round(purity, 4),
            "max_single_employer_cluster_share": round(max_single_emp_share, 4),
            "seed_stability_ari": seed_stab,
        })

    # HDBSCAN sweep in 32-dim PCA space
    hdbscan_sweep: list[dict] = []
    best_hdb_labels = None
    best_hdb_score = -1.0
    for mcs in (15, 25, 40):
        for ms in (5, 10):
            hdb = HDBSCAN(min_cluster_size=mcs, min_samples=ms, metric="euclidean", cluster_selection_method="eom")
            cl = hdb.fit_predict(X32)
            n_clusters = len({int(c) for c in cl if c >= 0})
            noise_frac = float(np.mean(cl == -1))
            non_noise = [i for i in range(len(cl)) if cl[i] >= 0]
            sil_nn = float(silhouette_score(X32[non_noise], cl[non_noise])) if n_clusters >= 2 and len(non_noise) > n_clusters else 0.0
            kn_nn = [i for i in known_idx if cl[i] >= 0]
            if kn_nn and n_clusters >= 2:
                y_kn = [c_fams[i] for i in kn_nn]
                cl_kn = [int(cl[i]) for i in kn_nn]
                nmi_nn = float(normalized_mutual_info_score(y_kn, cl_kn))
                ari_nn = float(adjusted_rand_score(y_kn, cl_kn))
                pur_hits = 0
                for cid in set(cl_kn):
                    lbls = [y_kn[j] for j in range(len(y_kn)) if cl_kn[j] == cid]
                    if lbls:
                        pur_hits += max(lbls.count(u) for u in set(lbls))
                pur_nn = pur_hits / max(1, len(y_kn))
            else:
                nmi_nn = ari_nn = pur_nn = 0.0

            rec = {
                "min_cluster_size": mcs,
                "min_samples": ms,
                "n_clusters": n_clusters,
                "noise_fraction": round(noise_frac, 4),
                "silhouette_non_noise": round(sil_nn, 4),
                "ari_non_noise": round(ari_nn, 4),
                "nmi_non_noise": round(nmi_nn, 4),
                "purity_non_noise": round(pur_nn, 4),
            }
            hdbscan_sweep.append(rec)
            # Pick balanced HDBSCAN config (good purity + reasonable noise) for artifact cluster IDs
            score = pur_nn * (1.0 - 0.5 * noise_frac)
            if n_clusters >= 5 and score > best_hdb_score:
                best_hdb_score = score
                best_hdb_labels = cl

    # Fallback to KMeans(k=16) if HDBSCAN produced <5 clusters
    km16 = KMeans(n_clusters=min(16, len(corpus) - 1), n_init=10, random_state=42).fit_predict(X32)
    chosen_clusters = best_hdb_labels if best_hdb_labels is not None else km16

    # Unclassified-only clustering (discover hidden occupational groups!)
    unk_clusters: list[int] = []
    unk_n_clusters = 0
    if len(unk_idx) >= 30:
        X_unk = X32[unk_idx]
        km_u = KMeans(n_clusters=min(10, len(unk_idx) // 10), n_init=10, random_state=42)
        unk_clusters = [int(c) for c in km_u.fit_predict(X_unk)]
        unk_n_clusters = len(set(unk_clusters))

    # Separate 2D UMAP projection for interactive semantic map (cosine metric on normalized 768-dim E5)
    t_umap0 = time.perf_counter()
    reducer = umap.UMAP(n_neighbors=15, min_dist=0.12, n_components=2, metric="cosine", random_state=42)
    xy_umap = reducer.fit_transform(E_corp)
    t_umap = time.perf_counter() - t_umap0

    # Normalize UMAP coordinates to [-1, 1] for compact deterministic JSON
    xy_min = xy_umap.min(axis=0)
    xy_span = np.maximum(xy_umap.max(axis=0) - xy_min, 1e-6)
    xy_norm = 2.0 * ((xy_umap - xy_min) / xy_span) - 1.0

    # Exact Top-5 semantic nearest neighbors in ORIGINAL 768-dim cosine space (NOT 2D!)
    sim_mat = E_corp @ E_corp.T
    np.fill_diagonal(sim_mat, -1.0)
    top5_idx = np.argpartition(-sim_mat, kth=5, axis=1)[:, :5]
    neighbors_out: list[list[list]] = []
    for i in range(len(corpus)):
        cand = top5_idx[i]
        cand = cand[np.argsort(-sim_mat[i, cand])]
        neighbors_out.append([[int(j), round(float(sim_mat[i, j]), 3)] for j in cand])

    # Also train E5 Linear Probe on known corpus ads to predict fallback for `unknown` ads!
    E_known = E_corp[known_idx]
    y_known = [c_fams[i] for i in known_idx]
    lr_fb = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42)
    lr_fb.fit(E_known, y_known)
    unk_preds = []
    if unk_idx:
        E_unk_full = E_corp[unk_idx]
        probs_u = lr_fb.predict_proba(E_unk_full)
        classes_u = list(lr_fb.classes_)
        for pos, orig_i in enumerate(unk_idx):
            best_c = int(np.argmax(probs_u[pos]))
            unk_preds.append({
                "idx": int(orig_i),
                "canonical_job_id": corpus[orig_i]["canonical_job_id"],
                "pred_family": classes_u[best_c],
                "pred_prob": round(float(probs_u[pos, best_c]), 4),
                "unk_cluster": unk_clusters[pos] if pos < len(unk_clusters) else -1,
            })

    points = [
        {
            "canonical_job_id": corpus[i]["canonical_job_id"],
            "x": round(float(xy_norm[i, 0]), 4),
            "y": round(float(xy_norm[i, 1]), 4),
            "hdb_cluster": int(chosen_clusters[i]),
            "km16_cluster": int(km16[i]),
            "neighbors": neighbors_out[i],
        }
        for i in range(len(corpus))
    ]

    total_gpu_sec = time.perf_counter() - t0
    est_usd = (total_gpu_sec / 3600.0) * L4_USD_PER_HOUR

    return json.dumps({
        "model_id": MODEL_ID,
        "gpu": "L4",
        "embedding_dim": int(E_corp.shape[1]),
        "n_corpus": len(corpus),
        "n_known": len(known_idx),
        "n_unknown": len(unk_idx),
        "timings_seconds": {
            "model_load": round(t_load, 2),
            "ablation_5_reps": round(t_ab, 2),
            "corpus_encode": round(t_corp_enc, 2),
            "umap_2d": round(t_umap, 2),
            "total_gpu_seconds": round(total_gpu_sec, 2),
        },
        "estimated_cost_usd": round(est_usd, 5),
        "cost_per_1000_ads_usd": round((est_usd / max(1, len(corpus))) * 1000.0, 5),
        "representation_ablation": ablation_results,
        "best_representation": best_rep_name,
        "best_ablation_test_preds": [str(x) for x in best_te_preds],
        "best_ablation_test_probs": best_te_probs,
        "kmeans_sweep": kmeans_sweep,
        "hdbscan_sweep": hdbscan_sweep,
        "unclassified_n_clusters": unk_n_clusters,
        "unclassified_predictions": unk_preds,
        "points": points,
    }, ensure_ascii=False)


@app.local_entrypoint()
def main(
    input_path: str = "tmp/sprint314_eval/modal_discovery_input.json",
    output_path: str = "tmp/sprint314_eval/modal_discovery_results.json",
) -> None:
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    raw_json = run_discovery_suite.remote(payload)
    result = json.loads(raw_json)
    Path(output_path).write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    printable = {k: v for k, v in result.items() if k not in ("points", "unclassified_predictions", "best_ablation_test_preds", "best_ablation_test_probs")}
    printable["n_points"] = len(result.get("points", []))
    printable["n_unk_preds"] = len(result.get("unclassified_predictions", []))
    print(json.dumps(printable, indent=2, ensure_ascii=False))
