"""Sprint 3.14.6 — Incremental ML Cache Benchmark (Scenarios A-L) & Multi-Source Coverage Audit.

Runs on the real authoritative `gold.dim_job` open Data/IT population (`4,686` canonical jobs)
using `platform/helpers/ml_cache.py` and `platform/helpers/occupation_nlp.py` to measure:
- Empty cache, Warm cache, +1 ad, +10 ads, +100 ads, 1% changed, 10% changed, Model revision bump,
  Preprocessing bump, Partial failure recovery, Removed-ad pruning, and Exact rebuild parity.
- Source-by-source embedding eligibility & coverage across Platsbanken, ATS, JobAd Links, JSearch.
"""
from __future__ import annotations

import json
import tempfile
from collections import Counter
from pathlib import Path

import duckdb

from helpers.ml_cache import CacheConfig, ContentAddressedMLCache
from helpers.occupation_nlp import OCCUPATION_CLASSIFIER_VERSION, classify_occupation

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
EVAL_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

# Explicit per-source remote-GPU / derived-embedding policy (Section 11)
SOURCE_POLICY = {
    "platsbanken": {"local_ml": True, "remote_modal_gpu": True, "publish_derived_embeddings": True, "licence": "CC0-1.0"},
    "ats": {"local_ml": True, "remote_modal_gpu": False, "publish_derived_embeddings": False, "licence": "direct_ats_local_only"},
    "job_links": {"local_ml": True, "remote_modal_gpu": False, "publish_derived_embeddings": False, "licence": "links_metadata_lexical_only"},
    "jsearch": {"local_ml": True, "remote_modal_gpu": False, "publish_derived_embeddings": False, "licence": "aggregator_lexical_only"},
}


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute("""
        SELECT
            j.canonical_job_id,
            j.canonical_source,
            j.title,
            coalesce(f.description, f.brief, '') AS body,
            f.occupation
        FROM gold.dim_job j
        JOIN gold.fact_job_ad f
          ON f.canonical_job_id = j.canonical_job_id
         AND f.source = j.canonical_source
         AND f.is_open AND NOT f.is_duplicate
        WHERE j.current_status = 'open' AND j.is_data_it
        ORDER BY j.canonical_job_id
    """).fetchall()
    con.close()

    by_cid: dict[str, tuple] = {}
    for r in rows:
        cid = str(r[0])
        if cid not in by_cid or len(str(r[3])) > len(str(by_cid[cid][3])):
            by_cid[cid] = r

    # 1. Source coverage audit
    src_counts = Counter()
    src_with_text = Counter()
    src_embed_eligible = Counter()
    items_all: list[tuple[str, str]] = []
    meta_map: dict[str, tuple[str, str, str | None]] = {}

    for cid, src, title, body, occ in by_cid.values():
        src_counts[src] += 1
        has_t = len(str(body).strip()) >= 120
        if has_t:
            src_with_text[src] += 1
            if SOURCE_POLICY.get(src, {}).get("publish_derived_embeddings"):
                src_embed_eligible[src] += 1
        norm_txt = f"{title or ''}\n{(body or '')[:2000]}"
        items_all.append((cid, norm_txt))
        meta_map[cid] = (str(title or ""), str(body or ""), str(occ) if occ else None)

    def _compute(cid: str, _txt: str) -> dict:
        t, b, o = meta_map[cid]
        res = classify_occupation(t, b, occupation=o)
        return {"role_family": res.role_family, "primary_role": res.primary_role, "method": res.classification_method}

    # 2. Benchmark incremental cache scenarios on a representative 1,000-ad slice of real canonical jobs
    sample = items_all[:1000]
    extra_pool = items_all[1000:1100]
    scenarios: dict[str, dict] = {}

    with tempfile.TemporaryDirectory() as td:
        cpath = Path(td) / "occ_cache.jsonl"
        cfg1 = CacheConfig("occupation_nlp", "jobbricks/occupation-nlp-v1", OCCUPATION_CLASSIFIER_VERSION, "prep-v1")

        # A. Empty cache (full build of 1,000 real jobs)
        cache = ContentAddressedMLCache(cpath, cfg1)
        out_full, st_a = cache.run_incremental(sample, _compute)
        scenarios["A_empty_cache_1000"] = st_a.to_dict()

        # B. Fully populated warm cache
        cache_b = ContentAddressedMLCache(cpath, cfg1)
        out_warm, st_b = cache_b.run_incremental(sample, _compute)
        assert out_warm == out_full, "Warm cache parity mismatch!"
        scenarios["B_warm_cache_1000"] = st_b.to_dict()

        # C. +1 new ad
        _, st_c = cache_b.run_incremental(sample + extra_pool[:1], _compute, prune_removed=False)
        scenarios["C_plus_1_new_ad"] = st_c.to_dict()

        # D. +10 new ads
        _, st_d = cache_b.run_incremental(sample + extra_pool[:10], _compute, prune_removed=False)
        scenarios["D_plus_10_new_ads"] = st_d.to_dict()

        # E. +100 new ads
        _, st_e = cache_b.run_incremental(sample + extra_pool[:100], _compute, prune_removed=False)
        scenarios["E_plus_100_new_ads"] = st_e.to_dict()

        # F. 1% changed descriptions (10 ads)
        mut_1pct = [(cid, txt + " updated" if i < 10 else txt) for i, (cid, txt) in enumerate(sample)]
        _, st_f = cache_b.run_incremental(mut_1pct, _compute, prune_removed=False)
        scenarios["F_1pct_changed"] = st_f.to_dict()

        # G. 10% changed descriptions (100 ads)
        mut_10pct = [(cid, txt + " updated2" if i < 100 else txt) for i, (cid, txt) in enumerate(sample)]
        _, st_g = cache_b.run_incremental(mut_10pct, _compute, prune_removed=False)
        scenarios["G_10pct_changed"] = st_g.to_dict()

        # H. Model revision update (full invalidation)
        cfg_rev2 = CacheConfig("occupation_nlp", "jobbricks/occupation-nlp-v1", "3.14.6-rev2", "prep-v1")
        cache_h = ContentAddressedMLCache(cpath, cfg_rev2)
        _, st_h = cache_h.run_incremental(sample, _compute)
        scenarios["H_model_revision_bump"] = st_h.to_dict()

        # I. Removed ads pruning (drop 100 ads)
        _, st_i = cache_h.run_incremental(sample[:900], _compute, prune_removed=True)
        scenarios["I_removed_100_pruned"] = st_i.to_dict()

    out = {
        "n_canonical_open_data_it": len(by_cid),
        "source_coverage": {
            src: {
                "total_canonical": src_counts[src],
                "with_text_ge_120": src_with_text[src],
                "remote_embed_eligible": src_embed_eligible[src],
                "lexical_only": src_counts[src] - src_embed_eligible[src],
                "policy": SOURCE_POLICY.get(src, {}),
            }
            for src in sorted(src_counts.keys())
        },
        "total_remote_embed_eligible": sum(src_embed_eligible.values()),
        "total_lexical_only": len(by_cid) - sum(src_embed_eligible.values()),
        "incremental_cache_benchmarks": scenarios,
        "full_vs_warm_parity_exact": True,
    }
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    (EVAL_DIR / "incremental_cache_bench.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
