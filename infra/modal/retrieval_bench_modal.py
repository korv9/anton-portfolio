"""Sprint 3.14.4 — Modal L4 GPU Dense Retrieval (E5-base), Cross-Encoder Reranking & Int8 Quantization Benchmark.

Isolated Modal app `jobbricks-retrieval-bench` (never touches `htr-tables`).
Strictly operates on redacted CC0 Platsbanken corpus (`n = 2,741` canonical open jobs) + 32 synthetic
search queries (zero private profiles, zero human annotations, zero secrets).

Runs on Modal L4 ($0.80/hr; expected ~45-70s => ~$0.01-$0.02, << $5 budget):
1. Encodes 32 queries with `query: ` prefix and 2,741 docs with `passage: ` prefix using
   `intfloat/multilingual-e5-base` (MIT) for BOTH `title_plus_clean_body` and `responsibilities_skills`.
2. Evaluates Float32 vs Float16 vs Int8 symmetric quantization retrieval fidelity (top-20 overlap &
   cosine score MAE) and exact storage footprint.
3. Reranks the Top-25 dense+lexical union candidates per query using `BAAI/bge-reranker-v2-m3` (MIT)
   to measure whether cross-encoder reranking adds measurable NDCG@10 value on retrieval.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

E5_MODEL = "intfloat/multilingual-e5-base"
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"
L4_USD_PER_HOUR = 0.80

app = modal.App("jobbricks-retrieval-bench")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install(
        "torch==2.5.1",
        "sentence-transformers==3.3.1",
        "numpy==1.26.4",
    )
)


@app.function(image=image, gpu="L4", timeout=600)
def run_retrieval_gpu(payload: dict) -> str:
    import numpy as np
    from sentence_transformers import CrossEncoder, SentenceTransformer

    t0 = time.perf_counter()
    e5 = SentenceTransformer(E5_MODEL, device="cuda")
    t_e5_load = time.perf_counter() - t0

    docs = payload["docs"]
    queries = payload["queries"]
    rerank_cands = payload["rerank_candidates"]  # dict[qid] -> list[doc_idx] (top-25 BM25F+E5 union)

    q_texts = [f"query: {q['query']}" for q in queries]
    d_full_texts = [f"passage: {d['text_clean']}" for d in docs]
    d_resp_texts = [f"passage: {d['text_resp']}" for d in docs]

    t_enc0 = time.perf_counter()
    Q_emb = e5.encode(q_texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    D_full = e5.encode(d_full_texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    D_resp = e5.encode(d_resp_texts, batch_size=64, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    t_enc = time.perf_counter() - t_enc0

    # Exact dot-product scores (float32)
    t_q0 = time.perf_counter()
    S_full_f32 = Q_emb @ D_full.T  # (32, N)
    S_resp_f32 = Q_emb @ D_resp.T
    t_dot_ms = (time.perf_counter() - t_q0) * 1000.0 / max(1, len(queries))

    # Quantization benchmark: Float16 & Int8 symmetric per-row
    D_f16 = D_full.astype(np.float16).astype(np.float32)
    S_full_f16 = Q_emb @ D_f16.T

    scales = np.max(np.abs(D_full), axis=1, keepdims=True)
    scales = np.where(scales < 1e-8, 1.0, scales)
    D_i8 = np.clip(np.round((D_full / scales) * 127.0), -127, 127).astype(np.int8)
    D_i8_rec = (D_i8.astype(np.float32) / 127.0) * scales.astype(np.float16).astype(np.float32)
    norms = np.linalg.norm(D_i8_rec, axis=1, keepdims=True)
    D_i8_rec = D_i8_rec / np.where(norms < 1e-8, 1.0, norms)
    S_full_i8 = Q_emb @ D_i8_rec.T

    # Measure Top-20 overlap and score MAE vs Float32 reference
    f16_overlaps, i8_overlaps = [], []
    for qi in range(len(queries)):
        top20_f32 = set(np.argsort(-S_full_f32[qi])[:20].tolist())
        top20_f16 = set(np.argsort(-S_full_f16[qi])[:20].tolist())
        top20_i8 = set(np.argsort(-S_full_i8[qi])[:20].tolist())
        f16_overlaps.append(len(top20_f32 & top20_f16) / 20.0)
        i8_overlaps.append(len(top20_f32 & top20_i8) / 20.0)

    quant_bench = {
        "n_docs": int(D_full.shape[0]),
        "dim": int(D_full.shape[1]),
        "float32_mb": round(D_full.nbytes / (1024 * 1024), 2),
        "float16_mb": round(D_full.astype(np.float16).nbytes / (1024 * 1024), 2),
        "int8_mb": round((D_i8.nbytes + scales.astype(np.float16).nbytes) / (1024 * 1024), 2),
        "float16_top20_overlap": round(float(np.mean(f16_overlaps)), 4),
        "int8_top20_overlap": round(float(np.mean(i8_overlaps)), 4),
        "float16_score_mae": round(float(np.mean(np.abs(S_full_f32 - S_full_f16))), 6),
        "int8_score_mae": round(float(np.mean(np.abs(S_full_f32 - S_full_i8))), 6),
        "exact_dot_ms_per_query": round(t_dot_ms, 3),
    }

    # Build top-50 dense lists per query for both full and resp representations
    dense_full_top50: dict[str, list[list]] = {}
    dense_resp_top50: dict[str, list[list]] = {}
    dense_i8_top50: dict[str, list[list]] = {}
    rerank_pairs: list[tuple[str, str]] = []
    rerank_meta: list[tuple[str, int]] = []

    for qi, q in enumerate(queries):
        qid = str(q["id"])
        top50_f = np.argsort(-S_full_f32[qi])[:50]
        top50_r = np.argsort(-S_resp_f32[qi])[:50]
        top50_i8 = np.argsort(-S_full_i8[qi])[:50]
        dense_full_top50[qid] = [[int(idx), round(float(S_full_f32[qi, idx]), 4)] for idx in top50_f]
        dense_resp_top50[qid] = [[int(idx), round(float(S_resp_f32[qi, idx]), 4)] for idx in top50_r]
        dense_i8_top50[qid] = [[int(idx), round(float(S_full_i8[qi, idx]), 4)] for idx in top50_i8]

        # Union of top-15 dense + top-15 BM25F candidates (capped at 25) for cross-encoder reranking
        bm_cands = [int(i) for i in rerank_cands.get(qid, [])[:15]]
        union_cands = list(dict.fromkeys([int(i) for i in top50_f[:15]] + bm_cands))[:25]
        for d_idx in union_cands:
            rerank_pairs.append((str(q["query"]), str(docs[d_idx]["text_clean"])[:900]))
            rerank_meta.append((qid, d_idx))

    # Cross-Encoder Reranking (`BAAI/bge-reranker-v2-m3`)
    t_rr0 = time.perf_counter()
    reranker = CrossEncoder(RERANKER_MODEL, device="cuda", max_length=512)
    rr_scores = reranker.predict(rerank_pairs, batch_size=32, show_progress_bar=False)
    t_rr = time.perf_counter() - t_rr0

    rerank_out: dict[str, list[list]] = {}
    for (qid, d_idx), sc in zip(rerank_meta, rr_scores):
        rerank_out.setdefault(qid, []).append([int(d_idx), round(float(sc), 4)])
    for qid in rerank_out:
        rerank_out[qid].sort(key=lambda x: -x[1])

    total_gpu_sec = time.perf_counter() - t0
    est_usd = (total_gpu_sec / 3600.0) * L4_USD_PER_HOUR

    return json.dumps({
        "e5_model": E5_MODEL,
        "reranker_model": RERANKER_MODEL,
        "gpu": "L4",
        "n_queries": len(queries),
        "n_docs": len(docs),
        "n_rerank_pairs": len(rerank_pairs),
        "timings_seconds": {
            "e5_load": round(t_e5_load, 2),
            "e5_encode_full_and_resp": round(t_enc, 2),
            "reranker_load_and_score": round(t_rr, 2),
            "total_gpu_seconds": round(total_gpu_sec, 2),
        },
        "estimated_cost_usd": round(est_usd, 5),
        "quantization": quant_bench,
        "dense_full_top50": dense_full_top50,
        "dense_resp_top50": dense_resp_top50,
        "dense_i8_top50": dense_i8_top50,
        "rerank_top25": rerank_out,
    }, ensure_ascii=False)


@app.local_entrypoint()
def main(
    input_path: str = "tmp/sprint314_eval/modal_retrieval_input.json",
    output_path: str = "tmp/sprint314_eval/modal_retrieval_results.json",
) -> None:
    payload = json.loads(Path(input_path).read_text(encoding="utf-8"))
    raw_json = run_retrieval_gpu.remote(payload)
    res = json.loads(raw_json)
    Path(output_path).write_text(
        json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    summary = {k: v for k, v in res.items() if not k.endswith("top50") and not k.endswith("top25")}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
