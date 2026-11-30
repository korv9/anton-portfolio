"""Nulls and floors for the concept layer (build.py steps 4 and 5), numpy and the standard library.

- `absent_floor`: a concept's representatives must be closer to it than ABSENT_QUANTILE of all
  chunk x concept similarities in their corpus. The z-score is within one concept, so without
  this a concept the corpus never touches would still get its "best" chunks as representatives.
- `representative_rank`: the rank of each chunk among a concept's representatives in its corpus.
- `pair_max_null`: the best pair between two representative sets is a maximum over |A| x |B|
  pairs, so it is compared with the maximum over random sets of the same sizes, not with one
  random pair.
- `rank1_interval`: a 95 % Wilson interval for a rank-1 share and the 95th percentile of the
  share under chance (each chunk's closest concept drawn uniformly from all of them).
"""
from __future__ import annotations

from math import comb, sqrt

import numpy as np
import pandas as pd

ABSENT_QUANTILE = 0.9
NULL_ROUNDS = 1000


def absent_floor(sim: np.ndarray, corpus: np.ndarray, quantile: float = ABSENT_QUANTILE) -> dict[str, float]:
    """Per corpus, the similarity a chunk x concept pair must reach to count as present."""
    return {str(c): float(np.quantile(sim[corpus == c], quantile)) for c in np.unique(corpus)}


def representative_rank(alignment: pd.DataFrame, floors: dict[str, float], top_rank: int, keep: int) -> pd.Series:
    """1..keep for a corpus x concept's representatives (highest z first), NaN for every other row.
    Eligible: the concept is among the chunk's `top_rank` closest and above the corpus's floor."""
    eligible = (alignment["rank"] <= top_rank) & (alignment.similarity >= alignment.corpus_id.map(floors))
    ranked = (alignment.where(eligible).groupby(["corpus_id", "concept_id"])["z_score"]
              .rank(ascending=False, method="first"))
    return ranked.where(ranked <= keep)


def pair_max_null(vectors: np.ndarray, pool_a: np.ndarray, pool_b: np.ndarray, size_a: int, size_b: int,
                  rng: np.random.Generator, rounds: int = NULL_ROUNDS) -> dict[str, float]:
    """Mean and 95th percentile of the most similar pair between random sets drawn from two pools."""
    best = np.empty(rounds)
    for r in range(rounds):
        a = vectors[rng.choice(pool_a, size_a, replace=False)]
        b = vectors[rng.choice(pool_b, size_b, replace=False)]
        best[r] = (a @ b.T).max()
    return {"mean": float(best.mean()), "p95": float(np.quantile(best, 0.95))}


def rank1_interval(hits: int, n: int, chance: float) -> dict[str, float]:
    """Share, 95 % Wilson interval and the chance share's 95th percentile (binomial, exact)."""
    z, share = 1.959964, hits / n
    centre = (share + z * z / (2 * n)) / (1 + z * z / n)
    half = z * sqrt(share * (1 - share) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    total, null = 0.0, 1.0
    for k in range(n + 1):
        total += comb(n, k) * chance ** k * (1 - chance) ** (n - k)
        if total >= 0.95:
            null = k / n
            break
    return {"share": share, "low": max(0.0, centre - half), "high": min(1.0, centre + half), "null_p95": null}
