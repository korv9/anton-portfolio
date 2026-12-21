"""Shared employer entity resolution, domain hygiene, agency detection, and explainable prioritization.

Single source of truth for Python ingestion/discovery modules so org.nr validation, Swedish company
name normalization, non-company host filtering, and priority scoring stay consistent across
offline extraction, deterministic career-page discovery, Tavily fallback, and Data Platform views.
"""
from __future__ import annotations

import csv
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

SEED_PATH = Path(__file__).resolve().parents[1] / "seeds" / "non_company_hosts.csv"
OVERRIDES_PATH = Path(__file__).resolve().parents[1] / "seeds" / "employer_overrides.csv"
VALID_OVERRIDE_TYPES = frozenset({
    "confirm_org",
    "mark_intermediary",
    "mark_corporate_group",
    "mark_foreign",
    "reject_match",
})

# Confidence levels for employer domain / career-page / ATS relationships.
CONFIDENCE_VERIFIED = "verified"
CONFIDENCE_HIGH = "high_confidence"
CONFIDENCE_CANDIDATE = "candidate"
CONFIDENCE_AMBIGUOUS = "ambiguous"
CONFIDENCE_REJECTED = "rejected"

VALID_CONFIDENCE_LEVELS = frozenset({
    CONFIDENCE_VERIFIED,
    CONFIDENCE_HIGH,
    CONFIDENCE_CANDIDATE,
    CONFIDENCE_AMBIGUOUS,
    CONFIDENCE_REJECTED,
})

# Hostname validation (strict bare hostname, no scheme/path/query/userinfo).
DOMAIN_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
ORG_NR_RE = re.compile(r"^[2-9][0-9][2-9][0-9]{7}$")

# Swedish legal suffixes & regional/group tokens stripped during normalized name matching.
LEGAL_SUFFIX_RE = re.compile(
    r"\b("
    r"aktiebolaget|aktiebolag|ab|publ|hb|kb|handelsbolag|kommanditbolag|"
    r"ekonomisk\s+förening|ek\s+för|ekonomisk\s+forening|ek\s+for|filial|stiftelse|"
    r"sverige|sweden|svenska|scandinavia|nordic|nordics|europe|"
    r"group|holding|international|intl|global|"
    r"ltd|limited|inc|corp|corporation|gmbh|as|a/s|oy|oyj|bv|nv|plc|llc|"
    r"i|och"
    r")\b",
    re.I,
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9åäö]+")
_SV_PRESERVE = str.maketrans({"å": "\u0001", "ä": "\u0002", "ö": "\u0003"})
_SV_RESTORE = str.maketrans({"\u0001": "å", "\u0002": "ä", "\u0003": "ö"})

# Name-based recruitment agency / staffing intermediary patterns (used alongside SCB SNI 78xxx).
AGENCY_NAME_RE = re.compile(
    r"\b("
    r"bemanning|rekrytering|staffing|recruiting|recruitment|"
    r"headhunting|search\s*&?\s*selection|talent\s+acquisition|"
    r"manpower|randstad|adecco|academic\s+work|poolia|experis|"
    r"studentconsulting|bravura|lernia|uniflex|jefferson\s+wells|"
    r"onepartnergroup|tng|wise\s+it|wise\s+professionals|komet|framtid"
    r")\b",
    re.I,
)


def _luhn_valid(digits: str) -> bool:
    if len(digits) != 10 or not digits.isdigit():
        return False
    total = 0
    for idx, ch in enumerate(digits):
        val = int(ch) * (2 if idx % 2 == 0 else 1)
        total += val - 9 if val > 9 else val
    return total % 10 == 0


def classify_org_number(raw: object) -> dict:
    """Classify a Swedish org.nr candidate into validation status, normalized 10-digit value, and legal form."""
    if raw is None or isinstance(raw, bool):
        return {"status": "missing", "normalized": None, "legal_form": None}
    text = str(raw).strip().upper()
    if not text:
        return {"status": "missing", "normalized": None, "legal_form": None}
    if text.startswith("SE") and text.endswith("01") and len(text) >= 14:
        text = text[2:-2]
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("16"):
        digits = digits[2:]
    if len(digits) != 10:
        return {"status": "malformed", "normalized": None, "legal_form": None}
    if digits[0] in ("0", "1") or int(digits[2:4]) < 20:
        return {"status": "sole_trader_or_person", "normalized": None, "legal_form": "sole_trader_or_person"}
    if not _luhn_valid(digits):
        return {"status": "invalid_checksum", "normalized": None, "legal_form": None}
    lead = digits[0]
    legal_form = {
        "2": "public_authority",
        "3": "foreign_entity",
        "5": "company_ab",
        "6": "partnership",
        "7": "cooperative",
        "8": "nonprofit",
        "9": "partnership",
    }.get(lead, "other")
    return {"status": "valid_legal_entity", "normalized": digits, "legal_form": legal_form}


def normalize_org_number(raw: object) -> str | None:
    """Normalize a Swedish organisation number (handles hyphens, 16-prefix, SE...01 VAT) + Luhn."""
    return classify_org_number(raw)["normalized"]


def normalize_legal_name(name: str | None) -> str:
    """Lowercase legal name preserving Swedish å/ä/ö and legal suffixes (folds non-Swedish accents)."""
    if not name:
        return ""
    lowered = unicodedata.normalize("NFC", str(name)).lower().translate(_SV_PRESERVE)
    folded = unicodedata.normalize("NFKD", lowered).encode("ascii", "ignore").decode("ascii").translate(_SV_RESTORE)
    folded = folded.replace("&", " ")
    return NON_ALNUM_RE.sub(" ", folded).strip()


def normalize_company_name(name: str | None) -> str:
    """Fold diacritics, strip punctuation BEFORE legal suffixes, and compact to normalized tokens."""
    if not name:
        return ""
    clean = normalize_legal_name(name)
    stripped = LEGAL_SUFFIX_RE.sub(" ", clean)
    return NON_ALNUM_RE.sub(" ", stripped).strip()


def normalize_company_compact(name: str | None) -> str:
    """Compact alphanumeric company name key (no spaces) for fuzzy equality checks."""
    return normalize_company_name(name).replace(" ", "")


@lru_cache(maxsize=1)
def load_employer_overrides() -> dict[str, dict]:
    """Load auditable version-controlled employer identity overrides from platform/seeds/employer_overrides.csv."""
    overrides: dict[str, dict] = {}
    if OVERRIDES_PATH.exists():
        with OVERRIDES_PATH.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                bkey = (row.get("board_key") or "").strip()
                otype = (row.get("override_type") or "").strip().lower()
                if not bkey or otype not in VALID_OVERRIDE_TYPES:
                    continue
                org = normalize_org_number(row.get("organisation_number"))
                if otype == "confirm_org" and not org:
                    continue
                overrides[bkey] = {
                    "board_key": bkey,
                    "override_type": otype,
                    "organisation_number": org,
                    "reason": (row.get("reason") or "").strip(),
                    "provenance": (row.get("provenance") or "manual_pr_review").strip(),
                }
    return overrides


@lru_cache(maxsize=1)
def load_non_company_hosts() -> dict[str, str]:
    """Load shared ATS, job board, social, shortener, and agency portal hostnames from dbt seed."""
    hosts: dict[str, str] = {}
    if SEED_PATH.exists():
        with SEED_PATH.open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                host = (row.get("host") or "").strip().lower().lstrip(".")
                cat = (row.get("category") or "other").strip().lower()
                if host:
                    hosts[host] = cat
    return hosts


def non_company_host_category(host: str | None) -> str | None:
    """Return the blocklist category if host (or a parent domain) is a non-company host, else None."""
    if not host:
        return None
    clean = host.strip().lower().removeprefix("www.")
    if not clean:
        return None
    blocked = load_non_company_hosts()
    if clean in blocked:
        return blocked[clean]
    parts = clean.split(".")
    for idx in range(1, len(parts) - 1):
        suffix = ".".join(parts[idx:])
        if suffix in blocked:
            return blocked[suffix]
    return None


def is_non_company_host(host: str | None) -> bool:
    """True when host belongs to a shared ATS, job board, social network, URL shortener, or agency portal."""
    return non_company_host_category(host) is not None


def extract_bare_host(url_or_host: str | None) -> str | None:
    """Extract a normalized bare hostname (no scheme/www/port/path) from a URL or bare host string."""
    if not url_or_host or not isinstance(url_or_host, str):
        return None
    raw = url_or_host.strip()
    if not raw or " " in raw or "@" in raw:
        return None
    candidate = raw if "://" in raw else f"https://{raw}"
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return None
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    if not host or not DOMAIN_RE.match(host):
        return None
    # Reject raw IP addresses and obvious internal TLDs
    if host.endswith((".local", ".internal", ".localhost")):
        return None
    if all(part.isdigit() for part in host.split(".")):
        return None
    return host


def normalize_company_domain(url_or_host: str | None) -> str | None:
    """Return a validated, normalized official company hostname, or None if invalid or non-company."""
    host = extract_bare_host(url_or_host)
    if not host or is_non_company_host(host):
        return None
    return host


def root_domain(host: str | None) -> str | None:
    """Best-effort registrable domain (e.g. careers.acme.se -> acme.se, jobs.acme.co.uk -> acme.co.uk)."""
    clean = extract_bare_host(host)
    if not clean:
        return None
    parts = clean.split(".")
    if len(parts) <= 2:
        return clean
    if len(parts) >= 3 and parts[-2] in {"co", "com", "org", "net", "gov", "ac"} and len(parts[-1]) == 2:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def domain_matches_company_name(domain: str | None, *names: str | None) -> bool:
    """Check whether a bare hostname plausibly corresponds to any of the employer's known names."""
    root = root_domain(domain)
    if not root:
        return False
    label = root.split(".")[0].replace("-", "")
    if len(label) < 3:
        return False
    for name in names:
        compact = normalize_company_compact(name)
        if not compact:
            continue
        if label == compact or (len(label) >= 4 and (label in compact or compact in label)):
            return True
        tokens = [t for t in normalize_company_name(name).split() if len(t) >= 3]
        if tokens and (tokens[0] == label or (len(tokens) >= 2 and "".join(tokens[:2]) == label)):
            return True
    return False


def classify_intermediary(
    *,
    is_intermediary_flag: bool = False,
    sni_code: str | None = None,
    name: str | None = None,
    domain: str | None = None,
) -> tuple[bool, str | None]:
    """Identify recruitment agencies and staffing intermediaries with an explicit reason code."""
    if sni_code and str(sni_code).strip().startswith("78"):
        return True, "sni_78_staffing"
    if is_intermediary_flag:
        return True, "industry_classifier"
    if domain and non_company_host_category(domain) == "agency_portal":
        return True, "agency_portal_domain"
    if name and AGENCY_NAME_RE.search(name):
        return True, "agency_name_pattern"
    return False, None


def score_employer_priority(
    *,
    open_ads: int = 0,
    historical_ads: int = 0,
    ted_awards: int = 0,
    has_domain: bool = False,
    has_ats: bool = False,
    is_intermediary: bool = False,
    is_public_sector: bool = False,
    has_org_number: bool = True,
) -> dict:
    """Compute a bounded, explainable discovery priority score (0-100) so agencies cannot dominate.

    Features are log/cap-normalized rather than raw linear sums so a single high-volume staffing
    agency posting 200 ads cannot drown out direct product companies and public-sector employers.
    """
    reasons: list[str] = []

    # 1. Recent hiring demand (capped at 40 pts via log scaling)
    open_pts = round(min(40.0, 14.0 * math.log1p(max(0, int(open_ads)))), 1)
    if open_ads > 0:
        reasons.append(f"active_hiring:{open_ads}_open_ads")

    # 2. Historical hiring consistency (capped at 20 pts)
    hist_pts = round(min(20.0, 5.5 * math.log1p(max(0, int(historical_ads)))), 1)
    if historical_ads >= 5:
        reasons.append(f"repeat_hirer:{historical_ads}_historical_ads")

    # 3. Public procurement / TED awards (capped at 15 pts)
    ted_pts = round(min(15.0, 7.5 * math.log1p(max(0, int(ted_awards)))), 1)
    if ted_awards > 0:
        reasons.append(f"ted_supplier:{ted_awards}_awards")

    # 4. Readiness & missing-coverage bonus (capped at 25 pts)
    gap_pts = 0.0
    if has_domain and not has_ats:
        gap_pts += 15.0
        reasons.append("has_domain_missing_ats")
    elif not has_domain and not has_ats:
        gap_pts += 10.0
        reasons.append("missing_domain_and_ats")
    if is_public_sector and not has_ats:
        gap_pts += 6.0
        reasons.append("public_sector_employer")
    if has_org_number:
        gap_pts += 4.0
    else:
        reasons.append("missing_org_number")

    raw_score = open_pts + hist_pts + ted_pts + gap_pts

    # 5. Agency / intermediary dampening (keeps them inspectable but prevents top-of-queue domination)
    if is_intermediary:
        raw_score *= 0.35
        reasons.append("agency_dampened")

    score = round(min(100.0, max(0.0, raw_score)), 1)
    if score >= 55.0:
        tier = "high"
    elif score >= 30.0:
        tier = "medium"
    else:
        tier = "low"

    return {
        "score": score,
        "tier": tier,
        "reasons": reasons,
    }


_STOP_TOKENS = frozenset({
    "the", "and", "for", "med", "och", "van", "der", "aktiebolag", "ab", "sweden", "sverige",
    "nordic", "group", "holding", "consulting", "solutions", "services", "tech", "technology",
    "digital", "systems", "software", "partners", "capital", "invest", "management",
})


class EmployerResolutionIndex:
    """In-memory deterministic blocking & exact-match index for precision-first (>=99%) employer resolution."""

    def __init__(self, overrides: dict[str, dict] | None = None) -> None:
        self.overrides = overrides if overrides is not None else load_employer_overrides()
        self.by_exact_legal_name: dict[str, set[str]] = {}
        self.by_stripped_name: dict[str, set[str]] = {}
        self.by_root_domain: dict[str, set[str]] = {}
        self.by_token: dict[str, set[str]] = {}
        self.org_meta: dict[str, dict] = {}

    def add_organisation(
        self,
        org_number: object,
        *,
        name: str | None = None,
        legal_name: str | None = None,
        trade_name: str | None = None,
        domain: str | None = None,
        sni_code: str | None = None,
        is_intermediary: bool = False,
        aliases: list[str] | tuple[str, ...] = (),
    ) -> None:
        num = normalize_org_number(org_number)
        if not num:
            return
        meta = self.org_meta.setdefault(num, {
            "org_number": num,
            "name": name or legal_name or num,
            "legal_name": legal_name,
            "domain": None,
            "sni_code": sni_code,
            "is_intermediary": bool(is_intermediary),
        })
        if name and meta["name"] == num:
            meta["name"] = name
        if legal_name and not meta.get("legal_name"):
            meta["legal_name"] = legal_name
        if is_intermediary:
            meta["is_intermediary"] = True
        if sni_code and not meta.get("sni_code"):
            meta["sni_code"] = sni_code

        for candidate_name in (name, legal_name, trade_name, *aliases):
            if not candidate_name:
                continue
            exact = normalize_legal_name(candidate_name)
            if len(exact) >= 3:
                self.by_exact_legal_name.setdefault(exact, set()).add(num)
            stripped = normalize_company_name(candidate_name)
            if len(stripped) >= 4:
                self.by_stripped_name.setdefault(stripped, set()).add(num)
                for tok in stripped.split():
                    if len(tok) >= 3 and tok not in _STOP_TOKENS:
                        self.by_token.setdefault(tok, set()).add(num)

        norm_dom = normalize_company_domain(domain)
        if norm_dom:
            rdom = root_domain(norm_dom)
            if rdom and not is_non_company_host(rdom):
                self.by_root_domain.setdefault(rdom, set()).add(num)
                if not meta.get("domain"):
                    meta["domain"] = norm_dom

    def rank_review_candidates(self, name: str | None, *, limit: int = 3) -> list[dict]:
        """Use token blocking + RapidFuzz (when available) strictly for REVIEW_REQUIRED candidate ranking."""
        stripped = normalize_company_name(name)
        if len(stripped) < 3:
            return []
        blocked: set[str] = set()
        for tok in stripped.split():
            if len(tok) >= 3 and tok not in _STOP_TOKENS:
                blocked.update(self.by_token.get(tok, ()))
        if not blocked:
            return []
        try:
            from rapidfuzz import fuzz
            scorer = lambda a, b: float(fuzz.token_sort_ratio(a, b))
        except Exception:
            scorer = lambda a, b: 100.0 if a == b else (75.0 if a in b or b in a else 0.0)
        scored: list[tuple[float, str, str]] = []
        for num in blocked:
            m = self.org_meta.get(num) or {}
            cname = m.get("name") or num
            score = scorer(stripped, normalize_company_name(cname))
            if score >= 65.0:
                scored.append((score, num, cname))
        scored.sort(key=lambda x: (-x[0], x[1]))
        return [{"org_number": num, "name": cname, "similarity": round(sc, 1)} for sc, num, cname in scored[:limit]]


def resolve_ats_board_employer(
    board_key: str,
    index: EmployerResolutionIndex,
    *,
    employer_name: str | None = None,
    feed_company_name: str | None = None,
    domain: str | None = None,
    tier1_org_claims: list[tuple[str, str]] | tuple[tuple[str, str], ...] = (),
) -> dict:
    """Precision-first (>=99% target) explainable ATS board-to-employer resolver with strict abstention."""
    override = index.overrides.get(board_key)
    rejected_orgs: set[str] = set()
    if override:
        otype = override["override_type"]
        if otype == "confirm_org" and override.get("organisation_number"):
            return {
                "organisation_number": override["organisation_number"],
                "resolution_tier": "VERIFIED",
                "status": "RESOLVED",
                "match_rule": "override_confirm_org",
                "evidence": [f"override:{override.get('provenance', 'manual')}"],
                "candidates": [],
            }
        if otype == "mark_foreign":
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "FOREIGN_OR_AGGREGATOR",
                "match_rule": "override_mark_foreign",
                "evidence": [f"override:{override.get('provenance', 'manual')}"],
                "candidates": [],
            }
        if otype == "mark_corporate_group":
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "CORPORATE_GROUP",
                "match_rule": "override_mark_corporate_group",
                "evidence": [f"override:{override.get('provenance', 'manual')}"],
                "candidates": [],
            }
        if otype == "mark_intermediary":
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "RECRUITMENT_INTERMEDIARY",
                "match_rule": "override_mark_intermediary",
                "evidence": [f"override:{override.get('provenance', 'manual')}"],
                "candidates": [],
            }
        if otype == "reject_match":
            if override.get("organisation_number"):
                rejected_orgs.add(override["organisation_number"])
            else:
                return {
                    "organisation_number": None,
                    "resolution_tier": None,
                    "status": "UNRESOLVED",
                    "match_rule": "override_reject_all",
                    "evidence": [f"override:{override.get('provenance', 'manual')}"],
                    "candidates": [],
                }

    # 1. Tier 1: Authoritative Luhn-valid org.nr claims
    valid_claims: dict[str, list[str]] = {}
    for raw_num, src in tier1_org_claims:
        num = normalize_org_number(raw_num)
        if num and num not in rejected_orgs:
            valid_claims.setdefault(num, []).append(str(src))
    if len(valid_claims) > 1:
        return {
            "organisation_number": None,
            "resolution_tier": None,
            "status": "CONFLICT",
            "match_rule": "tier1_org_conflict",
            "evidence": [f"conflict_orgs:{len(valid_claims)}"],
            "candidates": [{"org_number": k, "sources": v} for k, v in sorted(valid_claims.items())],
        }
    if len(valid_claims) == 1:
        num, srcs = next(iter(valid_claims.items()))
        return {
            "organisation_number": num,
            "resolution_tier": "VERIFIED",
            "status": "RESOLVED",
            "match_rule": f"tier1_{srcs[0]}",
            "evidence": sorted(set(srcs)),
            "candidates": [],
        }

    # 2. Pre-Tier-2 Guardrails (foreign/aggregator hosts and intermediaries)
    norm_dom = normalize_company_domain(domain)
    if domain and not norm_dom:
        raw_host = extract_bare_host(domain) or ""
        if raw_host and is_non_company_host(raw_host):
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "FOREIGN_OR_AGGREGATOR",
                "match_rule": "non_company_host_guard",
                "evidence": [f"non_company_host:{raw_host}"],
                "candidates": [],
            }
    primary_name = employer_name or feed_company_name
    for cand_interm_name in (employer_name, feed_company_name):
        is_interm, agency_reason = classify_intermediary(name=cand_interm_name, domain=norm_dom)
        if is_interm:
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "RECRUITMENT_INTERMEDIARY",
                "match_rule": "intermediary_guard",
                "evidence": [str(agency_reason or "agency_name")],
                "candidates": [],
            }

    # 3. Tier 2: Zero-ambiguity deterministic matches (exact legal name, unique stripped name, unique verified domain)
    name_match_org: str | None = None
    name_match_rule: str | None = None
    name_conflict_set: set[str] = set()
    for cand_name in (employer_name, feed_company_name):
        if not cand_name:
            continue
        exact = normalize_legal_name(cand_name)
        exact_hits = {n for n in index.by_exact_legal_name.get(exact, ()) if n not in rejected_orgs}
        if len(exact_hits) == 1:
            name_match_org = next(iter(exact_hits))
            name_match_rule = "exact_legal_name_unique"
            break
        if len(exact_hits) > 1:
            name_conflict_set.update(exact_hits)
            break
        stripped = normalize_company_name(cand_name)
        if len(stripped) >= 4:
            strip_hits = {n for n in index.by_stripped_name.get(stripped, ()) if n not in rejected_orgs}
            if len(strip_hits) == 1:
                name_match_org = next(iter(strip_hits))
                name_match_rule = "stripped_name_unique"
                break
            if len(strip_hits) > 1:
                name_conflict_set.update(strip_hits)
                break

    dom_match_org: str | None = None
    if norm_dom:
        rdom = root_domain(norm_dom)
        dom_hits = {n for n in index.by_root_domain.get(rdom, ()) if n not in rejected_orgs}
        if len(dom_hits) == 1:
            dom_match_org = next(iter(dom_hits))
        elif len(dom_hits) > 1:
            name_conflict_set.update(dom_hits)

    # Abstain whenever any signal hit multiple distinct legal entities (never mask ambiguity with another signal)
    if len(name_conflict_set) > 1:
        lead_tokens = {
            (normalize_company_name((index.org_meta.get(n) or {}).get("name")).split() or [""])[0]
            for n in name_conflict_set
        }
        status = "CORPORATE_GROUP" if (len(lead_tokens) == 1 and next(iter(lead_tokens))) else "AMBIGUOUS"
        return {
            "organisation_number": None,
            "resolution_tier": None,
            "status": status,
            "match_rule": "multiple_candidates_abstained",
            "evidence": [f"candidate_count:{len(name_conflict_set)}"],
            "candidates": [{"org_number": n, "name": (index.org_meta.get(n) or {}).get("name")} for n in sorted(name_conflict_set)[:5]],
        }

    # Cross-check name vs domain for contradictions
    if name_match_org and dom_match_org and name_match_org != dom_match_org:
        return {
            "organisation_number": None,
            "resolution_tier": None,
            "status": "CONFLICT",
            "match_rule": "name_domain_conflict",
            "evidence": [f"name:{name_match_org}", f"domain:{dom_match_org}"],
            "candidates": [{"org_number": name_match_org}, {"org_number": dom_match_org}],
        }

    chosen = name_match_org or dom_match_org
    if chosen:
        meta = index.org_meta.get(chosen) or {}
        if meta.get("is_intermediary"):
            return {
                "organisation_number": None,
                "resolution_tier": None,
                "status": "RECRUITMENT_INTERMEDIARY",
                "match_rule": "matched_org_is_intermediary",
                "evidence": [f"org:{chosen}"],
                "candidates": [],
            }
        evidence = []
        if name_match_org and name_match_rule:
            evidence.append(name_match_rule)
        if dom_match_org:
            evidence.append("verified_domain_unique")
        return {
            "organisation_number": chosen,
            "resolution_tier": "HIGH_CONFIDENCE",
            "status": "RESOLVED",
            "match_rule": name_match_rule if name_match_org else "verified_domain_unique",
            "evidence": evidence,
            "candidates": [],
        }

    review_cands = index.rank_review_candidates(primary_name)
    return {
        "organisation_number": None,
        "resolution_tier": None,
        "status": "AMBIGUOUS" if review_cands else "UNRESOLVED",
        "match_rule": "review_candidates_only" if review_cands else "insufficient_evidence",
        "evidence": [],
        "candidates": review_cands,
    }


def resolve_listing_employer(
    *,
    employer_name: str | None,
    urls: list[str] | tuple[str, ...] = (),
    index: EmployerResolutionIndex,
    allow_intermediary: bool = True,
) -> dict:
    """Precision-first deterministic employer resolution for job listings (JobAd Links, JSearch, ATS).

    Precedence:
      1. Unique exact legal/display/alias name (Swedish å/ä/ö preserved)
      2. Unique normalized company name (len >= 4)
      3. Unique verified company root domain extracted from employer/apply URLs (excluding non_company_hosts)
    Abstains whenever >1 distinct verified legal entity matches or name & domain disagree.
    """
    raw_name = (employer_name or "").strip()
    name_org: str | None = None
    name_rule: str | None = None
    ambiguous_cands: set[str] = set()

    if raw_name:
        exact = normalize_legal_name(raw_name)
        exact_hits = index.by_exact_legal_name.get(exact, set()) if len(exact) >= 3 else set()
        if len(exact_hits) == 1:
            name_org = next(iter(exact_hits))
            name_rule = "exact_legal_or_alias_unique"
        elif len(exact_hits) > 1:
            ambiguous_cands |= exact_hits
        else:
            stripped = normalize_company_name(raw_name)
            stripped_hits = index.by_stripped_name.get(stripped, set()) if len(stripped) >= 4 else set()
            if len(stripped_hits) == 1:
                name_org = next(iter(stripped_hits))
                name_rule = "normalized_name_unique"
            elif len(stripped_hits) > 1:
                ambiguous_cands |= stripped_hits

    dom_orgs: set[str] = set()
    for u in urls:
        norm_dom = normalize_company_domain(u)
        if not norm_dom:
            continue
        rdom = root_domain(norm_dom)
        if not rdom or is_non_company_host(rdom):
            continue
        dom_orgs |= index.by_root_domain.get(rdom, set())
    dom_org = next(iter(dom_orgs)) if len(dom_orgs) == 1 else None

    if name_org and dom_orgs and name_org not in dom_orgs:
        return {
            "organisation_number": None,
            "status": "CONFLICT",
            "match_rule": "name_domain_conflict",
            "candidate_count": len(dom_orgs) + 1,
        }

    if ambiguous_cands and not dom_org:
        return {
            "organisation_number": None,
            "status": "AMBIGUOUS",
            "match_rule": "multiple_legal_entities",
            "candidate_count": len(ambiguous_cands),
        }

    # If name was ambiguous (e.g. corporate group) but domain uniquely pinpoints one of those legal entities, accept it.
    if ambiguous_cands and dom_org:
        if dom_org in ambiguous_cands:
            chosen = dom_org
            rule = "domain_disambiguated_unique"
        else:
            return {
                "organisation_number": None,
                "status": "CONFLICT",
                "match_rule": "ambiguous_name_domain_mismatch",
                "candidate_count": len(ambiguous_cands) + 1,
            }
    elif name_org:
        chosen = name_org
        rule = name_rule or "name_unique"
    elif dom_org:
        chosen = dom_org
        rule = "verified_domain_unique"
    else:
        return {
            "organisation_number": None,
            "status": "UNRESOLVED",
            "match_rule": "insufficient_evidence",
            "candidate_count": len(dom_orgs),
        }

    meta = index.org_meta.get(chosen) or {}
    if not allow_intermediary and meta.get("is_intermediary"):
        return {
            "organisation_number": None,
            "status": "RECRUITMENT_INTERMEDIARY",
            "match_rule": "matched_org_is_intermediary",
            "candidate_count": 1,
        }
    return {
        "organisation_number": chosen,
        "status": "RESOLVED",
        "match_rule": rule,
        "candidate_count": 1,
    }
