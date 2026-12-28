"""Sprint 3.14 Modal L4 GPU experiment: Zero-Shot Multilingual NLI (mDeBERTa-v3-base-mnli-xnli, MIT)
and Multilingual Cross-Encoder Reranking (BAAI/bge-reranker-v2-m3, Apache 2.0) on redacted
CC0 Platsbanken test advertisements.

Separate Modal app `jobbricks-early-career-bench` (zero interference with htr-tables).
Budget cap: strictly < $0.50 on L4 (~2-3 minutes total runtime at $0.80/hr = ~$0.04).
"""
from __future__ import annotations

import json
from pathlib import Path
import time
import modal

APP_NAME = "jobbricks-early-career-bench"
L4_USD_PER_HOUR = 0.80  # Published Modal L4 list price

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install(
        "torch==2.5.1",
        "transformers==4.48.3",
        "sentencepiece==0.2.0",
        "protobuf==5.29.3",
        "accelerate==1.3.0",
    )
)

app = modal.App(APP_NAME, image=image)

NLI_MODEL = "MoritzLaurer/mDeBERTa-v3-base-mnli-xnli"  # MIT license
RERANKER_MODEL = "BAAI/bge-reranker-v2-m3"  # Apache 2.0 license

HYPOTHESES = {
    "accessible_profile_b": "A candidate with relevant education and 6-12 months of internship experience could reasonably satisfy the stated experience requirements.",
    "requires_several_years": "The employer explicitly requires several years of professional work experience.",
    "receives_mentorship": "The candidate will receive mentorship or structured guidance from experienced colleagues.",
    "provides_mentorship": "The candidate is expected to mentor or coach other employees.",
}

RERANK_QUERY = (
    "Early-career Data or IT role suitable for a candidate with relevant education and 6-12 months of internship "
    "or practical experience, offering mentorship, learning opportunities, or flexible experience requirements "
    "without requiring 3+ years of professional experience or senior leadership."
)


@app.function(gpu="L4", timeout=600)
def run_gpu_benchmark(records: list[dict]) -> dict:
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    t0 = time.perf_counter()
    device = "cuda" if torch.cuda.is_available() else "cpu"

    # 1. Zero-shot NLI (mDeBERTa-v3-base-mnli-xnli)
    t_nli0 = time.perf_counter()
    nli_tok = AutoTokenizer.from_pretrained(NLI_MODEL)
    nli_mod = AutoModelForSequenceClassification.from_pretrained(NLI_MODEL).to(device).eval()
    label2id = {k.lower(): v for k, v in nli_mod.config.label2id.items()}
    ent_idx = label2id.get("entailment", 0)
    con_idx = label2id.get("contradiction", 2)

    nli_out: list[dict] = []
    with torch.no_grad():
        for rec in records:
            premise = f"{rec['title']}\n\n{rec['text_redacted'][:1500]}"
            row_scores = {}
            pairs_a = [premise] * len(HYPOTHESES)
            pairs_b = list(HYPOTHESES.values())
            enc = nli_tok(pairs_a, pairs_b, padding=True, truncation=True, max_length=512, return_tensors="pt").to(device)
            probs = torch.softmax(nli_mod(**enc).logits, dim=-1).cpu().tolist()
            for (h_key, _), pr in zip(HYPOTHESES.items(), probs):
                row_scores[h_key] = {
                    "entail": round(pr[ent_idx], 4),
                    "contra": round(pr[con_idx], 4),
                }
            nli_out.append({"canonical_job_id": rec["canonical_job_id"], "nli": row_scores})
    nli_sec = round(time.perf_counter() - t_nli0, 2)
    del nli_mod, nli_tok
    torch.cuda.empty_cache()

    # 2. Multilingual Cross-Encoder Reranker (BAAI/bge-reranker-v2-m3)
    # Compare full_text vs extracted_evidence representations
    t_rr0 = time.perf_counter()
    rr_tok = AutoTokenizer.from_pretrained(RERANKER_MODEL)
    rr_mod = AutoModelForSequenceClassification.from_pretrained(RERANKER_MODEL).to(device).eval()

    full_scores: list[float] = []
    ev_scores: list[float] = []
    batch_size = 16
    with torch.no_grad():
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            full_texts = [f"{r['title']}\n\n{r['text_redacted'][:1800]}" for r in batch]
            enc_f = rr_tok([RERANK_QUERY] * len(batch), full_texts, padding=True, truncation=True, max_length=512, return_tensors="pt").to(device)
            full_scores.extend(rr_mod(**enc_f).logits.squeeze(-1).cpu().tolist())

            ev_texts = [f"{r['title']}\n{r.get('evidence_text') or r['text_redacted'][:400]}" for r in batch]
            enc_e = rr_tok([RERANK_QUERY] * len(batch), ev_texts, padding=True, truncation=True, max_length=512, return_tensors="pt").to(device)
            ev_scores.extend(rr_mod(**enc_e).logits.squeeze(-1).cpu().tolist())
    rr_sec = round(time.perf_counter() - t_rr0, 2)

    total_sec = round(time.perf_counter() - t0, 2)
    est_usd = round((total_sec / 3600.0) * L4_USD_PER_HOUR, 4)

    return {
        "n_records": len(records),
        "device": device,
        "nli_model": NLI_MODEL,
        "reranker_model": RERANKER_MODEL,
        "nli_seconds": nli_sec,
        "reranker_seconds": rr_sec,
        "total_gpu_seconds": total_sec,
        "estimated_cost_usd": est_usd,
        "predictions": [
            {
                "canonical_job_id": records[i]["canonical_job_id"],
                "nli": nli_out[i]["nli"],
                "reranker_full": round(float(full_scores[i]), 4),
                "reranker_evidence": round(float(ev_scores[i]), 4),
            }
            for i in range(len(records))
        ],
    }


@app.local_entrypoint()
def main(
    input_json: str = "tmp/sprint314_eval/test_set.json",
    output_json: str = "tmp/sprint314_eval/modal_gpu_preds.json",
) -> None:
    in_path = Path(input_json)
    all_recs = json.loads(in_path.read_text(encoding="utf-8"))
    # Licence & provenance boundary: send ONLY redacted Platsbanken (CC0) ads to external GPU compute.
    import re
    _email_re = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
    cc0_recs = [
        {
            "canonical_job_id": r["canonical_job_id"],
            "title": r["title"],
            "text_redacted": _email_re.sub("[redacted]", r["text_redacted"]),
            "evidence_text": _email_re.sub("[redacted]", r.get("evidence_text") or ""),
        }
        for r in all_recs
        if r.get("source") == "platsbanken"
    ]
    print(f"Dispatching {len(cc0_recs)} redacted CC0 Platsbanken test ads to Modal L4 ({APP_NAME})...")
    result = run_gpu_benchmark.remote(cc0_recs)
    Path(output_json).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(
        f"Modal L4 complete: n={result['n_records']}, total_gpu_s={result['total_gpu_seconds']}s, "
        f"est_cost=${result['estimated_cost_usd']}"
    )
