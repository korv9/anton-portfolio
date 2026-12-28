"""Sprint 3.14.6 — Dedicated `intfloat/multilingual-e5-small` Float32 vs Float16 vs Int8 Benchmark (Modal L4).

Verifies Section 10 directly without assuming E5-base quantization results transfer to E5-small (384-dim).
Isolated Modal app `jobbricks-e5small-quant` (~25s GPU => ~$0.005, << $5 budget).
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import modal

MODEL_ID = "intfloat/multilingual-e5-small"
L4_USD_PER_HOUR = 0.80
app = modal.App("jobbricks-e5small-quant")

image = (
    modal.Image.debian_slim(python_version="3.11")
    .pip_install("torch==2.5.1", "sentence-transformers==3.3.1", "numpy==1.26.4")
)


@app.function(image=image, gpu="L4", timeout=300)
def bench_e5_small(payload: dict) -> str:
    import numpy as np
    from sentence_transformers import SentenceTransformer

    t0 = time.perf_counter()
    st = SentenceTransformer(MODEL_ID, revision="c007d7ef6fd86656326059b28395a7a03a7c5846", device="cuda", trust_remote_code=False)
    t_load = time.perf_counter() - t0

    docs = payload["docs"]
    queries = payload["queries"]
    q_txts = [f"query: {q['query']}" for q in queries]
    d_txts = [f"passage: {d['text_clean']}" for d in docs]

    # Measure token truncation rate (> 512 tokens)
    tok = st.tokenizer
    tok_lens = [len(tok.encode(t, truncation=False)) for t in d_txts]
    trunc_count = sum(1 for l in tok_lens if l > 512)

    t_e0 = time.perf_counter()
    Q = st.encode(q_txts, batch_size=32, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    D = st.encode(d_txts, batch_size=64, normalize_embeddings=True, show_progress_bar=False).astype(np.float32)
    t_enc = time.perf_counter() - t_e0

    t_d0 = time.perf_counter()
    S_f32 = Q @ D.T
    dot_ms = (time.perf_counter() - t_d0) * 1000.0 / max(1, len(queries))

    D_f16 = D.astype(np.float16).astype(np.float32)
    S_f16 = Q @ D_f16.T

    scales = np.max(np.abs(D), axis=1, keepdims=True)
    scales = np.where(scales < 1e-8, 1.0, scales)
    D_i8 = np.clip(np.round((D / scales) * 127.0), -127, 127).astype(np.int8)
    D_i8_rec = (D_i8.astype(np.float32) / 127.0) * scales.astype(np.float16).astype(np.float32)
    norms = np.linalg.norm(D_i8_rec, axis=1, keepdims=True)
    D_i8_rec = D_i8_rec / np.where(norms < 1e-8, 1.0, norms)
    S_i8 = Q @ D_i8_rec.T

    ov10_f16, ov20_f16, ov10_i8, ov20_i8 = [], [], [], []
    for qi in range(len(queries)):
        t10 = set(np.argsort(-S_f32[qi])[:10].tolist())
        t20 = set(np.argsort(-S_f32[qi])[:20].tolist())
        ov10_f16.append(len(t10 & set(np.argsort(-S_f16[qi])[:10].tolist())) / 10.0)
        ov20_f16.append(len(t20 & set(np.argsort(-S_f16[qi])[:20].tolist())) / 20.0)
        ov10_i8.append(len(t10 & set(np.argsort(-S_i8[qi])[:10].tolist())) / 10.0)
        ov20_i8.append(len(t20 & set(np.argsort(-S_i8[qi])[:20].tolist())) / 20.0)

    total_s = time.perf_counter() - t0
    return json.dumps({
        "model_id": MODEL_ID,
        "gpu": "L4",
        "n_docs": int(D.shape[0]),
        "dim": int(D.shape[1]),
        "docs_exceeding_512_tokens": trunc_count,
        "truncation_pct": round(100.0 * trunc_count / max(1, len(d_txts)), 2),
        "p95_token_len": int(np.percentile(tok_lens, 95)),
        "load_s": round(t_load, 2),
        "encode_s": round(t_enc, 2),
        "total_gpu_s": round(total_s, 2),
        "estimated_cost_usd": round((total_s / 3600.0) * L4_USD_PER_HOUR, 5),
        "exact_dot_ms_per_query": round(dot_ms, 3),
        "float32_mb": round(D.nbytes / (1024 * 1024), 2),
        "float16_mb": round(D.astype(np.float16).nbytes / (1024 * 1024), 2),
        "int8_mb": round((D_i8.nbytes + scales.astype(np.float16).nbytes) / (1024 * 1024), 2),
        "float16_top10_overlap": round(float(np.mean(ov10_f16)), 4),
        "float16_top20_overlap": round(float(np.mean(ov20_f16)), 4),
        "int8_top10_overlap": round(float(np.mean(ov10_i8)), 4),
        "int8_top20_overlap": round(float(np.mean(ov20_i8)), 4),
        "int8_score_mae": round(float(np.mean(np.abs(S_f32 - S_i8))), 6),
    }, ensure_ascii=False)


@app.local_entrypoint()
def main() -> None:
    eval_dir = Path("tmp/sprint314_eval")
    payload = json.loads((eval_dir / "modal_retrieval_input.json").read_text(encoding="utf-8"))
    raw = bench_e5_small.remote({"docs": payload["docs"], "queries": payload["queries"]})
    res = json.loads(raw)
    (eval_dir / "e5_small_quant_results.json").write_text(
        json.dumps(res, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(res, indent=2, ensure_ascii=False))
