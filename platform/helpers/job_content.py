"""Public JobSearch text projection and conservative, sentence-bound requirements."""
import csv
from datetime import datetime, time, timezone
from html.parser import HTMLParser
import ipaddress
import re
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

VERSION = 'job-requirements-v6'
# The technology vocabulary, one row per skill: platform/seeds/technology_patterns.csv, also the dbt
# seed bridge_job_skills reads. Lower-case patterns that Python re and DuckDB's RE2 both accept.
SKILLS = {r['skill']: (r['kind'], r['pattern']) for r in csv.DictReader(
    (Path(__file__).resolve().parents[1] / 'seeds/technology_patterns.csv').open(encoding='utf-8'))}


def skill_match(pattern, text):
    """A vocabulary pattern read as dbt reads it (bridge_job_skills, bridge_job_ad_skill): on the lower-cased
    text, with ASCII word boundaries as DuckDB's RE2 has them, so search and trends agree."""
    return re.search(pattern, text.lower(), re.ASCII)
PREFERRED = r'meriterande|önskvärt|en fördel|ett plus|gärna|nice.to.have|preferred|a plus|an advantage'
REQUIRED = r'\bkrav\b|måste|du (?:ska|skall|har)|vi (?:kräver|söker dig som har)|required|must.have|you (?:must|have)|(?:minst|minimum|at least)\s+(?:\d+|ett|två|tre|fyra|fem|sex|sju|åtta|nio|tio|one|two|three|four|five|six|seven|eight|nine|ten)\+?\s*(?:års?|years?|yrs?)'
# Swedish phone numbers: "070 123 45 67", "070.123.45.67", "073 - 123 45 67", "070–1234567", "(08) 123 45 67",
# "+46 (0)70 123 45 67", "+46 (70) 1234567", "46 701-23 45 67". At least nine digits, so "08.00-17.00" stays.
EMAIL = r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}'
_GAP = r"[ \t\u00a0\u202f]*"
_SEP = rf"(?:{_GAP}[.\u2013\u2014-]?{_GAP}\)?{_GAP})"
PHONE = (rf"(?<!\w)(?:(?:\+[1-9]\d{{0,2}}\)?{_GAP}(?:\(0\))?{_SEP}\(?|00{_GAP}[1-9]\d{{0,2}}{_SEP}\(?|\(?0)(?:\d{_SEP}){{7,10}}"
         rf"|46{_GAP}(?:\d{_SEP}){{8}}"
         rf"|\(?0[1-9]\d{{0,2}}\)?{_GAP}[-\u2013\u2014 ]{_GAP}(?:\d{_SEP}){{5,6}})\d(?!\w)")
# A person's name in a contact sentence (redact_names). Capitalised words, so names after a contact
# word are caught without touching the rest of the ad; a one-word name is left, since it cannot be
# told from an employer ("Kontakta Försvarsmakten").
CONTACT_MARK = '[kontaktperson utelämnad]'
_MARKS = r'\[kontakt(?:uppgift|person) utelämnad\]'
_WORD = r"[A-ZÅÄÖÆØÉÈÜ][a-zåäöæøéèüáíóúñç]+(?:-[A-ZÅÄÖÆØÉÈÜ]?[a-zåäöæøéèüáíóúñç]+)?"
PERSON = rf"{_WORD}(?:[ \t]+(?:(?:von|van|de|af|del)[ \t]+)?{_WORD}){{1,3}}"
_ROLES = (r'kontaktpersoner|kontaktperson|kontakter|kontakt|rekryteringsansvarig|rekryterande\s+\w*chef|'
          r'ansvarig\s+rekryterare|rekryterare|rekryteringskonsult|rekryteringspartner|rekryteringsspecialist|'
          r'konsultchef|hr-\w+|fackliga?\s+(?:företrädare|representanter|representant|kontakter|kontakt)|'
          r'contact\s+persons?|recruiters?|recruitment\s+consultant|hiring\s+manager|talent\s+acquisition\s+\w+')
_ASKS = (r'kontakta(?:s\s+av)?|ring|mejla|maila|hör\s+av\s+dig\s+till|vänd\s+dig\s+till|'
         r'frågor[^.\n]{0,40}?\s(?:till|av|hos)|please\s+contact|contact|reach\s+out\s+to|'
         r'get\s+in\s+touch\s+with|questions?[^.\n]{0,40}?\s(?:to|with)')
_FILL = r'(?:gärna|vår|våra|din|er|ansvarig|närmaste|our|your|the)'
_LINK = r'(?:alternativt|eller|samt|och|or|and)'
_CUE = (rf"(?<![\w-])(?i:{_ASKS}|{_ROLES})(?:[ \t]*[:,–—-]+)?\s+(?:(?i:{_FILL}|{_ROLES})(?:[ \t]*[:,–—-]+)?\s+)*"
        rf"|(?<![\w-])(?:Unionen|Saco(?:-S)?|SACO(?:-S)?|Ledarna|Vision|Seko|SEKO|OFR(?:/\w+)?|ST)\s*[:–—-]\s*"
        rf"|{_MARKS}[,;)]?\s*{_LINK}\s+")
_LIST = rf"{PERSON}(?:(?:[ \t]*[,/][ \t]*|[ \t]+{_LINK}[ \t]+){PERSON})*"
# Titles, teams and companies that follow the same words. At either end of the capitalised words they
# are kept ("Talent Partner <name>"); elsewhere, or with under two words left, it is not a person.
NOT_A_NAME = frozenset("""work talent specialist manager partner team engineering recruitment product platform
    ingenjörer data consultant enhetschef om unit system development case assignment group operating don senior
    digital support owners owner consulting tech region kommun stad stads sverige sweden ab center centre service
    services customer person us university universitet högskola avdelning department chef rekryterare recruiter
    hr it cloud azure microsoft google life""".split())
NEGATED = r'inget krav|inte ett krav|krävs inte|not required|not a requirement|no .{0,20}required'
# A heading that introduces requirements: "Krav:", "Vi söker dig som har:", "We believe you have:".
REQUIRED_HEADING = (
    r'^\s*(?:krav|skallkrav|kvalifikationer|qualifications|requirements|must.have|'
    r'vem\s+är\s+du|din\s+profil|om\s+dig|vi\s+söker\s+dig\s+som|who\s+you\s+are|'
    r'your\s+profile|what\s+you\s+bring)\s*[:?]?\s*$'
    r'|(?:du|som|you)\s+(?:har|have|bring)\s*:\s*$'
)
# Spoken languages other than the Swedish and English rule below, named as a skill to have.
LANGUAGES = (r'\b(?:spanska|spanish|tyska|german|franska|french|finska|finnish|norska|norwegian|danska|danish|'
             r'arabiska|arabic|polska|polish|italienska|italian|ryska|russian|kinesiska|chinese|mandarin|'
             r'japanska|japanese|portugisiska|portuguese|nederländska|dutch|turkiska|turkish)\b')
LANGUAGE_CONDITION = (rf'(?:flytande|fluent|proficien\w*|goda kunskaper i)\s+(?:\w+\s+(?:och|and)\s+)?{LANGUAGES}'
                      rf'|{LANGUAGES}[\w-]*\s+(?:i tal och skrift|speaking|written|spoken)')


class PlainHTML(HTMLParser):
    """Empty markup allowlist. Content is subsequently rendered only as text."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'iframe', 'object', 'template'):
            self.hidden += 1
        elif not self.hidden and tag in ('p', 'br', 'li', 'div', 'h1', 'h2', 'h3'):
            self.parts.append('\n')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'iframe', 'object', 'template'):
            self.hidden = max(0, self.hidden - 1)
        elif not self.hidden and tag in ('p', 'li', 'div'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def public_url(value):
    if not isinstance(value, str) or re.search(r'[\s\x00-\x1f\\]', value):
        return None
    try:
        u = urlsplit(value)
        if u.scheme != 'https' or not u.hostname or u.username or u.password or u.port not in (None, 443):
            return None
        if u.hostname == 'localhost' or '.' not in u.hostname:
            return None
        try:
            if not ipaddress.ip_address(u.hostname).is_global:
                return None
        except ValueError:
            pass
        return value
    except ValueError:
        return None


def instant(value, *, deadline=False):
    try:
        d = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if deadline and len(value) == 10:
            d = datetime.combine(d.date(), time.max)
        return (d if d.tzinfo else d.replace(tzinfo=ZoneInfo('Europe/Stockholm'))).astimezone(timezone.utc)
    except (ValueError, TypeError, AttributeError):
        return None


def active(ad, at):
    deadline = instant(ad.get('application_deadline'), deadline=True)
    country = (ad.get('workplace_address') or {}).get('country_code')
    # JobSearch uses its legacy country taxonomy code 199 for Sverige, not ISO SE.
    return (ad.get('removed') is not True and country in (None, 'SE', '199')
            and (deadline is None or deadline >= at))


def redact_names(text):
    """(text with people's names replaced where a contact word or contact detail marks them, how many)."""
    count = 0

    def person(match):
        nonlocal count
        words = match[0].split()
        plain = [not NOT_A_NAME & set(re.split('-', w.casefold())) for w in words]
        if True not in plain:
            return match[0]
        first, last = plain.index(True), len(plain) - plain[::-1].index(True)
        if last - first < 2 or not all(plain[first:last]):
            return match[0]
        count += 1
        return ' '.join(words[:first] + [CONTACT_MARK] + words[last:])

    def listed(match):
        return match[1] + re.sub(PERSON, person, match[2])

    # Until nothing changes: a mark just written is the cue for the name beside it.
    while True:
        before = count
        text = re.sub(rf"({_CUE})({_LIST})", listed, text)
        text = re.sub(rf"()({PERSON})(?=[,:;]?\s*\(?(?i:(?:tel\.?|telefon|tfn|mobil|mob\.?|phone|e-?post|e-?mail|mail|mejl)[:.]?\s*)?{_MARKS}|[ \t]+{_LINK}[ \t]+{_MARKS})",
                      listed, text)
        if count == before:
            return text, count


def redact(text):
    """(text with e-mail addresses, phone numbers and marked contact names replaced, how many)."""
    count = 0
    for pattern in (EMAIL, PHONE):
        text, n = re.subn(pattern, '[kontaktuppgift utelämnad]', text)
        count += n
    text, n = redact_names(text)
    return text, count + n


def public_text(ad):
    description = ad.get('description') or {}
    text = description.get('text')
    origin = 'description.text'
    if not isinstance(text, str) or not text.strip():
        parser = PlainHTML()
        parser.feed(description.get('text_formatted') or '')
        text, origin = ''.join(parser.parts), 'description.text_formatted_as_text'
    # Retain wording and whitespace except disclosed contact redactions.
    text, count = redact(text)
    for contact in ad.get('application_contacts') or []:
        name = contact.get('name') if isinstance(contact, dict) else None
        if name and len(name) > 3:
            text, n = re.subn(r'(?<!\w)' + re.escape(name) + r'(?!\w)', '[kontaktperson utelämnad]', text)
            count += n
    return text, origin, count


# A sentence that expresses clearance/citizenship, required Swedish/English, or hybrid/remote/onsite work.
CLEARANCE = (r'\b(?:säkerhetspröv\w*|säkerhetsklass\w*|säkerhetsskyddslagen|security\s+clearance'
             r'|(?:svenskt?\s+|swedish\s+)(?:medborgarskap|citizenship)'
             r'|(?:krav\s+på|kräver|krävs|require[sd]?)\s+(?:visst\s+)?(?:medborgarskap|citizenship)'
             r'|(?:medborgarskap|citizenship)\s+(?:är\s+ett\s+krav|krävs|required))\b')
_CLEARANCE_NEG = r'\b(?:ingen|inget|inte|ej|utan|oavsett|regardless\s+of|irrespective\s+of)\b[^.\n]{0,30}(?:säkerhetspröv|säkerhetsklass|medborgarskap|security\s+clearance|citizenship)'
_LANG_QUAL = (r'(?:flytande|fluent|proficien\w*|mycket goda?\s+(?:kunskaper\s+i)?|goda?\s+kunskaper\s+i|behärskar'
              r'|talar och skriver|obehindrat|krävs|krav\s+(?:på)?|required'
              r'|(?:i\s+(?:både\s+)?|både\s+i?\s*)tal\s+och\s+skrift|skriftligt\s+och\s+muntligt'
              r'|written\s+and\s+spoken|speaking\s+and\s+writing|in\s+speech\s+and\s+writing)')
_LANG_CODE = (('sv', r'\b(?:svenska|swedish)\b(?!\s+(?:or\s+eu\s+)?(?:driver\'?s?\s+licen|körkort|medborgarskap|citizenship|marknad|företag|myndighet|kron))'),
              ('en', r'\b(?:engelska|english)\b'))
_WORKPLACE_MAP = {'distansarbete': 'remote', 'hybridarbete': 'hybrid', 'arbete på plats': 'onsite'}
_HYBRID_WORK = (r'\b(?:hybridarbete|hybrid-?modell|hybridarbetsplats|hybridupplägg|hybridkontor)\b'
                r'|\bhybrid\b(?!-?\s*(?:cloud|moln|it\b|infra\w*|miljö\w*|network\w*|nätverk\w*|architect\w*|arkitektur\w*|platform\w*|plattform\w*|system\w*|data\b))'
                r'|(?:delvis|partly|partially)\s+(?:på\s+distans|hemifrån|remote)'
                r'|\b(?:flexibel\s+arbetsplats|möjlighet\s+till\s+(?:visst\s+)?distansarbete|arbeta\s+delvis\s+hemifrån|flexible\s+working\s+arrangements?)\b'
                r'|(?:\d+(?:\s*[-–]\s*\d+)?|en|två|tre|fyra|one|two|three|four)\s+(?:dagar?\s+(?:i\s+veckan|per\s+vecka)|days?\s+(?:a|per)\s+week)\s+(?:på\s+(?:kontor\w*|plats|distans)|hemifrån|remote|on[- ]?site|in[- ]?office)'
                r'|distans(?:arbete)?\s*[:–-]\s*(?:upp\s+till\s+)?[1-9]\d?\s*%')
_REMOTE_WORK = (r'helt (?:på distans|hemifrån|remote)|(?<![–-])\b100\s*%\s*(?:på\s+)?(?:distans|remote)(?!\s*:\s*[1-9]\d?\s*%)'
                r'|full(?:y)?[- ]remote|remote[- ](?:first|only)|\b(?:utförs|sker|görs|arbetar du|jobbar du)\s+(?:helt\s+)?på distans'
                r'|distansanställning|\bis an? (?:\w+ )?remote (?:position|role|job)\b|work from anywhere')
_NOT_REMOTE = r'delvis|hybrid|dagar? i veckan|days? (?:a|per) week|ibland|partly|partial|\b(?:not|inte|ej|ingen|no)\b'
_ONSITE_WORK = (r'\barbete\s+på\s+plats\b|\barbetet\s+(?:utförs|sker|görs)\s+(?:huvudsakligen\s+)?på\s+plats\b'
                r'|\bpå\s+plats\s+(?:i\s+våra\s+lokaler|på\s+(?:vårt\s+)?kontor)\b'
                r'|(?:endast|uteslutande|helt|100\s*%)\s+på\s+(?:plats|kontor\w*)|(?:100\s*%\s*|fully\s+|strictly\s+)on[- ]?site\b'
                r'|(?:ingen|inte|ej)\s+(?:möjlighet\s+till\s+)?distans|no\s+remote\s+(?:work|option)|remote\s+work\s+is\s+not\b')


_SENTENCE_SPLIT = re.compile(r'(?<=[!?])\s+|(?<=\.)\s+(?=[A-ZÅÄÖ])')


def _sentences(text):
    for line in (text or '').splitlines():
        if line.strip():
            yield from _SENTENCE_SPLIT.split(line)


def requires_clearance(text):
    """True when the ad states a security clearance or citizenship requirement (and does not negate it)."""
    for s in _sentences(text):
        if re.search(NEGATED, s, re.I) or re.search(_CLEARANCE_NEG, s, re.I):
            continue
        m = re.search(CLEARANCE, s, re.I)
        if not m:
            continue
        if (m.group().casefold().startswith('säkerhetsklass')
                and re.search(r'\berfarenhet\s+(?:av|från|inom)\s+säkerhetsklass', s, re.I)
                and not re.search(r'\b(?:krävs|krav|placerad|tjänst\w*|befattning\w*|säkerhetspröv)', s, re.I)):
            continue
        return True
    return False


def required_languages(text):
    """Spoken/written language codes ('sv', 'en') explicitly required by the ad."""
    found = set()
    for s in _sentences(text):
        if re.search(NEGATED, s, re.I):
            continue
        if re.search(r'\b(?:svenska|swedish)\s+(?:eller|or)\s+(?:engelska|english)\b|\b(?:engelska|english)\s+(?:eller|or)\s+(?:svenska|swedish)\b', s, re.I):
            continue
        for code, lang in _LANG_CODE:
            if (re.search(rf'(?:{_LANG_QUAL}[^.\n]{{0,40}}{lang}|{lang}[^.\n]{{0,40}}{_LANG_QUAL})', s, re.I)
                    and not re.search(rf'(?:{PREFERRED})[^.\n]{{0,40}}{lang}|{lang}[^.\n]{{0,30}}(?:är\s+)?(?:{PREFERRED})', s, re.I)):
                found.add(code)
    return [c for c in ('sv', 'en') if c in found]


def work_mode(text, workplace=None):
    """Normalized work mode ('remote', 'hybrid', 'onsite') from JobTech workplace_model or ad text."""
    mapped = _WORKPLACE_MAP.get((workplace or '').strip().casefold())
    if mapped:
        return mapped
    sents = list(_sentences(text))
    if any(re.search(_HYBRID_WORK, s, re.I) for s in sents):
        return 'hybrid'
    if any(re.search(_REMOTE_WORK, s, re.I) and not re.search(_NOT_REMOTE, s, re.I) for s in sents):
        return 'remote'
    if any(re.search(_ONSITE_WORK, s, re.I) for s in sents):
        return 'onsite'
    return None


_TEAM_SIGNAL = (
    r'\b(?:bygga\s+upp|skala\s+upp|starta\s+upp|etablera|forma|utöka|förstärka|växa)\s+'
    r'(?:ett\s+nytt\s+|ett\s+växande\s+|vårt\s+|en\s+ny\s+)?'
    r'(?:[\w-]+\s+){0,3}?(?:data-?team|bi-?team|utvecklingsteam|tech-?team|team|avdelning|dataplattform|ai-?satsning)\b'
    r'|\b(?:nyinrättad\s+roll|ny\s+roll\s+(?:hos\s+oss|i\s+teamet)|vi\s+(?:växer|expanderar)\s+(?:och\s+söker|kraftigt|snabbt)|storsatsar\s+på)\b'
    r'|\b(?:rekrytera|anställa)\s+(?:[\w-]+\s+){0,3}?(?:utvecklare|data\s+engineers?|analytiker|ingenjörer|teamet|ett\s+team)\b'
    r'|\b(?:build\s+out|build\s+up|scale\s+up|scaling|expanding|establish|hire\s+and\s+grow|grow\s+and\s+lead)\s+'
    r'(?:a\s+new\s+|our\s+|the\s+)?(?:[\w-]+\s+){0,3}?(?:team|engineering\s+org|data\s+platform|data\s+team)\b'
    r'|\b(?:newly\s+created\s+role|greenfield\s+(?:project|platform|initiative))\b'
)
_TEAM_NOISE = r'\b(?:tillsammans\s+med|grow\s+with|build\s+alignment|build\s+frameworks|utvecklingsstandard)\b'


def team_building_signal(text):
    """Return the supporting sentence when an ad signals team-building or hiring expansion, else None."""
    for s in _sentences(text):
        if len(s) < 20 or re.search(_TEAM_NOISE, s, re.I) or re.search(NEGATED, s, re.I):
            continue
        if re.search(_TEAM_SIGNAL, s, re.I):
            return ' '.join(s.split())[:220]
    return None


def requirements(text, ad, skills=None):
    """skills: the vocabulary to read, {label: (kind, pattern)}; SKILLS unless a caller has a wider one."""
    skills = SKILLS if skills is None else skills
    result, seen = [], set()
    heading = None
    for line_number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            heading = None
            continue
        # A line that ends in a colon may be longer ("Det är ett plus om du har erfarenhet inom något av följande:").
        short_heading = ((len(line) < 65 and not re.search(r'[.!?]', line))
                         or (len(line) < 90 and line.rstrip().endswith(':')))
        if short_heading and (line.rstrip().endswith(':') or re.fullmatch(r'\s*(?:krav|skallkrav|kvalifikationer|qualifications|requirements|must.have|meriterande|preferred|vem\s+är\s+du|din\s+profil|om\s+dig|who\s+you\s+are|your\s+profile|what\s+you\s+bring)\s*\??\s*', line, re.I)):
            heading = ('preferred' if re.search(PREFERRED, line, re.I) else
                       'required' if re.search(REQUIRED_HEADING, line, re.I) else None)
        for sentence in _SENTENCE_SPLIT.split(line):
            level = ('ambiguous' if re.search(NEGATED, sentence, re.I) else
                     # Under a "Meriterande:" heading, "du har ..." is still a merit.
                     'preferred' if heading == 'preferred' or re.search(PREFERRED, sentence, re.I) else
                     'required' if re.search(REQUIRED, sentence, re.I) else heading or 'ambiguous')
            observations = [(label, kind) for label, (kind, pattern) in skills.items() if skill_match(pattern, sentence)]
            for kind, pattern in (
                ('seniority', r'\b(?:senior|junior|lead|principal)\b'),
                ('education', r'utbildning|examen|högskol|universitet|degree|bachelor|master|ph\.?d|doktor'),
                ('experience', r'\d+\s*(?:års?|years?)|erfarenhet|experience'),
                ('conditions', r'heltid|deltid|tillsvidare|visstid|provanställning|full.time|part.time'),
                ('conditions', r'personalansvar|people management|manage a team|ledarerfarenhet|medborgarskap|citizenship|säkerhetsprövning|security clearance|svenska.*(?:tal|skrift)|swedish.*(?:fluent|proficien)'),
                ('conditions', LANGUAGE_CONDITION),
                ('responsibilities', r'arbetsuppgifter|du kommer|ansvara|ansvarar|responsibilities|you will'),
                ('benefits', r'friskvård|förmåner|pension|benefits'),
            ):
                match = re.search(pattern, sentence, re.I)
                if match:
                    observations.append((match.group(), kind))
            for label, kind in observations:
                key = (label.casefold(), kind, level, sentence)
                if key not in seen:
                    result.append({'label': label, 'category': kind, 'strength': level,
                                   'source_field': 'description', 'line': line_number, 'quote': sentence})
                    seen.add(key)
    for key, strength in (('must_have', 'required'), ('nice_to_have', 'preferred')):
        raw = ad.get(key)
        items = raw.get('skills') if isinstance(raw, dict) else raw if isinstance(raw, list) else []
        for skill in items or []:
            skill_label = skill.get('label') if isinstance(skill, dict) else skill if isinstance(skill, str) else None
            if skill_label:
                normalized = next((name for name, (_, pattern) in skills.items()
                    if skill_match(pattern, skill_label)), skill_label)
                result.append({'label': normalized, 'category': 'structured_skill', 'strength': strength,
                               'source_field': key + '.skills', 'line': None, 'quote': skill_label})
    return {'version': VERSION, 'requirements': result,
            'limitations': 'Sentence rules and official structured tags; unqualified mentions remain ambiguous. No LLM or suitability score.'}


def label(value):
    return value.get('label') if isinstance(value, dict) else value if isinstance(value, str) else None


def detail(ad, card):
    text, origin, redactions = public_text(ad)
    analysis = requirements(text, ad)
    remote = []
    for line in text.splitlines():
        if re.search(r'distans|hybrid|remote', line, re.I):
            remote.append(line)
    return {**{k: card[k] for k in ('job_id', 'document_hash', 'source_url')},
            'description_text': text, 'text_origin': origin, 'contact_redactions': redactions,
            'application_url': public_url((ad.get('application_details') or {}).get('url')),
            'employment_type': label(ad.get('employment_type')), 'working_hours': label(ad.get('working_hours_type')),
            'duration': label(ad.get('duration')), 'salary': (ad.get('salary_description') or None),
            'salary_type': label(ad.get('salary_type')), 'remote_evidence': remote,
            'analysis': analysis}


def package(ads, cards, generated_at, valid_until, registry_hash, *, remaining=False):
    by_id = {str(a['id']): a for a in ads}
    newest = sorted(cards, key=lambda c: c['job_id'])
    newest.sort(key=lambda c: instant(c['publication_date']), reverse=True)
    return {'schema_version': 1, 'state': 'available', 'generated_at': generated_at,
            'valid_until': valid_until, 'registry_hash': registry_hash,
            'selection': ('Remaining observed active Data/IT advertisements, fetched only when selected.' if remaining else
                'Latest 50 active Data/IT advertisements in the observed JobSearch window; publication instant descending, job_id ascending.'),
            'jobs': [detail(by_id[c['job_id']], c) for c in (newest[50:] if remaining else newest[:50])]}
