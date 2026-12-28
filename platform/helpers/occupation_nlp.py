"""Responsibility-aware hierarchical occupational classification for Swedish & English Data/IT ads.

Solves two structural weaknesses of title-only first-match regex classification (`job_roles.py`):
1. Support/operations vs engineering ambiguity on shared technologies ("support users working with
   Power BI" vs "develop Power BI semantic models"; "AI-powered customer service" vs "develop and
   deploy ML models"; "maintain SQL Server backups" vs "build ETL/ELT data pipelines").
2. Unclassified catch-alls (`other`/`None`) for non-Platsbanken sources and mis-bucketed
   infrastructure/ERP/design roles (`Drifttekniker`, `Nätverkstekniker`, `UX Designer`,
   `Power Platform-konsult`, `Applikationskonsult Dynamics 365`).

Design:
- Pure Python, deterministic, fast (<0.5ms/ad on CPU), zero new dependencies.
- Hierarchical taxonomy: 8 `role_family` domains -> 21 granular `primary_role` labels + `unknown`
  abstention, with a 100% backward-compatible mapping (`LEGACY_ROLE_MAP`) to `job_roles.py` keys.
- Combines four transparent evidence channels:
    (1) Normalized title patterns (explicit role specificity),
    (2) Action-object responsibility clauses (build/develop vs support/operate vs analyze vs manage),
    (3) Domain skill-cluster coherence,
    (4) Optional JobTech/SSYK occupation label prior (weak tie-breaker only, never overrides
        explicit title/responsibility evidence).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable

OCCUPATION_CLASSIFIER_VERSION = "3.14.2-occ-v1"

# ---------------------------------------------------------------------------
# 1. Hierarchical Taxonomy (Role Family -> Primary Roles -> Legacy Role Key)
# ---------------------------------------------------------------------------

ROLE_TO_FAMILY: dict[str, str] = {
    "data_engineering": "data_analytics",
    "analytics_engineering": "data_analytics",
    "bi": "data_analytics",
    "data_analysis": "data_analytics",
    "data_science": "data_analytics",
    "ml_engineering": "ai_ml",
    "applied_ai": "ai_ml",
    "software": "software_engineering",
    "python_backend": "software_engineering",
    "fullstack": "software_engineering",
    "frontend": "software_engineering",
    "embedded": "software_engineering",
    "architecture": "software_engineering",
    "devops_cloud": "cloud_devops",
    "security": "security",
    "qa_test": "qa_testing",
    "it_support": "it_operations_support",
    "it_infrastructure": "it_operations_support",
    "it_management": "it_management_design",
    "ux_design": "it_management_design",
    "enterprise_applications": "it_management_design",
    "unknown": "unknown",
}

# Backward-compatible mapping to existing `job_roles.py` / frontend `ROLE_KEYS`.
LEGACY_ROLE_MAP: dict[str, str | None] = {
    "data_engineering": "data_engineering",
    "analytics_engineering": "analytics_engineering",
    "bi": "bi",
    "data_analysis": "data_analysis",
    "data_science": "data_science",
    "ml_engineering": "ml_engineering",
    "applied_ai": "applied_ai",
    "software": "software",
    "python_backend": "python_backend",
    "fullstack": "fullstack",
    "frontend": "frontend",
    "embedded": "embedded",
    "architecture": "architecture",
    "devops_cloud": "devops_cloud",
    "security": "security",
    "qa_test": "qa_test",
    "it_support": "it_support",
    "it_infrastructure": "it_support",
    "it_management": "it_management",
    "ux_design": "frontend",
    "enterprise_applications": "it_management",
    "unknown": None,
}

# Canonical JobTech/SSYK occupation priors (weak tie-breaker only, weight=0.6).
JOBTECH_OCCUPATION_PRIOR: dict[str, str] = {
    "mjukvaru- och systemutvecklare m.fl.": "software",
    "systemutvecklare/programmerare": "software",
    "webbutvecklare": "frontend",
    "systemanalytiker och it-arkitekter m.fl.": "architecture",
    "it-arkitekt": "architecture",
    "systemtestare och testledare": "qa_test",
    "it-säkerhetsspecialister": "security",
    "drifttekniker, it": "it_infrastructure",
    "nätverks- och systemtekniker m.fl.": "it_infrastructure",
    "systemadministratörer": "it_infrastructure",
    "databasutvecklare och -administratörer m.fl.": "data_engineering",
    "dataanalytiker": "data_analysis",
    "business intelligence-analytiker": "bi",
    "supporttekniker, it": "it_support",
    "it-projektledare": "it_management",
    "systemförvaltare": "it_management",
    "ux-designer": "ux_design",
}

# ---------------------------------------------------------------------------
# 2. Title Patterns (More specific roles first; separated infra/support/ERP/UX)
# ---------------------------------------------------------------------------

TITLE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("analytics_engineering", re.compile(r"\banalytics[- ]?engineer\w*\b", re.I)),
    (
        "data_engineering",
        re.compile(
            r"\b(?:data[- ]?engineer\w*|dataingenjör\w*|data[- ]?platform[- ]?engineer\w*"
            r"|dataplattform\w*|etl[- ]?(?:developer|engineer|utvecklare)"
            r"|data[- ]?warehouse[- ]?(?:developer|engineer|architect|utvecklare)"
            r"|data[- ]?architect\w*|dataarkitekt\w*)\b",
            re.I,
        ),
    ),
    ("data_science", re.compile(r"\b(?:data[- ]?scien\w*|datavetare)\b", re.I)),
    (
        "ml_engineering",
        re.compile(
            r"\b(?:ml[- ]?engineer\w*|machine[- ]?learning[- ]?(?:engineer|scientist|developer)"
            r"|mlops|maskininlärning\w*|deep[- ]?learning|computer[- ]?vision[- ]?(?:engineer|developer|utvecklare)"
            r"|ai[- ]?(?:engineer|ml[- ]?engineer|ingenjör|utvecklare|developer|architect|arkitekt))\b",
            re.I,
        ),
    ),
    (
        "applied_ai",
        re.compile(
            r"\b(?:applied[- ]?ai|llm[- ]?(?:engineer|developer)|gen[- ]?ai[- ]?(?:engineer|developer|specialist)"
            r"|generative[- ]?ai|ai[- ]?specialist|ai[- ]?researcher)\b",
            re.I,
        ),
    ),
    (
        "bi",
        re.compile(
            r"\b(?:bi[- ]?(?:developer|engineer|utvecklare|konsult|consultant|architect|arkitekt|analyst|analytiker)"
            r"|business[- ]?intelligence[- ]?(?:developer|engineer|utvecklare|analyst|analytiker|specialist)"
            r"|power[- ]?bi[- ]?(?:developer|utvecklare|specialist|konsult|consultant)"
            r"|rapportutvecklare|qlik[- ]?(?:utvecklare|developer)|tableau[- ]?(?:developer|utvecklare))\b",
            re.I,
        ),
    ),
    (
        "data_analysis",
        re.compile(
            r"\b(?:data[- ]?analy\w*|dataanalytiker|product[- ]?analyst|produktanalytiker"
            r"|quantitative[- ]?analyst|kvantitativ[- ]?analytiker|webbanalytiker|web[- ]?analyst)\b",
            re.I,
        ),
    ),
    (
        "ux_design",
        re.compile(
            r"\b(?:ux[- ]?designer|ui[- ]?designer|ux/ui|ui/ux|product[- ]?designer"
            r"|interaktionsdesigner|interaction[- ]?designer|service[- ]?designer|tjänstedesigner)\b",
            re.I,
        ),
    ),
    (
        "enterprise_applications",
        re.compile(
            r"\b(?:dynamics[- ]?365|business[- ]?central|sap[- ]?(?:konsult|consultant|specialist|arkitekt|utvecklare|developer)"
            r"|salesforce[- ]?(?:konsult|consultant|admin|developer|utvecklare)"
            r"|power[- ]?platform[- ]?(?:konsult|consultant|specialist|utvecklare|developer)"
            r"|microsoft[- ]?365[- ]?(?:konsult|consultant|specialist)|m365[- ]?(?:konsult|specialist)"
            r"|servicenow[- ]?(?:konsult|consultant|developer|utvecklare)"
            r"|erp[- ]?(?:konsult|consultant|specialist|utvecklare)|applikationskonsult|affärssystem(?:konsult|utvecklare|specialist|arkitekt)\w*"
            r"|(?:visma|fortnox|ifs|unit4|agresso|jeeves|workday)[- ]?(?:konsult|consultant|specialist|utvecklare))\b",
            re.I,
        ),
    ),
    (
        "it_support",
        re.compile(
            r"\b(?:supporttekniker\w*|help[- ]?desk\w*|service[- ]?desk\w*|it[- ]?support\w*|teknisk[- ]?support\w*"
            r"|technical[- ]?support|application[- ]?support|applikationssupport\w*|customer[- ]?support"
            r"|kundsupport\w*|kundtjänst\w*|first[- ]?line|second[- ]?line|1st[- ]?line|2nd[- ]?line"
            r"|onsite[- ]?tekniker|klienttekniker|it[- ]?tekniker|datatekniker|support[- ]?engineer"
            r"|support[- ]?specialist|it[- ]?ansvarig\s*/\s*it[- ]?tekniker|it[- ]?specialist)\b",
            re.I,
        ),
    ),
    (
        "it_infrastructure",
        re.compile(
            r"\b(?:drifttekniker\w*|nätverkstekniker\w*|nätverksspecialist\w*|network[- ]?(?:engineer|technician|specialist)"
            r"|systemtekniker\w*|systemadministratör\w*|sysadmin|serverhallstekniker|datacenter[- ]?tekniker"
            r"|data[- ]?center[- ]?technician|windowstekniker|linuxtekniker|it/ot[- ]?tekniker"
            r"|databasadministratör|database[- ]?administrator|\bdba\b|infrastrukturtekniker\w*"
            r"|säkerhetstekniker|driftansvarig|operativ[- ]?drift|it[- ]?drift\w*|projekttekniker\s+inom\s+nätverk)\b",
            re.I,
        ),
    ),
    (
        "security",
        re.compile(
            r"\b(?:cyber[- ]?security|cybersäkerhet\w*|it[- ]?säkerhet\w*|informationssäkerhet\w*"
            r"|systemsäkerhet\w*|security[- ]?(?:engineer|architect|analyst|specialist|consultant)"
            r"|säkerhetsarkitekt|soc[- ]?analyst|iam[- ]?specialist|pentest\w*|appsec|devsecops"
            r"|it[- ]?compliance[- ]?officer|säkerhetstestare)\b",
            re.I,
        ),
    ),
    (
        "devops_cloud",
        re.compile(
            r"\b(?:devops|sre|site[- ]?reliability|platform[- ]?engineer\w*|plattformsingenjör\w*"
            r"|cloud[- ]?(?:engineer|infrastructure[- ]?engineer|platform|specialist|developer)"
            r"|molningenjör\w*|molnspecialist|kubernetes[- ]?engineer|infrastructure[- ]?engineer)\b",
            re.I,
        ),
    ),
    (
        "qa_test",
        re.compile(
            r"\b(?:qa[- ]?(?:engineer|lead|specialist|tester|analyst)|quality[- ]?assurance"
            r"|test[- ]?(?:engineer|automation|lead|manager)|testingenjör\w*|testautomatiser\w*"
            r"|testledare|systemtestare|apptestare|\btestare\b|verification[- ]?engineer|verifieringsingenjör\w*)\b",
            re.I,
        ),
    ),
    (
        "embedded",
        re.compile(
            r"\b(?:embedded[- ]?(?:engineer|developer|utvecklare|systems?)|inbyggda[- ]?system"
            r"|firmware|fpga|plc[- ]?(?:programmerare|utvecklare)|robotprogrammerare|robotics[- ]?engineer)\b",
            re.I,
        ),
    ),
    (
        "architecture",
        re.compile(
            r"\b(?:lösningsarkitekt\w*|solution[- ]?architect\w*|enterprise[- ]?architect\w*"
            r"|enterprisearkitekt\w*|informationsarkitekt\w*|it[- ]?arkitekt\w*|systemarkitekt\w*"
            r"|software[- ]?architect\w*|mjukvaruarkitekt\w*|domänarkitekt\w*|infrastrukturarkitekt\w*"
            r"|integrationsarkitekt\w*|(?:cloud|azure|aws|gcp)[- ]?architect\w*|huvudarkitekt)\b",
            re.I,
        ),
    ),
    (
        "it_management",
        re.compile(
            r"\b(?:it[- ]?projektledare|teknisk[- ]?projektledare|project[- ]?manager|projektledare"
            r"|product[- ]?owner|produktägare|product[- ]?manager|produktchef|scrum[- ]?master"
            r"|agile[- ]?coach|systemförvaltare|applikationsförvaltare|förvaltningsledare"
            r"|förvaltningsproduktledare|engineering[- ]?manager|it[- ]?chef|it[- ]?samordnare"
            r"|it[- ]?koordinator|systemkoordinator|configuration[- ]?manager|digitaliseringsstrateg"
            r"|digitaliseringsledare|kravanalytiker|kravledare|verksamhetsanalytiker|verksamhetsutvecklare"
            r"|information[- ]?manager|data[- ]?manager|applikationsspecialist|tjänsteansvarig)\b",
            re.I,
        ),
    ),
    ("fullstack", re.compile(r"\bfull[- ]?stack\w*\b", re.I)),
    ("frontend", re.compile(r"\b(?:front[- ]?end\w*|webbutvecklare|web[- ]?developer|react[- ]?developer)\b", re.I)),
    ("python_backend", re.compile(r"\bpython[- ]?(?:developer|engineer|utvecklare|backend)\b", re.I)),
    (
        "software",
        re.compile(
            r"\b(?:\w*utvecklare|software[- ]?(?:engineer\w*|developer\w*)|mjukvaruingenjör\w*"
            r"|back[- ]?end[- ]?(?:engineer|developer)|integration[- ]?(?:engineer|developer|utvecklare)"
            r"|systemingenjör\w*|system(?:s)?[- ]?engineer\w*|tech(?:nical)?[- ]?lead|\bdeveloper\b|\bprogrammerare\b)\b",
            re.I,
        ),
    ),
)

# Non-IT industrial/domain titles that should abstain unless strong software/data responsibilities exist.
NON_IT_ENGINEERING_TITLE = re.compile(
    r"\b(?:projektingenjör|produktionsingenjör|elingenjör|mekanikingenjör|byggingenjör"
    r"|konstruktör|anläggningsingenjör|kvalitetsingenjör|processingenjör|driftsingenjör"
    r"|rail|järnväg|fastighetstekniker|servicetekniker)\b",
    re.I,
)

# ---------------------------------------------------------------------------
# 3. Responsibility Action-Object Patterns (Clause-Level Semantic Signals)
# ---------------------------------------------------------------------------

_SENT_SPLIT = re.compile(r"(?:\n+|[.!?]\s+|;\s+|•\s+|\*\s+)")

# Action verbs (Swedish + English)
ACTION_BUILD = re.compile(
    r"\b(?:bygg\w*|utveckl\w*|design\w*|implementer\w*|konstruer\w*|modeller\w*|kod\w*"
    r"|programmer\w*|automati\w*|skriv\w*|skapa\w*|driftsätt\w*|träna\w*"
    r"|build\w*|develop\w*|design\w*|implement\w*|architect\w*|code\b|coding|program\w*"
    r"|engineer\w*|deploy\w*|train\w*|fine[- ]?tun\w*|author\w*|model\w*)\b",
    re.I,
)

ACTION_SUPPORT_OPERATE = re.compile(
    r"\b(?:supporter\w*|stött\w*\s+användar\w*|hjälp\w*\s+(?:användar\w*|kund\w*|kolleg\w*)"
    r"|felsök\w*|ärendehanter\w*|ta\s+emot\s+ärenden|registrera\s+ärenden|first[- ]?line|second[- ]?line"
    r"|helpdesk|servicedesk|användarstöd|kundservice|kundtjänst|byta\s+hårdvara|installera\s+(?:datorer|klienter|skrivare)"
    r"|support\w*\s+(?:users?|customers?|clients?|end[- ]?users?)|troubleshoot\w*|handle\s+tickets?"
    r"|resolve\s+(?:tickets?|incidents?)|customer\s+service|user\s+support|backup\w*|patch\w*"
    r"|underhåll\w*\s+databas\w*|maintain\w*\s+(?:sql\s+)?databases?|database\s+administration"
    r"|monitor\w*\s+(?:servers?|backups?|alerts?)|active\s+directory|intune|klienthantering)\b",
    re.I,
)

ACTION_ANALYZE = re.compile(
    r"\b(?:analyser\w*|visualiser\w*|rapporter\w*|ta\s+fram\s+(?:rapporter|insikter|dashboards?)"
    r"|analy[sz]\w*|visuali[sz]\w*|reporting|insights?|dashboards?|a/b[- ]?test\w*|forecast\w*|statisti\w*)\b",
    re.I,
)

ACTION_MANAGE = re.compile(
    r"\b(?:projektled\w*|kravställ\w*|produktäg\w*|upphandl\w*|förvalt\w*\s+(?:system|applikation)"
    r"|samordn\w*|budgetansvar|leverantörsstyrning|stakeholder\w*|roadmap|product\s+backlog"
    r"|project\s+manag\w*|vendor\s+manag\w*|requirements?\s+gathering)\b",
    re.I,
)

# Domain Objects (paired with action verbs in the same clause!)
DOMAIN_OBJECTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "data_engineering",
        re.compile(
            r"\b(?:data[- ]?pipelines?|etl|elt|data[- ]?warehouse|datalager|lakehouse|databricks"
            r"|pyspark|spark|airflow|snowflake|delta[- ]?lake|kafka|data[- ]?ingestion|dataintegration"
            r"|data[- ]?platform|dataplattform|medallion|fabric)\b",
            re.I,
        ),
    ),
    (
        "analytics_engineering",
        re.compile(
            r"\b(?:dbt|semantic[- ]?layer|dimensional[- ]?model\w*|dimensionsmodell\w*"
            r"|star[- ]?schema|data[- ]?mart\w*|analytics[- ]?engineering)\b",
            re.I,
        ),
    ),
    (
        "bi",
        re.compile(
            r"\b(?:power[- ]?bi|dax|power[- ]?query|qlik|tableau|looker|semantic[- ]?model\w*"
            r"|bi[- ]?(?:rapporter|lösningar|dashboards?|solutions?)|business[- ]?intelligence|beslutsstöd)\b",
            re.I,
        ),
    ),
    (
        "data_analysis",
        re.compile(
            r"\b(?:dataanalys|data[- ]?analysis|sql[- ]?queries|kpi[- ]?(?:er|s)?|affärsinsikter"
            r"|business[- ]?insights?|customer[- ]?analytics|webbanalys|google[- ]?analytics)\b",
            re.I,
        ),
    ),
    (
        "ml_engineering",
        re.compile(
            r"\b(?:ml[- ]?models?|machine[- ]?learning[- ]?models?|maskininlärningsmodell\w*"
            r"|mlops|pytorch|tensorflow|scikit[- ]?learn|feature[- ]?store|model[- ]?serving"
            r"|inference[- ]?pipeline|computer[- ]?vision|nlp[- ]?models?|deep[- ]?learning)\b",
            re.I,
        ),
    ),
    (
        "applied_ai",
        re.compile(
            r"\b(?:llm\w*|rag\b|retrieval[- ]?augmented|langgraph|langchain|prompt[- ]?engineering"
            r"|generative[- ]?ai|generativ[- ]?ai|ai[- ]?agents?|ai[- ]?agenter|foundation[- ]?models?)\b",
            re.I,
        ),
    ),
    (
        "data_science",
        re.compile(
            r"\b(?:statistical[- ]?model\w*|statistisk[- ]?modell\w*|prediktiv[- ]?modell\w*"
            r"|predictive[- ]?model\w*|hypothesis[- ]?testing|causal[- ]?inference|econometric\w*)\b",
            re.I,
        ),
    ),
    (
        "devops_cloud",
        re.compile(
            r"\b(?:kubernetes|terraform|helm|argocd|ci/cd|github[- ]?actions|iac|infrastructure[- ]?as[- ]?code"
            r"|docker|containers?|cloud[- ]?infrastructure|azure[- ]?devops|aws[- ]?cdk|prometheus|grafana)\b",
            re.I,
        ),
    ),
    (
        "software",
        re.compile(
            r"\b(?:apis?|rest[- ]?api|graphql|microservices?|mikrotjänster|backend|c#|\.net|java\b"
            r"|golang|\brust\b|spring[- ]?boot|systemutveckling|mjukvaruutveckling|software[- ]?development"
            r"|webbapplikation\w*|unit[- ]?tests?|code[- ]?reviews?)\b",
            re.I,
        ),
    ),
    (
        "frontend",
        re.compile(
            r"\b(?:react|typescript|vue|angular|next\.?js|css|html|frontend|webbgränssnitt"
            r"|användargränssnitt|wcag|tillgänglighet|design[- ]?system)\b",
            re.I,
        ),
    ),
    (
        "security",
        re.compile(
            r"\b(?:penetration[- ]?test\w*|siem|soc\b|iso[- ]?27001|nis2|zero[- ]?trust|sårbarhets\w*"
            r"|vulnerability|incident[- ]?response|iam\b|identity[- ]?and[- ]?access|cryptograph\w*)\b",
            re.I,
        ),
    ),
    (
        "qa_test",
        re.compile(
            r"\b(?:testautomatisering|test[- ]?automation|playwright|selenium|cypress|testfall"
            r"|test[- ]?cases?|regressionstest\w*|regression[- ]?test\w*|kvalitetssäkring|qa[- ]?process)\b",
            re.I,
        ),
    ),
    (
        "embedded",
        re.compile(
            r"\b(?:rtos|firmware|c/c\+\+|embedded[- ]?c|can[- ]?bus|fpga|microcontroller|mikrokontroller"
            r"|inbyggda[- ]?system|bare[- ]?metal|yocto|plc)\b",
            re.I,
        ),
    ),
    (
        "it_infrastructure",
        re.compile(
            r"\b(?:active[- ]?directory|vmware|hyper-v|windows[- ]?server|linux[- ]?server|brandvägg\w*"
            r"|firewall\w*|switchar|routers?|vlan|tcp/ip|datacenter|serverhall|sql[- ]?server[- ]?dba"
            r"|oracle[- ]?dba|backup[- ]?och[- ]?återställning|patchning|intune|sccm|m365[- ]?drift)\b",
            re.I,
        ),
    ),
    (
        "it_support",
        re.compile(
            r"\b(?:servicedesk|helpdesk|ärendehantering|ticketing|first[- ]?line|second[- ]?line"
            r"|användarsupport|slutanvändar\w*|end[- ]?user[- ]?support|kundservice|kundtjänst"
            r"|arbetsplatssupport|datorutrustning|skrivare|felanmälan|incidenthantering)\b",
            re.I,
        ),
    ),
    (
        "enterprise_applications",
        re.compile(
            r"\b(?:dynamics[- ]?365|business[- ]?central|sap[- ]?s/4hana|salesforce|servicenow"
            r"|power[- ]?automate|power[- ]?apps|sharepoint|erp[- ]?system|affärssystem)\b",
            re.I,
        ),
    ),
    (
        "ux_design",
        re.compile(
            r"\b(?:figma|wireframes?|prototyp\w*|användartest\w*|user[- ]?research|usability"
            r"|interaktionsdesign|design[- ]?thinking|ux[- ]?writing)\b",
            re.I,
        ),
    ),
)

# Explicit AI-as-tool-user / customer service boilerplate (NOT AI engineering!)
AI_TOOL_USER_CLAUSE = re.compile(
    r"\b(?:ai[- ]?(?:powered|driven|drivna|baserad\w*)\s+(?:customer\s+service|kundservice|kundtjänst|support|chat|verktyg)"
    r"|använda\s+ai[- ]?verktyg|use\s+ai[- ]?tools?\s+(?:to|in)\s+(?:customer|support|sales|marketing)"
    r"|copilot\s+(?:i\s+vardagen|for\s+office|i\s+microsoft\s+365))\b",
    re.I,
)

# Explicit DBA maintenance vs Data Engineering build disambiguator
DBA_MAINTENANCE_CLAUSE = re.compile(
    r"\b(?:backup\w*|patch\w*|patching|failover|replication|index[- ]?tuning|databasdrift"
    r"|underhåll\w*\s+(?:och\s+drift\s+av\s+)?(?:sql[- ]?server|oracle|databas\w*)"
    r"|maintain\w*\s+(?:and\s+administer\s+)?(?:sql[- ]?server|oracle|postgres\w*|databases?)"
    r"|database\s+administration|databasadministration)\b",
    re.I,
)


@dataclass
class OccupationResult:
    role_family: str
    primary_role: str
    secondary_roles: list[str] = field(default_factory=list)
    legacy_role: str | None = None
    classification_method: str = "abstain"
    confidence: float = 0.0
    confidence_band: str = "abstain"
    support_vs_build_ratio: float = 0.0
    evidence: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "role_family": self.role_family,
            "primary_role": self.primary_role,
            "secondary_roles": self.secondary_roles,
            "legacy_role": self.legacy_role,
            "classification_method": self.classification_method,
            "confidence": round(self.confidence, 4),
            "confidence_band": self.confidence_band,
            "support_vs_build_ratio": round(self.support_vs_build_ratio, 4),
            "evidence": self.evidence[:5],
        }


def _match_title(headline: str) -> list[tuple[str, str]]:
    """Return all matching (role, matched_span) pairs on the normalized headline."""
    h = (headline or "").strip()
    if not h:
        return []
    hits: list[tuple[str, str]] = []
    seen: set[str] = set()
    for role_name, pat in TITLE_PATTERNS:
        m = pat.search(h)
        if m and role_name not in seen:
            hits.append((role_name, m.group(0)))
            seen.add(role_name)
    return hits


def _score_responsibilities(text: str) -> tuple[dict[str, float], list[str], float]:
    """Score each role from clause-level action-object responsibility pairs.

    Returns (role_scores, evidence_strings, support_vs_build_ratio).
    """
    scores: dict[str, float] = {}
    evidence: list[str] = []
    build_clauses = 0
    support_clauses = 0

    if not text:
        return scores, evidence, 0.0

    # Cap at 6,000 chars for fast deterministic runtime on very long ads.
    clauses = _SENT_SPLIT.split(text[:6000])
    for raw_clause in clauses:
        clause = raw_clause.strip()
        if len(clause) < 12:
            continue

        is_ai_tool_user = bool(AI_TOOL_USER_CLAUSE.search(clause))
        is_dba_maint = bool(DBA_MAINTENANCE_CLAUSE.search(clause))

        has_build = bool(ACTION_BUILD.search(clause))
        has_support = bool(ACTION_SUPPORT_OPERATE.search(clause))
        has_analyze = bool(ACTION_ANALYZE.search(clause))
        has_manage = bool(ACTION_MANAGE.search(clause))

        if has_build and not has_support:
            build_clauses += 1
        elif has_support:
            support_clauses += 1

        # Explicit AI-as-tool-user in customer service/support -> route to it_support, NOT applied_ai!
        if is_ai_tool_user:
            scores["it_support"] = scores.get("it_support", 0.0) + 1.5
            if len(evidence) < 8:
                evidence.append(f"resp:ai_tool_user->it_support ({clause[:60]})")
            continue

        # Explicit DBA maintenance -> route to it_infrastructure, NOT data_engineering!
        if is_dba_maint and not re.search(r"\b(?:etl|elt|pipeline|airflow|dbt|databricks|spark|snowflake)\b", clause, re.I):
            scores["it_infrastructure"] = scores.get("it_infrastructure", 0.0) + 1.6
            if len(evidence) < 8:
                evidence.append(f"resp:dba_maint->it_infrastructure ({clause[:60]})")
            continue

        for role_name, obj_pat in DOMAIN_OBJECTS:
            m = obj_pat.search(clause)
            if not m:
                continue
            token = m.group(0)

            # Action-object disambiguation:
            # Supporting end-users on Power BI / Azure / SQL / software is IT Support, not Engineering!
            if has_support and not has_build and role_name in (
                "bi", "devops_cloud", "data_engineering", "software", "frontend", "applied_ai", "ml_engineering"
            ):
                scores["it_support"] = scores.get("it_support", 0.0) + 1.4
                if len(evidence) < 8:
                    evidence.append(f"resp:support+{token}->it_support")
                continue

            # Weight by action alignment:
            weight = 0.45  # bare skill/object mention
            act_label = "mention"
            if role_name in (
                "data_engineering", "analytics_engineering", "ml_engineering", "applied_ai",
                "software", "python_backend", "fullstack", "frontend", "devops_cloud", "embedded",
            ):
                if has_build:
                    weight = 1.35
                    act_label = "build"
            elif role_name in ("bi", "data_analysis", "data_science"):
                if has_build or has_analyze:
                    weight = 1.30
                    act_label = "analyze/build"
            elif role_name in ("it_support", "it_infrastructure"):
                if has_support:
                    weight = 1.40
                    act_label = "operate/support"
                else:
                    weight = 0.70
            elif role_name in ("it_management", "enterprise_applications"):
                if has_manage or has_support:
                    weight = 1.15
                    act_label = "manage/consult"
            elif role_name in ("qa_test", "security", "ux_design"):
                if has_build or has_analyze:
                    weight = 1.25
                    act_label = "craft"

            scores[role_name] = scores.get(role_name, 0.0) + weight
            if act_label != "mention" and len(evidence) < 8:
                evidence.append(f"resp:{act_label}+{token}->{role_name}")

    total_act = build_clauses + support_clauses
    support_ratio = (support_clauses / total_act) if total_act > 0 else 0.0
    return scores, evidence, support_ratio


def classify_occupation(
    headline: str,
    description: str = "",
    occupation: str | None = None,
    skills: Iterable[str] | None = None,
) -> OccupationResult:
    """Classify an advertisement into a hierarchical, responsibility-aware occupation.

    Combines title specificity, clause-level action-object responsibility scores, optional skills,
    and optional JobTech occupation prior. Abstains (`primary_role='unknown'`) when evidence is
    weak or belongs to non-IT industrial engineering without IT responsibilities.
    """
    h = (headline or "").strip()
    desc = (description or "").strip()
    evidence: list[str] = []

    title_hits = _match_title(h)
    resp_scores, resp_evidence, support_ratio = _score_responsibilities(desc)

    combined: dict[str, float] = dict(resp_scores)

    # 1. Title signals (high specificity, weight 3.0 for primary match, 1.5 for secondary).
    for idx, (r_name, span) in enumerate(title_hits):
        w = 3.0 if idx == 0 else 1.5
        # Guard: if title only matched generic `software` ("utvecklare"/"systemingenjör"),
        # allow a specific technical title or strong responsibility evidence to outrank it.
        if r_name == "software" and len(title_hits) > 1:
            w = 1.0
        combined[r_name] = combined.get(r_name, 0.0) + w
        evidence.append(f"title:{span}->{r_name}")

    # Guard: Non-IT industrial engineering title (e.g. "Projektingenjör till RRC Rail")
    is_non_it_title = bool(NON_IT_ENGINEERING_TITLE.search(h)) and not title_hits

    # 2. Optional skills signal (lightweight boost, capped so keywords alone never override support context).
    if skills and support_ratio < 0.70:
        skill_set = {str(s).casefold() for s in skills if s}
        if "dbt" in skill_set:
            combined["analytics_engineering"] = combined.get("analytics_engineering", 0.0) + 0.8
        if skill_set & {"databricks", "pyspark", "snowflake", "airflow", "kafka"}:
            combined["data_engineering"] = combined.get("data_engineering", 0.0) + 0.7
        if "power bi" in skill_set and (skill_set & {"dax", "qlik", "tableau", "sql"}):
            combined["bi"] = combined.get("bi", 0.0) + 0.6
        if skill_set & {"pytorch", "tensorflow", "mlops"}:
            combined["ml_engineering"] = combined.get("ml_engineering", 0.0) + 0.7
        if "python" in skill_set and "software" in combined and not any(
            k in combined for k in ("data_engineering", "ml_engineering", "data_science", "frontend")
        ):
            combined["python_backend"] = combined.get("python_backend", 0.0) + 0.5

    # 3. Optional JobTech occupation prior (weak tie-breaker only: 0.65).
    occ_key = (occupation or "").strip().casefold()
    occ_prior = JOBTECH_OCCUPATION_PRIOR.get(occ_key)
    if occ_prior and not is_non_it_title:
        combined[occ_prior] = combined.get(occ_prior, 0.0) + 0.65
        evidence.append(f"jobtech:{occupation}->{occ_prior}")

    evidence.extend(resp_evidence[:4])

    # 4. Special disambiguation: if title is vague ("Power BI Specialist", "Azure Specialist",
    # "AI-koordinator", "Konsult") and responsibilities are overwhelmingly support/operate,
    # prevent misclassification as engineering/AI.
    if support_ratio >= 0.75 and combined.get("it_support", 0.0) >= 1.4:
        for eng_role in ("bi", "applied_ai", "ml_engineering", "data_engineering", "devops_cloud"):
            if eng_role in combined and not any(t[0] == eng_role for t in title_hits):
                combined[eng_role] *= 0.35

    # If non-IT industrial title has no strong IT build/analyze responsibility (>= 2.0), abstain!
    if is_non_it_title:
        max_it = max(combined.values(), default=0.0)
        if max_it < 2.2:
            return OccupationResult(
                role_family="unknown",
                primary_role="unknown",
                secondary_roles=[],
                legacy_role=None,
                classification_method="abstain",
                confidence=0.0,
                confidence_band="abstain",
                support_vs_build_ratio=support_ratio,
                evidence=[f"abstain:non_it_title ({h[:50]})"],
            )

    if not combined:
        return OccupationResult(
            role_family="unknown",
            primary_role="unknown",
            secondary_roles=[],
            legacy_role=None,
            classification_method="abstain",
            confidence=0.0,
            confidence_band="abstain",
            support_vs_build_ratio=support_ratio,
            evidence=["abstain:no_signal"],
        )

    ranked = sorted(combined.items(), key=lambda kv: (-kv[1], kv[0]))
    top_role, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0.0

    # Abstain when total evidence is too weak (e.g. single weak mention or bare JobTech prior only).
    if top_score < 1.0:
        return OccupationResult(
            role_family="unknown",
            primary_role="unknown",
            secondary_roles=[],
            legacy_role=None,
            classification_method="abstain",
            confidence=round(min(0.45, top_score / 2.5), 4),
            confidence_band="abstain",
            support_vs_build_ratio=support_ratio,
            evidence=evidence or ["abstain:low_evidence"],
        )

    # Determine classification method
    title_roles = {r for r, _ in title_hits}
    has_resp_for_top = resp_scores.get(top_role, 0.0) >= 0.8
    if top_role in title_roles and has_resp_for_top:
        method = "title_responsibility"
    elif top_role in title_roles:
        method = "title_only"
    elif has_resp_for_top:
        method = "responsibility_body"
    else:
        method = "taxonomy_fallback"

    # Secondary roles (meaningfully present alongside primary, >= 45% of top score and >= 1.2)
    secondary = [
        r for r, s in ranked[1:3]
        if s >= 1.2 and s >= 0.45 * top_score and r != top_role
    ]

    # Calibrated heuristic confidence in [0, 0.99] based on signal strength & margin
    margin = max(0.0, top_score - second_score)
    raw_conf = 0.45 + 0.14 * min(top_score, 4.0) + 0.06 * min(margin, 2.5)
    if method == "title_responsibility":
        raw_conf += 0.08
    elif method == "taxonomy_fallback":
        raw_conf -= 0.15
    confidence = max(0.20, min(0.99, raw_conf))
    if confidence >= 0.80:
        band = "high"
    elif confidence >= 0.60:
        band = "medium"
    else:
        band = "low"

    return OccupationResult(
        role_family=ROLE_TO_FAMILY.get(top_role, "unknown"),
        primary_role=top_role,
        secondary_roles=secondary,
        legacy_role=LEGACY_ROLE_MAP.get(top_role),
        classification_method=method,
        confidence=confidence,
        confidence_band=band,
        support_vs_build_ratio=support_ratio,
        evidence=evidence,
    )


_BOILERPLATE_PENALTY_RE = re.compile(
    r"\b(?:vi erbjuder|om företaget|om oss|about us|equal opportunity|kollektivavtal|"
    r"friskvårdsbidrag|facklig kontaktperson|ansök redan idag|urval sker löpande|"
    r"personuppgifter|gdpr|bakgrundskontroll|säkerhetsprövning)\b",
    re.I,
)


def _description_richness(title: str, description: str) -> float:
    """Information-richness score that rewards real role text and penalises boilerplate."""
    b = (description or "").strip()
    if not b:
        return 0.0
    bp_hits = len(_BOILERPLATE_PENALTY_RE.findall(b))
    eff_len = max(0.0, min(len(b), 3500) - bp_hits * 180.0)
    return eff_len / 500.0


def resolve_canonical_occupation(
    versions: Iterable[dict[str, str | None]],
) -> tuple[OccupationResult, dict[str, object]]:
    """Classify a canonical job ONCE by aggregating the richest evidence across its source versions.

    Prevents cross-source conflicts caused by brief-only `job_links` duplicates or missing JobTech
    metadata on ATS feeds. Returns `(OccupationResult, provenance_dict)`.
    """
    ver_list = list(versions)
    if not ver_list:
        return classify_occupation("", ""), {"strategy": "empty", "source_count": 0, "had_conflict": False}

    per_source_roles: list[str] = []
    best_body_v = ver_list[0]
    best_rich = -1.0
    best_title = str(ver_list[0].get("title") or "")
    best_title_specific = False
    occ_prior: str | None = None

    for v in ver_list:
        t = str(v.get("title") or "")
        b = str(v.get("description") or v.get("brief") or "")
        occ = v.get("occupation")
        if occ and str(occ).strip() and not occ_prior:
            occ_prior = str(occ).strip()
        r_single = classify_occupation(t, b, occupation=occ)
        per_source_roles.append(r_single.primary_role)
        rich = _description_richness(t, b) + (1.5 if r_single.classification_method == "title_responsibility" else 0.0)
        if rich > best_rich:
            best_rich = rich
            best_body_v = v
        if (
            not best_title_specific
            and r_single.classification_method in ("title_responsibility", "title_only")
            and r_single.primary_role not in ("unknown", "software")
        ):
            best_title = t
            best_title_specific = True

    if not best_title_specific:
        best_title = str(best_body_v.get("title") or "")

    best_body = str(best_body_v.get("description") or best_body_v.get("brief") or "")
    result = classify_occupation(best_title, best_body, occupation=occ_prior)
    had_conflict = len(set(per_source_roles)) > 1
    provenance = {
        "strategy": "canonical_evidence_aggregation",
        "source_count": len(ver_list),
        "had_conflict": had_conflict,
        "source_roles": sorted(set(per_source_roles)),
        "selected_body_source": str(best_body_v.get("source") or "unknown"),
        "used_jobtech_prior": bool(occ_prior),
    }
    return result, provenance
