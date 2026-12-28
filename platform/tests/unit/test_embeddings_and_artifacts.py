"""Tests for E5-small artifact contract, persistent cache store, and Python<->TS BM25F parity."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

import numpy as np
import pytest

from helpers.ml_cache import (
    CacheConfig,
    ContentAddressedMLCache,
    LocalFileCacheStore,
    load_run_telemetry,
    write_run_telemetry,
)
from helpers.model_registry import assert_model_allowed
from helpers.search_artifact import (
    load_search_artifact,
    pack_int8_binary,
    rollback_search_artifact,
    unpack_int8_binary,
    validate_search_artifact,
    write_search_artifact,
)
from helpers.semantic_retrieval import (
    BM25Doc,
    BM25FIndex,
    parse_negative_constraints,
    quantize_int8,
    tokenize,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
FIXTURE_PATH = REPO_ROOT / "platform" / "tests" / "fixtures" / "bm25f_parity_fixture.json"


def test_model_registry_guards_block_rejected_models() -> None:
    entry = assert_model_allowed("intfloat/multilingual-e5-small")
    assert entry.trust_remote_code is False
    with pytest.raises(ValueError):
        assert_model_allowed("qilun-ai/job-level-classifier")
    with pytest.raises(ValueError):
        assert_model_allowed("BAAI/bge-reranker-v2-m3")
    with pytest.raises(KeyError):
        assert_model_allowed("unknown/model-does-not-exist")


def test_search_artifact_write_validate_corrupt_and_rollback(tmp_path: Path) -> None:
    rng = np.random.default_rng(42)
    vecs = rng.normal(size=(5, 384)).astype(np.float32)
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    q1, s1 = quantize_int8(vecs)
    ids1 = [f"job-{i}" for i in range(5)]

    out_dir = tmp_path / "search_release"
    m1 = write_search_artifact(
        out_dir,
        canonical_ids=ids1,
        q_int8=q1,
        scales_f32=s1.astype(np.float32),
        model_id="intfloat/multilingual-e5-small",
        model_revision="rev-1",
        preprocessing_version="e5-passage-v1",
        release_id="rel-1",
        catalog_version="cat-1",
    )
    rep = validate_search_artifact(
        out_dir,
        expected_model_id="intfloat/multilingual-e5-small",
        expected_revision="rev-1",
        expected_dim=384,
        active_catalog_ids=set(ids1),
    )
    assert rep.compatible is True
    assert rep.errors == []
    assert rep.document_count == 5

    # Incompatible revision must be rejected
    bad_rev = validate_search_artifact(out_dir, expected_revision="rev-2")
    assert bad_rev.compatible is False
    assert any("Revision mismatch" in e for e in bad_rev.errors)

    # Write v2 (preserves v1 as last-known-good)
    q2, s2 = quantize_int8(vecs[:3])
    m2 = write_search_artifact(
        out_dir,
        canonical_ids=ids1[:3],
        q_int8=q2,
        scales_f32=s2.astype(np.float32),
        model_id="intfloat/multilingual-e5-small",
        model_revision="rev-2",
        preprocessing_version="e5-passage-v1",
        release_id="rel-2",
        catalog_version="cat-2",
    )
    assert m2["release_id"] == "rel-2"

    # Corrupt binary -> validation must fail
    bin_path = out_dir / "search-vectors-int8.bin"
    raw = bytearray(bin_path.read_bytes())
    raw[0] ^= 0xFF
    bin_path.write_bytes(bytes(raw))
    corrupt_rep = validate_search_artifact(out_dir)
    assert corrupt_rep.compatible is False
    assert any("checksum" in e.lower() for e in corrupt_rep.errors)

    # Rollback must restore valid v1
    assert rollback_search_artifact(out_dir) is True
    restored_manifest, restored_ids, _, _ = load_search_artifact(out_dir)
    assert restored_manifest["release_id"] == m1["release_id"]
    assert restored_ids == ids1


def test_pack_unpack_roundtrip() -> None:
    q = np.array([[10, -20, 30, 0], [-127, 127, 1, -1]], dtype=np.int8)
    s = np.array([0.25, 0.5], dtype=np.float32)
    raw = pack_int8_binary(q, s)
    q2, s2 = unpack_int8_binary(raw, 2, 4)
    assert np.array_equal(q, q2)
    assert np.allclose(s, s2)


def test_local_file_cache_store_survives_fresh_cache_dir(tmp_path: Path) -> None:
    store = LocalFileCacheStore(tmp_path / "remote_store")
    cfg = CacheConfig(
        task="test_task",
        model_id="intfloat/multilingual-e5-small",
        model_revision="rev-a",
        preprocessing_version="v1",
        embedding_dim=4,
        quantisation="int8",
    )
    # Process A
    p_a = tmp_path / "proc_a" / "cache.jsonl"
    c_a = ContentAddressedMLCache(p_a, cfg)
    res_a, stats_a = c_a.run_incremental([("id1", "hello world"), ("id2", "python sql")], lambda cid, txt: {"len": len(txt)})
    assert stats_a.cache_misses == 2
    assert store.persist("cache.jsonl", p_a) > 0

    # Process B: completely fresh directory, restores only from store
    p_b = tmp_path / "proc_b" / "cache.jsonl"
    assert store.restore("cache.jsonl", p_b) is True
    c_b = ContentAddressedMLCache(p_b, cfg)
    called = []
    res_b, stats_b = c_b.run_incremental(
        [("id1", "hello world"), ("id2", "python sql")],
        lambda cid, txt: (called.append(cid), {"len": len(txt)})[1],
    )
    assert stats_b.cache_hits == 2
    assert stats_b.cache_misses == 0
    assert called == []
    assert res_a == res_b

    # Telemetry persistence
    t_path = tmp_path / "telemetry.json"
    write_run_telemetry(t_path, task="test_task", model_id=cfg.model_id, model_revision=cfg.model_revision, stats=stats_b)
    loaded = load_run_telemetry(t_path)
    assert loaded is not None
    assert loaded["cache_hits"] == 2


def test_bm25f_python_typescript_exact_parity() -> None:
    """Verify Python `semantic_retrieval.py` and TypeScript `bm25f.ts` produce identical scores & ranks."""
    fix = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    docs = fix["documents"]
    py_results: dict[str, list[list[object]]] = {}

    for q in fix["queries"]:
        neg = parse_negative_constraints(q)
        elig = [d for d in docs if not ("it_support" in neg and d["role_key"] == "it_support")]
        bm = BM25FIndex().fit(
            [
                BM25Doc(
                    doc_id=d["id"],
                    title_tokens=tokenize(d["headline"]),
                    skills_tokens=tokenize(" ".join(d["features"])),
                    occupation_tokens=tokenize(d["occupation"]),
                    employer_tokens=tokenize(d["employer"]),
                    published=d["published"],
                )
                for d in elig
            ]
        )
        scores = bm.score_all(q)
        ranked = sorted(
            [(elig[i]["id"], float(scores[i]), elig[i]["published"]) for i in range(len(elig)) if scores[i] > 0],
            key=lambda x: (-x[1], [-ord(c) for c in x[2]], x[0]),
        )
        py_results[q] = [[r[0], round(r[1], 6)] for r in ranked]

    node_script = (
        "import fs from 'node:fs';"
        "import { rankByBM25F } from './frontend/src/jobs/bm25f.ts';"
        f"const fix = JSON.parse(fs.readFileSync({json.dumps(str(FIXTURE_PATH))}, 'utf8'));"
        "const rows = fix.documents.map((d) => ({"
        "  ad: { id: d.id, headline: d.headline, occupation: d.occupation, employer: d.employer, published: d.published, role: d.role_key },"
        "  features: d.features,"
        "}));"
        "const out = {};"
        "for (const q of fix.queries) {"
        "  out[q] = rankByBM25F(rows, q).map((x) => [x.row.ad.id, Number(x.score.toFixed(6))]);"
        "}"
        "console.log(JSON.stringify(out));"
    )
    ts_out = subprocess.check_output(
        ["node", "--experimental-strip-types", "-e", node_script],
        cwd=str(REPO_ROOT),
        text=True,
    )
    ts_results = json.loads(ts_out)

    for q in fix["queries"]:
        py_r = py_results[q]
        ts_r = ts_results[q]
        assert [x[0] for x in py_r] == [x[0] for x in ts_r], f"Rank order mismatch on query: {q}"
        for (pid, ps), (tid, ts) in zip(py_r, ts_r):
            assert pid == tid
            assert abs(float(ps) - float(ts)) < 1e-4, f"Score mismatch on {q}/{pid}: py={ps} vs ts={ts}"
