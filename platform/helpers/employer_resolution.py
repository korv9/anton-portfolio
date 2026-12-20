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
    r"aktiebolag|ab|publ|hb|kb|handelsbolag|kommanditbolag|"
    r"ekonomisk\s+forening|ek\s+for|filial|stiftelse|"
    r"sverige|sweden|svenska|scandinavia|nordic|nordics|europe|"
    r"group|holding|international|intl|global|"
    r"ltd|limited|inc|corp|corporation|gmbh|as|a/s|oy|oyj|bv|nv|plc|llc|"
    r"i|och"
    r")\b",
    re.I,
)
NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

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


def normalize_org_number(raw: object) -> str | None:
    """Normalize a Swedish organisation number (handles hyphens, 16-prefix, SE...01 VAT) + Luhn."""
    if raw is None or isinstance(raw, bool):
        return None
    text = str(raw).strip().upper()
    if not text:
        return None
    if text.startswith("SE") and text.endswith("01") and len(text) >= 14:
        text = text[2:-2]
    digits = re.sub(r"\D", "", text)
    if len(digits) == 12 and digits.startswith("16"):
        digits = digits[2:]
    if not ORG_NR_RE.match(digits):
        return None
    return digits if _luhn_valid(digits) else None


def normalize_company_name(name: str | None) -> str:
    """Fold diacritics, strip Swedish/Nordic/international legal & regional suffixes, compact to tokens."""
    if not name:
        return ""
    folded = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode("ascii").lower()
    folded = folded.replace("&", " ")
    folded = LEGAL_SUFFIX_RE.sub(" ", folded)
    return NON_ALNUM_RE.sub(" ", folded).strip()


def normalize_company_compact(name: str | None) -> str:
    """Compact alphanumeric company name key (no spaces) for fuzzy equality checks."""
    return normalize_company_name(name).replace(" ", "")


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
