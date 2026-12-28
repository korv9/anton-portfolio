"""Lexical (BM25 / BM25F), Hybrid Reciprocal Rank Fusion (RRF), Int8 Quantization & Explainable Retrieval.

Zero new external dependencies (uses Python stdlib + numpy). Designed for exact nearest-neighbour
and hybrid retrieval over jobBricks' canonical vacancy corpus (~2,700-5,000 jobs), where exact
dot-product search takes <2 ms on CPU and requires no vector database.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Iterable

import numpy as np

RETRIEVAL_VERSION = "3.14.4-ir-v1"

_TOKEN_RE = re.compile(r"(?u)[a-zA-ZåäöÅÄÖ0-9+#.-]+")
_SINGLE_CHAR_TECH = frozenset({"r", "c"})
_STOPWORDS = frozenset({
    "och", "att", "med", "till", "för", "som", "inom", "ett", "den", "det", "har", "kan",
    "ska", "vill", "söker", "hos", "vår", "vårt", "våra", "dig", "din", "dina", "från",
    "även", "eller", "samt", "genom", "över", "under", "efter", "före", "bara", "jag",
    "the", "and", "for", "with", "you", "our", "are", "that", "this", "from", "will",
    "have", "your", "about", "into", "role", "work", "team", "working", "want", "looking",
})

_NEG_SUPPORT_RE = re.compile(
    r"\b(?:(?:inte|ej|undvik\w*)\s+(?:användar|it[- ]?)?support|not\s+(?:user\s+|it\s+)?support|avoid\s+(?:it\s+)?support|no\s+helpdesk)\b",
    re.I,
)


def tokenize(text: str) -> list[str]:
    out: list[str] = []
    for raw in _TOKEN_RE.findall((text or "").lower()):
        t = ".net" if raw == ".net" else raw.strip(".-")
        if (len(t) >= 2 or t in _SINGLE_CHAR_TECH) and t not in _STOPWORDS:
            out.append(t)
    return out


def parse_negative_constraints(query: str) -> set[str]:
    """Extract explicit negative occupational constraints from natural-language queries."""
    neg: set[str] = set()
    if _NEG_SUPPORT_RE.search(query or ""):
        neg.add("it_support")
        neg.add("it_operations_support")
    return neg


@dataclass
class BM25Doc:
    doc_id: str
    title_tokens: list[str]
    body_tokens: list[str] = ()  # type: ignore[assignment]
    role_family: str = "unknown"
    primary_role: str = "unknown"
    skills_tokens: tuple[str, ...] | list[str] = ()
    occupation_tokens: tuple[str, ...] | list[str] = ()
    employer_tokens: tuple[str, ...] | list[str] = ()
    published: str = ""


class BM25FIndex:
    """Exact field-weighted BM25F index aligned 1:1 with `frontend/src/jobs/bm25f.ts`."""

    def __init__(
        self,
        k1: float = 1.5,
        b: float = 0.75,
        title_weight: float = 2.5,
        skills_weight: float = 1.8,
        occupation_weight: float = 1.5,
        employer_weight: float = 1.0,
        body_weight: float = 1.0,
    ) -> None:
        self.k1 = k1
        self.b = b
        self.title_weight = title_weight
        self.skills_weight = skills_weight
        self.occupation_weight = occupation_weight
        self.employer_weight = employer_weight
        self.body_weight = body_weight
        self.docs: list[BM25Doc] = []
        self.doc_tf: list[Counter[str]] = []
        self.doc_len: list[float] = []
        self.avg_len: float = 1.0
        self.idf: dict[str, float] = {}

    def fit(self, docs: Iterable[BM25Doc]) -> "BM25FIndex":
        self.docs = list(docs)
        df: Counter[str] = Counter()
        self.doc_tf = []
        self.doc_len = []
        for d in self.docs:
            tf: Counter[str] = Counter()
            for t in d.title_tokens:
                tf[t] += self.title_weight
            for t in d.skills_tokens:
                tf[t] += self.skills_weight
            for t in d.occupation_tokens:
                tf[t] += self.occupation_weight
            for t in d.employer_tokens:
                tf[t] += self.employer_weight
            for t in d.body_tokens:
                tf[t] += self.body_weight
            self.doc_tf.append(tf)
            self.doc_len.append(sum(tf.values()) or 1.0)
            for term in tf.keys():
                df[term] += 1
        n = max(1, len(self.docs))
        self.avg_len = sum(self.doc_len) / n
        self.idf = {
            term: math.log(1.0 + (n - freq + 0.5) / (freq + 0.5))
            for term, freq in df.items()
        }
        return self

    def score_all(self, query: str) -> np.ndarray:
        cleaned = _NEG_SUPPORT_RE.sub(" ", query or "")
        q_tokens = list(dict.fromkeys(tokenize(cleaned)))
        scores = np.zeros(len(self.docs), dtype=np.float32)
        if not q_tokens or not self.docs:
            return scores
        for i, tf in enumerate(self.doc_tf):
            dl = self.doc_len[i]
            denom_base = self.k1 * (1.0 - self.b + self.b * (dl / self.avg_len))
            s = 0.0
            for t in q_tokens:
                f = tf.get(t, 0.0)
                if f > 0.0:
                    s += self.idf.get(t, 0.0) * (f * (self.k1 + 1.0)) / (f + denom_base)
            scores[i] = s
        return scores


def reciprocal_rank_fusion(
    rankings: list[np.ndarray],
    weights: list[float] | None = None,
    k: int = 60,
) -> np.ndarray:
    """Fuse multiple score arrays via weighted Reciprocal Rank Fusion (RRF)."""
    if not rankings:
        return np.array([], dtype=np.float32)
    n = len(rankings[0])
    w_list = weights or [1.0] * len(rankings)
    fused = np.zeros(n, dtype=np.float64)
    for scores, w in zip(rankings, w_list):
        order = np.argsort(-scores)
        ranks = np.empty(n, dtype=np.int32)
        ranks[order] = np.arange(1, n + 1)
        # Only credit documents with positive signal when lexical scores are 0
        pos_mask = scores > 0 if np.any(scores <= 0) else np.ones(n, dtype=bool)
        fused[pos_mask] += w / (k + ranks[pos_mask])
    return fused.astype(np.float32)


def quantize_int8(embeddings: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Per-row symmetric int8 quantization of L2-normalized embeddings (4x smaller than float32)."""
    emb = np.asarray(embeddings, dtype=np.float32)
    scales = np.max(np.abs(emb), axis=1, keepdims=True)
    scales = np.where(scales < 1e-8, 1.0, scales)
    q = np.clip(np.round((emb / scales) * 127.0), -127, 127).astype(np.int8)
    return q, scales.squeeze(1).astype(np.float16)


def dequantize_int8(q: np.ndarray, scales: np.ndarray) -> np.ndarray:
    """Reconstruct float32 unit-norm vectors from int8 + float16 row scales."""
    mat = (q.astype(np.float32) / 127.0) * scales.astype(np.float32)[:, None]
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    return mat / np.where(norms < 1e-8, 1.0, norms)


def extract_match_evidence(query: str, title: str, body: str, max_excerpts: int = 2) -> list[str]:
    """Return short verified advertisement excerpts overlapping query terms (zero fabricated text)."""
    q_terms = set(tokenize(query))
    if not q_terms or not body:
        return []
    sents = re.split(r"(?:\n+|[.!?]\s+)", body[:4000])
    scored: list[tuple[int, str]] = []
    for s in sents:
        cl = " ".join(s.split()).strip()
        if len(cl) < 20 or len(cl) > 220:
            continue
        ov = len(q_terms & set(tokenize(cl)))
        if ov > 0:
            scored.append((ov, cl))
    scored.sort(key=lambda x: (-x[0], len(x[1])))
    return [txt for _, txt in scored[:max_excerpts]]
