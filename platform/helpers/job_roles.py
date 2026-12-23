"""What a Data/IT ad says about the job, as rules: its role category (title first, text second),
seniority (`experience_level`), what kind of opportunity it is (`opportunity`) and full remote work.

history.py tags every ad of the year with its role; features.py gives the board each open ad's
facts, which the role, level and place filters read.
"""
from __future__ import annotations

import re
from functools import lru_cache

CLASSIFIER_VERSION = "3.12.1"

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
    ("frontend", r"front.?end|react|ux.?utvecklare|webbutvecklare|ux[- ]?designer|ui[- ]?designer|product\s+designer|\bui/ux\b"),
    ("security", r"cyber.?security|cybersäkerhet\w*|it[- ]?säkerhet|informationssäkerhet|systemsäkerhet\w*|security.?engineer|security\s+architect|säkerhetsarkitekt|soc[- ]?analyst|iam[- ]?specialist|pentest|appsec|devsecops"),
    ("devops_cloud", r"\bdevops\b|\bsre\b|site reliability|cloud.?engineer|cloud.?specialist|molnspecialist|molningenjör|platform.?engineer|infrastruktur|systemadministratör|sysadmin|nätverkstekniker|nätverksspecialist|network.?engineer|drifttekniker|data\s+center\s+technician|windowstekniker|linuxtekniker"),
    ("qa_test", r"\bqa\b|quality assurance|test.?engineer|testingenjör|testautomatiser|test\s+automation|testledare|test\s+lead|\btestare\b|verification\s+engineer|verifieringsingenjör|kvalitetssäkr"),
    ("embedded", r"\bembedded\b|inbyggda system|firmware|\bfpga\b|\bplc\b"),
    ("architecture", r"lösningsarkitekt|solution.?architect|enterprise.?architect|enterprisearkitekt|informationsarkitekt|it[- ]?arkitekt|systemarkitekt|software\s+architect|(?:cloud|azure|aws|gcp).?architect"),
    ("it_management", r"projektledare|project.?manager|product.?owner|produktägare|product\s+manager|produktchef|scrum.?master|agile.?coach|systemförvaltare|applikationsförvaltare|förvaltningsledare|engineering.?manager|it[- ]?chef|it[- ]?samordnare|it[- ]?koordinator|configuration\s+manager|digitaliseringsstrateg|kravanalytiker|verksamhetsutvecklare"),
    ("it_support", r"supporttekniker|helpdesk|servicedesk|service.?desk|it[- ]?tekniker|onsite[- ]?tekniker|systemtekniker|klienttekniker|datatekniker|it[- ]?support|teknisk support|systemspecialist|applikationsspecialist|it[- ]?specialist"),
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
GENERIC_DEV = (
    r"\w*utvecklare\b|software (?:engineer|developer)|back.?end[- ]?(?:engineer|developer)"
    r"|systemingenjör\w*|system(?:s)?\s+engineer\w*|tech(?:nical)?\s+lead\b|\bdeveloper\b|\bprogrammerare\b"
)
# "arkitekt"/"architect" is a senior title; "Arkitektur"/"Architecture" in a title is not.
# "erfaren"/"erfarna" is senior; "erfarenhet" ("ingen tidigare erfarenhet krävs") is NOT.
SENIOR = r"\b(?:senior\w*|lead|teamlead|techlead|principal|staff|director|vp|cto|cio|ciso|sr|chef|head of|erfar(?:en|na)|\w*arkitekt(?!ur)\w*|\w*architect(?!ure)\w*)\b"
MID = r"\b(?:mid[- ]?level|medior|mellannivå)\b"
JUNIOR = r"\b(?:junior\w*|graduate|trainee\w*|jr|nyexad\w*|nyexaminerad\w*|nyutexaminerad\w*|entry.level|blivande|associate\s+(?:software|data|engineer|developer|analyst|consultant))\b"
# The body names the level it hires: "vi söker en junior utvecklare", "Erfarenhetsnivå: Junior". Any other
# "junior" in a body is usually a colleague, a mentee or a reference number: right in 3 of 16 reviewed ads.
JUNIOR_ASK = (
    r"\b(?:söker (?:nu |därför )*(?:en |dig som är |dig som är en )?|(?:looking for|seeking|hiring) (?:an? )?|(?:rollen|tjänsten) är (?:en )?|(?:den|denna) (?:här )?)(?:relativt |ganska |fairly )?"
    r"junior\w*\b(?!\W+(?:och|eller|and|or|/|till|to)\b)"
    r"|\b(?:erfarenhetsnivå|senioritet|seniority|experience level|level|nivå)\s*:\s*(?:junior|entry.level)\b(?!\W*(?:,|/|och|eller|and|or|mid|senior|till|to)\b)"
)
# One ad for several levels has no level of its own: "öppna för både juniora och seniora".
OPEN_LEVELS = (
    r"\b(?:både|såväl|both|either)\b[^.!?\n]{0,40}\b(?:junior\w*|nyexaminerad\w*|graduates?)\b[^.!?\n]{0,40}\b(?:senior\w*|erfar(?:en|na|enhet)|experienced?)\b"
    r"|\bjunior\w*\b(?:,| /|/| och| eller| and| or| till| to|-)+ ?(?:\w+[- ]?level|medior|mid)?\W*(?:och |eller |and |or )?(?:mer |more )?senior\w*\s+(?:kandidat\w*|profil\w*|roll\w*|konsult\w*|candidates?|profiles?|roles?|opportunit\w*|level\w*)\b"
    r"|\b(?:oavsett (?:om|som) du|whether you)\b[^.!?\n]{0,80}\b(?:nyexaminerad|nyutexaminerad|början av|junior|graduate|early)\b"
    r"|\b(?:also )?open to (?:more )?junior\b|\böppna för (?:mer |även )*juniora\b"
)
# New-graduate wording beside a stated number of years: one ad with two candidates, so no level.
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
# "Minst tre års eftergymnasial utbildning" and "minst två år kvar av studierna" ask for studies, not work.
STUDY_TRAIL = r"\s*(?:kvar\b|(?:\w+\s+)?\w*utbildning\w*|\w*studier\b|(?:of |at )?(?:\w+ )?(?:university|college|higher|academic)\b)"
# Meriterande / nice-to-have lead before a years mention: not a hard minimum requirement.
PREFERRED_YEAR_LEAD = (
    r"(?:\bmeriterande\b|\bgärna\b|\bett plus\b|\bbonus\b|\bönskvärt\b|\bfördel\b"
    r"|\bnice to have\b|\bpreferred\b|\bdesirable\b|\badvantage\b|\bplus if\b)"
)
# What the ad offers, read from its title. Students come for an internship, a LIA placement or a thesis;
# a trainee or graduate programme is a first job. No match is ordinary employment.
# Swedish "intern" also means internal ("Intern IT-support"), so the bare word needs an English neighbour.
_INTERN = (r"\b(?:summer|student|graduate|data|software|ml|ai|it|analytics|science|engineering|developer|design|research|security|product|technology|business)\s+interns?\b"
           r"|\binterns?\b\s*(?:$|[-–—,(|/:])|\bintern (?:software|developer|engineer|analyst|in|for|within)\b")
OPPORTUNITIES = (
    ("thesis", r"\b(?:examensarbet\w*|ex-?jobb\w*|(?:kandidat|master|magister)(?:arbet|uppsats)\w*|(?:(?:master|bachelor)(?:['’]?s)?|degree) (?:thesis|project)|thesis)\b"),
    ("lia", r"\b(?:(?-i:LIA)|lia-?(?:praktik\w*|plats\w*|student\w*|period\w*)|lärande i arbete)\b"),
    ("internship", r"\b(?:praktik(?:plats\w*|ant\w*)?|(?:sommar|student)praktik\w*|(?:summer )?internships?|student placement)\b|" + _INTERN),
    # Paid work beside studies. The bare word is not enough: "Student" must be the one hired.
    ("student_job", r"\bstudent(?:medarbetare|konsult|test\w*|jobb|anställ\w*|assistent)\w*\b|\b(?:working student|student (?:worker|assistant|job)|student(?:er)? sökes)\b|^\W*(?:it-)?student (?:för|till|i|in)\b"),
    ("graduate_program", r"\b(?:graduate|talent|talang)[- ]?program\w*"),
    ("trainee", r"\btrainee\w*"),
)
STUDENT = frozenset({"thesis", "lia", "internship", "student_job"})
# Someone who runs a programme or supervises students is not in it.
_RUNS_PROGRAMME = r"\b(?:handledare|samordnare|koordinator|coordinator|manager|ansvarig|supervisor|recruiter|rekryterare|chef|lead|head)\b"
# Section headings, matched against a short line or the start of one. ATS text often has no line
# breaks, so the phrases that open a section in running text count too.
_SECTIONS = (
    ("preferred", r"meriterande|det är (?:ett plus|meriterande)|vi ser gärna|nice to have|preferred qualifications|bonus points?|bra om du"),
    ("requirements", r"kvalifikation\w*|krav(?:profil)?|vi söker dig som|vem är du|din (?:profil|bakgrund|kompetens)|om dig|du som söker|skallkrav|requirements?|qualifications?|about you|who you are|your (?:profile|background|experience)|what you(?:'ll)? (?:bring|need)|we(?:'re| are) looking for"),
    ("tasks", r"arbetsuppgifter\w*|om (?:rollen|tjänsten|uppdraget)|(?:din|dina) (?:roll|uppgifter|ansvarsområden)|vad du kommer (?:att )?göra|rollen innebär|responsibilities|about the (?:role|position|job)|the role|what you(?:'ll| will) do|your (?:role|responsibilities|mission)|key duties"),
    ("offer", r"vi erbjuder|vad vi erbjuder|vad erbjuder vi|förmåner|what we offer|we offer|benefits|why join|varför"),
    ("employer", r"om (?:oss|företaget|bolaget|kunden)|about us|about the company|who we are|vilka är vi|vi är\b"),
    ("process", r"ansök(?:an|ningsprocess\w*)?|urval|så söker du|how to apply|application process|kontakt\w*|övrig information"),
)
_HEAD = re.compile("|".join(f"(?P<{k}>{p})" for k, p in _SECTIONS), re.I)
# Each of these reads one sentence about the candidate (context_level).
_NEG = r"(?:inte|ej|inga?|utan|not|no|never|without)"
OPEN_DOOR = re.compile(
    r"\b(?:nyexaminerad\w*|nyexad\w*|nyutexaminerad\w*|nyutbildad\w*|new(?:ly)? grad\w*|recent(?:ly)? grad\w*"
    r"|(?:i början av|tidigt i) (?:sin |din |en )?(?:it-?)?karriär\w*|(?:early in|start of|beginning of) (?:your|their) career"
    r"|(?:ingen|inga) (?:tidigare |formella? )*(?:arbets(?:livs)?|yrkes|branch)?-?(?:erfarenhet\w*|förkunskap\w*)(?: \w+){0,3} (?:krävs|behövs|är (?:ett )?krav)"
    r"|(?:behöver|krävs) (?:inte|ingen|inga) (?:\w+ ){0,3}\w*(?:erfarenhet\w*|förkunskap\w*)"
    r"|no (?:prior |previous |professional )*experience (?:is )?(?:required|needed|necessary)"
    r"|(?:oavsett om|whether) (?:du|you)\b.{0,80}\b(?:nyexaminerad|början|graduate|early)"
    r"|(?:ditt|your) första (?:jobb|steg)|your first (?:job|role)|första jobbet)\b", re.I)
# An explicit welcome to new graduates or people at the start of their career, or no experience asked at all.
# "Du behöver inte ha erfarenhet av allt" and "ditt första steg" are left out: they are said to everyone.
GRADUATE_TITLE = re.compile(r"\b(?:nyexad\w*|nyexaminerad\w*|nyutexad\w*|nyutexaminerad\w*|graduates?|trainee\w*|entry.level|talang(?:er)?)\b", re.I)
_RUNS_GRADUATES = re.compile(r"recruit|rekryter|manager|ansvarig|acquisition|samordnare|coordinator", re.I)
WELCOME = re.compile(
    r"\b(?:(?:nyexaminerad|nyexad|nyutexad|nyutexaminerad|nyutbildad|snart färdigutbildad|färdigutbildad)\w*|(?:new|recent|fresh)(?:ly)? grad(?:uates?|uated|s)?\b"
    r"|graduates are (?:very |also )?welcome|welcomes? (?:applications from )?graduates"
    r"|(?:i början av|tidigt i|i starten av) (?:sin |din |en |er )?(?:it-?|yrkes)?karriär\w*|(?:early in|(?:at the )?(?:start|beginning) of) (?:your|their|a) career"
    r"|(?:ingen|inga) (?:tidigare |formella? )*(?:arbets(?:livs)?|yrkes|bransch)?-?erfarenhet\w* (?:krävs|behövs|är (?:ett )?krav)(?! (?:av|inom|från|med)\b)"
    r"|(?:tidigare )?(?:arbetslivs|yrkes)?erfarenhet är (?:inget|inte ett) krav|behöver ingen (?:tidigare )?(?:arbetslivs|yrkes)?erfarenhet(?! (?:av|inom|från|med)\b)"
    r"|no (?:prior |previous |professional |work )*experience (?:is )?(?:required|needed|necessary)"
    r"|soon to graduate|entry.level)", re.I)
# Juniors named as candidates, alone or beside seniors: "vi söker både juniora och erfarna utvecklare".
# Only the word itself is published, since the words between can be anything.
JUNIORS_WANTED = re.compile(
    r"\b(?:söker|välkomnar|öppna? för|intresserade av|looking for|hiring|welcome|interested in|open to|whether you(?:['’]re| are)|vare sig du är|oavsett om du är)\b"
    r"(?P<between>[^.!?]{0,90}?)\b(?P<junior>junior(?:a|er|s)?)\b"
    r"|\b(?P<roles>junior)(?:,|/| eller| or| and| och) ?(?:mid[- ]?level|mellan)?\W{0,5}(?:and |or |eller |och )?senior\w* (?:roll|role|opportunit)", re.I)
_NOT_THE_HIRE = re.compile(r"mentor|coach|handled|stöt|support(?:a|ing)|guid|train|utbilda|lead|leda|varit|förbi", re.I)
# What a staffing firm says about itself, and sentences about colleagues or those the candidate will teach.
_NOT_A_WELCOME = re.compile(
    r"\bhjälp(?:er|a) (?:vi )?(?:dig|människor|både)\b|\bkarriärmål\b|\bwe help\b|\btiden (?:du|som du)\b|\b(?:mentor|coach|handled|vägled|utbild)\w* (?:\w+ ){0,2}(?:junior|nyexad|nyexaminerad|nyutexaminerad|recent grad|new grad)"
    r"|\b(?:nyexaminerade|nyutexaminerade) (?:kollegor|medarbetare|konsulter)\b"
    r"|\bjunior\w*\W{1,5}(?:\w+\W{1,5}){0,4}?(?:kollegor|colleagues|team ?(?:members?|medlemmar))\b|\b(?:kunder|clients) (?:som )?(?:söker|looking)\b|\brekryterar och hyr ut\b|\bhyr ut\b", re.I)
_REFUSED_BEFORE = re.compile(r"\b(?:inte|ej|inget|ingen|inga|utan|not|no|never|without|cannot|can['’]?t|don['’]?t|won['’]?t)\s+(?:[\w-]+\s+){0,6}$", re.I)
_NO_REFUSAL = re.compile(r"\b(?:tveka|hesitate|hindra|fel|worry|orolig|bara|only|just)\b", re.I)
_REFUSED_AFTER = re.compile(r"^\W{0,3}(?:\w+\s+){0,3}(?:inte|ej|not|cannot)\b(?! (?:tveka|hesitate|bara|only|a (?:must|requirement)|ett krav))", re.I)
SENIOR_NEED = re.compile(
    r"\b(?:(?:lång|gedigen|mycket god|omfattande|bred och djup|djup|mångårig|extensive|deep|substantial|significant|proven|strong)"
    r" (?:och \w+ |and \w+ |praktisk |dokumenterad |professional |hands-on |technical )*(?:\w*erfarenhet\w*|experience|track record))\b", re.I)
LEADS = re.compile(
    r"\b(?:(?:mentor|coach|handled|vägled|guid)\w* (?:andra|övriga|mindre erfarna|juniora?|kollegor|teamet|utvecklare|other|less experienced|junior|colleagues|team ?m)"
    r"|(?:sätt\w*|driv\w*|ansvar\w* för|äg(?:a|er)|led(?:a|er)|defin\w+|owns?|driv\w+|sets?|leads?) (?:\w+ ){0,3}(?:arkitektur\w*|tekniska? (?:riktning\w*|strategi\w*|vision\w*|beslut\w*)|architecture|technical (?:direction|strategy|vision|decisions))"
    r"|tekniskt (?:ledarskap|ledande)|technical leadership)\b", re.I)
# Years job_roles.YEARS does not read: no experience word after them ("5+ years as an engineer"),
# an open range ("5–10+ år"), and a small number in words ("några års erfarenhet").
YEARS_BARE = re.compile(
    r"\b(\d{1,2})\s*(?:[-–]\s*\d{1,2}\s*)?\+?\s*(?:års?|years?)\W+(?:i|inom|som|av|med|in|as|of|with|working|building|doing)\b", re.I)
FEW_YEARS = re.compile(r"\b(?:några|ett par|(?:två|2)[,/ ]+(?:tre|3)|a few|a couple of) (?:års?|years?'?)\b", re.I)
# "Two years of university studies" and "ett uppdrag på 2 år" are not experience.
_NOT_WORK = re.compile(r"\b(?:\w*studier|\w*utbildning\w*|studies|university|education|uppdrag\w* (?:på|om|i)|kontrakt\w*|contract|assignment|visstid\w*)\b", re.I)
_ASKED = re.compile(r"\b(?:du|dig|din|you|your|erfarenhet\w*|experience|minst|at least)\b|\+", re.I)
_PREFERRED = re.compile(r"\b(?:meriterande|gärna|ett plus|fördel|bonus|önskvärt|nice to have|preferred|advantage\w*|a plus|desirable|merit)\b", re.I)
_OURS = re.compile(r"\b(?:vi har|vårt|våra|we have|our|företaget har|bolaget har|teamet har|du får|du kommer (?:att )?få|you will get)\b", re.I)


# Hybrid work is still work at the ad's own office, so only full-remote wording widens the place.
FULL_REMOTE = (r"helt (?:på distans|hemifrån|remote)|100\s*%\s*(?:på\s+)?(?:distans|remote)|full(?:y)?[- ]remote"
               r"|remote[- ](?:first|only)|\b(?:utförs|sker|görs|arbetar du|jobbar du)\s+(?:helt\s+)?på distans"
               r"|distansanställning|\bis an? (?:\w+ )?remote (?:position|role|job)\b|work from anywhere")
# Partial remote ("på distans en dag i veckan") or a negation ("Remote work is not available").
NOT_FULL_REMOTE = r"delvis|hybrid|dagar? i veckan|days? (?:a|per) week|ibland|partly|partial|\b(?:not|inte|ej|ingen|no)\b"
# Hybrid, remote-possible, and onsite wording for the 5-state workplace model.
WORKPLACE_STRUCTURED = {
    "distansarbete": "remote",
    "remote": "remote",
    "hybridarbete": "hybrid",
    "hybrid": "hybrid",
    "arbete på plats": "onsite",
    "onsite": "onsite",
    "on-site": "onsite",
    "on site": "onsite",
}
HYBRID_WORK = (
    r"\b(?:hybridarbete|hybrid-?modell|hybridarbetsplats|hybridupplägg|hybridkontor|hybrid\s+work)\b"
    r"|\bhybrid\b(?!-?\s*(?:cloud|moln|it\b|infra\w*|miljö\w*|network\w*|nätverk\w*|architect\w*|arkitektur\w*|platform\w*|plattform\w*|system\w*|data\b))"
    r"|(?:delvis|partly|partially)\s+(?:på\s+distans|hemifrån|remote)"
    r"|(?:\d+(?:\s*[-–]\s*\d+)?|en|två|tre|fyra|one|two|three|four)\s+(?:dagar?\s+(?:i\s+veckan|per\s+vecka)|days?\s+(?:a|per)\s+week)\s+(?:på\s+(?:kontor\w*|plats|distans)|hemifrån|remote|on[- ]?site|in[- ]?office)"
    r"|(?:distans(?:arbete)?|hemifrån|på\s+kontor\w*|remote)\s+(?:upp\s+till\s+)?(?:\d+(?:\s*[-–]\s*\d+)?|en|två|tre|fyra|one|two|three|four)\s+(?:dagar?\s+(?:i\s+veckan|per\s+vecka)|days?\s+(?:a|per)\s+week)"
)
REMOTE_POSSIBLE = (
    r"\b(?:möjlighet\s+till\s+(?:visst\s+)?distansarbete|distansarbete\s+möjligt|100\s*%\s*distans\s+möjligt"
    r"|flexibel\s+arbetsplats|remote\s+(?:possible|option|friendly|flexible)|flexible\s+working\s+arrangements?)\b"
)
ONSITE_WORK = (
    r"\barbete\s+på\s+plats\b|\barbetet\s+(?:utförs|sker|görs)\s+(?:huvudsakligen\s+)?på\s+plats\b"
    r"|\bpå\s+plats\s+(?:i\s+våra\s+lokaler|på\s+(?:vårt\s+)?kontor)\b"
    r"|(?:endast|uteslutande|helt|100\s*%)\s+på\s+(?:plats|kontor\w*)|(?:100\s*%\s*|fully\s+|strictly\s+)on[- ]?site\b"
    r"|(?:ingen|inte|ej)\s+(?:möjlighet\s+till\s+)?distans|no\s+remote\s+(?:work|option)|remote\s+work\s+is\s+not\b"
)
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


@lru_cache(maxsize=4)  # one ad asks for the same text up to three times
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
        if any(s <= m.start() < e for s, e, _ in up_to) or re.match(STUDY_TRAIL, text[m.end():m.end() + 60], re.I):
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
    """True when the title names a junior, graduate or trainee role, or the body says it hires a junior."""
    return bool(re.search(JUNIOR, headline or "", re.I) or re.search(JUNIOR_ASK, text or "", re.I))


def graduate_welcome(headline: str, text: str) -> tuple[str, str] | None:
    """(the title or sentence, the words in it) that say new graduates are welcome, else None. It is about who
    may apply and not about the level: an ad for two years of experience, or for several levels, can say it too.
    Only the words are published; the sentence stays in the warehouse, since it may name a contact."""
    title = (headline or "").strip()
    if re.search(SENIOR, title, re.I) and not re.search(r"\bjunior|\bgraduate" if re.search(r"\b(?:senior|lead)\b", title, re.I) else JUNIOR, title, re.I):
        return None
    if (m := GRADUATE_TITLE.search(title)) and not _RUNS_GRADUATES.search(title):
        return title, m[0]
    for s in sentences(text):
        m = WELCOME.search(s) or JUNIORS_WANTED.search(s)
        if not m or _NOT_A_WELCOME.search(s) or _REFUSED_AFTER.search(s[m.end():]):
            continue
        before = _REFUSED_BEFORE.search(s[:m.start()])
        if before and not _NO_REFUSAL.search(s[:m.start()][max(0, before.start() - 12):]):
            continue
        words = m[0]
        if m.re is JUNIORS_WANTED:
            between = m["between"] or ""
            if _NOT_THE_HIRE.search(between) or re.search(r"\b(?:inte|ej|not)\b(?! (?:bara|only))", between, re.I):
                continue
            words = m["junior"] or m["roles"]
        at = max(0, m.start() - 120)
        return (s if len(s) <= 240 else s[at:at + 240].strip()), words
    return None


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


def opportunity(headline: str) -> str | None:
    """thesis, lia, internship, student_job, graduate_program or trainee; None for ordinary employment. Only the
    title decides: a body that mentions interns describes someone else's placement."""
    title = headline or ""
    if not re.search(_RUNS_PROGRAMME, title, re.I):
        for kind, pattern in OPPORTUNITIES:
            if re.search(pattern, title, re.I):
                return kind
    return None


def context_level(text: str) -> tuple[str | None, str | None]:
    """(level, the sentence that decided it) from wording the year rules do not read, or (None, None).

    Only sentences about the candidate count: a preferred qualification, the employer's own experience
    and colleagues do not. An opening for new graduates gives no level, since most such ads welcome
    experienced people too, and neither does "documented experience" alone."""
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
        if (m := YEARS_BARE.search(s)) and not _NOT_WORK.search(s) and _ASKED.search(s) and int(m[1]) <= 15 and (years is None or int(m[1]) > years[0]):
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


def years_level(years_min: int, years_max: int) -> str | None:
    """5+ years is senior, 2-4 mid, at most 2 with a start at 0 or 1 junior. "1-3 years" is mid and
    "0-3" no level: reviewers read "2 years" as junior in 3 of 18 ads, and "1-3" in 3 of 8."""
    if years_min >= 5 or (years_min >= 2 and years_max >= 7):
        return "senior"
    if years_min >= 2 or (years_min == 1 and years_max >= 3):
        return "mid"
    return "junior" if years_max <= 2 else "mid" if years_max >= 4 else None


def experience(headline: str, text: str, kind: str | None = None) -> tuple[str | None, str | None]:
    """(level, reason). The strongest evidence decides: the title, a programme, the years required,
    wording that names the level, then the context rules. Reasons: title, programme, years, wording,
    context; open_levels when the ad hires at several levels and so has none; None without evidence."""
    title, body = headline or "", text or ""
    if kind in STUDENT:
        return None, None
    senior, junior = re.search(SENIOR, title, re.I), re.search(JUNIOR, title, re.I)
    lo, hi = years_range(body, required_only=True)
    if senior and junior:
        # "Junior Solution Architect" is junior; "Junior/Senior Developer" is both.
        return (None, "open_levels") if re.match(r"senior|erfar|sr", senior[0], re.I) else ("junior", "title")
    if senior:
        return "senior", "title"
    if junior or kind:
        if lo is not None and lo >= 3:
            return None, "open_levels"
        return "junior", "title" if junior and not kind else "programme"
    if re.search(MID, title, re.I):
        return "mid", "title"
    if lo is not None and years_level(lo, hi) == "junior":
        return "junior", "years"
    if re.search(OPEN_LEVELS, body, re.I):
        return None, "open_levels"
    if re.search(JUNIOR_ASK, body, re.I) and (lo is None or lo < 2):
        return "junior", "wording"
    if lo is not None:
        level = years_level(lo, hi)
        # "flera års erfarenhet" next to "nyexaminerad välkommen" describes two candidates.
        if re.search(GRADUATE_TEXT, body, re.I):
            return None, "open_levels"
        return level, "years" if level else None
    level, _ = context_level(body)
    return level, "context" if level else None


def with_ai(found: dict, answer: dict | None) -> dict:
    """The facts of an ad with the cached AI answer (seniority.py) where the rules found nothing.

    A rule's level, an ad for several levels and a student opportunity are never overwritten. The
    answer `graduate` is no level (4 of 7 were junior) and no evidence: graduate_welcome() reads the words."""
    level = (answer or {}).get("level")
    if "level_reason" in found or found.get("opportunity"):
        return found
    return {**found, "experience_level": level, "level_reason": "ai"} if level in ("junior", "mid", "senior") else found


def remote_quote(text: str) -> str | None:
    """The first sentence that states full remote work, without partial or negated wording in a ±120-char window."""
    for sentence in re.split(r"\n|(?<=[.!?])\s+", text or ""):
        for m in re.finditer(FULL_REMOTE, sentence, re.I):
            window = sentence[max(0, m.start() - 120):min(len(sentence), m.end() + 120)]
            if not re.search(NOT_FULL_REMOTE, window, re.I):
                return sentence.strip()
    return None


def classify_workplace(text: str, workplace: str | None = None) -> str:
    """5-state workplace model: 'remote' | 'hybrid' | 'onsite' | 'remote_possible' | 'unknown'.

    Normalizes both Swedish JobTech labels ('Distansarbete', 'Hybridarbete', 'Arbete på plats')
    and English ATS labels ('remote', 'hybrid', 'onsite', 'on-site'). Structured labels take
    precedence except when an 'onsite' ad explicitly mentions remote flexibility ('remote_possible').
    """
    structured = WORKPLACE_STRUCTURED.get((workplace or "").strip().casefold())
    body = text or ""
    has_full_remote = remote_quote(body) is not None
    has_remote_possible = bool(re.search(REMOTE_POSSIBLE, body, re.I))
    has_hybrid = bool(re.search(HYBRID_WORK, body, re.I))
    has_onsite = bool(re.search(ONSITE_WORK, body, re.I))

    if structured == "remote":
        return "remote"
    if structured == "hybrid":
        return "hybrid"
    if structured == "onsite":
        if has_remote_possible and not has_onsite:
            return "remote_possible"
        return "onsite"
    if has_hybrid:
        return "hybrid"
    if has_full_remote:
        return "remote"
    if has_onsite:
        return "onsite"
    if has_remote_possible:
        return "remote_possible"
    return "unknown"


def facts(headline: str, text: str, workplace: str | None = None) -> dict:
    """The board's facts of one ad. remote: JobTech/ATS remote workplace model, or full-remote
    wording in the text; Hybridarbete is not remote. The role is the title's only: the board's role
    profiles list an ad by what it is called, not by a role its body mentions. False and empty ones,
    and the role "other", are left out to keep features.json small."""
    text = re.sub(r"[^\S\n]{2,}", " ", text or "")  # some patterns are slow on long runs of spaces
    y_min, y_max = years_range(text)
    wm = classify_workplace(text, workplace)
    remote = wm == "remote"
    name, from_title = role(headline, text)
    is_junior = has_junior_signal(headline, text)
    is_senior = bool(re.search(SENIOR, headline or "", re.I))
    kind = opportunity(headline)
    level, reason = experience(headline, text, kind)
    welcome = graduate_welcome(headline, text)
    out = {
        "role": name if from_title else None,
        "remote": remote,
        "junior": is_junior,
        "senior": is_senior,
        "years": y_max,
        "years_min": y_min if (y_min is not None and y_min != y_max) else None,
        "years_max": y_max if (y_min is not None and y_min != y_max) else None,
        "experience_level": level,
        "level_reason": reason,
        "opportunity": kind,
        "graduate": welcome is not None,
        "graduate_quote": welcome[1] if welcome else None,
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
        "role": "data_engineering", "remote": True, "senior": True, "years": 5, "experience_level": "senior", "level_reason": "title"}
    assert facts("Junior BI-utvecklare", "Hybrid, två dagar i veckan på distans.") == {
        "role": "bi", "junior": True, "experience_level": "junior", "level_reason": "title"}
    assert facts("Data Engineer", "Vi söker dig med 1-3 års erfarenhet av Python.") == {
        "role": "data_engineering", "years": 3, "years_min": 1, "years_max": 3, "experience_level": "mid", "level_reason": "years"}
    assert facts("Junior Data Engineer", "Vi söker dig med 1-3 års erfarenhet.").get("graduate") is None
    assert facts("Trainee inom data", "")["graduate"] is True
    assert facts("Utvecklare", "Minst 2 års erfarenhet, men även nyexaminerade är välkomna.")["graduate_quote"] == "nyexaminerade"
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
