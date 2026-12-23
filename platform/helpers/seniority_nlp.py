"""Text signals, masking, splits and metrics for the seniority benchmark (Sprint 3.11).

Nothing here runs in production. seniority_benchmark.py (silver/job_assistant) uses it to compare
classifiers on the ads job_roles.facts() leaves without a level. Labels: junior, mid, senior, or
None when a classifier abstains.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import NamedTuple

import numpy as np

from helpers.job_roles import (
    _ASKED, _NEG, _NOT_WORK, _OURS, _PREFERRED, FEW_YEARS, OPEN_DOOR, OPEN_LEVELS, STUDENT, YEARS_BARE,
    context_level, opportunity, sections, years_range,
)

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


# --- Signals read by rules (Sprint 3.12) --------------------------------------------------------
# extract() returns one row per signal with the section and the character span that carries it. A signal that
# is not found is absent: features() gives None and never "no", because silence in an ad is not evidence.
EVIDENCE_VERSION = "1"


class Signal(NamedTuple):
    name: str
    section: str
    start: int
    end: int
    strength: str  # required | preferred | stated
    value: float | None = None
    method: str = "rule"
    version: str = EVIDENCE_VERSION


_YOU = r"\b(?:du|dig|din|ditt|dina|you|your)\b"
_LESS = r"(?:mindre erfarna|juniora?|nya|yngre|less experienced|junior|new|other|andra|övriga)"
_PEOPLE = r"(?:kollegor\w*|medarbetare|utvecklare|konsulter|ingenjörer|teammedlemmar|teamet|colleagues|engineers|developers|consultants|analysts|team ?m\w+|the team|staff)"
_TECH = r"(?:arkitektur\w*|teknikval\w*|tekniska? (?:riktning\w*|strategi\w*|vision\w*|beslut\w*|vägval\w*)|architecture|technical (?:direction|strategy|vision|decisions?|roadmap))"
# (signal, pattern). Who holds the responsibility is part of each pattern: "you will be mentored" and
# "you will mentor" never match the same one.
PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = tuple((name, re.compile(p, re.I)) for name, p in (
    ("receives_guidance",
     r"\b(?:handledning|stöd|vägledning|mentorskap|support|guidance|mentorship|coaching) (?:av|från|by|from)\b"
     r"|\b(?:egen|en|personlig) (?:mentor|handledare|fadder|buddy)\b|\b(?:mentor(?:ed)?|coached|guided|supervised|supported) by\b"
     r"|\b(?:will|kommer att) (?:mentor|coach|guide|handleda|vägleda) (?:you|dig)\b|\b(?:mentorskap|mentorship)[- ]?program\w*"
     r"|\ba (?:dedicated |personal )?(?:mentor|buddy)\b|\bunder (?:handledning|supervision|guidance)\b"),
    ("provides_mentorship",
     rf"\b(?:handled|coach|vägled|mentor|guid|utbild|train)\w* (?:och \w+ |and \w+ )?(?:{_LESS} )*{_PEOPLE}\b"
     rf"|\b(?:mentor|handledare|bollplank|coach|teknisk förebild) (?:för|till|to|for) (?:{_LESS} |våra |our |the )*{_PEOPLE}\b"),
    ("training_offered",
     r"\b(?:gedigen|grundlig|ordentlig|strukturerad|thorough|structured|comprehensive) (?:introduktion\w*|onboarding|upplärning|training|introduction)"
     r"|\b(?:introduktions|traine|utbildnings|onboarding)-?program\w*|\bvi (?:lär|utbildar) dig\b|\bwe(?:'ll| will)? (?:teach|train) you\b|\bfull training\b"),
    ("independent",
     r"\bsjälvständig\w*|\bsjälvgående\b|\bpå egen hand\b|\bindependently\b|\bautonomous\w*\b|\bself[- ](?:driven|sufficient|directed)\b|\bminimal supervision\b"),
    ("owns_delivery",
     r"\b(?:helhetsansvar\w*|totalansvar\w*|huvudansvar\w*|end[- ]to[- ]end (?:ownership|responsib\w+)|full ownership|take ownership|own the (?:delivery|development|product|service|roadmap))"
     r"|\bansvar\w* (?:hela vägen )?från (?:idé|krav|behov)\w* till\b"),
    ("owns_architecture",
     rf"\b(?:sätt\w*|driv\w*|ansvar\w* för|äg(?:a|er)|led(?:a|er)|defin\w+|fatta\w*|owns?|driv(?:e|es|ing)|set(?:s|ting)?|lead(?:s|ing)?|responsible for|shape) (?:[\w-]+ ){{0,4}}{_TECH}\b"),
    ("technical_lead",
     r"\btekniskt? (?:ledar\w*|ledande|lead)\b|\btechnical(?:ly)? lead\w*|\btech lead\b|\b(?:leda|leder|lead(?:ing)?) (?:ett |a |the |an |vårt |our )?(?:\w+ ){0,2}(?:team|utvecklingsteam\w*|squad)\b"),
    ("people_manager",
     r"\b(?:personalansvar\w*|personalledning|personnel responsib\w+|people manage\w+|line manage\w+|direct reports)\b"),
    ("strategic",
     r"\b(?:strategiskt? (?:ansvar|ledar\w*|beslut\w*|rådgiv\w*)|(?:it|data|digitaliserings|teknik)-?strategi(?:n|er)?\b|strategic (?:direction|decisions|advis\w+)|(?:data|technology|it) strategy|(?:rådgivare|advisor) (?:till|to))\b"),
    ("substantial_experience",
     r"\b(?:lång|gedigen|mycket god|omfattande|bred|djup|mångårig|flerårig|stor|extensive|deep|substantial|significant|proven|strong|solid|vast)"
     r" (?:och \w+ |and \w+ |praktisk |dokumenterad |professional |hands-on |technical |relevant |industry )*(?:\w*erfarenhet\w*|experience|track record|background)\b"),
    ("worked_before",
     r"\b(?:har (?:tidigare )?arbetat (?:som|med|i|inom)|(?:tidigare|dokumenterad|praktisk|relevant) (?:arbets|yrkes)?(?:livs)?erfarenhet|arbetslivserfarenhet|yrkeserfarenhet"
     r"|(?:previous|prior|professional|hands-on|proven|practical|work) experience|have worked (?:as|with|in))\b"),
    ("basic_knowledge",
     r"\b(?:grundläggande (?:kunskap\w*|förståelse|erfarenhet)|viss erfarenhet|någon erfarenhet|basic (?:knowledge|understanding)|some experience|familiarity with|intresse (?:för|av))\b"),
    ("degree", r"\b(?:examen|högskoleutbildning\w*|civilingenjör\w*|yrkeshögskol\w*|bachelor\w*|master['’]?s|degree|akademisk utbildning)\b"),
    ("advisory_client", r"\b(?:hos (?:våra )?kund\w*|kunduppdrag\w*|client (?:sites?|projects?|engagements?)|rådgivande|advisory)\b"),
))
_REQUIRES = re.compile(r"\b(?:krav\w*|kräv\w*|måste|ska ha|skall|minst|required?|must|mandatory|at least|minimum|need to)\b", re.I)
_TEAM = re.compile(r"\b(?:teamet|gruppen|kollegor|colleagues|the team|our team|konsulterna|we are|vi är)\b", re.I)


def _strength(sentence: str, section: str) -> str:
    if section == "preferred" or _PREFERRED.search(sentence):
        return "preferred"
    return "required" if section == "requirements" or _REQUIRES.search(sentence) else "stated"


def extract(title: str, text: str) -> list[Signal]:
    """The signals of an ad, in text order. start and end index `text`."""
    text, out, at = text or "", [], 0
    for section, s in sections(text):
        found = text.find(s, at)
        if found < 0:  # sentences() strips bullets, never words
            continue
        at = found + len(s)
        strength = _strength(s, section)

        def add(name: str, m: re.Match, value: float | None = None, strength: str = strength, section: str = section, base: int = found) -> None:
            out.append(Signal(name, section, base + m.start(), base + m.end(), strength, value))

        if (m := OPEN_DOOR.search(s)) and not re.search(rf"\b{_NEG}\W+(?:\w+\W+)?$", s[:m.start()], re.I):
            add("open_to_new", m)
        ours = _OURS.search(s) and not re.search(r"\b(?:du har|you have|vi söker)\b", s, re.I)
        if not ours and _ASKED.search(s) and not _NOT_WORK.search(s):
            lo, hi = years_range(s)
            m = re.search(r"\d+|\b(?:en|ett|två|tre|fyra|fem|sex|sju|åtta|nio|tio|one|two|three|four|five|six|seven|eight|nine|ten|flera|fler\w*|mångårig\w*|several|many)\b", s, re.I)
            bare = YEARS_BARE.search(s)
            if lo is not None and m:
                add("years_max", m, hi)
                add("years", m, lo)
            elif bare and int(bare[1]) <= 15:
                add("years", bare, int(bare[1]))
            elif few := FEW_YEARS.search(s):
                add("years", few, 2)
        for name, pattern in PATTERNS:
            m = pattern.search(s)
            if not m:
                continue
            candidate = name in ("substantial_experience", "worked_before", "basic_knowledge", "independent")
            # "Vi har gedigen erfarenhet" is the employer; "teamet arbetar självständigt" is the team.
            if candidate and (ours or section in ("employer", "offer", "process") or (_TEAM.search(s) and not re.search(_YOU, s, re.I))):
                continue
            if re.search(rf"\b{_NEG}\W+(?:\w+\W+){{0,2}}$", s[:m.start()], re.I):
                continue
            add(name, m)
    return out


NAMES = ("open_to_new", *(n for n, _ in PATTERNS))
FEATURES = ("years_required", "years_preferred", "years_max", *NAMES, "substantial_required", "worked_required",
            "several_levels", "requirement_sentences", "autonomy", "support")


def features(title: str, text: str) -> dict[str, float | None]:
    """Numbers for a classifier. Counts are capped at 3; None is "the ad does not say"."""
    signals = extract(title, text)
    asked = [s.value for s in signals if s.name == "years" and s.strength != "preferred"]
    wished = [s.value for s in signals if s.name == "years" and s.strength == "preferred"]
    upper = [s.value for s in signals if s.name == "years_max" and s.strength != "preferred"]
    out: dict[str, float | None] = {
        "years_required": max(asked) if asked else None, "years_preferred": max(wished) if wished else None,
        "years_max": max(upper) if upper else None}
    for name in NAMES:
        n = sum(s.name == name for s in signals)
        out[name] = float(min(n, 3)) if n else None

    def firm(name: str) -> float | None:
        return float(min(3, sum(s.name == name and s.strength == "required" for s in signals))) or None

    out["substantial_required"], out["worked_required"] = firm("substantial_experience"), firm("worked_before")
    out["several_levels"] = 1.0 if re.search(OPEN_LEVELS, text or "", re.I) else None
    out["requirement_sentences"] = float(min(20, sum(k == "requirements" for k, _ in sections(text)))) or None
    # One scale for how far the responsibility reaches, the highest that is stated.
    scale = (("strategic", 4), ("owns_architecture", 3), ("technical_lead", 3), ("people_manager", 3), ("provides_mentorship", 3), ("owns_delivery", 2), ("independent", 1))
    out["autonomy"] = next((float(v) for k, v in scale if out[k]), None)
    out["support"] = float(sum(bool(out[k]) for k in ("receives_guidance", "training_offered", "open_to_new"))) or None
    return out
