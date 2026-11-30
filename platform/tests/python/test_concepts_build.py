"""Concept layer (platform/nlp/concepts): sampling, chunking, the absence floor, the pair null and the
rank-1 interval, on small synthetic inputs."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform/nlp/concepts"))

import build  # noqa: E402
import nulls  # noqa: E402


def test_spread_takes_the_same_number_from_every_group_in_order():
    frame = pd.DataFrame({"doc": ["a"] * 10 + ["b"] * 3, "pos": list(range(10)) + [0, 1, 2]})
    out = build.spread(frame, "doc", 6, "pos")
    assert out.groupby("doc").size().to_dict() == {"a": 3, "b": 3}
    assert out[out.doc == "a"].pos.tolist() == [0, 4, 9]


def test_group_paragraphs_respects_both_word_limits():
    lines = ["w " * 30, "w " * 15, "w " * 500, "w " * 5]
    chunks = build.group_paragraphs(lines, min_words=40, max_words=220)
    assert all(build.words(c) <= 220 for c in chunks)
    assert build.words(chunks[0]) == 45 and sum(map(build.words, chunks)) == 550


def test_middle_paragraph_is_chosen_by_the_speech_id_not_the_text():
    text = "\n".join(f"para{i} " + "ord " * 45 for i in range(3))
    first = build.middle_paragraph(text, "H901-12")
    assert first == build.middle_paragraph(text, "H901-12") and first[1].startswith(f"para{first[0]}")
    assert build.middle_paragraph("för kort", "x") is None


def test_centring_removes_the_corpus_signal_from_neighbours():
    rng = np.random.default_rng(0)
    groups = np.array(["a"] * 50 + ["b"] * 50)
    raw = rng.normal(size=(100, 8)) + np.where(groups == "a", 4, -4)[:, None]
    raw /= np.linalg.norm(raw, axis=1, keepdims=True)
    assert build.same_rate(raw, groups, k=5) > 0.95
    assert build.same_rate(build.centre_by(raw, groups), groups, k=5) < 0.8
    assert build.chance(groups) == (2 * 50 * 49) / (100 * 99)


def test_an_absent_concept_gets_no_representatives():
    rng = np.random.default_rng(1)
    n, corpus = 200, np.array(["myth"] * 200)
    present, absent = rng.normal(0.5, 0.05, n), rng.normal(0.1, 0.05, n)
    sim = np.column_stack([present, absent])
    alignment = pd.DataFrame({
        "corpus_id": np.repeat(corpus, 2), "concept_id": np.tile(["here", "gone"], n),
        "similarity": sim.ravel(), "rank": np.tile([1, 2], n),
        "z_score": ((sim - sim.mean(axis=0)) / sim.std(axis=0)).ravel()})
    ranks = nulls.representative_rank(alignment, nulls.absent_floor(sim, corpus), top_rank=3, keep=8)
    kept = alignment[ranks.notna()]
    assert set(kept.concept_id) == {"here"} and len(kept) == 8
    # Without the floor the z-score alone would pick eight chunks for the absent concept too.
    open_floor = nulls.representative_rank(alignment, {"myth": -1.0}, top_rank=3, keep=8)
    assert (alignment[open_floor.notna()].concept_id == "gone").sum() == 8


def test_the_pair_null_is_the_best_of_random_sets_not_one_random_pair():
    rng = np.random.default_rng(2)
    vectors = rng.normal(size=(400, 16))
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
    a, b = np.arange(200), np.arange(200, 400)
    single = np.quantile((vectors[rng.choice(a, 4000)] * vectors[rng.choice(b, 4000)]).sum(axis=1), 0.95)
    null = nulls.pair_max_null(vectors, a, b, 8, 8, np.random.default_rng(3), rounds=300)
    assert null["p95"] > null["mean"] > single
    assert nulls.pair_max_null(vectors, a, b, 1, 1, np.random.default_rng(3), rounds=2000)["p95"] < null["mean"]


def test_rank1_interval_against_one_in_twenty_eight():
    chance = nulls.rank1_interval(18, 500, 1 / 28)
    assert chance["low"] < 1 / 28 < chance["high"] and chance["share"] <= chance["null_p95"]
    strong = nulls.rank1_interval(60, 500, 1 / 28)
    assert strong["low"] > strong["null_p95"] > 1 / 28
    assert nulls.rank1_interval(0, 500, 1 / 28)["low"] < 1e-12
