"""Structured early-career accessibility evidence extraction, employer-aware boilerplate suppression,
hard-barrier detection, and model-parity scoring for Swedish and English Data/IT job ads.

Sprint 3.14.1 (`early-career-v1.2`):
  - Separates three orthogonal dimensions: role seniority, opportunity type (8 classes), and
    early-career accessibility (6 states) without overwriting existing seniority.
  - Handles alternative qualification pathways ("3 years or a relevant degree"), modal verb
    preference ("du har gärna arbetat några år"), supervised autonomy ("självständigt med stöd
    av teamet") vs day-one ownership, and mentorship direction ("få stöd av seniora" vs "stödja juniora").
  - Supports point-in-time employer-aware boilerplate suppression (`BoilerplateIndex`) that
    downweights generic culture phrases repeated across senior/leadership ads while protecting
    explicit graduate/no-experience statements.
  - Executes the exact same trained model weights (`early_career_weights.json`) in evaluation
    and production delivery (`features.py`, `export.py`).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import re
from typing import Any

from helpers import job_content, job_roles, seniority_nlp

EXTRACTION_VERSION = "ec-extract-v2.0"
MODEL_VERSION = "early-career-v2.0"
MIN_TEXT_CHARS = 120
WEIGHTS_PATH = Path(__file__).resolve().parent / "early_career_weights.json"

ASSESSMENTS = (
    "explicitly_accessible",
    "likely_accessible",
    "possibly_accessible",
    "insufficient_evidence",
    "likely_inaccessible",
    "explicitly_inaccessible",
)

# Sprint 3.14.7 multidimensional accessibility classes (Section 4)
ACCESSIBILITY_CLASSES = (
    "EXPLICIT_JUNIOR",
    "JUNIOR_FRIENDLY",
    "POTENTIALLY_ACCESSIBLE",
    "EXPERIENCED_REQUIRED",
    "INSUFFICIENT_EVIDENCE",
)

REQUIREMENT_STRENGTHS = (
    "MANDATORY",
    "PREFERRED",
    "OPTIONAL",
    "EXPLICITLY_NOT_REQUIRED",
    "ALTERNATIVE",
    "UNKNOWN",
)

CANDIDATE_PROFILES = {
    "A": "graduate_no_experience",
    "B": "graduate_internship",
    "C": "junior_1y_employment",
    "D": "early_career_2y_employment",
    "E": "experienced_3y_employment",
}

OPPORTUNITY_TYPES = (
    "employment",
    "graduate_program",
    "trainee",
    "internship",
    "lia",
    "thesis",
    "student_job",
    "other",
)

STUDENT_OPPORTUNITY_TYPES = frozenset({"internship", "lia", "thesis", "student_job"})

# Explicit early-career statements that MUST NOT be penalized even when repeated across a graduate programme.
PROTECTED_SIGNALS = frozenset({"no_experience_required", "open_to_new", "years_required_low"})

_NORM_WS = re.compile(r"\s+")
_NON_WORD = re.compile(r"[^\wåäöÅÄÖ]+")

# --- Opportunity-type patterns (title + body) ---
_OPP_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("lia", re.compile(r"\b(?:lia|lärande i arbete|yh-?praktik)\b", re.I)),
    ("thesis", re.compile(r"\b(?:exjobb\w*|examensarbete\w*|master['’]?s? thesis|bachelor['’]?s? thesis|degree project)\b", re.I)),
    ("internship", re.compile(r"\b(?:internship|intern\b|sommarpraktik|praktikplats|praktikant|summer intern)\b", re.I)),
    ("student_job", re.compile(r"\b(?:studentjobb|extrajobb|deltid vid sidan av studier|working student|student assistant|studenterbjudande)\b", re.I)),
    ("graduate_program", re.compile(r"\b(?:graduate program\w*|new grad program\w*|young professionals? program\w*)\b", re.I)),
    ("trainee", re.compile(r"\b(?:trainee\w*|talangprogram\w*|talent program\w*|acceleratorprogram\w*)\b", re.I)),
)

# --- Title-level hard seniority barriers ---
_SENIOR_TITLE = re.compile(
    r"\b(?:senior\w*|sr\.?|lead|principal|staff|architect|arkitekt|head of|director|vp\b|"
    r"chief|cto|cio|cdo|manager|chef|teamledare|gruppchef|avdelningschef|expert|specialist|"
    r"experienced|erfar(?:en|na))\b",
    re.I,
)
_JUNIOR_TITLE = re.compile(
    r"\b(?:junior\w*|jr\.?|entry[- ]?level|associate|nyexaminerad\w*|nyutexaminerad\w*|graduate|trainee)\b",
    re.I,
)

# --- Negation, modality, alternative pathway & subject helpers ---
_NEG_PREFIX = re.compile(
    r"\b(?:inte|ej|inga|ingen|utan|behöver inte|krävs inte|kräver inte|inte ett krav|inget krav|"
    r"not|no|never|without|don['’]?t need|do not need|not required|no need|aren['’]?t expected)\b",
    re.I,
)
_PREF_CUE = re.compile(
    r"\b(?:meriterande|önskvärt|ett plus|en fördel|gärna|bonus|inte ett krav|inget krav|"
    r"ser gärna|har gärna|men det viktigaste|"
    r"preferred|nice[- ]to[- ]have|a plus|an advantage|desirable|optional|beneficial|merit|asset)\b",
    re.I,
)
_REQ_CUE = re.compile(
    r"\b(?:krav|krävs|kräver|måste|ska ha|skall ha|minst|dokumenterad|required|must have|"
    r"mandatory|at least|minimum|essential|you have at least|need to have)\b",
    re.I,
)
_EMPLOYER_SUBJECT = re.compile(
    r"\b(?:vi har|vårt företag har|bolaget har|vi är ett|sedan \d{4}|funnits i \d+ år|"
    r"we have over|our company has|founded in|in business for \d+ years|over \d+ years of history)\b",
    re.I,
)
_ALT_PATHWAY = re.compile(
    r"\b(?:eller (?:en )?(?:relevant |motsvarande )?(?:utbildning|examen|högskoleutbildning|universitetsutbildning|yh-?utbildning|kunskap|praktisk erfarenhet)|"
    r"utbildning kan ersätta|"
    r"or (?:a )?(?:relevant |equivalent )?(?:university |bachelor['’]?s? |master['’]?s? )?(?:degree|education|training|practical experience))\b",
    re.I,
)
_SUPERVISED_AUTONOMY = re.compile(
    r"\b(?:självständig\w* med stöd av (?:teamet|kollegor|erfarna|mentor)|"
    r"utvecklar successivt din självständighet|"
    r"independently with (?:support|guidance) (?:from|of) (?:the team|colleagues|experienced|a mentor)|"
    r"gradually build(?:ing)? (?:your )?independence)\b",
    re.I,
)

# Written Swedish & English number words for robust duration parsing (Section 8)
_WORD_NUMBERS: dict[str, int] = {
    "noll": 0, "ett": 1, "en": 1, "två": 2, "tre": 3, "fyra": 4, "fem": 5, "sex": 6, "sju": 7, "åtta": 8, "nio": 9, "tio": 10,
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
_WORD_YEARS_RE = re.compile(
    r"\b(?:(minst|upp till|cirka|ca\.?|at least|minimum|up to|about|around)\s+)?"
    r"(ett|en|två|tre|fyra|fem|sex|sju|åtta|nio|tio|one|two|three|four|five|six|seven|eight|nine|ten)\s+"
    r"(?:års?\s+(?:arbetslivs|yrkes)?erfarenhet|years?(?:\s+of)?\s+(?:professional |work |relevant )?experience)\b",
    re.I,
)
_VAGUE_EXP_RE = re.compile(
    r"\b(?:några års? (?:arbetslivs|yrkes)?erfarenhet|ett par års? (?:arbetslivs|yrkes)?erfarenhet|"
    r"flera års? (?:arbetslivs|yrkes)?erfarenhet|mångårig (?:arbetslivs|yrkes)?erfarenhet|"
    r"gedigen (?:arbetslivs|yrkes)?erfarenhet|lång (?:arbetslivs|yrkes)?erfarenhet|"
    r"god (?:arbetslivs|yrkes)?erfarenhet (?:inom|av)|dokumenterad (?:arbetslivs|yrkes)?erfarenhet (?:inom|av)|"
    r"kommit en bit i din karriär|arbetat några år|"
    r"several years(?:\s+of)?\s+(?:professional |work )?experience|"
    r"a few years(?:\s+of)?\s+(?:professional |work )?experience|"
    r"a couple of years(?:\s+of)?\s+(?:professional |work )?experience|"
    r"(?:extensive|solid|strong|proven) (?:professional |work )?experience(?:\s+(?:in|within|with))?)\b",
    re.I,
)
_INCLUSIVE_RANGE_RE = re.compile(
    r"\b(?:oavsett (?:om|som) du är nyexaminerad|både nyexaminerade och|"
    r"whether you are (?:a )?(?:recent|new|fresh) graduate or|"
    r"whether you are early in your career or)\b",
    re.I,
)
_TECH_SUPPORT_DUTY_RE = re.compile(
    r"\b(?:teknisk|it[- ]?|kund|användar|system|applikations|drift|1st|2nd|3rd|first|second|third)[- ]?support\b",
    re.I,
)
_REQ_WORKED_BULLET_RE = re.compile(
    r"\b(?:praktisk vana av|erfarenhet av (?:säkerhetsorienterat |operativt |självständigt )?arbete|"
    r"experience (?:within|reviewing|assessing|managing|leading))\b",
    re.I,
)
_OPEN_OVERRIDE_RE = re.compile(
    r"\b(?:men vi är öppna för rätt person|men det viktigaste är din vilja|"
    r"vi anpassar rollen efter din erfarenhet|vi välkomnar både nyexaminerade och erfarna|"
    r"du behöver inte uppfylla alla krav|don['’]?t worry if you do not meet every requirement|"
    r"we care more about what you can become)\b",
    re.I,
)
_TECH_NOT_REQUIRED_RE = re.compile(
    r"\b(?:du behöver inte (?:tidigare )?ha arbetat med|behöver inte tidigare erfarenhet av|"
    r"you do not need prior experience with|no prior experience with)\b",
    re.I,
)

# --- Early-career semantic signals (complementing seniority_nlp.PATTERNS) ---
_EC_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    (
        "no_experience_required",
        re.compile(
            r"\b(?:ingen tidigare (?:arbetslivs)?erfarenhet krävs|krävs ingen (?:tidigare )?erfarenhet|"
            r"erfarenhet från arbetslivet är inget krav|tidigare arbetslivserfarenhet krävs inte|"
            r"behöver inte ha (?:tidigare )?(?:arbetslivs)?erfarenhet|"
            r"behöver inte ha \d+ års erfarenhet|"
            r"no (?:prior|previous|formal) (?:work |professional )?experience (?:is )?(?:required|needed)|"
            r"prior experience is not required|professional experience is not required|"
            r"previous professional employment is not a mandatory requirement|"
            r"experience is not a requirement)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "potential_over_experience",
        re.compile(
            r"\b(?:du behöver inte kunna allt(?: från början)?|"
            r"värdesätter (?:din )?potential|potential (?:och|framför) (?:vilja|erfarenhet)|"
            r"vilja att (?:lära|utvecklas)|nyfikenhet och vilja|"
            r"det viktigaste är din vilja att lära|"
            r"personlighet och (?:engagemang|vilja|inställning)|"
            r"rätt inställning (?:är )?viktigare än|"
            r"don['’]?t need to (?:know everything|tick every box|meet every requirement)|"
            r"value(?:s)? (?:curiosity|potential|willingness to learn)|"
            r"potential over experience|ability and willingness to learn|"
            r"eager to learn|hunger to learn)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "gradual_responsibility",
        re.compile(
            r"\b(?:successivt ta (?:ett )?(?:större|mer) ansvar|växa in i rollen|"
            r"stegvis (?:ta|bygga|öka)|utvecklas in i rollen|"
            r"gradually take on (?:more|greater) responsibility|grow into the role|"
            r"ramp up with support|progressive responsibility)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "team_support_experienced",
        re.compile(
            r"\b(?:arbeta (?:tillsammans|nära) (?:med )?(?:erfarna|seniora) (?:kollegor|utvecklare|ingenjörer|konsulter|specialister)|"
            r"få stöd av (?:våra )?(?:erfarna|seniora) (?:kollegor|utvecklare|ingenjörer)|"
            r"tillsammans med ett erfaret team|"
            r"work (?:closely )?(?:alongside|with) (?:experienced|senior) (?:colleagues|developers|engineers|analysts)|"
            r"learn from experienced (?:colleagues|engineers|developers)|"
            r"pair programming with senior)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "flexible_experience",
        re.compile(
            r"\b(?:kanske (?:har )?arbetat något år|något års? erfarenhet|"
            r"tidigare erfarenhet (?:är )?meriterande|erfarenhet (?:är )?meriterande|"
            r"vi anpassar rollen efter din erfarenhet|vi söker personer på olika nivåer|"
            r"vi välkomnar både nyexaminerade och erfarna|vi är öppna för olika bakgrunder|"
            r"du har kanske nyligen avslutat dina studier|har du precis avslutat dina studier|"
            r"du behöver inte uppfylla alla krav|don['’]?t worry if you do not meet every requirement|"
            r"we care more about what you can become|you may be early in your career|"
            r"experience can come from personal projects|"
            r"welcome applications from candidates at different stages|"
            r"oavsett var du är i din karriär|tidigt i din karriär|början av din karriär|"
            r"early in your career|start of your career|at the beginning of your career|"
            r"olika erfarenhetsnivåer|all experience levels|both junior and|"
            r"eller motsvarande utbildning|equivalent education)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "education_accessible",
        re.compile(
            r"\b(?:nyexaminerad\w*|nyutexaminerad\w*|snart klar med din utbildning|"
            r"erfarenhet från studier, praktik eller egna projekt|utbildning kan ersätta|"
            r"yrkeshögskol\w*|yh-?utbildning|yh-?examen|"
            r"recent(?:ly)? graduat\w*|fresh graduate|new graduate|"
            r"egna projekt|skolprojekt|projekt från utbildningen|lia-?erfarenhet|"
            r"academic (?:or personal )?projects|internship experience accepted|coursework or projects|"
            r"practical experience from internships)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "supervised_autonomy",
        _SUPERVISED_AUTONOMY,
        "positive",
    ),
    (
        "provides_mentorship_extra",
        re.compile(
            r"\b(?:(?:stödja|stötta|mentora|coacha|vägleda|utbilda\w*) (?:våra )?(?:juniora|mindre erfarna|nya) (?:utvecklare|kollegor|ingenjörer|tekniska kollegor)|"
            r"du ger stöd till juniora|du utbildar våra nya)\b",
            re.I,
        ),
        "barrier",
    ),
    (
        "independent_day_one",
        re.compile(
            r"\b(?:självständig\w* från (?:dag ett|första dagen)|självgående från start|"
            r"leverera självständigt från (?:dag ett|start|första dagen)|"
            r"självständigt driva tekniska beslut från (?:dag ett|första dagen)|"
            r"hit the ground running|independently from day one|autonomous from day one|"
            r"immediately take full ownership)\b",
            re.I,
        ),
        "barrier",
    ),
    (
        "experience_explicitly_required",
        re.compile(
            r"\b(?:(?:arbetslivs|yrkes)erfarenhet (?:är )?ett krav|"
            r"kräver (?:tidigare )?(?:arbetslivs|yrkes)erfarenhet|"
            r"måste ha (?:tidigare )?(?:arbetslivs|yrkes)erfarenhet|"
            r"professional experience is required|work experience is required|"
            r"prior industry experience is mandatory|proven professional experience required)\b",
            re.I,
        ),
        "barrier",
    ),
)

SIGNAL_LABELS: dict[str, tuple[str, str]] = {
    "open_to_new": ("Öppen för nyexaminerade eller juniora", "Open to graduates or early-career"),
    "no_experience_required": ("Ingen tidigare arbetslivserfarenhet krävs", "No prior work experience required"),
    "potential_over_experience": ("Värdesätter potential och vilja att lära", "Values potential and willingness to learn"),
    "gradual_responsibility": ("Successivt ökande ansvar i rollen", "Gradually increasing responsibility"),
    "team_support_experienced": ("Arbete nära erfarna kollegor", "Works alongside experienced colleagues"),
    "receives_guidance": ("Handledning eller mentorskap erbjuds", "Mentorship or guidance is provided"),
    "training_offered": ("Strukturerad introduktion eller upplärning", "Structured onboarding or training"),
    "flexible_experience": ("Tidigare erfarenhet är meriterande eller flexibel", "Prior experience is preferred or flexible"),
    "education_accessible": ("Relevant utbildning, YH eller projekt lyfts fram", "Education, YH or projects are highlighted"),
    "supervised_autonomy": ("Självständigt arbete med stöd av teamet", "Independent work with team support"),
    "several_levels": ("Öppen för flera erfarenhetsnivåer", "Open to multiple experience levels"),
    "years_preferred_low": ("Erfarenhetsår anges som meriterande", "Years of experience listed as preferred"),
    "years_required_low": ("Lågt erfarenhetskrav (0–1 år)", "Low experience requirement (0–1 years)"),
}

FEATURE_NAMES: tuple[str, ...] = (
    "open_to_new",
    "no_experience_required",
    "potential_over_experience",
    "gradual_responsibility",
    "team_support_experienced",
    "receives_guidance",
    "training_offered",
    "flexible_experience",
    "education_accessible",
    "supervised_autonomy",
    "several_levels",
    "basic_knowledge",
    "junior_title",
    "years_preferred_flag",
    "years_required_le_1",
    "positive_signal_count",
    "positive_distinct_types",
    "boilerplate_suppressed_count",
    "years_required_val",
    "years_preferred_val",
    "years_required_ge_3",
    "years_required_ge_5",
    "senior_title",
    "substantial_required",
    "worked_required",
    "independent_day_one",
    "experience_explicitly_required",
    "provides_mentorship",
    "owns_architecture",
    "technical_lead",
    "people_manager",
    "strategic",
    "owns_delivery",
    "independent",
    "autonomy_level",
    "hard_barrier_count",
    "has_contradiction",
    "text_len_log",
    "has_full_text",
    "is_english",
    "is_regular_employment",
)


def norm_sentence(text: str) -> str:
    return _NORM_WS.sub(" ", _NON_WORD.sub(" ", (text or "").lower())).strip()


class BoilerplateIndex:
    """Point-in-time employer-aware & global cross-seniority boilerplate detector.

    Downweights generic supportive sentences repeated across senior/leadership ads from the
    same employer (or globally >=30% senior), while NEVER penalizing explicit graduate /
    no-experience statements (`PROTECTED_SIGNALS`).
    """

    def __init__(
        self,
        emp_sent_df: Counter[tuple[str, str]] | None = None,
        emp_sent_senior: Counter[tuple[str, str]] | None = None,
        global_sent_df: Counter[str] | None = None,
        global_sent_senior: Counter[str] | None = None,
    ) -> None:
        self.emp_sent_df = emp_sent_df or Counter()
        self.emp_sent_senior = emp_sent_senior or Counter()
        self.global_sent_df = global_sent_df or Counter()
        self.global_sent_senior = global_sent_senior or Counter()

    def is_boilerplate(self, quote: str, *, employer_key: str | None, signal: str, section: str) -> bool:
        if signal in PROTECTED_SIGNALS:
            return False
        nq = norm_sentence(quote)
        if len(nq) < 16:
            return False
        if employer_key:
            eh = self.emp_sent_df.get((employer_key, nq), 0)
            es = self.emp_sent_senior.get((employer_key, nq), 0)
            if eh >= 3 and es >= 1:
                return True
        gh = self.global_sent_df.get(nq, 0)
        gs = self.global_sent_senior.get(nq, 0)
        if gh >= 5 and (gs / gh) >= 0.30:
            return True
        if section in ("employer", "offer") and gh >= 3 and gs >= 1:
            return True
        return False


@dataclass(frozen=True)
class EvidenceItem:
    signal: str
    section: str
    strength: str
    polarity: str
    start: int
    end: int
    text: str
    boilerplate: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal": self.signal,
            "section": self.section,
            "strength": self.strength,
            "polarity": self.polarity,
            "start": self.start,
            "end": self.end,
            "text": self.text,
            "boilerplate": self.boilerplate,
        }


def detect_opportunity_type(title: str, text: str, *, existing_facts: dict[str, Any] | None = None) -> str:
    t = title or ""
    body = text or ""
    for opp, pat in _OPP_PATTERNS:
        if pat.search(t):
            return opp
    f = existing_facts if existing_facts is not None else job_roles.facts(t, body)
    opp_existing = f.get("opportunity")
    if opp_existing in ("lia", "thesis", "internship", "student_job"):
        return str(opp_existing)
    for opp in ("graduate_program", "trainee"):
        pat = dict(_OPP_PATTERNS)[opp]
        if pat.search(body[:1200]):
            return opp
    return "employment"


_TRAILING_PREF_CUE = re.compile(
    r"\b(?:är meriterande|är önskvärt|är ett plus|är en fördel|is preferred|is a plus|is an advantage|is desirable|is optional)\b",
    re.I,
)


def _sentence_strength(sentence: str, section: str, match_start: int) -> str:
    prefix = sentence[max(0, match_start - 48):match_start]
    before = sentence[:match_start]
    after = sentence[match_start:min(len(sentence), match_start + 60)]
    if _NEG_PREFIX.search(prefix):
        return "negated"
    if _REQ_CUE.search(prefix) or re.search(r"\b(?:skall[- ]?krav|ska[- ]?krav|krav:)\b", before, re.I):
        return "required"
    # Never let a trailing ", gärna inom X" downgrade a mandatory experience clause!
    if section == "preferred" or _PREF_CUE.search(prefix) or _TRAILING_PREF_CUE.search(after):
        return "preferred"
    if section == "requirements" or _REQ_CUE.search(after):
        return "required"
    return "stated"


def _clean_quote(text: str, start: int, end: int, max_len: int = 180) -> tuple[int, int, str]:
    n = len(text)
    s_start, s_end = max(0, start), min(n, end)
    left_bound, right_bound = max(0, s_start - 90), min(n, s_end + 90)
    left_seg = text[left_bound:s_start]
    for sep in ("\n", ". ", "! ", "? "):
        idx = left_seg.rfind(sep)
        if idx >= 0:
            left_bound = left_bound + idx + len(sep)
            left_seg = text[left_bound:s_start]
    right_seg = text[s_end:right_bound]
    for sep in ("\n", ". ", "! ", "? "):
        idx = right_seg.find(sep)
        if idx >= 0:
            right_bound = s_end + idx + (1 if sep != "\n" else 0)
            right_seg = text[s_end:right_bound]
    raw_slice = text[left_bound:right_bound]
    ltrim = len(raw_slice) - len(raw_slice.lstrip())
    rtrim = len(raw_slice) - len(raw_slice.rstrip())
    q_start, q_end = left_bound + ltrim, right_bound - rtrim
    if q_end - q_start > max_len:
        q_start = max(q_start, s_start - 30)
        q_end = min(q_end, q_start + max_len)
    return q_start, q_end, text[q_start:q_end]


def extract_evidence(
    title: str,
    text: str,
    *,
    existing_facts: dict[str, Any] | None = None,
    boilerplate: BoilerplateIndex | None = None,
    employer_key: str | None = None,
) -> dict[str, Any]:
    """Single-pass structured semantic evidence extraction (3x-5x faster than v1.1)."""
    title_s = title or ""
    body_s = text or ""
    facts_obj = existing_facts if existing_facts is not None else job_roles.facts(title_s, body_s)
    opp_type = detect_opportunity_type(title_s, body_s, existing_facts=facts_obj)
    has_full_text = len(body_s.strip()) >= MIN_TEXT_CHARS

    # Single pass over seniority_nlp.extract() — derive counts directly without calling features()!
    base_sigs = seniority_nlp.extract(title_s, body_s)
    several_levels = bool(re.search(seniority_nlp.OPEN_LEVELS, body_s, re.I))

    items: list[EvidenceItem] = []
    seen_spans: set[tuple[str, int]] = set()
    boilerplate_suppressed = 0

    def _add(signal: str, section: str, strength: str, polarity: str, start: int, end: int) -> None:
        nonlocal boilerplate_suppressed
        key = (signal, start // 40)
        if key in seen_spans:
            return
        q_start, q_end, quote = _clean_quote(body_s, start, end)
        if not quote or body_s[q_start:q_end] != quote:
            return
        is_bp = False
        if polarity == "positive" and boilerplate is not None:
            is_bp = boilerplate.is_boilerplate(quote, employer_key=employer_key, signal=signal, section=section)
            if is_bp:
                boilerplate_suppressed += 1
        seen_spans.add(key)
        items.append(EvidenceItem(signal, section, strength, polarity, q_start, q_end, quote, is_bp))

    non_neg_years_req: list[int] = []
    years_max_list: list[int] = []
    years_pref_list: list[int] = []
    worked_req = 0
    owns_delivery = 0
    independent = 0
    autonomy_names: set[str] = set()

    for sig in base_sigs:
        if sig.name in ("open_to_new", "receives_guidance", "training_offered", "basic_knowledge"):
            if sig.name == "receives_guidance":
                _, _, sent_ctx = _clean_quote(body_s, sig.start, sig.end, max_len=240)
                if _TECH_SUPPORT_DUTY_RE.search(sent_ctx):
                    continue
            _add(sig.name, sig.section, sig.strength, "positive", sig.start, sig.end)
        elif sig.name == "years":
            _, _, sent_ctx = _clean_quote(body_s, sig.start, sig.end, max_len=240)
            prefix = body_s[max(0, sig.start - 48):sig.start]
            after = body_s[sig.end:min(len(body_s), sig.end + 50)]
            if _NEG_PREFIX.search(prefix):
                _add("no_experience_required", sig.section, "negated", "positive", sig.start, sig.end)
            elif _ALT_PATHWAY.search(sent_ctx):
                # Alternative pathway ("3 years or a relevant university degree"): NOT a mandatory hard barrier!
                _add("flexible_experience", sig.section, "preferred", "positive", sig.start, sig.end)
            elif (
                not _REQ_CUE.search(prefix)
                and (sig.strength == "preferred" or _PREF_CUE.search(prefix) or _TRAILING_PREF_CUE.search(after))
            ):
                if sig.value is not None:
                    years_pref_list.append(int(sig.value))
                # High preferred years (>=4) is neutral, NEVER positive evidence for Profile B!
                if (sig.value or 0) <= 3:
                    _add("years_preferred_low", sig.section, "preferred", "positive", sig.start, sig.end)
            else:
                if sig.value is not None:
                    non_neg_years_req.append(int(sig.value))
                    if sig.value <= 1:
                        _add("years_required_low", sig.section, sig.strength, "positive", sig.start, sig.end)
                    elif sig.value >= 3:
                        _add(f"years_required_{int(sig.value)}p", sig.section, sig.strength, "barrier", sig.start, sig.end)
        elif sig.name == "years_max" and sig.strength != "preferred" and sig.value is not None:
            years_max_list.append(int(sig.value))
        elif sig.name in ("provides_mentorship", "owns_architecture", "technical_lead", "people_manager", "strategic"):
            _, _, sent_ctx = _clean_quote(body_s, sig.start, sig.end, max_len=240)
            if sig.name == "provides_mentorship" and re.search(
                r"\b(?:from a mentor|by a mentor|with a mentor|dedicated mentor|dedikerad mentor|få (?:stöd|en mentor)|guidance from)\b",
                sent_ctx,
                re.I,
            ):
                _add("receives_guidance", sig.section, "stated", "positive", sig.start, sig.end)
                continue
            autonomy_names.add(sig.name)
            _add(sig.name, sig.section, sig.strength, "barrier", sig.start, sig.end)
        elif sig.name == "substantial_experience" and sig.strength == "required":
            _, _, sent_ctx = _clean_quote(body_s, sig.start, sig.end, max_len=240)
            if _INCLUSIVE_RANGE_RE.search(sent_ctx):
                _add("open_to_new", sig.section, "stated", "positive", sig.start, sig.end)
            else:
                _add("substantial_required", sig.section, "required", "barrier", sig.start, sig.end)
        elif sig.name == "worked_before" and sig.strength == "required":
            worked_req += 1
        elif sig.name == "owns_delivery":
            owns_delivery += 1
            autonomy_names.add("owns_delivery")
        elif sig.name == "independent":
            _, _, sent_ctx = _clean_quote(body_s, sig.start, sig.end, max_len=240)
            if not _SUPERVISED_AUTONOMY.search(sent_ctx):
                independent += 1
                autonomy_names.add("independent")

    # Sentence scan for extended early-career semantic signals
    at = 0
    for section, sent in seniority_nlp.sections(body_s):
        found = body_s.find(sent, at)
        if found < 0:
            continue
        at = found + len(sent)
        is_emp_subj = bool(_EMPLOYER_SUBJECT.search(sent)) and not re.search(r"\b(?:du|dig|din|you|your)\b", sent, re.I)
        for sig_name, pat, polarity in _EC_PATTERNS:
            m = pat.search(sent)
            if not m:
                continue
            if is_emp_subj and sig_name in ("experience_explicitly_required", "independent_day_one"):
                continue
            strength = _sentence_strength(sent, section, m.start())
            if polarity == "barrier" and strength == "negated":
                _add("no_experience_required", section, "negated", "positive", found + m.start(), found + m.end())
                continue
            if polarity == "barrier" and strength == "preferred":
                continue
            norm_name = "provides_mentorship" if sig_name == "provides_mentorship_extra" else sig_name
            _add(norm_name, section, strength, polarity, found + m.start(), found + m.end())

        # Written-number Swedish/English experience duration extraction (Section 8)
        if not is_emp_subj:
            for wm in _WORD_YEARS_RE.finditer(sent):
                qualifier = (wm.group(1) or "").lower()
                word_num = (wm.group(2) or "").lower()
                val = _WORD_NUMBERS.get(word_num)
                if val is None:
                    continue
                s_str = _sentence_strength(sent, section, wm.start())
                if s_str == "negated":
                    _add("no_experience_required", section, "negated", "positive", found + wm.start(), found + wm.end())
                elif _ALT_PATHWAY.search(sent):
                    _add("flexible_experience", section, "preferred", "positive", found + wm.start(), found + wm.end())
                elif s_str == "preferred" or _OPEN_OVERRIDE_RE.search(sent):
                    years_pref_list.append(val)
                    if val <= 3:
                        _add("years_preferred_low", section, "preferred", "positive", found + wm.start(), found + wm.end())
                elif qualifier in ("upp till", "up to"):
                    years_max_list.append(val)
                    if val <= 3:
                        _add("years_preferred_low", section, "stated", "positive", found + wm.start(), found + wm.end())
                else:
                    non_neg_years_req.append(val)
                    if val <= 1:
                        _add("years_required_low", section, s_str, "positive", found + wm.start(), found + wm.end())
                    elif val >= 3:
                        _add(f"years_required_{val}p", section, s_str, "barrier", found + wm.start(), found + wm.end())

            # Vague experience expressions preserved without inventing integers (Section 8)
            vm = _VAGUE_EXP_RE.search(sent)
            if vm:
                v_str = _sentence_strength(sent, section, vm.start())
                if v_str == "negated":
                    _add("no_experience_required", section, "negated", "positive", found + vm.start(), found + vm.end())
                elif _INCLUSIVE_RANGE_RE.search(sent):
                    _add("open_to_new", section, "stated", "positive", found + vm.start(), found + vm.end())
                elif _ALT_PATHWAY.search(sent) or _OPEN_OVERRIDE_RE.search(sent) or v_str == "preferred":
                    _add("flexible_experience", section, "preferred", "positive", found + vm.start(), found + vm.end())
                else:
                    _add("substantial_required", section, "required", "barrier", found + vm.start(), found + vm.end())

            # Mandatory prior-experience bullet in requirements section
            if section == "requirements":
                rw = _REQ_WORKED_BULLET_RE.search(sent)
                if rw and _sentence_strength(sent, section, rw.start()) not in ("negated", "preferred"):
                    worked_req += 1

            # Technology-specific negation ("Du behöver inte tidigare ha arbetat med Azure")
            tm = _TECH_NOT_REQUIRED_RE.search(sent)
            if tm:
                _add("flexible_experience", section, "negated", "positive", found + tm.start(), found + tm.end())

    senior_title = bool(_SENIOR_TITLE.search(title_s)) and not bool(_JUNIOR_TITLE.search(title_s))
    junior_title = bool(_JUNIOR_TITLE.search(title_s))
    existing_senior = facts_obj.get("experience_level") == "senior" and not several_levels

    years_req_val = float(max(non_neg_years_req)) if non_neg_years_req else 0.0
    years_max_val = float(max(years_max_list)) if years_max_list else 0.0
    years_pref_val = float(max(years_pref_list)) if years_pref_list else 0.0

    hard_barriers: list[str] = []
    if years_req_val >= 3.0 or (years_req_val >= 2.0 and years_max_val >= 4.0):
        hard_barriers.append(f"years_required>={int(years_req_val)}")
    if senior_title:
        hard_barriers.append("senior_title")
    if existing_senior and "senior_title" not in hard_barriers:
        hard_barriers.append("existing_senior")
    barrier_sigs = {it.signal for it in items if it.polarity == "barrier"}
    for b in ("people_manager", "owns_architecture", "technical_lead", "strategic", "provides_mentorship",
              "substantial_required", "independent_day_one", "experience_explicitly_required"):
        if b in barrier_sigs:
            hard_barriers.append(b)

    # Keep non-boilerplate positive evidence as primary evidence
    pos_items = [it for it in items if it.polarity == "positive" and not it.boilerplate]
    pos_sigs = {it.signal for it in pos_items}
    if several_levels:
        pos_sigs.add("several_levels")

    contradictions: list[str] = []
    if pos_sigs and hard_barriers:
        contradictions = [f"{p}_vs_{hard_barriers[0]}" for p in sorted(pos_sigs)[:3]]

    low_body = body_s.lower()
    sv_hits = sum(low_body.count(w) for w in (" och ", " att ", " för ", " med ", " som "))
    en_hits = sum(low_body.count(w) for w in (" and ", " the ", " with ", " you ", " for "))
    is_english = 1.0 if (en_hits > sv_hits and len(body_s) >= 40) else 0.0

    autonomy_scale = (("strategic", 4), ("owns_architecture", 3), ("technical_lead", 3), ("people_manager", 3),
                      ("provides_mentorship", 3), ("owns_delivery", 2), ("independent", 1))
    autonomy_lvl = next((float(v) for k, v in autonomy_scale if k in autonomy_names or k in barrier_sigs), 0.0)

    feat_vec: dict[str, float] = {
        "open_to_new": 1.0 if "open_to_new" in pos_sigs else 0.0,
        "no_experience_required": 1.0 if "no_experience_required" in pos_sigs else 0.0,
        "potential_over_experience": 1.0 if "potential_over_experience" in pos_sigs else 0.0,
        "gradual_responsibility": 1.0 if "gradual_responsibility" in pos_sigs else 0.0,
        "team_support_experienced": 1.0 if "team_support_experienced" in pos_sigs else 0.0,
        "receives_guidance": 1.0 if "receives_guidance" in pos_sigs else 0.0,
        "training_offered": 1.0 if "training_offered" in pos_sigs else 0.0,
        "flexible_experience": 1.0 if "flexible_experience" in pos_sigs else 0.0,
        "education_accessible": 1.0 if "education_accessible" in pos_sigs else 0.0,
        "supervised_autonomy": 1.0 if "supervised_autonomy" in pos_sigs else 0.0,
        "several_levels": 1.0 if several_levels else 0.0,
        "basic_knowledge": 1.0 if "basic_knowledge" in pos_sigs else 0.0,
        "junior_title": 1.0 if junior_title else 0.0,
        "years_preferred_flag": 1.0 if (years_pref_val > 0 or "years_preferred_low" in pos_sigs) else 0.0,
        "years_required_le_1": 1.0 if (0.0 < years_req_val <= 1.0) else 0.0,
        "positive_signal_count": float(min(10, len(pos_items))),
        "positive_distinct_types": float(len(pos_sigs)),
        "boilerplate_suppressed_count": float(min(10, boilerplate_suppressed)),
        "years_required_val": min(10.0, years_req_val),
        "years_preferred_val": min(10.0, years_pref_val),
        "years_required_ge_3": 1.0 if years_req_val >= 3.0 else 0.0,
        "years_required_ge_5": 1.0 if years_req_val >= 5.0 else 0.0,
        "senior_title": 1.0 if senior_title else 0.0,
        "substantial_required": 1.0 if "substantial_required" in barrier_sigs else 0.0,
        "worked_required": float(min(3, worked_req)),
        "independent_day_one": 1.0 if "independent_day_one" in barrier_sigs else 0.0,
        "experience_explicitly_required": 1.0 if "experience_explicitly_required" in barrier_sigs else 0.0,
        "provides_mentorship": 1.0 if "provides_mentorship" in barrier_sigs else 0.0,
        "owns_architecture": 1.0 if "owns_architecture" in barrier_sigs else 0.0,
        "technical_lead": 1.0 if "technical_lead" in barrier_sigs else 0.0,
        "people_manager": 1.0 if "people_manager" in barrier_sigs else 0.0,
        "strategic": 1.0 if "strategic" in barrier_sigs else 0.0,
        "owns_delivery": float(min(3, owns_delivery)),
        "independent": float(min(3, independent)),
        "autonomy_level": autonomy_lvl,
        "hard_barrier_count": float(len(hard_barriers)),
        "has_contradiction": 1.0 if contradictions else 0.0,
        "text_len_log": round(math.log1p(len(body_s)), 3),
        "has_full_text": 1.0 if has_full_text else 0.0,
        "is_english": is_english,
        "is_regular_employment": 1.0 if opp_type not in STUDENT_OPPORTUNITY_TYPES else 0.0,
    }

    return {
        "opportunity_type": opp_type,
        "has_full_text": has_full_text,
        "evidence": [it.to_dict() for it in pos_items[:6]],
        "barrier_evidence": [it.to_dict() for it in items if it.polarity == "barrier"][:6],
        "hard_barriers": hard_barriers,
        "contradictions": contradictions,
        "boilerplate_suppressed": boilerplate_suppressed,
        "features": feat_vec,
        "years_required": years_req_val if years_req_val > 0 else None,
        "years_preferred": years_pref_val if years_pref_val > 0 else None,
        "extraction_version": EXTRACTION_VERSION,
        "model_version": MODEL_VERSION,
    }


def assess_rule_baseline(
    title: str,
    text: str,
    *,
    profile: str = "B",
    existing_facts: dict[str, Any] | None = None,
    boilerplate: BoilerplateIndex | None = None,
    employer_key: str | None = None,
) -> dict[str, Any]:
    """Deterministic semantic rules with profile-parameterized hard-barrier guards."""
    ext = extract_evidence(title, text, existing_facts=existing_facts, boilerplate=boilerplate, employer_key=employer_key)
    f = ext["features"]
    barriers = list(ext["hard_barriers"])

    y_req = f["years_required_val"]
    if profile == "A":
        if y_req >= 1.0 and f"years_required>={int(y_req)}" not in barriers:
            barriers.append(f"years_required>={int(y_req)}")
        if f["worked_required"] > 0 and "worked_required" not in barriers:
            barriers.append("worked_required")
    elif profile == "B":
        # Profile B (graduate + 6-12m internship): >=2y mandatory professional experience is a barrier unless alternative pathway exists
        if y_req >= 2.0 and not f["flexible_experience"] and not f["education_accessible"] and f"years_required>={int(y_req)}" not in barriers:
            barriers.append(f"years_required>={int(y_req)}")
        if (
            f["worked_required"] >= 2.0
            and not f["flexible_experience"]
            and not f["open_to_new"]
            and not f["no_experience_required"]
            and not f["junior_title"]
            and "worked_required" not in barriers
        ):
            barriers.append("worked_required")
    elif profile == "C":
        barriers = [b for b in barriers if not (b.startswith("years_required>=") and y_req <= 2.0)]
    elif profile == "D":
        barriers = [b for b in barriers if not (b.startswith("years_required>=") and y_req <= 3.0)]
    elif profile == "E":
        barriers = [b for b in barriers if not (b.startswith("years_required>=") and y_req <= 4.0) and b != "substantial_required"]

    pos_strong = (
        f["open_to_new"]
        + f["no_experience_required"]
        + f["junior_title"]
        + f["years_required_le_1"] * (1.0 if profile != "A" else 0.0)
    )
    pos_support = (
        f["potential_over_experience"]
        + f["gradual_responsibility"]
        + f["team_support_experienced"]
        + f["receives_guidance"]
        + f["training_offered"]
        + f["flexible_experience"]
        + f["education_accessible"]
        + f["supervised_autonomy"]
        + f["several_levels"]
        + f["years_preferred_flag"]
    )

    if not ext["has_full_text"] and not f["junior_title"] and not barriers:
        assessment = "insufficient_evidence"
        score = 0.0
    elif barriers:
        severe = any(
            b in barriers
            for b in ("senior_title", "existing_senior", "people_manager", "owns_architecture", "technical_lead", "strategic")
        ) or y_req >= 5.0
        assessment = "explicitly_inaccessible" if severe or len(barriers) >= 2 else "likely_inaccessible"
        score = -1.0 - 0.5 * len(barriers)
    elif pos_strong >= 1.0:
        assessment = "explicitly_accessible"
        score = 3.0 + 0.4 * pos_support
    elif pos_support >= 2.0:
        assessment = "likely_accessible"
        score = 1.5 + 0.5 * pos_support
    elif pos_support >= 1.0:
        assessment = "possibly_accessible"
        score = 0.7 + 0.3 * pos_support
    elif f["owns_delivery"] > 0 or f["independent"] > 0:
        assessment = "likely_inaccessible"
        score = -0.5
    else:
        assessment = "insufficient_evidence"
        score = 0.0

    return {
        **ext,
        "profile": profile,
        "assessment": assessment,
        "score": round(score, 4),
        "hard_barriers": barriers,
    }


def assess_multidimensional(
    title: str,
    text: str,
    *,
    profile: str = "B",
    existing_facts: dict[str, Any] | None = None,
    boilerplate: BoilerplateIndex | None = None,
    employer_key: str | None = None,
    weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Sprint 3.14.7 multidimensional accessibility assessment (Sections 4, 5, 24).

    Maps independent signals into the 5-class taxonomy (`EXPLICIT_JUNIOR`, `JUNIOR_FRIENDLY`,
    `POTENTIALLY_ACCESSIBLE`, `EXPERIENCED_REQUIRED`, `INSUFFICIENT_EVIDENCE`) while preserving
    `advertised_seniority` and `explicit_junior_terminology` as orthogonal fields.
    """
    facts_obj = existing_facts if existing_facts is not None else job_roles.facts(title or "", text or "")
    res = assess_rule_baseline(
        title, text, profile=profile, existing_facts=facts_obj, boilerplate=boilerplate, employer_key=employer_key
    )
    f = res["features"]
    adv_sen = str(facts_obj.get("experience_level") or "unspecified")
    explicit_jun = bool(f["junior_title"] or f["open_to_new"] or adv_sen == "junior")
    barriers = list(res["hard_barriers"])
    uncertainty_reasons: list[str] = []

    if not res["has_full_text"]:
        uncertainty_reasons.append("short_or_missing_description")
    if res["contradictions"]:
        uncertainty_reasons.append("contradictory_signals")
    if explicit_jun and barriers:
        uncertainty_reasons.append("junior_title_contradicts_mandatory_barrier")

    if res["opportunity_type"] in STUDENT_OPPORTUNITY_TYPES:
        acc_class = "INSUFFICIENT_EVIDENCE"
        uncertainty_reasons.append(f"non_ordinary_employment:{res['opportunity_type']}")
    elif barriers:
        acc_class = "EXPERIENCED_REQUIRED"
    elif explicit_jun:
        acc_class = "EXPLICIT_JUNIOR"
    elif res["assessment"] in ("explicitly_accessible", "likely_accessible"):
        acc_class = "JUNIOR_FRIENDLY"
    elif res["assessment"] == "possibly_accessible":
        acc_class = "POTENTIALLY_ACCESSIBLE"
        uncertainty_reasons.append("single_weak_or_implicit_signal")
    elif res["assessment"] in ("likely_inaccessible", "explicitly_inaccessible"):
        acc_class = "EXPERIENCED_REQUIRED"
    else:
        acc_class = "INSUFFICIENT_EVIDENCE"
        if not uncertainty_reasons:
            uncertainty_reasons.append("no_experience_or_accessibility_evidence")

    w = weights if weights is not None else load_model_weights()
    prob = round(score_with_weights(res, w), 4) if w is not None else None
    return {
        "version": MODEL_VERSION,
        "extraction_version": EXTRACTION_VERSION,
        "advertised_seniority": adv_sen,
        "explicit_junior_terminology": explicit_jun,
        "accessibility": acc_class,
        "candidate_profile": CANDIDATE_PROFILES.get(profile, profile),
        "profile_code": profile,
        "opportunity_type": res["opportunity_type"],
        "mandatory_years": res["years_required"],
        "preferred_years": res["years_preferred"],
        "hard_barrier": bool(barriers),
        "hard_barriers": barriers,
        "contradictions": res["contradictions"],
        "uncertainty_reasons": uncertainty_reasons,
        "evidence": res["evidence"],
        "barrier_evidence": res["barrier_evidence"],
        "rule_score": res["score"],
        "model_score": prob,
        "assessment_method": "multidimensional_semantic_v2",
    }


@lru_cache(maxsize=1)
def load_model_weights(path: Path = WEIGHTS_PATH) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("feature_names") != list(FEATURE_NAMES):
            return None
        return doc
    except (OSError, ValueError):
        return None


def score_with_weights(ext: dict[str, Any], weights: dict[str, Any]) -> float:
    """Exact pure-Python linear/LTR scorer matching scikit-learn StandardScaler + linear model."""
    f = ext["features"]
    means = weights["mean"]
    scales = weights["scale"]
    coefs = weights["coef"]
    intercept = float(weights.get("intercept") or 0.0)
    z = intercept
    for i, name in enumerate(FEATURE_NAMES):
        s = float(scales[i]) or 1.0
        z += ((float(f[name]) - float(means[i])) / s) * float(coefs[i])
    if weights.get("kind") == "logistic":
        return 1.0 / (1.0 + math.exp(-max(-30.0, min(30.0, z))))
    return z


def compact_public_summary(
    title: str,
    text: str,
    *,
    allow_recommend: bool = True,
    existing_facts: dict[str, Any] | None = None,
    boilerplate: BoilerplateIndex | None = None,
    employer_key: str | None = None,
    weights: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Build a compact, PII-redacted, quote-verified public summary using exact model-parity scoring."""
    if not allow_recommend:
        return None
    res = assess_rule_baseline(
        title, text, profile="B", existing_facts=existing_facts, boilerplate=boilerplate, employer_key=employer_key
    )
    if res["opportunity_type"] in STUDENT_OPPORTUNITY_TYPES:
        return None
    if res["hard_barriers"]:
        return None
    if not res["evidence"]:
        return None

    # Sprint 3.14.7: Shortcut-free v2.0 deterministic semantic rules outperformed both collinear v1.2
    # weights and 200-ad distilled students on independent human labels (0.7323 vs 0.6630/0.6916 ROC-AUC).
    # Explicit `weights` may still be passed for controlled parity experiments.
    if weights is not None:
        sc = score_with_weights(res, weights)
        if sc < float(weights["threshold"]):
            return None
        assessment = "explicitly_accessible" if res["assessment"] == "explicitly_accessible" else "likely_accessible"
        model_ver = str(weights.get("model_version") or MODEL_VERSION)
    else:
        if res["assessment"] not in ("explicitly_accessible", "likely_accessible"):
            return None
        assessment = res["assessment"]
        model_ver = MODEL_VERSION

    signals: list[str] = []
    best_quote: str | None = None
    for ev in res["evidence"]:
        sig = ev["signal"]
        if sig not in SIGNAL_LABELS:
            continue
        if sig not in signals:
            signals.append(sig)
        if best_quote is None and ev.get("text"):
            q = job_content.redact(ev["text"])[0].strip()
            if q and len(q) >= 12:
                best_quote = q[:160]
    if not signals or not best_quote:
        return None

    return {
        "assessment": assessment,
        "signals": signals[:3],
        "quote": best_quote,
        "model_version": model_ver,
    }


def content_cache_key(title: str, text: str) -> str:
    h = hashlib.sha256()
    h.update(MODEL_VERSION.encode("utf-8"))
    h.update(b"\x00")
    h.update((title or "").encode("utf-8"))
    h.update(b"\x00")
    h.update((text or "")[:6000].encode("utf-8"))
    return h.hexdigest()[:16]
