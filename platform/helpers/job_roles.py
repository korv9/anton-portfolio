"""What a Data/IT ad says about the job, as rules: its role category (title first, text second),
seniority (a senior title, a junior word, the years of experience asked) and full remote work.

history.py tags every ad of the year with its role; features.py gives the board each open ad's
facts, which the role, level and place filters read.
"""
from __future__ import annotations

import re

# Title first, in this order; the first that matches names the role.
ROLE_PATTERNS = (
    ("analytics_engineering", r"analytics.?engineer"),
    ("data_engineering", r"data.?engineer|dataingenjör|data.?platform|dataplattform|\betl\b|data.?warehouse|\bdwh\b|data.?arkitekt|data.?architect"),
    ("data_science", r"data.?scien\w*|datavetare"),
    ("ml_engineering", r"machine.?learning|\bml.?(?:engineer|ops)|mlops|maskininlärning|deep.?learning|djupinlärning|computer.?vision"),
    ("applied_ai", r"\bai\b|artificial intelligence|\bllm|\bgen[- ]?ai\b|generativ"),
    ("bi", r"\bbi\b|business intelligence|power bi|rapportutvecklare"),
    ("data_analysis", r"data.?anal|\w*analytiker\b|\banalyst\b"),
    ("python_backend", r"python|back.?end"),
    ("fullstack", r"full.?stack"),
    ("frontend", r"front.?end|react|ux.?utvecklare|webbutvecklare"),
    ("security", r"cyber.?security|it[- ]?säkerhet|informationssäkerhet|security.?engineer|soc[- ]?analyst|pentest|appsec|devsecops"),
    ("devops_cloud", r"\bdevops\b|\bsre\b|site reliability|cloud.?engineer|cloud.?specialist|platform.?engineer|infrastruktur|systemadministratör|sysadmin|nätverkstekniker|network.?engineer|drifttekniker"),
    ("qa_test", r"\bqa\b|quality assurance|test.?engineer|testingenjör|testautomatiser|testledare|\btestare\b|kvalitetssäkr"),
    ("embedded", r"\bembedded\b|inbyggda system|firmware|\bfpga\b|\bplc\b"),
    ("architecture", r"lösningsarkitekt|solution.?architect|enterprise.?architect|it[- ]?arkitekt|systemarkitekt|cloud.?architect"),
    ("it_management", r"projektledare|project.?manager|product.?owner|produktägare|scrum.?master|agile.?coach|systemförvaltare|applikationsförvaltare|engineering.?manager|it[- ]?chef|kravanalytiker|verksamhetsutvecklare"),
    ("it_support", r"supporttekniker|helpdesk|servicedesk|service.?desk|it[- ]?tekniker|datatekniker|it[- ]?support|teknisk support|systemspecialist|applikationsspecialist|it[- ]?specialist"),
)
# The board's role profiles (the role filter, Upcoming roles and contracts use these keys) and the
# role categories each covers. A generic developer title is a systems developer ("software").
PROFILES = {
    "data_engineer": ("data_engineering",), "analytics_engineer": ("analytics_engineering",),
    "data_analyst": ("data_analysis",), "bi_developer": ("bi",), "data_scientist": ("data_science",),
    "ml_engineer": ("ml_engineering", "applied_ai"), "frontend_developer": ("frontend",),
    "systems_developer": ("python_backend", "fullstack", "software"),
}
# What a procurement's title and descriptions ask for, read as the role profiles a supplier would
# staff it with (contract_roles): a reading of the contract, not a vacancy.
CONTRACT_PATTERNS = (
    ("data_engineer", r"data.?plattform\w*|data.?platform|data.?warehouse|datalager|\betl\b|dataintegration"
                      r"|data.?engineer\w*|databricks|microsoft fabric|datamigrering"),
    ("analytics_engineer", r"analytics engineer\w*|\bdbt\b"),
    ("data_analyst", r"dataanalys\w*|analystjänst\w*|statistik\w*|analytiker\w*|data analys\w*"),
    ("bi_developer", r"business intelligence|\bbi\b|beslutsstöd\w*|power bi|\bqlik\w*|tableau"),
    ("data_scientist", r"data science|maskininlärning|machine learning|artificiell intelligens|\bai\b|prediktiv\w*"),
    ("ml_engineer", r"mlops|ml.?engineer\w*|ai.?plattform\w*|språkmodell\w*|\bllm\w*"),
    ("frontend_developer", r"webbplats\w*|webbutveckling|webbdesign|frontend|användargränssnitt|intranät\w*|e-tjänst\w*"),
    ("systems_developer", r"systemutveckling|programvaruutveckling|applikationsutveckling|mjukvaruutveckling"
                          r"|utveckling och förvaltning|systemförvaltning|applikationsförvaltning|it-konsult\w*"),
)
# A generic developer title (including Swedish compounds like Javautvecklare, Applikationsutvecklare)
# is Python backend when the ad names Python, else generic software developer.
GENERIC_DEV = r"\w*utvecklare\b|software (?:engineer|developer)|\bdeveloper\b|\bprogrammerare\b"
# "arkitekt"/"architect" is a senior title; "Arkitektur"/"Architecture" in a title is not.
# "erfaren"/"erfarna" is senior; "erfarenhet" ("ingen tidigare erfarenhet krävs") is NOT.
SENIOR = r"\b(?:senior\w*|lead|principal|staff|sr|chef|head of|erfar(?:en|na)|\w*arkitekt(?!ur)\w*|\w*architect(?!ure)\w*)\b"
JUNIOR = r"\b(?:junior\w*|graduate|trainee\w*|jr|nyexad\w*|nyexaminerad\w*|nyutexaminerad\w*|entry.level|blivande)\b"
# Negative context where "junior" or "blivande" in body text does NOT describe a junior vacancy.
JUNIOR_FALSE_LEAD = r"(?:mentor\w*|coach\w*|handled\w*|stött\w*|guid\w*|leda|lead|supporting|helping)\s+(?:\w+\s+){0,3}$"
JUNIOR_FALSE_TRAIL = r"^\s+(?:kolleg\w*|teammedlem\w*|utvecklare\s+i\s+teamet)"
# Graduate (true junior): a junior word in the title, or the text says the role is for new graduates
# or asks no experience. "Graduate degree" is a postgraduate degree, and "blivande kollegor" (future
# colleagues) is no junior word, so neither counts.
GRADUATE_TITLE = r"\b(?:junior\w*|jr|trainee\w*|graduate|nyexad\w*|nyexaminerad\w*|nyutexaminerad\w*|entry.level)\b"
GRADUATE_TEXT = (
    r"\b(?:nyexad\w*|nyexaminerad\w*|nyutexaminerad\w*|nyutbildad\w*|snart färdigutbildad\w*"
    r"|new grads?|recent(?:ly)? graduated?|trainee\w*|talent program\w*"
    r"|graduate[- ]?(?:program\w*|role|position|tjänst|trainee\w*)|entry.level"
    r"|i början av (?:din )?karriär\w*|tidigt i (?:din )?karriär\w*|early in (?:your )?career"
    r"|(?:ingen|inga)\s+(?:tidigare\s+)?(?:arbets|yrkes)?erfarenhet\w*\s+(?:krävs|behövs|är ett krav)"
    r"|no (?:prior |previous )?(?:work |professional )?experience (?:is )?(?:required|needed|necessary)"
    r"|direkt (?:efter|från) (?:examen|skolan|studierna|utbildningen))\b"
)
NUMBERS = {"noll": 0, "zero": 0, "ett": 1, "one": 1, "två": 2, "two": 2, "tre": 3, "three": 3, "fyra": 4, "four": 4, "fem": 5,
           "five": 5, "sex": 6, "six": 6, "sju": 7, "seven": 7, "åtta": 8, "eight": 8, "nio": 9, "nine": 9,
           "tio": 10, "ten": 10}
_N = r"(\d{1,2}|" + "|".join(NUMBERS) + r")"
# Upper-bounded ranges: "upp till 2 års erfarenhet", "up to 3 years of experience", "max 2 år" -> (0, N).
YEARS_UP_TO = (
    r"\b(?:upp till|up to|max(?:imalt)?|högst)\s+(?:cirka\s+|ca\.?\s+|omkring\s+|around\s+|approx\.?\s*)?"
    + _N + r"\s*(?:års?|years?'?|yrs)\b"
)
# Explicit ranges: "1-3 års erfarenhet", "0–2 years of experience", "1 till 3 år", "2 to 4 yrs".
YEARS_RANGE = (
    r"\b" + _N + r"\s*(?:[-–—]|\btill\b|\bto\b)\s*" + _N
    + r"\s*(?:års?|years?'?|yrs)\s+(?:[\w/+#&-]+\s+){0,6}?(?:\w*erfarenhet\w*|experience|arbete)\b"
    + r"|\b(?:minst|minimum|at least|cirka|ca|omkring|around)?\s*" + _N
    + r"\s*(?:[-–—]|\btill\b|\bto\b)\s*" + _N + r"\s*(?:års?|years?'?|yrs)\b"
)
# "4+ years of professional team-based software development experience", "Minst 4 års arbete",
# "minst fem år": a number, then up to six words before the experience word, or "minst/at least".
YEARS = (r"\(?" + _N + r"\s*\+?\s*\)?\s*(?:års?|years?'?|yrs)\s+(?:[\w/+#&-]+\s+){0,6}?(?:\w*erfarenhet\w*|experience|arbete)\b"
         r"|\b(?:minst|minimum|at least)\s+" + _N + r"\s*\+?\s*(?:års?|years?)\b")
# "flerårig", "flera års", "several years": no number, read as three years.
# Only with experience wording close by: "pågår under flera år" and "mångårigt samarbete" are no ask.
SEVERAL = (r"\b(?:flerårig\w*|mångårig\w*|flera års?|several years|many years|multiple years)"
           r"\s+(?:[\w/+#&-]+\s+){0,4}?(?:\w*erfarenhet\w*|experience)\b")
# A number after these words is the company's own age or record, not an ask: "Vi har 12 års erfarenhet".
COMPANY_LEAD = r"(?:\bvi har|\bwe have|\bföretaget har|\bbolaget har|\bwith over|\bmed över|\bfor over|\bi över)\s*$"
# Meriterande / nice-to-have lead before a years mention: not a hard minimum requirement.
PREFERRED_YEAR_LEAD = (
    r"(?:\bmeriterande\b|\bgärna\b|\bett plus\b|\bbonus\b|\bönskvärt\b|\bfördel\b"
    r"|\bnice to have\b|\bpreferred\b|\bdesirable\b|\badvantage\b|\bplus if\b)"
)
# Hybrid work is still work at the ad's own office, so only full-remote wording widens the place.
FULL_REMOTE = (r"helt (?:på distans|hemifrån|remote)|100\s*%\s*(?:på\s+)?(?:distans|remote)|full(?:y)?[- ]remote"
               r"|remote[- ](?:first|only)|\b(?:utförs|sker|görs|arbetar du|jobbar du)\s+(?:helt\s+)?på distans"
               r"|distansanställning|\bis an? (?:\w+ )?remote (?:position|role|job)\b|work from anywhere")
# Partial remote ("på distans en dag i veckan") or a negation ("Remote work is not available").
NOT_FULL_REMOTE = r"delvis|hybrid|dagar? i veckan|days? (?:a|per) week|ibland|partly|partial|\b(?:not|inte|ej|ingen|no)\b"
# A role read from "analytiker"/"analyst" or "backend" needs this in the ad as well.
DATA_CONTEXT = (r"\bsql\b|power bi|\bbi\b|statisti|datamängd|\bdatasets?\b|dataanalys|analys av data"
                r"|analys\w* (?:large |stora )?data|data.?driven|data science")


def role(headline: str, text: str, python: str | None = None) -> tuple[str, bool]:
    """(role category, read from the title). A role found only in the body is marked uncertain.

    python: how strongly the ad asks for Python (required, preferred, ambiguous) or None.
    "analytiker"/"analyst" is data analysis only with data wording in the ad, "backend" is Python
    backend only when the title names Python or the ad requires it, a generic developer title
    ("Systemutvecklare", "Software Engineer") is Python backend when the ad names Python, and a
    bare "AI" in the body (company boilerplate: "data, AI, molntjänster") names no role.
    """
    data = bool(re.search(DATA_CONTEXT, text or "", re.I))
    for source, from_title in ((headline, True), (text[:600], False)):
        for name, pattern in ROLE_PATTERNS:
            for m in re.finditer(pattern, source or "", re.I):
                word = m.group().casefold()
                if ((name == "data_analysis" and not word.startswith("data") and not data)
                        or (name == "python_backend" and word != "python" and python != "required")
                        or (name == "applied_ai" and word == "ai" and not from_title)):
                    continue
                return name, from_title
        if from_title and python and re.search(GENERIC_DEV, headline or "", re.I):
            return "python_backend", True
        if from_title and re.search(GENERIC_DEV, headline or "", re.I):
            return "software", True
    # Secondary skill-signature fallback on body text when neither title nor intro names a role.
    body = text or ""
    if re.search(r"\b(?:databricks|pyspark|snowflake|apache\s+airflow|delta\s+lake)\b", body, re.I):
        return "data_engineering", False
    if re.search(r"\bpower\s*bi\b", body, re.I) and re.search(r"\b(?:dax|qlik|tableau|power\s+query)\b", body, re.I):
        return "bi", False
    if re.search(r"\bkubernetes\b", body, re.I) and re.search(r"\b(?:terraform|helm|ansible|argocd)\b", body, re.I):
        return "devops_cloud", False
    return "other", False


CPV_ROLE_PREFIXES = (
    ("data_engineer", ("7231", "7232", "7230")),
    ("bi_developer", ("7221248", "4848")),
    ("security", ("7221273", "72611")),
    ("devops_cloud", ("7250", "7225", "7270", "7261")),
    ("it_management", ("72224", "72221")),
    ("frontend_developer", ("72413", "72415", "7242")),
    ("systems_developer", ("72262", "72212", "7223", "7224", "7220", "4800")),
)


def cpv_roles(cpv_codes: list[str] | None) -> list[list[str]]:
    """[[profile, 'CPV <code>'], ...] inferred from 8-digit TED CPV sub-codes."""
    if not cpv_codes:
        return []
    out, seen = [], set()
    for code in cpv_codes:
        digits = re.sub(r"[^0-9]", "", str(code or ""))
        for name, prefixes in CPV_ROLE_PREFIXES:
            if name not in seen and any(digits.startswith(p) for p in prefixes):
                seen.add(name)
                out.append([name, f"CPV {digits}"])
    return out


def contract_roles(text: str, cpv_codes: list[str] | None = None) -> list[list[str]]:
    """[[profile, the words or CPV code found], ...] for each role profile a procurement's title,
    descriptions, or CPV sub-codes name: a reading of what the contract needs, not a vacancy."""
    out, seen = [], set()
    for name, pattern in CONTRACT_PATTERNS:
        m = re.search(pattern, text or "", re.I)
        if m:
            seen.add(name)
            out.append([name, m.group()])
    for name, evidence in cpv_roles(cpv_codes):
        if name not in seen:
            seen.add(name)
            out.append([name, evidence])
    return out


def _parse_num(token: str) -> int:
    return int(token) if token.isdigit() else NUMBERS[token.casefold()]


def _is_preferred_context(text: str, pos: int) -> bool:
    """True when the immediate sentence fragment before pos frames the years as nice-to-have."""
    lead = text[max(0, pos - 55):pos]
    # Stay within the current sentence/line so a previous bullet does not leak.
    lead = re.split(r"[.!?\n]", lead)[-1]
    return bool(re.search(PREFERRED_YEAR_LEAD, lead, re.I))


def _up_to_spans(text: str) -> list[tuple[int, int, int]]:
    """[(start, end, upper_bound), ...] for 'upp till N år' / 'up to N years'."""
    out = []
    for m in re.finditer(YEARS_UP_TO, text, re.I):
        if re.search(COMPANY_LEAD, text[max(0, m.start() - 30):m.start()], re.I):
            continue
        num = _parse_num(m.group(1))
        if 0 <= num <= 15:
            out.append((m.start(), m.end(), num))
    return out


def years_range(text: str, *, required_only: bool = False) -> tuple[int | None, int | None]:
    """(years_min, years_max) asked by the ad; preserves explicit ranges like '1-3 år' and
    upper-bounded phrases like 'upp till 2 år' -> (0, 2)."""
    text = text or ""
    up_to = _up_to_spans(text)
    ranges: list[tuple[int, int]] = []
    for start, _, hi in up_to:
        if required_only and _is_preferred_context(text, start):
            continue
        ranges.append((0, hi))
    for m in re.finditer(YEARS_RANGE, text, re.I):
        if re.search(COMPANY_LEAD, text[max(0, m.start() - 30):m.start()], re.I):
            continue
        if required_only and _is_preferred_context(text, m.start()):
            continue
        nums = [_parse_num(g) for g in m.groups() if g]
        if len(nums) == 2 and nums[0] <= nums[1] <= 15:
            ranges.append((nums[0], nums[1]))
    if ranges:
        return min(lo for lo, _ in ranges), max(hi for _, hi in ranges)
    found = years_asked(text, required_only=required_only)
    if not found:
        return None, None
    return min(found), max(found)


def years_asked(text: str, *, required_only: bool = False) -> list[int]:
    """Years of experience the ad asks for; 'several years' counts as three. Over 15 is not an ask."""
    text = text or ""
    up_to = _up_to_spans(text)
    found: list[int] = []
    for m in re.finditer(YEARS, text, re.I):
        if re.search(COMPANY_LEAD, text[max(0, m.start() - 30):m.start()], re.I):
            continue
        if any(s <= m.start() < e for s, e, _ in up_to):
            continue
        if required_only and _is_preferred_context(text, m.start()):
            continue
        for n in m.groups():
            if n:
                val = _parse_num(n)
                if val <= 15:
                    found.append(val)
    for m in re.finditer(SEVERAL, text, re.I):
        if required_only and _is_preferred_context(text, m.start()):
            continue
        found.append(3)
        break
    return found


def has_junior_signal(headline: str, text: str) -> bool:
    """True when the title names a junior/graduate/trainee role, or the body does without
    mentoring/colleague false-positive context ('coachar juniora kollegor', 'blivande kollegor')."""
    if re.search(JUNIOR, headline or "", re.I):
        return True
    body = text or ""
    for m in re.finditer(JUNIOR, body, re.I):
        lead = body[max(0, m.start() - 40):m.start()]
        trail = body[m.end():min(len(body), m.end() + 40)]
        if re.search(JUNIOR_FALSE_LEAD, lead, re.I):
            continue
        if m.group(0).casefold() == "blivande" and re.search(JUNIOR_FALSE_TRAIL, trail, re.I):
            continue
        if m.group(0).casefold() == "graduate" and re.match(r"\s+degree\b", trail, re.I):
            continue
        return True
    return False


def is_graduate(headline: str, text: str, senior: bool, years_min: int | None) -> bool:
    """A true junior role for a new graduate: no senior title, no required experience beyond a range
    starting at zero ('0-2 år' and 'upp till 2 år' are fine; '1-3 år', '1 år' and 'flera års' are not
    unless framed as meriterande/preferred), and a junior word in the title or new-graduate wording in
    the text."""
    if senior:
        return False
    effective_min = years_range(text, required_only=True)[0] if text else years_min
    if effective_min is not None and effective_min > 0:
        # Broad ads ("oavsett om du har flera års erfarenhet ... eller är i början av din karriär")
        # explicitly welcome new graduates even when SEVERAL matched "flera års erfarenhet".
        only_several = not re.search(YEARS_RANGE, text or "", re.I) and not re.search(YEARS, text or "", re.I)
        if not (only_several and re.search(GRADUATE_TEXT, text or "", re.I)):
            return False
    return bool(re.search(GRADUATE_TITLE, headline or "", re.I) or re.search(GRADUATE_TEXT, text or "", re.I))


def classify_experience(junior: bool, senior: bool, years_min: int | None, years_max: int | None) -> str | None:
    """Pre-classified seniority bucket: junior (0-2 yrs, max <= 3), mid (3-4 yrs or wide ranges like 1-5/2-5),
    or senior (5+ yrs, senior title, or wide senior-leaning ranges like 2-8 yrs)."""
    if senior or (years_min is not None and years_min >= 5):
        return "senior"
    if years_min is not None:
        if years_min >= 3:
            return "mid"
        if years_max is not None and years_max >= 4:
            return "senior" if (years_min >= 2 and years_max >= 7) else "mid"
        return "junior"
    if junior:
        return "junior"
    if years_max is not None:
        return "junior" if years_max <= 2 else ("senior" if years_max >= 5 else "mid")
    return None


def remote_quote(text: str) -> str | None:
    """The first sentence that states full remote work, without partial or negated wording."""
    for sentence in re.split(r"\n|(?<=[.!?])\s+", text or ""):
        if re.search(FULL_REMOTE, sentence, re.I) and not re.search(NOT_FULL_REMOTE, sentence, re.I):
            return sentence.strip()
    return None


def facts(headline: str, text: str, workplace: str | None = None) -> dict:
    """The board's facts of one ad. remote: JobTech's workplace model Distansarbete, or full-remote
    wording in the text; Hybridarbete is not remote. The role is the title's only: the board's role
    profiles list an ad by what it is called, not by a role its body mentions. False and empty ones,
    and the role "other", are left out to keep features.json small."""
    y_min, y_max = years_range(text)
    remote = workplace == "Distansarbete" or (workplace != "Arbete på plats" and remote_quote(text) is not None)
    name, from_title = role(headline, text)
    is_junior = has_junior_signal(headline, text)
    is_senior = bool(re.search(SENIOR, headline or "", re.I))
    level = classify_experience(is_junior, is_senior, y_min, y_max)
    graduate = is_graduate(headline, text, is_senior, y_min)
    out = {
        "role": name if from_title else None,
        "remote": remote,
        "junior": is_junior,
        "senior": is_senior,
        "years": y_max,
        "years_min": y_min if (y_min is not None and y_min != y_max) else None,
        "years_max": y_max if (y_min is not None and y_min != y_max) else None,
        "experience_level": level,
        "graduate": graduate,
    }
    return {k: v for k, v in out.items() if v is not None and v is not False and v != "other"}


if __name__ == "__main__":
    assert role("Data Engineer", "")[0] == "data_engineering"
    assert role("Data Scientist", "")[0] == "data_science"
    assert role("Systemutvecklare .NET", "")[0] == "software"
    assert role("Systemutvecklare", "", python="required")[0] == "python_backend"
    assert contract_roles("Ramavtal för BI och beslutsstöd, Power BI") == [["bi_developer", "BI"]]
    assert contract_roles("Drift av servrar") == []
    assert facts("Senior Data Engineer", "Minst 5 års erfarenhet. Arbetet sker helt på distans.") == {
        "role": "data_engineering", "remote": True, "senior": True, "years": 5, "experience_level": "senior"}
    assert facts("Junior BI-utvecklare", "Hybrid, två dagar i veckan på distans.") == {
        "role": "bi", "junior": True, "experience_level": "junior", "graduate": True}
    assert facts("Data Engineer", "Vi söker dig med 1-3 års erfarenhet av Python.") == {
        "role": "data_engineering", "years": 3, "years_min": 1, "years_max": 3, "experience_level": "junior"}
    assert facts("Junior Data Engineer", "Vi söker dig med 1-3 års erfarenhet.").get("graduate") is None
    assert facts("Junior Data Engineer", "Har du 0-2 års erfarenhet?")["graduate"] is True
    assert facts("Utvecklare", "Passar dig som är nyexaminerad.")["graduate"] is True
    assert facts("Utvecklare", "Ingen tidigare erfarenhet krävs.")["graduate"] is True
    assert facts("Data Engineer", "Du coachar juniora kollegor.").get("graduate") is None
    assert facts("Utvecklare", "Dina blivande kollegor.").get("graduate") is None
    assert facts("Data Scientist", "Master's or graduate degree in statistics.").get("graduate") is None
    assert facts("Junior utvecklare", "Minst 2 års erfarenhet av Java.").get("graduate") is None
    assert facts("Senior Trainee Lead", "").get("graduate") is None
    assert years_asked("Vi har 12 års erfarenhet av konsulting.") == []
    assert facts("Projektledare", "") == {"role": "it_management"}
    assert facts("IT-projektledare", "Du leder en Data Engineer och en BI-utvecklare.") == {"role": "it_management"}
    assert facts("Utvecklare", "", "Distansarbete") == {"role": "software", "remote": True}
    assert facts("Utvecklare", "Arbetet sker helt på distans.", "Arbete på plats") == {"role": "software"}
    print("ok")
