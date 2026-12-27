"""Structured early-career accessibility evidence extraction, hard-barrier detection,
and explainable ranking for Swedish and English Data/IT job advertisements.

Separates three orthogonal dimensions (Sprint 3.14):
  1. Role seniority (`junior`, `mid`, `senior`, `unspecified`) — preserved from existing classifiers.
  2. Opportunity type (`employment`, `graduate_program`, `trainee`, `internship`, `lia`, `thesis`, `student_job`, `other`).
  3. Early-career accessibility (`explicitly_accessible`, `likely_accessible`, `possibly_accessible`,
     `insufficient_evidence`, `likely_inaccessible`, `explicitly_inaccessible`).

Every positive signal is traceable to a verified verbatim quote (`text == original[start:end]`)
with PII redacted before any public export. Generic welcoming language never overrides
explicit mandatory barriers.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
import re
from typing import Any

from helpers import job_content, job_roles, seniority_nlp

MODEL_VERSION = "early-career-v1.1"
MIN_TEXT_CHARS = 120

ASSESSMENTS = (
    "explicitly_accessible",
    "likely_accessible",
    "possibly_accessible",
    "insufficient_evidence",
    "likely_inaccessible",
    "explicitly_inaccessible",
)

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
    r"chief|cto|cio|cdo|manager|chef|teamledare|gruppchef|avdelningschef|expert|specialist)\b",
    re.I,
)
_JUNIOR_TITLE = re.compile(
    r"\b(?:junior\w*|jr\.?|entry[- ]?level|associate|nyexaminerad\w*|nyutexaminerad\w*|graduate|trainee)\b",
    re.I,
)

# --- Negation & modality helpers ---
_NEG_PREFIX = re.compile(
    r"\b(?:inte|ej|inga|ingen|utan|behöver inte|krävs inte|kräver inte|inte ett krav|inget krav|"
    r"not|no|never|without|don['’]?t need|do not need|not required|no need|aren['’]?t expected)\b",
    re.I,
)
_PREF_CUE = re.compile(
    r"\b(?:meriterande|önskvärt|ett plus|en fördel|gärna|bonus|inte ett krav|inget krav|"
    r"preferred|nice[- ]to[- ]have|a plus|an advantage|desirable|optional|beneficial|merit|asset)\b",
    re.I,
)
_REQ_CUE = re.compile(
    r"\b(?:krav|krävs|kräver|måste|ska ha|skall ha|minst|dokumenterad|required|must have|"
    r"mandatory|at least|minimum|essential|you have at least|need to have)\b",
    re.I,
)
_EMPLOYER_SUBJECT = re.compile(
    r"\b(?:vi har|vårt företag har|bolaget har|vi är ett|we have over|our company has|founded in)\b",
    re.I,
)

# --- New early-career semantic signals (complementing seniority_nlp.PATTERNS) ---
_EC_PATTERNS: tuple[tuple[str, re.Pattern[str], str], ...] = (
    # Positive learning, flexibility & mentorship signals
    (
        "no_experience_required",
        re.compile(
            r"\b(?:ingen tidigare (?:arbetslivs)?erfarenhet krävs|krävs ingen (?:tidigare )?erfarenhet|"
            r"behöver inte ha (?:tidigare )?(?:arbetslivs)?erfarenhet|"
            r"behöver inte ha \d+ års erfarenhet|"
            r"no (?:prior|previous|formal) (?:work )?experience (?:is )?(?:required|needed)|"
            r"prior experience is not required|professional experience is not required|"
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
            r"\b(?:successivt ta (?:större|mer) ansvar|växa in i rollen|"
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
            r"welcome applications from candidates at different stages|"
            r"oavsett var du är i din karriär|tidigt i din karriär|början av din karriär|"
            r"early in your career|start of your career|at the beginning of your career|"
            r"olika erfarenhetsnivåer|all experience levels|both junior and|"
            r"eller motsvarande (?:erfarenhet|kunskap)|equivalent practical experience)\b",
            re.I,
        ),
        "positive",
    ),
    (
        "education_accessible",
        re.compile(
            r"\b(?:nyexaminerad\w*|nyutexaminerad\w*|snart klar med din utbildning|"
            r"yrkeshögskol\w*|yh-?utbildning|yh-?examen|"
            r"recent(?:ly)? graduat\w*|fresh graduate|new graduate|"
            r"egna projekt|skolprojekt|projekt från utbildningen|lia-?erfarenhet|"
            r"academic (?:or personal )?projects|internship experience accepted|coursework or projects)\b",
            re.I,
        ),
        "positive",
    ),
    # Negative / hard-barrier signals not explicitly distinguished in seniority_nlp
    (
        "independent_day_one",
        re.compile(
            r"\b(?:självständig\w* från dag ett|självgående från start|"
            r"leverera självständigt från (?:dag ett|start)|"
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

# Plain-language signal labels for compact explainable UI (sv / en)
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
    "several_levels": ("Öppen för flera erfarenhetsnivåer", "Open to multiple experience levels"),
    "years_preferred_low": ("Erfarenhetsår anges som meriterande", "Years of experience listed as preferred"),
    "years_required_low": ("Lågt erfarenhetskrav (0–1 år)", "Low experience requirement (0–1 years)"),
}

FEATURE_NAMES: tuple[str, ...] = (
    # Positive evidence features
    "open_to_new",
    "no_experience_required",
    "potential_over_experience",
    "gradual_responsibility",
    "team_support_experienced",
    "receives_guidance",
    "training_offered",
    "flexible_experience",
    "education_accessible",
    "several_levels",
    "basic_knowledge",
    "junior_title",
    "years_preferred_flag",
    "years_required_le_2",
    "positive_signal_count",
    "positive_distinct_types",
    # Barrier / seniority features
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
    # Context features
    "text_len_log",
    "has_full_text",
    "is_english",
    "is_regular_employment",
)


@dataclass(frozen=True)
class EvidenceItem:
    signal: str
    section: str
    strength: str  # required | preferred | negated | stated
    polarity: str  # positive | barrier
    start: int
    end: int
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "signal": self.signal,
            "section": self.section,
            "strength": self.strength,
            "polarity": self.polarity,
            "start": self.start,
            "end": self.end,
            "text": self.text,
        }


def detect_opportunity_type(title: str, text: str, *, existing_facts: dict[str, Any] | None = None) -> str:
    """Classify opportunity type into 8 explicit categories, prioritizing title cues."""
    t = title or ""
    body = text or ""
    for opp, pat in _OPP_PATTERNS:
        if pat.search(t):
            return opp
    # Fallback to existing job_roles opportunity detector for body-level student/internship cues
    f = existing_facts if existing_facts is not None else job_roles.facts(t, body)
    opp_existing = f.get("opportunity")
    if opp_existing in ("lia", "thesis", "internship", "student_job"):
        return str(opp_existing)
    for opp in ("graduate_program", "trainee"):
        pat = dict(_OPP_PATTERNS)[opp]
        if pat.search(body[:1200]):
            return opp
    return "employment"


def _sentence_strength(sentence: str, section: str, match_start: int) -> str:
    prefix = sentence[max(0, match_start - 48):match_start]
    if _NEG_PREFIX.search(prefix):
        return "negated"
    if section == "preferred" or _PREF_CUE.search(sentence):
        return "preferred"
    if section == "requirements" or _REQ_CUE.search(sentence):
        return "required"
    return "stated"


def _clean_quote(text: str, start: int, end: int, max_len: int = 180) -> tuple[int, int, str]:
    """Expand match to clean sentence slice within `text`, verifying exact substring provenance."""
    n = len(text)
    s_start = max(0, start)
    s_end = min(n, end)
    # Expand left/right to sentence boundary within window
    left_bound = max(0, s_start - 90)
    right_bound = min(n, s_end + 90)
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
    q_start = left_bound + ltrim
    q_end = right_bound - rtrim
    if q_end - q_start > max_len:
        q_start = max(q_start, s_start - 30)
        q_end = min(q_end, q_start + max_len)
    quote = text[q_start:q_end]
    return q_start, q_end, quote


def extract_evidence(title: str, text: str) -> dict[str, Any]:
    """Extract structured, quote-verified early-career evidence, hard barriers, and contradictions."""
    title_s = title or ""
    body_s = text or ""
    existing_facts = job_roles.facts(title_s, body_s)
    opp_type = detect_opportunity_type(title_s, body_s, existing_facts=existing_facts)
    has_full_text = len(body_s.strip()) >= MIN_TEXT_CHARS

    # 1. Reuse existing seniority_nlp extraction for years, autonomy, mentorship, open_to_new
    base_sigs = seniority_nlp.extract(title_s, body_s)
    base_feats = seniority_nlp.features(title_s, body_s)

    items: list[EvidenceItem] = []
    seen_spans: set[tuple[str, int]] = set()

    def _add(signal: str, section: str, strength: str, polarity: str, start: int, end: int) -> None:
        key = (signal, start // 40)
        if key in seen_spans:
            return
        q_start, q_end, quote = _clean_quote(body_s, start, end)
        if not quote or body_s[q_start:q_end] != quote:
            return
        seen_spans.add(key)
        items.append(EvidenceItem(signal, section, strength, polarity, q_start, q_end, quote))

    # Map relevant base signals into structured evidence
    for sig in base_sigs:
        if sig.name in ("open_to_new", "receives_guidance", "training_offered", "basic_knowledge"):
            _add(sig.name, sig.section, sig.strength, "positive", sig.start, sig.end)
        elif sig.name == "years":
            # Check negation explicitly right before match
            prefix = body_s[max(0, sig.start - 48):sig.start]
            if _NEG_PREFIX.search(prefix):
                _add("no_experience_required", sig.section, "negated", "positive", sig.start, sig.end)
            elif sig.strength == "preferred":
                _add("years_preferred_low" if (sig.value or 0) <= 3 else "flexible_experience", sig.section, "preferred", "positive", sig.start, sig.end)
            elif sig.value is not None and sig.value <= 1:
                _add("years_required_low", sig.section, sig.strength, "positive", sig.start, sig.end)
            elif sig.value is not None and sig.value >= 3:
                _add(f"years_required_{int(sig.value)}p", sig.section, sig.strength, "barrier", sig.start, sig.end)
        elif sig.name in ("provides_mentorship", "owns_architecture", "technical_lead", "people_manager", "strategic"):
            _add(sig.name, sig.section, sig.strength, "barrier", sig.start, sig.end)
        elif sig.name == "substantial_experience" and sig.strength == "required":
            _add("substantial_required", sig.section, "required", "barrier", sig.start, sig.end)

    # 2. Scan sentence-by-sentence for new early-career semantic signals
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
            # Negated barrier ("du behöver inte vara självgående från dag ett" / "experience is not required")
            if polarity == "barrier" and strength == "negated":
                _add("no_experience_required", section, "negated", "positive", found + m.start(), found + m.end())
                continue
            if polarity == "barrier" and strength == "preferred":
                # Preferred barrier is not a hard barrier
                continue
            _add(sig_name, section, strength, polarity, found + m.start(), found + m.end())

    # 3. Title-level cues & existing seniority guard
    senior_title = bool(_SENIOR_TITLE.search(title_s)) and not bool(_JUNIOR_TITLE.search(title_s))
    junior_title = bool(_JUNIOR_TITLE.search(title_s))
    existing_senior = existing_facts.get("experience_level") == "senior" and not bool(base_feats.get("several_levels"))

    # 4. Aggregate hard barriers (never overridable by generic welcoming language)
    hard_barriers: list[str] = []
    # Recompute non-negated years_required directly from our verified barrier items
    non_neg_years_req = [
        int(sig.value)
        for sig in base_sigs
        if sig.name == "years"
        and sig.value is not None
        and sig.strength != "preferred"
        and not _NEG_PREFIX.search(body_s[max(0, sig.start - 48):sig.start])
    ]
    years_req_val = float(max(non_neg_years_req)) if non_neg_years_req else 0.0
    years_max_val = float(base_feats.get("years_max") or 0.0)
    years_pref_val = float(base_feats.get("years_preferred") or 0.0)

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

    pos_items = [it for it in items if it.polarity == "positive"]
    pos_sigs = {it.signal for it in pos_items}
    if base_feats.get("several_levels"):
        pos_sigs.add("several_levels")

    # 5. Contradictions: encouraging/welcoming signals alongside explicit mandatory hard barriers
    contradictions: list[str] = []
    if pos_sigs and hard_barriers:
        contradictions = [f"{p}_vs_{hard_barriers[0]}" for p in sorted(pos_sigs)[:3]]

    # 6. Build numeric feature vector (strictly aligned with FEATURE_NAMES)
    low_body = body_s.lower()
    sv_hits = sum(low_body.count(w) for w in (" och ", " att ", " för ", " med ", " som "))
    en_hits = sum(low_body.count(w) for w in (" and ", " the ", " with ", " you ", " for "))
    is_english = 1.0 if (en_hits > sv_hits and len(body_s) >= 40) else 0.0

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
        "several_levels": 1.0 if base_feats.get("several_levels") else 0.0,
        "basic_knowledge": 1.0 if "basic_knowledge" in pos_sigs else 0.0,
        "junior_title": 1.0 if junior_title else 0.0,
        "years_preferred_flag": 1.0 if (years_pref_val > 0 or "years_preferred_low" in pos_sigs) else 0.0,
        "years_required_le_2": 1.0 if (0.0 < years_req_val <= 1.0) else 0.0,
        "positive_signal_count": float(min(10, len(pos_items))),
        "positive_distinct_types": float(len(pos_sigs)),
        "years_required_val": min(10.0, years_req_val),
        "years_preferred_val": min(10.0, years_pref_val),
        "years_required_ge_3": 1.0 if years_req_val >= 3.0 else 0.0,
        "years_required_ge_5": 1.0 if years_req_val >= 5.0 else 0.0,
        "senior_title": 1.0 if senior_title else 0.0,
        "substantial_required": 1.0 if "substantial_required" in barrier_sigs else 0.0,
        "worked_required": float(base_feats.get("worked_required") or 0.0),
        "independent_day_one": 1.0 if "independent_day_one" in barrier_sigs else 0.0,
        "experience_explicitly_required": 1.0 if "experience_explicitly_required" in barrier_sigs else 0.0,
        "provides_mentorship": 1.0 if "provides_mentorship" in barrier_sigs else 0.0,
        "owns_architecture": 1.0 if "owns_architecture" in barrier_sigs else 0.0,
        "technical_lead": 1.0 if "technical_lead" in barrier_sigs else 0.0,
        "people_manager": 1.0 if "people_manager" in barrier_sigs else 0.0,
        "strategic": 1.0 if "strategic" in barrier_sigs else 0.0,
        "owns_delivery": float(base_feats.get("owns_delivery") or 0.0),
        "independent": float(base_feats.get("independent") or 0.0),
        "autonomy_level": float(base_feats.get("autonomy") or 0.0),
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
        "features": feat_vec,
        "years_required": years_req_val if years_req_val > 0 else None,
        "years_preferred": years_pref_val if years_pref_val > 0 else None,
        "model_version": MODEL_VERSION,
    }


def assess_rule_baseline(title: str, text: str, *, profile: str = "B") -> dict[str, Any]:
    """Baseline D: High-precision deterministic semantic rules with strict hard-barrier guards.

    Profiles:
      - 'A' (Graduate, 0 yr): blocks years_required >= 2 and worked_required.
      - 'B' (Early career, 6-12m internship/practical — primary persona): blocks years_required >= 3 and hard barriers.
      - 'C' (Junior professional, 1-3 yr): blocks years_required >= 4 and senior leadership barriers.
    """
    ext = extract_evidence(title, text)
    f = ext["features"]
    barriers = list(ext["hard_barriers"])

    # Profile-specific barrier adjustments
    y_req = f["years_required_val"]
    if profile == "A":
        if y_req >= 2.0 and f"years_required>={int(y_req)}" not in barriers:
            barriers.append(f"years_required>={int(y_req)}")
        if f["worked_required"] > 0 and "worked_required" not in barriers:
            barriers.append("worked_required")
    elif profile == "C":
        barriers = [b for b in barriers if not (b.startswith("years_required>=") and y_req <= 3.0)]

    pos_strong = (
        f["open_to_new"]
        + f["no_experience_required"]
        + f["junior_title"]
        + f["years_required_le_2"] * (1.0 if profile != "A" else 0.0)
    )
    pos_support = (
        f["potential_over_experience"]
        + f["gradual_responsibility"]
        + f["team_support_experienced"]
        + f["receives_guidance"]
        + f["training_offered"]
        + f["flexible_experience"]
        + f["education_accessible"]
        + f["several_levels"]
        + f["years_preferred_flag"]
    )

    if not ext["has_full_text"] and not f["junior_title"] and not barriers:
        assessment = "insufficient_evidence"
        score = 0.0
    elif barriers:
        # Hard barriers ALWAYS override welcoming language.
        severe = any(
            b in barriers
            for b in ("senior_title", "people_manager", "owns_architecture", "technical_lead", "strategic")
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


def compact_public_summary(title: str, text: str, *, allow_recommend: bool = True) -> dict[str, Any] | None:
    """Build a compact, PII-redacted, quote-verified public summary for delivery JSON (`features.json` / `links.json`).

    Returns None when the ad is not recommended (preserving payload budget and zero clutter).
    Only promotes ads with zero hard barriers, regular employment, and verified verbatim evidence.
    """
    res = assess_rule_baseline(title, text, profile="B")
    if not allow_recommend:
        return None
    if res["opportunity_type"] in STUDENT_OPPORTUNITY_TYPES:
        return None
    if res["hard_barriers"]:
        return None
    if res["assessment"] not in ("explicitly_accessible", "likely_accessible"):
        return None
    if not res["evidence"]:
        return None

    # Deduplicate signal codes and pick the strongest verified, PII-redacted quote from SIGNAL_LABELS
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
        "assessment": res["assessment"],
        "signals": signals[:3],
        "quote": best_quote,
        "model_version": MODEL_VERSION,
    }


def content_cache_key(title: str, text: str) -> str:
    """Stable 16-char SHA-256 cache key invalidated automatically on MODEL_VERSION or content change."""
    h = hashlib.sha256()
    h.update(MODEL_VERSION.encode("utf-8"))
    h.update(b"\x00")
    h.update((title or "").encode("utf-8"))
    h.update(b"\x00")
    h.update((text or "")[:6000].encode("utf-8"))
    return h.hexdigest()[:16]
