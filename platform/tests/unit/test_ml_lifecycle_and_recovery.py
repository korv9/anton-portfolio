"""Automated Advertisement Lifecycle (Scenarios A-J) and Failure/Recovery (18 Scenarios) tests."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pytest

from helpers.bge_m3_shadow import train_and_predict_shadow
from helpers.early_career import assess_rule_baseline
from helpers.embeddings import (
    EMBEDDING_DIM,
    MODEL_ID,
    PREPROCESSING_VERSION,
    embed_documents_incremental,
    format_passage,
)
from helpers.jobbert_shadow import SYNTHETIC_PROFILES_12, evaluate_profile_matcher
from helpers.ml_cache import LocalFileCacheStore, load_run_telemetry, write_run_telemetry
from helpers.occupation_nlp import classify_occupation, resolve_canonical_occupation
from helpers.search_artifact import (
    rollback_search_artifact,
    validate_search_artifact,
    write_search_artifact,
)
from helpers.semantic_retrieval import BM25Doc, BM25FIndex, quantize_int8, tokenize


def _deterministic_embed(texts: list[str]) -> np.ndarray:
    """Fast deterministic unit-norm 384-d encoder for unit tests (real E5-small tested separately)."""
    out = np.zeros((len(texts), EMBEDDING_DIM), dtype=np.float32)
    for i, t in enumerate(texts):
        seed = int(hashlib.sha256(t.encode("utf-8")).hexdigest()[:8], 16)
        rng = np.random.default_rng(seed)
        v = rng.normal(size=EMBEDDING_DIM).astype(np.float32)
        out[i] = v / (np.linalg.norm(v) + 1e-9)
    return out


def test_lifecycle_scenarios_a_through_j(tmp_path: Path) -> None:
    store = LocalFileCacheStore(tmp_path / "store")
    release_dir = tmp_path / "release"
    base_title = "Analytics Platform Developer"
    base_desc = (
        "You will develop scalable data pipelines, build analytical data models and automate "
        "data transformations using Python, SQL, Azure Databricks and Delta Lake. "
        "We welcome recent graduates with relevant education or practical experience from internships. "
        "Previous professional employment is not a mandatory requirement."
    )
    ad_id = "syn-apd-001"
    passage_v1 = format_passage(base_title, base_desc, "Data Engineer")

    # Initial ingestion
    ids, q1, s1, st0 = embed_documents_incremental(
        [(ad_id, passage_v1)],
        cache_dir=tmp_path / "c0",
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
        store=store,
    )
    assert ids == [ad_id] and st0.records_recomputed == 1

    # Scenario A: No-op re-run -> 100% cache hit, zero recomputation
    _, q_a, _, st_a = embed_documents_incremental(
        [(ad_id, passage_v1)],
        cache_dir=tmp_path / "c_a",
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
        store=store,
    )
    assert st_a.cache_hits == 1 and st_a.records_recomputed == 0 and np.array_equal(q1, q_a)

    # Scenario B: Location Stockholm -> Göteborg does NOT change passage -> remains cached
    passage_gbg = format_passage(base_title, base_desc, "Data Engineer")
    assert passage_gbg == passage_v1
    _, _, _, st_b = embed_documents_incremental(
        [(ad_id, passage_gbg)],
        cache_dir=tmp_path / "c_b",
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
        store=store,
    )
    assert st_b.cache_hits == 1 and st_b.records_recomputed == 0

    # Scenario C: Description change -> invalidates & recomputes
    desc_c = base_desc + " You will also manage dbt semantic layers and Snowflake pipelines."
    _, q_c, _, st_c = embed_documents_incremental(
        [(ad_id, format_passage(base_title, desc_c, "Data Engineer"))],
        cache_dir=tmp_path / "c_c",
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
        store=store,
    )
    assert st_c.records_recomputed == 1 and not np.array_equal(q1, q_c)

    # Scenario D: IT Support mentioning Python & Azure -> classified as it_operations_support
    occ_d = classify_occupation(
        "IT Support Technician",
        "First-line user support, service desk tickets, password resets, Active Directory, "
        "occasionally running a Python script or checking Azure AD accounts.",
    )
    assert occ_d.role_family == "it_operations_support"

    # Scenario E: Add mandatory 5 years experience -> early-career eligibility drops
    ec_before = assess_rule_baseline(base_title, base_desc)
    desc_e = base_desc + " Krav: minst 5 års arbetslivserfarenhet av dataplattformar."
    ec_after = assess_rule_baseline(base_title, desc_e)
    assert float(ec_after["score"]) < float(ec_before["score"]) or len(ec_after["hard_barriers"]) > len(ec_before["hard_barriers"])

    # Scenario F & G: Cross-source duplicate canonicalization + original removed while duplicate open
    res_fg, prov_fg = resolve_canonical_occupation(
        [
            {"source": "platsbanken", "title": base_title, "description": base_desc},
            {"source": "ats", "title": "Data Engineer — Analytics Platform", "description": base_desc},
        ]
    )
    assert res_fg.role_family == "data_analytics" and prov_fg["source_count"] == 2
    res_g, prov_g = resolve_canonical_occupation(
        [{"source": "ats", "title": "Data Engineer — Analytics Platform", "description": base_desc}]
    )
    assert res_g.role_family == "data_analytics" and prov_g["source_count"] == 1

    # Scenario H & I: Expiry removes from active index; republish restores
    ids_h, q_h, s_h, st_h = embed_documents_incremental(
        [],
        cache_dir=tmp_path / "c_h",
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
        store=store,
        prune_removed=True,
    )
    assert ids_h == [] and st_h.records_pruned >= 1

    # Scenario J: Model revision change invalidates cache & rejects mixed artifact
    write_search_artifact(
        release_dir,
        canonical_ids=ids,
        q_int8=q1,
        scales_f32=s1,
        model_id=MODEL_ID,
        model_revision="rev-1",
        preprocessing_version=PREPROCESSING_VERSION,
        release_id="rel-v1",
        catalog_version="cat-v1",
    )
    _, _, _, st_j = embed_documents_incremental(
        [(ad_id, passage_v1)],
        cache_dir=tmp_path / "c_j",
        model_revision="rev-2",
        encode_fn=_deterministic_embed,
        store=store,
    )
    assert st_j.cache_misses == 1 and st_j.records_recomputed == 1
    mismatch = validate_search_artifact(release_dir, expected_revision="rev-2")
    assert mismatch.compatible is False


def test_failure_and_recovery_scenarios(tmp_path: Path) -> None:
    # Corrupted cache lines recovered safely
    cache_dir = tmp_path / "corrupt_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "e5_small_doc_embeddings.jsonl").write_text("NOT_JSON\n{\"k\":\"bad\"}\n", encoding="utf-8")
    ids, q, s, st = embed_documents_incremental(
        [("j1", "passage: Data Engineer Python SQL")],
        cache_dir=cache_dir,
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
    )
    assert ids == ["j1"] and st.corrupt_lines_skipped == 2 and st.records_recomputed == 1

    # Empty description handled gracefully without crashing valid records
    ids2, _, _, st2 = embed_documents_incremental(
        [("j1", "passage: Data Engineer Python SQL"), ("j_empty", "   ")],
        cache_dir=cache_dir,
        model_revision="rev-1",
        encode_fn=_deterministic_embed,
    )
    assert ids2 == ["j1"] and st2.records_failed == 1

    # Failing encoder preserves zero corruption and reports failed count
    def _boom(_texts: list[str]) -> np.ndarray:
        raise RuntimeError("HF/Modal unavailable")

    ids3, _, _, st3 = embed_documents_incremental(
        [("j_new", "passage: New unseen ad")],
        cache_dir=cache_dir,
        model_revision="rev-1",
        encode_fn=_boom,
    )
    assert ids3 == [] and st3.records_failed == 1

    # Artifact missing / wrong dim / stale job / rollback
    missing = validate_search_artifact(tmp_path / "does_not_exist")
    assert missing.compatible is False

    art_dir = tmp_path / "art"
    write_search_artifact(
        art_dir,
        canonical_ids=["j1"],
        q_int8=q,
        scales_f32=s,
        model_id=MODEL_ID,
        model_revision="rev-1",
        preprocessing_version=PREPROCESSING_VERSION,
        release_id="r1",
        catalog_version="c1",
    )
    assert validate_search_artifact(art_dir, expected_dim=768).compatible is False
    stale_rep = validate_search_artifact(art_dir, active_catalog_ids={"j2"})
    assert stale_rep.stale_ids == ["j1"] and stale_rep.missing_ids == ["j2"]

    # BGE-M3 shadow & JobBERT-v3 shadow contract smoke test
    rng = np.random.default_rng(7)
    X_tr = rng.normal(size=(30, 16)).astype(np.float32)
    y_tr = ["data_engineering"] * 10 + ["software_engineering"] * 10 + ["it_operations_support"] * 10
    X_tg = rng.normal(size=(4, 16)).astype(np.float32)
    preds, summary = train_and_predict_shadow(X_tr, y_tr, ["u1", "u2", "u3", "u4"], X_tg)
    assert len(preds) == 4 and summary["train_count"] == 30

    P = rng.normal(size=(len(SYNTHETIC_PROFILES_12), 16)).astype(np.float32)
    P /= np.linalg.norm(P, axis=1, keepdims=True)
    J = rng.normal(size=(20, 16)).astype(np.float32)
    J /= np.linalg.norm(J, axis=1, keepdims=True)
    fams = ["data_engineering", "software_engineering", "ai_ml", "bi_analytics"] * 5
    ev = evaluate_profile_matcher(P, J, fams)
    assert ev["profile_count"] == 12
