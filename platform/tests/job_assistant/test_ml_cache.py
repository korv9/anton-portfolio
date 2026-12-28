"""Unit and failure-scenario tests for content-addressed incremental ML caching (Sprint 3.14.6)."""
from __future__ import annotations

from pathlib import Path

from helpers.ml_cache import CacheConfig, ContentAddressedMLCache, make_content_key


def _cfg(rev: str = "rev-1", prep: str = "prep-1") -> CacheConfig:
    return CacheConfig(
        task="occupation_nlp",
        model_id="jobbricks/occupation-nlp-v1",
        model_revision=rev,
        preprocessing_version=prep,
    )


def test_incremental_cache_hits_misses_invalidation_and_pruning(tmp_path: Path) -> None:
    cache_file = tmp_path / "occ_cache.jsonl"
    calls: list[str] = []

    def compute(cid: str, txt: str) -> dict:
        calls.append(cid)
        return {"role": "data_engineering", "len": len(txt)}

    # A. Empty cache -> 3 misses
    c1 = ContentAddressedMLCache(cache_file, _cfg())
    items = [("j1", "Data Engineer Python SQL"), ("j2", "BI Developer Power BI"), ("j3", "Frontend React")]
    out1, st1 = c1.run_incremental(items, compute)
    assert st1.cache_hits == 0 and st1.cache_misses == 3 and st1.records_recomputed == 3
    assert len(out1) == 3

    # B. Warm cache (reload from disk) -> 100% hits, 0 recomputed
    calls.clear()
    c2 = ContentAddressedMLCache(cache_file, _cfg())
    out2, st2 = c2.run_incremental(items, compute)
    assert st2.cache_hits == 3 and st2.cache_misses == 0 and st2.hit_rate == 1.0
    assert calls == []
    assert out2 == out1

    # C. 1 new ad + 1 removed ad -> 2 hits, 1 miss, 1 pruned
    items_upd = [("j1", "Data Engineer Python SQL"), ("j2", "BI Developer Power BI"), ("j4", "ML Engineer PyTorch")]
    out3, st3 = c2.run_incremental(items_upd, compute, prune_removed=True)
    assert st3.cache_hits == 2 and st3.cache_misses == 1 and st3.records_pruned == 1
    assert calls == ["j4"]
    assert set(out3.keys()) == {"j1", "j2", "j4"}

    # D. Model revision bump -> full invalidation (0 hits, 3 recomputed)
    calls.clear()
    c3 = ContentAddressedMLCache(cache_file, _cfg(rev="rev-2"))
    _, st4 = c3.run_incremental(items_upd, compute)
    assert st4.cache_hits == 0 and st4.cache_misses == 3 and st4.records_recomputed == 3


def test_corrupted_cache_and_partial_inference_failure_recovery(tmp_path: Path) -> None:
    cache_file = tmp_path / "corrupt.jsonl"
    valid_key = make_content_key(_cfg(), "Data Engineer")
    cache_file.write_text(
        f'{{"k":"{valid_key}","v":{{"role":"data_engineering"}}}}\n'
        "NOT VALID JSON {{{{\n"
        '{"missing_v": true}\n',
        encoding="utf-8",
        newline="\n",
    )

    def flaky_compute(cid: str, txt: str) -> dict:
        if cid == "bad":
            raise RuntimeError("simulated inference error")
        return {"role": "software"}

    cache = ContentAddressedMLCache(cache_file, _cfg())
    assert cache.corrupt_lines_skipped == 2

    out, st = cache.run_incremental(
        [("good_cached", "Data Engineer"), ("bad", "Broken Ad"), ("good_new", "Backend Dev")],
        flaky_compute,
    )
    assert st.cache_hits == 1
    assert st.records_recomputed == 1
    assert st.records_failed == 1
    assert set(out.keys()) == {"good_cached", "good_new"}
