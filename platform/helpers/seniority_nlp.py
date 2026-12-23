"""Text signals, masking, splits and metrics for the seniority benchmark (Sprint 3.11).

Nothing here runs in production. seniority_benchmark.py (silver/job_assistant) uses it to compare
classifiers on the ads job_roles.facts() leaves without a level. Labels: junior, mid, senior, or
None when a classifier abstains.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

import numpy as np

from helpers.job_roles import STUDENT, context_level, opportunity, sections

LEVELS = ("junior", "mid", "senior")
PREPROCESSING_VERSION = "1"

_SV = frozenset("och att det som för med av är du vi en ett på till har kan inom eller vår dig din om".split())
_EN = frozenset("and the of to you we with for our in are is will as your or be have on an that".split())


def language(text: str) -> str:
    """'sv', 'en' or 'other', by the share of common function words."""
    words = re.findall(r"[a-zåäöéü]+", (text or "").casefold())[:600]
    if not words:
        return "other"
    sv, en = (sum(w in s for w in words) / len(words) for s in (_SV, _EN))
    return "other" if max(sv, en) < 0.08 else "sv" if sv >= en else "en"


CANDIDATE = ("requirements", "tasks", "preferred", "intro")


def focus_text(title: str, text: str, limit: int = 2000) -> str:
    """The title and what the ad says about the candidate and the work, without the employer's
    presentation, benefits and application process."""
    rank = {k: i for i, k in enumerate(CANDIDATE)}
    kept = [(rank[k], s) for k, s in sections(text) if k in rank]
    return " ".join([(title or "").strip() + ".", *(s for _, s in sorted(kept, key=lambda x: x[0]))])[:limit]


# Words that state the level. The masked cohort removes them, so what is left must carry the answer.
_NUM = r"(?:\d{1,2}|noll|ett|en|två|tre|fyra|fem|sex|sju|åtta|nio|tio|one|two|three|four|five|six|seven|eight|nine|ten)"
MASK = re.compile(
    r"\b(?:junior\w*|jr|senior\w*|sr|medior|mid[- ]?level|mellannivå|lead|teamlead|techlead|principal|staff|"
    r"trainee\w*|graduates?|nyexad\w*|nyexaminerad\w*|nyutexaminerad\w*|nyutbildad\w*|entry[- ]level|erfaren|erfarna|"
    r"experienced|(?:sommar|summer)?(?:praktik\w*|intern(?:ship)?s?)|early[- ]career)\b"
    r"|\b(?:minst|minimum|at least|upp till|up to|cirka|ca|över|over|more than|mer än)?\s*" + _NUM
    + r"\s*\+?\s*(?:(?:[-–—]|till|to)\s*" + _NUM + r")?\s*\+?\s*(?:års?|years?'?|yrs)\b"
    r"|\b(?:flerårig\w*|mångårig\w*|(?:flera|några|många) års?|(?:several|many|multiple|a few) years)\b",
    re.I,
)


def mask(text: str) -> str:
    return re.sub(r"\s{2,}", " ", MASK.sub(" ", text or "")).strip()


def rule_level(title: str, text: str) -> tuple[str | None, str | None]:
    """The candidate rules of Sprint 3.11, which counted a placement or a thesis as junior. The rules
    themselves run in production since 3.11.1 (job_roles.context_level and opportunity)."""
    return ("junior", title) if opportunity(title) in STUDENT else context_level(text)


# --- Splits and near duplicates ---------------------------------------------------------------
def near_duplicates(a: Sequence[str], b: Sequence[str], threshold: float = 0.7) -> np.ndarray:
    """For each text in a, whether some text in b shares most of its five-word sequences."""
    from sklearn.feature_extraction.text import HashingVectorizer

    v = HashingVectorizer(analyzer="word", ngram_range=(5, 5), binary=True, n_features=2**22, norm="l2")
    if not len(a) or not len(b):
        return np.zeros(len(a), bool)
    y = v.transform(b).T.tocsr()
    x = v.transform(a)
    out = [np.asarray((x[i:i + 500] @ y).max(axis=1).todense()).ravel() for i in range(0, x.shape[0], 500)]
    return np.concatenate(out) >= threshold


def assign_split(groups: Sequence[str], test_share: float, seed: int) -> np.ndarray:
    """'dev' or 'test' per row; every row of a group (an employer) lands on the same side."""
    rng = np.random.default_rng(seed)
    names, sizes = np.unique(np.asarray(groups, dtype=str), return_counts=True)
    left, test = test_share * sizes.sum(), set()
    for i in rng.permutation(len(names)):
        if left >= sizes[i] / 2:
            test.add(names[i])
            left -= sizes[i]
    return np.array(["test" if g in test else "dev" for g in map(str, groups)])


# --- Metrics ----------------------------------------------------------------------------------
def metrics(truth: Iterable[str | None], pred: Iterable[str | None]) -> dict:
    """Truth None: the ad gives no basis for a level. Pred None: the classifier abstained.

    precision counts every accepted prediction, so a level given to an ad without evidence is an
    error. recall and F1 are over the ads that do have a level."""
    t, p = list(truth), list(pred)
    n, accepted = len(t), sum(x is not None for x in p)
    out: dict = {"n": n, "coverage": accepted / n if n else 0.0, "accepted": accepted,
                 "correct": sum(a == b for a, b in zip(t, p, strict=True) if b), "per_class": {}}
    out["accepted_precision"] = out["correct"] / accepted if accepted else None
    f1s, recalls, weights = [], [], []
    for c in LEVELS:
        tp = sum(a == b == c for a, b in zip(t, p, strict=True))
        said, real = p.count(c), t.count(c)
        prec, rec = tp / said if said else None, tp / real if real else None
        f1 = 2 * tp / (said + real) if said + real else None
        negatives = n - real
        out["per_class"][c] = {"precision": prec, "recall": rec, "f1": f1, "predicted": said, "support": real,
                               "false_positive_rate": (said - tp) / negatives if negatives else None}
        if real:
            f1s.append(f1)
            recalls.append(rec)
            weights.append(real)
    out["macro_f1"] = float(np.mean(f1s)) if f1s else None
    out["weighted_f1"] = float(np.average(f1s, weights=weights)) if f1s else None
    out["balanced_accuracy"] = float(np.mean(recalls)) if recalls else None
    names = [*LEVELS, None]
    out["confusion"] = [[sum(a == x and b == y for a, b in zip(t, p, strict=True)) for y in names] for x in names]
    return out


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if not n:
        return 0.0, 1.0
    q, d = k / n, 1 + z * z / n
    half = z * np.sqrt(q * (1 - q) / n + z * z / (4 * n * n))
    return float((q + z * z / (2 * n) - half) / d), float((q + z * z / (2 * n) + half) / d)


def cluster_bootstrap(groups: Sequence[str], stat, reps: int = 1000, seed: int = 0) -> tuple[float, float]:
    """95% interval of stat(row indexes) when whole employers are resampled."""
    rng = np.random.default_rng(seed)
    g = np.asarray(groups, dtype=str)
    rows = [np.flatnonzero(g == name) for name in np.unique(g)]
    vals = [stat(np.concatenate([rows[i] for i in rng.integers(0, len(rows), len(rows))])) for _ in range(reps)]
    vals = [v for v in vals if v is not None and not np.isnan(v)]
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))) if vals else (float("nan"), float("nan"))


def kappa(a: Sequence[str | None], b: Sequence[str | None]) -> float:
    n = len(a)
    same = sum(x == y for x, y in zip(a, b, strict=True)) / n
    names = set(a) | set(b)
    chance = sum(list(a).count(c) * list(b).count(c) for c in names) / n**2
    return (same - chance) / (1 - chance) if chance < 1 else 1.0
