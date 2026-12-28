"""Sprint 3.14.4 — Prepare CC0 Retrieval Payload & Run Lexical Baselines (Title Match, TF-IDF, BM25, BM25F).

Reuses the exact redacted CC0 Platsbanken canonical corpus (`n = 2,741` from `modal_discovery_input.json`)
so zero extra PII-redaction or DB-drift occurs. Outputs:
- `tmp/sprint314_eval/modal_retrieval_input.json` (for Modal L4 E5 + BGE-reranker-v2-m3 + Int8 quantisation)
- `tmp/sprint314_eval/lexical_retrieval_top50.json` (Title match, TF-IDF cosine, BM25, BM25F scores & latency)
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer

from helpers.semantic_retrieval import BM25Doc, BM25FIndex, tokenize
from silver.job_assistant.build_discovery_payload import extract_responsibilities_and_skills
from silver.job_assistant.retrieval_queries import QUERIES_32

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"


def main() -> None:
    inp = json.loads((EVAL_DIR / "modal_discovery_input.json").read_text(encoding="utf-8"))
    corpus = inp["corpus"]

    # Build lightweight docs list with clean text + responsibility-focused text
    docs = []
    bm25_docs_plain = []
    bm25_docs_field = []
    tfidf_texts = []

    for item in corpus:
        title = str(item["title_safe"])
        text_clean = str(item["text_clean"])
        text_resp = extract_responsibilities_and_skills(title, text_clean)
        docs.append({
            "canonical_job_id": item["canonical_job_id"],
            "title": title,
            "employer": item["employer_safe"],
            "location": item["location_safe"],
            "role_family": item["role_family"],
            "primary_role": item["primary_role"],
            "experience_level": item["experience_level"],
            "text_clean": text_clean[:1200],
            "text_resp": text_resp[:1000],
        })
        t_tok = tokenize(title)
        b_tok = tokenize(text_clean)
        bm25_docs_plain.append(BM25Doc(item["canonical_job_id"], [], t_tok + b_tok, item["role_family"], item["primary_role"]))
        bm25_docs_field.append(BM25Doc(item["canonical_job_id"], t_tok, b_tok, item["role_family"], item["primary_role"]))
        tfidf_texts.append(f"{title} {title} {text_clean[:1200]}")

    # Fit lexical baselines
    bm25_plain = BM25FIndex(title_weight=1.0).fit(bm25_docs_plain)
    bm25f = BM25FIndex(title_weight=2.5).fit(bm25_docs_field)

    vec = TfidfVectorizer(ngram_range=(1, 2), max_features=20000, min_df=2, sublinear_tf=True)
    X_tfidf = vec.fit_transform(tfidf_texts)

    title_top50: dict[str, list[list]] = {}
    tfidf_top50: dict[str, list[list]] = {}
    bm25_top50: dict[str, list[list]] = {}
    bm25f_top50: dict[str, list[list]] = {}
    rerank_candidates: dict[str, list[int]] = {}

    t_bm0 = time.perf_counter()
    for q in QUERIES_32:
        qid = str(q["id"])
        q_str = str(q["query"])
        q_toks = set(tokenize(q_str))

        # A. Normalised title keyword overlap (existing simple search proxy)
        s_title = np.array([
            len(q_toks & set(d.title_tokens)) / max(1, len(q_toks))
            for d in bm25_docs_field
        ], dtype=np.float32)

        # B. TF-IDF cosine
        qv = vec.transform([q_str])
        s_tfidf = np.asarray((X_tfidf @ qv.T).toarray()).ravel().astype(np.float32)

        # C. BM25 (flat) & D. BM25F (field-weighted)
        s_bm25 = bm25_plain.score_all(q_str)
        s_bm25f = bm25f.score_all(q_str)

        def _top50(arr: np.ndarray) -> list[list]:
            order = np.argsort(-arr)[:50]
            return [[int(i), round(float(arr[i]), 4)] for i in order if arr[i] > 0]

        title_top50[qid] = _top50(s_title)
        tfidf_top50[qid] = _top50(s_tfidf)
        bm25_top50[qid] = _top50(s_bm25)
        bm25f_top50[qid] = _top50(s_bm25f)
        rerank_candidates[qid] = [int(i) for i in np.argsort(-s_bm25f)[:20]]

    bm25f_ms = (time.perf_counter() - t_bm0) * 1000.0 / len(QUERIES_32)

    (EVAL_DIR / "lexical_retrieval_top50.json").write_text(
        json.dumps({
            "n_queries": len(QUERIES_32),
            "n_docs": len(docs),
            "avg_lexical_ms_per_query": round(bm25f_ms, 2),
            "title_top50": title_top50,
            "tfidf_top50": tfidf_top50,
            "bm25_top50": bm25_top50,
            "bm25f_top50": bm25f_top50,
        }, ensure_ascii=False),
        encoding="utf-8",
        newline="\n",
    )

    modal_in = {
        "queries": QUERIES_32,
        "docs": docs,
        "rerank_candidates": rerank_candidates,
    }
    p_in = EVAL_DIR / "modal_retrieval_input.json"
    p_in.write_text(json.dumps(modal_in, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(json.dumps({
        "n_queries": len(QUERIES_32),
        "n_docs": len(docs),
        "avg_lexical_ms_per_query": round(bm25f_ms, 2),
        "modal_input_mb": round(p_in.stat().st_size / (1024 * 1024), 2),
    }, indent=2))


if __name__ == "__main__":
    main()
