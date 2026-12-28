"""Modal L4 GPU occupational embedding & clustering benchmark (Sprint 3.14.2).

Tests the hypothesis that pretrained multilingual sentence embeddings (`intfloat/multilingual-e5-base`,
MIT license) excel at *occupational* similarity, classification and clustering even though
transformer NLI/rerankers failed on *seniority* in Sprint 3.14.

Safety & isolation:
- Separate Modal app `jobbricks-occupation-bench` (never touches `htr-tables`).
- Operates ONLY on CC0 Platsbanken redacted text (no ATS/JSearch/restricted data, no `.env`).
- Expected L4 GPU runtime: ~15-35s (~$0.004-$0.01 at Modal L4 list price $0.80/hr), well under $5.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

MODEL_ID = "intfloat/multilingual-e5-base"
L4_USD_PER_HOUR = 0.80

app = modal.App("jobbricks-occupation-bench")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "sentence-transformers==3.3.1",
        "scikit-learn==1.6.1",
        "numpy==1.26.4",
    )
)


@app.function(image=image, gpu="L4", timeout=300)
def run_embedding_benchmark(payload: dict) -> dict:
    import numpy as np
    from sentence_transformers import SentenceTransformer
    from sklearn.cluster import KMeans
    from sklearn.decomposition import PCA
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, adjusted_rand_score, f1_score, normalized_mutual_info_score
    from sklearn.neighbors import KNeighborsClassifier

    t0 = time.perf_counter()
    model = SentenceTransformer(MODEL_ID, device="cuda")
    t_load = time.perf_counter() - t0

    train = payload["train"]
    test = payload["test"]

    y_train = [x["y_family"] for x in train]
    y_test = [x["y_family"] for x in test]
    valid_fams = sorted(set(y_train) | set(y_test))

    # E5 models expect "passage: " prefix for document/job text
    tr_full = [f"passage: {x['title']}. {x['body']}" for x in train]
    te_full = [f"passage: {x['title']}. {x['body']}" for x in test]
    tr_body = [f"passage: {x['body']}" for x in train]
    te_body = [f"passage: {x['body']}" for x in test]
    te_title = [f"passage: {x['title']}" for x in test]

    t_enc0 = time.perf_counter()
    E_tr_full = model.encode(tr_full, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    E_te_full = model.encode(te_full, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    E_tr_body = model.encode(tr_body, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    E_te_body = model.encode(te_body, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    E_te_title = model.encode(te_title, batch_size=64, normalize_embeddings=True, show_progress_bar=False)
    t_enc = time.perf_counter() - t_enc0

    def _eval(y_true: list[str], y_pred: list[str]) -> dict:
        acc = accuracy_score(y_true, y_pred)
        mf1 = f1_score(y_true, y_pred, labels=valid_fams, average="macro", zero_division=0)
        wf1 = f1_score(y_true, y_pred, labels=valid_fams, average="weighted", zero_division=0)
        leak = sum(
            1 for t, p in zip(y_true, y_pred)
            if t == "it_operations_support" and p in ("data_analytics", "ai_ml", "software_engineering")
        )
        n_sup = max(1, sum(1 for t in y_true if t == "it_operations_support"))
        return {
            "accuracy": round(float(acc), 4),
            "macro_f1": round(float(mf1), 4),
            "weighted_f1": round(float(wf1), 4),
            "support_leak_into_dev_rate": round(leak / n_sup, 4),
            "support_leak_count": leak,
        }

    # 1. Prototype (Nearest Class Centroid) on Full Text & Body Only
    centroids_full = {}
    centroids_body = {}
    for fam in valid_fams:
        idx = [i for i, y in enumerate(y_train) if y == fam]
        c_f = E_tr_full[idx].mean(axis=0)
        centroids_full[fam] = c_f / (np.linalg.norm(c_f) + 1e-9)
        c_b = E_tr_body[idx].mean(axis=0)
        centroids_body[fam] = c_b / (np.linalg.norm(c_b) + 1e-9)

    C_f_mat = np.stack([centroids_full[f] for f in valid_fams])
    C_b_mat = np.stack([centroids_body[f] for f in valid_fams])
    pred_proto_full = [valid_fams[int(i)] for i in np.argmax(E_te_full @ C_f_mat.T, axis=1)]
    pred_proto_body = [valid_fams[int(i)] for i in np.argmax(E_te_body @ C_b_mat.T, axis=1)]

    # 2. kNN (k=9, cosine) on Full Text & Body Only
    knn_full = KNeighborsClassifier(n_neighbors=9, metric="cosine", weights="distance")
    knn_full.fit(E_tr_full, y_train)
    pred_knn_full = list(knn_full.predict(E_te_full))

    knn_body = KNeighborsClassifier(n_neighbors=9, metric="cosine", weights="distance")
    knn_body.fit(E_tr_body, y_train)
    pred_knn_body = list(knn_body.predict(E_te_body))

    # 3. Linear Probe (LogisticRegression on frozen E5 embeddings) on Full Text & Body Only
    lr_full = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42)
    lr_full.fit(E_tr_full, y_train)
    pred_lr_full = list(lr_full.predict(E_te_full))

    lr_body = LogisticRegression(max_iter=500, class_weight="balanced", C=3.0, random_state=42)
    lr_body.fit(E_tr_body, y_train)
    pred_lr_body = list(lr_body.predict(E_te_body))

    # 4. Unsupervised Clustering (KMeans k=len(valid_fams)) on Test Title vs Body vs Full Embeddings
    k = len(valid_fams)
    def _cluster_metrics(E: np.ndarray) -> dict:
        km = KMeans(n_clusters=k, n_init=10, random_state=42)
        cl = km.fit_predict(E)
        ari = adjusted_rand_score(y_test, cl)
        nmi = normalized_mutual_info_score(y_test, cl)
        # Purity
        purity_hits = 0
        for cid in range(k):
            labels_in_c = [y_test[i] for i in range(len(y_test)) if cl[i] == cid]
            if labels_in_c:
                purity_hits += max(labels_in_c.count(lbl) for lbl in set(labels_in_c))
        purity = purity_hits / max(1, len(y_test))
        return {
            "ari": round(float(ari), 4),
            "nmi": round(float(nmi), 4),
            "purity": round(float(purity), 4),
        }

    clustering = {
        "title_only": _cluster_metrics(E_te_title),
        "body_only": _cluster_metrics(E_te_body),
        "title_plus_body": _cluster_metrics(E_te_full),
    }

    # 5. 2D PCA projection of Test Full Embeddings (publication-safe: only x, y, role_family — zero text/PII!)
    pca = PCA(n_components=2, random_state=42)
    xy = pca.fit_transform(E_te_full)
    pca_points = [
        {"x": round(float(xy[i, 0]), 4), "y": round(float(xy[i, 1]), 4), "role_family": y_test[i]}
        for i in range(len(y_test))
    ]

    total_gpu_sec = time.perf_counter() - t0
    est_usd = (total_gpu_sec / 3600.0) * L4_USD_PER_HOUR

    return {
        "model_id": MODEL_ID,
        "gpu": "L4",
        "n_train": len(train),
        "n_test": len(test),
        "model_load_seconds": round(t_load, 2),
        "encode_seconds": round(t_enc, 2),
        "total_gpu_seconds": round(total_gpu_sec, 2),
        "estimated_cost_usd": round(est_usd, 5),
        "models": {
            "F1_e5_prototype_full": _eval(y_test, pred_proto_full),
            "F2_e5_prototype_body_only": _eval(y_test, pred_proto_body),
            "F3_e5_knn_full": _eval(y_test, pred_knn_full),
            "F4_e5_knn_body_only": _eval(y_test, pred_knn_body),
            "F5_e5_linear_probe_full": _eval(y_test, pred_lr_full),
            "F6_e5_linear_probe_body_only": _eval(y_test, pred_lr_body),
        },
        "clustering": clustering,
        "pca_explained_variance": [round(float(v), 4) for v in pca.explained_variance_ratio_],
        "pca_points": pca_points,
    }


@app.local_entrypoint()
def main(
    input_path: str = "tmp/sprint314_eval/modal_occ_input.json",
    output_path: str = "tmp/sprint314_eval/modal_occ_results.json",
) -> None:
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    result = run_embedding_benchmark.remote(payload)
    Path(output_path).write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # Print summary without the large pca_points array
    printable = {k: v for k, v in result.items() if k != "pca_points"}
    printable["n_pca_points"] = len(result.get("pca_points", []))
    print(json.dumps(printable, indent=2, ensure_ascii=False))
