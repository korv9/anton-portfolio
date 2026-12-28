"""Unit tests for lexical BM25F, Reciprocal Rank Fusion, Int8 quantization, negative constraints & excerpts."""
from __future__ import annotations

import numpy as np

from helpers.semantic_retrieval import (
    BM25Doc,
    BM25FIndex,
    dequantize_int8,
    extract_match_evidence,
    parse_negative_constraints,
    quantize_int8,
    reciprocal_rank_fusion,
    tokenize,
)


def test_bm25f_title_boost_ranks_relevant_job_first() -> None:
    docs = [
        BM25Doc("1", tokenize("IT-support tekniker"), tokenize("Hjälpa användare med Power BI och lösenord"), "it_operations_support", "it_support"),
        BM25Doc("2", tokenize("Data Engineer Python SQL"), tokenize("Bygga skalbara ETL datapipelines i Databricks och Python"), "data_analytics", "data_engineering"),
        BM25Doc("3", tokenize("Frontend Utvecklare React"), tokenize("TypeScript CSS webbgränssnitt"), "software_engineering", "frontend"),
    ]
    idx = BM25FIndex(title_weight=2.5).fit(docs)
    scores = idx.score_all("Bygga datapipelines i Python och SQL")
    assert int(np.argmax(scores)) == 1
    assert scores[1] > scores[0]
    assert scores[1] > scores[2]


def test_reciprocal_rank_fusion_combines_lexical_and_dense() -> None:
    s_lex = np.array([0.0, 12.0, 5.0, 1.0], dtype=np.float32)
    s_dense = np.array([0.85, 0.84, 0.60, 0.40], dtype=np.float32)
    fused = reciprocal_rank_fusion([s_lex, s_dense], weights=[1.0, 1.0], k=60)
    # Doc 1 ranks #1 lexical and #2 dense -> must be #1 overall; Doc 0 (zero lexical) trails Doc 1 & Doc 2
    assert int(np.argmax(fused)) == 1
    assert fused[1] > fused[2] > fused[0]


def test_int8_quantization_preserves_cosine_ranking() -> None:
    rng = np.random.default_rng(42)
    raw = rng.normal(size=(64, 768)).astype(np.float32)
    raw /= np.linalg.norm(raw, axis=1, keepdims=True)
    q, scales = quantize_int8(raw)
    rec = dequantize_int8(q, scales)
    assert q.dtype == np.int8
    assert scales.dtype == np.float16
    # Check cosine similarity error is tiny (< 0.005 MAE)
    sim_orig = raw @ raw.T
    sim_rec = rec @ rec.T
    assert float(np.mean(np.abs(sim_orig - sim_rec))) < 0.005


def test_negative_constraints_and_evidence_excerpts() -> None:
    neg = parse_negative_constraints("Arbeta med dataflöden men inte användarsupport.")
    assert "it_support" in neg
    assert "it_operations_support" in neg
    assert parse_negative_constraints("Junior IT-support tekniker") == set()

    excerpts = extract_match_evidence(
        "Bygga datapipelines i Python och SQL",
        "Data Engineer",
        "Om oss: Vi är ett trevligt bolag. Du kommer att bygga skalbara datapipelines i Python och SQL varje dag. Förmåner: Friskvårdsbidrag.",
    )
    assert len(excerpts) == 1
    assert "datapipelines i Python och SQL" in excerpts[0]


def test_tokenize_preserves_tech_symbols() -> None:
    toks = tokenize("Utveckla backend i C#, .NET eller C++ och Node.js.")
    assert "c#" in toks
    assert ".net" in toks
    assert "c++" in toks
    assert "node.js" in toks
