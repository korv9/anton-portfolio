"""Text signals, masking, splits and metrics for the seniority benchmark (Sprint 3.11).

Nothing here runs in production. seniority_benchmark.py (silver/job_assistant) uses it to compare
classifiers on the ads job_roles.facts() leaves without a level. Labels: junior, mid, senior, or
None when a classifier abstains.
"""
from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

import numpy as np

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


# Section headings, matched against a short line or the start of one. ATS text often has no line
# breaks, so the phrases that open a section in running text count too.
SECTIONS = (
    ("preferred", r"meriterande|det är (?:ett plus|meriterande)|vi ser gärna|nice to have|preferred qualifications|bonus points?|bra om du"),
    ("requirements", r"kvalifikation\w*|krav(?:profil)?|vi söker dig som|vem är du|din (?:profil|bakgrund|kompetens)|om dig|du som söker|skallkrav|requirements?|qualifications?|about you|who you are|your (?:profile|background|experience)|what you(?:'ll)? (?:bring|need)|we(?:'re| are) looking for"),
    ("tasks", r"arbetsuppgifter\w*|om (?:rollen|tjänsten|uppdraget)|(?:din|dina) (?:roll|uppgifter|ansvarsområden)|vad du kommer (?:att )?göra|rollen innebär|responsibilities|about the (?:role|position|job)|the role|what you(?:'ll| will) do|your (?:role|responsibilities|mission)|key duties"),
    ("offer", r"vi erbjuder|vad vi erbjuder|vad erbjuder vi|förmåner|what we offer|we offer|benefits|why join|varför"),
    ("employer", r"om (?:oss|företaget|bolaget|kunden)|about us|about the company|who we are|vilka är vi|vi är\b"),
    ("process", r"ansök(?:an|ningsprocess\w*)?|urval|så söker du|how to apply|application process|kontakt\w*|övrig information"),
)
_HEAD = re.compile("|".join(f"(?P<{k}>{p})" for k, p in SECTIONS), re.I)
CANDIDATE = ("requirements", "tasks", "preferred", "intro")


def sentences(text: str) -> list[str]:
    parts = re.split(r"\n+|(?<=[.!?:])\s+(?=[A-ZÅÄÖ•\-*])|\s*[•●▪]\s*", text or "")
    return [p.strip(" -*\t") for p in parts if len(p.strip(" -*\t")) >= 3]


def sections(text: str) -> list[tuple[str, str]]:
    """[(section, sentence), ...]. A heading or opening phrase holds until the next one."""
    now, out = "intro", []
    for s in sentences(text):
        m = _HEAD.search(s[:60])
        if m and (len(s) <= 60 or m.start() <= 12):
            now = m.lastgroup or now
        out.append((now, s))
    return out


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


# --- Improved deterministic rules -------------------------------------------------------------
# Each applies to one sentence about the candidate. Employer text, benefits and process are skipped.
_NEG = r"(?:inte|ej|inga?|utan|not|no|never|without)"
OPEN_DOOR = re.compile(
    r"\b(?:nyexaminerad\w*|nyexad\w*|nyutexaminerad\w*|nyutbildad\w*|new(?:ly)? grad\w*|recent(?:ly)? grad\w*"
    r"|(?:i början av|tidigt i) (?:sin |din |en )?(?:it-?)?karriär\w*|(?:early in|start of|beginning of) (?:your|their) career"
    r"|(?:ingen|inga) (?:tidigare |formella? )*(?:arbets(?:livs)?|yrkes|branch)?-?(?:erfarenhet\w*|förkunskap\w*)(?: \w+){0,3} (?:krävs|behövs|är (?:ett )?krav)"
    r"|(?:behöver|krävs) (?:inte|ingen|inga) (?:\w+ ){0,3}\w*(?:erfarenhet\w*|förkunskap\w*)"
    r"|no (?:prior |previous |professional )*experience (?:is )?(?:required|needed|necessary)"
    r"|(?:oavsett om|whether) (?:du|you)\b.{0,80}\b(?:nyexaminerad|början|graduate|early)"
    r"|(?:ditt|your) första (?:jobb|steg)|your first (?:job|role)|första jobbet)\b", re.I)
SENIOR_NEED = re.compile(
    r"\b(?:(?:lång|gedigen|mycket god|omfattande|bred och djup|djup|mångårig|extensive|deep|substantial|significant|proven|strong)"
    r" (?:och \w+ |and \w+ |praktisk |dokumenterad |professional |hands-on |technical )*(?:\w*erfarenhet\w*|experience|track record))\b", re.I)
LEADS = re.compile(
    r"\b(?:(?:mentor|coach|handled|vägled|guid)\w* (?:andra|övriga|mindre erfarna|juniora?|kollegor|teamet|utvecklare|other|less experienced|junior|colleagues|team ?m)"
    r"|(?:sätt\w*|driv\w*|ansvar\w* för|äg(?:a|er)|led(?:a|er)|defin\w+|owns?|driv\w+|sets?|leads?) (?:\w+ ){0,3}(?:arkitektur\w*|tekniska? (?:riktning\w*|strategi\w*|vision\w*|beslut\w*)|architecture|technical (?:direction|strategy|vision|decisions))"
    r"|tekniskt (?:ledarskap|ledande)|technical leadership)\b", re.I)
# A placement or a degree project is for students, whatever its text asks for.
STUDENT_TITLE = re.compile(r"\b(?:praktik(?:plats\w*|ant\w*)?|lia|lia-\w+|internship|intern|examensarbete\w*|exjobb\w*|(?:master'?s?|bachelor'?s?|degree)? ?thesis|working student)\b", re.I)
# Years job_roles.YEARS does not read: no experience word after them ("5+ years as an engineer"),
# an open range ("5–10+ år"), and a small number in words ("några års erfarenhet").
YEARS_BARE = re.compile(
    r"\b(\d{1,2})\s*(?:[-–]\s*\d{1,2}\s*)?\+?\s*(?:års?|years?)\W+(?:i|inom|som|av|med|in|as|of|with|working|building|doing)\b", re.I)
FEW_YEARS = re.compile(r"\b(?:några|ett par|(?:två|2)[,/ ]+(?:tre|3)|a few|a couple of) (?:års?|years?'?)\b", re.I)
_ASKED = re.compile(r"\b(?:du|dig|din|you|your|erfarenhet\w*|experience|minst|at least)\b|\+", re.I)
_PREFERRED = re.compile(r"\b(?:meriterande|gärna|ett plus|fördel|bonus|önskvärt|nice to have|preferred|advantage\w*|a plus|desirable|merit)\b", re.I)
_OURS = re.compile(r"\b(?:vi har|vårt|våra|we have|our|företaget har|bolaget har|teamet har|du får|du kommer (?:att )?få|you will get)\b", re.I)


def rule_level(title: str, text: str) -> tuple[str | None, str | None]:
    """(level, the sentence that decided it) from the wording job_roles does not read, or (None, None).

    An opening for new graduates gives no level: in the audit 3 of 9 such ads were junior, because
    most of them welcome experienced people too. A preferred qualification, the employer's own experience and colleagues never count, and
    neither does "documented experience" alone: on the dev ads it was mid in only 18 of 37."""
    if STUDENT_TITLE.search(title or ""):
        return "junior", title
    door = senior = lead = few = None
    years: tuple[int, str] | None = None
    for kind, s in sections(text):
        if kind not in ("requirements", "tasks", "intro") or _PREFERRED.search(s):
            continue
        # In running text the opening for graduates is often in the introduction; demands are not.
        if not door and (m := OPEN_DOOR.search(s)) and not re.search(rf"\b{_NEG}\W+(?:\w+\W+)?$", s[:m.start()], re.I):
            door = s
        if _OURS.search(s):
            continue
        if (m := YEARS_BARE.search(s)) and _ASKED.search(s) and int(m[1]) <= 15 and (years is None or int(m[1]) > years[0]):
            years = (int(m[1]), s)
        few = few or (s if FEW_YEARS.search(s) and _ASKED.search(s) else None)
        senior = senior or (s if SENIOR_NEED.search(s) else None)
        lead = lead or (s if LEADS.search(s) else None)
    if door:
        return None, None
    if years:
        return ("senior" if years[0] >= 5 else "mid" if years[0] >= 2 else "junior"), years[1]
    if senior and lead:
        return "senior", lead
    return ("mid", few) if few else (None, None)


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
