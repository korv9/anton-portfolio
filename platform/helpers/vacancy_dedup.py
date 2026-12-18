"""Cross-source vacancy deduplication and canonical URL/requisition extraction.

Matches listings across Platsbanken, JobAd Links, employer ATS feeds and JSearch using a strict,
explainable evidence hierarchy:
1. Shared ATS requisition ID scoped to the employer (e.g. teamtailor/acme/12345).
2. Verified common job-posting application URL (generic careers homepages excluded).
3. Conservative employer + normalized title + compatible location + publication window (<= 45 days).

Preserves separate requisitions, genuine multi-location openings (e.g. Stockholm vs Göteborg),
and ambiguous staffing ads. Keeps the earliest reliable publication date and prefers an active
direct employer application URL when available.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

SAFE_ID_RE = re.compile(r"^[0-9A-Za-z_-]{1,80}$")
MATCH_CONFIDENCE = {
    "canonical": 1.0,
    "platsbanken_id": 1.0,
    "ats_requisition_id": 1.0,
    "application_url": 0.95,
    "employer_title_location": 0.80,
}

TRACKING_PARAMS = frozenset({
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gh_src", "ref", "source", "src", "trk", "fbclid", "gclid",
})
GENERIC_PATHS = frozenset({
    "", "/", "/jobs", "/careers", "/career", "/karriar", "/lediga-jobb",
    "/lediga-tjanster", "/open-positions", "/positions", "/vacancies",
})
LEGAL_SUFFIX = re.compile(r"\b(ab|publ|aktiebolag|sverige|sweden|group|holding)\b", re.I)

ATS_REQ_PATTERNS = (
    ("teamtailor", re.compile(r"https?://([\w-]+)\.teamtailor\.com/jobs/(\d+)", re.I)),
    ("greenhouse", re.compile(r"https?://(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/([\w-]+)/jobs/(\d+)", re.I)),
    ("lever", re.compile(r"https?://jobs(?:\.eu)?\.lever\.co/([\w-]+)/([0-9a-f-]{8,})", re.I)),
    ("ashby", re.compile(r"https?://jobs\.ashbyhq\.com/([\w.-]+)/([0-9a-f-]{8,})", re.I)),
    ("smartrecruiters", re.compile(r"https?://(?:jobs|careers)\.smartrecruiters\.com/([\w-]+)/(\d+)", re.I)),
    ("recruitee", re.compile(r"https?://([\w-]+)\.recruitee\.com/o/([\w-]+)", re.I)),
    ("workable", re.compile(r"https?://apply\.workable\.com/([\w-]+)/j/([A-Z0-9]+)", re.I)),
    ("personio", re.compile(r"https?://([\w-]+)\.jobs\.personio\.(?:de|com)/job/(\d+)", re.I)),
    ("varbi", re.compile(r"https?://([\w-]+)\.varbi\.com/(?:se|en)/what:job/jobID:(\d+)", re.I)),
    ("workday", re.compile(r"https?://([\w-]+)\.wd\d+\.myworkdayjobs\.com/(?:[a-z]{2}(?:-[A-Z]{2})?/)?[\w-]+/job/[^/]+/[^/?#]+_([A-Za-z0-9_-]+)", re.I)),
    ("jobylon", re.compile(r"https?://emp\.jobylon\.com/(jobs)/(\d+)", re.I)),
    ("breezy", re.compile(r"https?://([\w-]+)\.breezy\.hr/p/([a-f0-9]+)", re.I)),
    ("reachmee", re.compile(r"https?://web\d*\.reachmee\.com/ext/([A-Za-z0-9_-]+)/\d+/job\?site=\d+&job_id=(\d+)", re.I)),
    ("teamtailor_custom", re.compile(r"https?://([\w.-]+)/jobs/(\d+)-[\w-]+", re.I)),
)


def fold_text(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().casefold())


def fold_employer(name: str | None) -> str:
    cleaned = LEGAL_SUFFIX.sub(" ", name or "")
    return re.sub(r"[^a-z0-9åäö]+", "", cleaned.casefold())


def extract_ats_requisition(url: str | None) -> tuple[str, str, str] | None:
    """Returns (platform, board_slug, requisition_id) if `url` points at a specific ATS job."""
    if not url:
        return None
    for platform, pat in ATS_REQ_PATTERNS:
        m = pat.search(url)
        if m:
            slug = m.group(1) if platform == "smartrecruiters" else m.group(1).lower()
            return platform, slug, m.group(2).lower()
    return None


def canonical_job_url(url: str | None) -> str | None:
    """Normalized https job URL with tracking params stripped, or None for generic careers pages."""
    if not url or not url.startswith("https://"):
        return None
    parsed = urlparse(url)
    path = parsed.path.rstrip("/") or "/"
    if path.casefold() in GENERIC_PATHS:
        return None
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_PARAMS
    ]
    return urlunparse((
        "https",
        parsed.netloc.lower(),
        path,
        "",
        urlencode(sorted(kept)),
        "",
    ))


def _url_has_job_identifier(url: str) -> bool:
    """True if the canonical URL carries an ATS requisition, query string, numeric ID, or UUID."""
    if extract_ats_requisition(url) is not None:
        return True
    parsed = urlparse(url)
    if parsed.query:
        return True
    return bool(re.search(r"(?:\d{3,}|[0-9a-f]{8}-[0-9a-f]{4}-)", parsed.path, re.I))


def _days_apart(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    try:
        return abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days)
    except ValueError:
        return None


def _location_compatible(a: dict, b: dict) -> bool:
    ma, mb = fold_text(a.get("municipality")), fold_text(b.get("municipality"))
    if ma and mb:
        return ma == mb
    ra, rb = fold_text(a.get("region")), fold_text(b.get("region"))
    if ra and rb:
        return ra == rb
    return not ma and not mb


def _earliest(a: str | None, b: str | None) -> str | None:
    if a and b:
        return min(a, b)
    return a or b


def _latest(a: str | None, b: str | None) -> str | None:
    if a and b:
        return max(a, b)
    return a or b


def _is_direct_ats(url: str | None) -> bool:
    return extract_ats_requisition(url) is not None


def safe_external_id(prefix: str, raw_id: str) -> str:
    """Return a stable ID matching ^[0-9A-Za-z_-]{1,80}$ (safe for D1 & URLs)."""
    candidate = f"{prefix}{raw_id}"
    if SAFE_ID_RE.match(candidate):
        return candidate
    digest = hashlib.sha256(raw_id.encode("utf-8")).hexdigest()[:16]
    return f"{prefix}{digest}"


def data_quality_score(entry: dict) -> float:
    """Completeness score in [0.0, 1.0] across key structured vacancy attributes."""
    checks = (
        bool(entry.get("organisation_number")),
        bool(entry.get("municipality") or entry.get("region")),
        bool(entry.get("application_deadline")),
        bool(entry.get("application_url") or _is_direct_ats(entry.get("url"))),
        bool(entry.get("has_text") or entry.get("brief") or entry.get("description")),
    )
    return round(sum(checks) / len(checks), 2)


def deduplicate_listings(listings: list[dict], *, max_days_apart: int = 45) -> list[dict]:
    """Merge cross-source listings into canonical vacancies with explainable source provenance.

    Input records have: id, source, headline, employer, organisation_number, municipality, region,
    published, first_seen, url, application_url (optional), all_urls (optional),
    platsbanken_id (optional), last_seen (optional), is_active (optional),
    requisition_id (optional), intermediary (optional).
    """
    canonical: list[dict] = []
    req_sets: list[set[tuple[str, str, str]]] = []
    seen_source_ids: set[tuple[str, str]] = set()
    by_id: dict[str, int] = {}
    by_req: dict[tuple[str, str, str], int] = {}
    by_url: dict[str, int] = {}
    by_key: dict[tuple[str, str], list[int]] = {}

    for rec in listings:
        src_key = (str(rec.get("source") or "unknown"), str(rec.get("id") or ""))
        if src_key[1] and src_key in seen_source_ids:
            continue
        if src_key[1]:
            seen_source_ids.add(src_key)
        raw_urls = [u for u in (rec.get("application_url"), rec.get("url"), *(rec.get("all_urls") or ())) if u]
        urls = list(dict.fromkeys(raw_urls))
        req = None
        for u in urls:
            req = extract_ats_requisition(u)
            if req:
                break
        if not req and rec.get("requisition_id") and rec.get("board"):
            parts = str(rec["board"]).split("/", 1)
            if len(parts) == 2:
                req = (parts[0].lower(), parts[1].lower(), str(rec["requisition_id"]).lower())

        norm_urls = [cu for u in urls if (cu := canonical_job_url(u))]
        emp_id = rec.get("organisation_number") or fold_employer(rec.get("employer"))
        title_key = fold_text(rec.get("headline"))

        match_idx: int | None = None
        evidence = "canonical"

        pb_id = rec.get("platsbanken_id")
        if pb_id and str(pb_id) in by_id:
            match_idx = by_id[str(pb_id)]
            evidence = "platsbanken_id"
        if match_idx is None and req and req in by_req:
            match_idx = by_req[req]
            evidence = "ats_requisition_id"
        if match_idx is None:
            rec_source = rec.get("source") or "unknown"
            for cu in norm_urls:
                if cu in by_url:
                    cand_idx = by_url[cu]
                    cand = canonical[cand_idx]
                    # Generic landing pages without an ID/query (e.g. /emerging-talent) must not
                    # collapse unrelated job titles. Likewise, two ads from the SAME source with
                    # different titles (e.g. an employer copy-pasting an application URL onto a
                    # different role on Platsbanken) must not collapse into one canonical job.
                    same_source = any(s["source"] == rec_source for s in cand.get("sources", []))
                    if (same_source or not _url_has_job_identifier(cu)) and fold_text(cand.get("headline")) != title_key:
                        continue
                    match_idx = cand_idx
                    evidence = "application_url"
                    break
        if match_idx is None and emp_id and title_key:
            rec_source = rec.get("source") or "unknown"
            for idx in by_key.get((emp_id, title_key), []):
                cand = canonical[idx]
                # Never merge two listings from the same source via Tier 3 (fuzzy match is cross-source only)
                if any(s["source"] == rec_source for s in cand.get("sources", [])):
                    continue
                # Never merge two jobs that both carry distinct employer-scoped requisition IDs
                if req and req_sets[idx] and req not in req_sets[idx]:
                    continue
                if not _location_compatible(cand, rec):
                    continue
                gap = _days_apart(
                    cand.get("published") or cand.get("first_seen"),
                    rec.get("published") or rec.get("first_seen"),
                )
                if gap is not None and gap > max_days_apart:
                    continue
                # Conservative: never merge ambiguous intermediary listings without strong URL/req match
                if cand.get("intermediary") or rec.get("intermediary"):
                    continue
                match_idx = idx
                evidence = "employer_title_location"
                break

        source_entry = {
            "source": rec.get("source") or "unknown",
            "source_id": rec.get("id"),
            "url": rec.get("url") or rec.get("application_url"),
            "application_url": rec.get("application_url") or rec.get("url"),
            "employer": rec.get("employer"),
            "published": rec.get("published"),
            "first_seen": rec.get("first_seen"),
            "last_seen": rec.get("last_seen") or rec.get("first_seen"),
            "is_active": bool(rec.get("is_active", True)),
            "match_evidence": evidence,
            "match_confidence": MATCH_CONFIDENCE.get(evidence, 0.80),
        }

        if match_idx is None:
            idx = len(canonical)
            entry = {
                **rec,
                "last_seen": rec.get("last_seen") or rec.get("first_seen"),
                "merged_ids": [rec.get("id")],
                "sources": [source_entry],
            }
            canonical.append(entry)
            req_sets.append({req} if req else set())
        else:
            idx = match_idx
            entry = canonical[idx]
            if req:
                req_sets[idx].add(req)
            entry["merged_ids"].append(rec.get("id"))
            entry["sources"].append(source_entry)
            entry["published"] = _earliest(entry.get("published"), rec.get("published"))
            entry["first_seen"] = _earliest(entry.get("first_seen"), rec.get("first_seen"))
            entry["last_seen"] = _latest(entry.get("last_seen"), rec.get("last_seen") or rec.get("first_seen"))
            if not entry.get("organisation_number") and rec.get("organisation_number"):
                entry["organisation_number"] = rec["organisation_number"]
            if not entry.get("municipality") and rec.get("municipality"):
                entry["municipality"] = rec["municipality"]
            if not entry.get("region") and rec.get("region"):
                entry["region"] = rec["region"]
            # Prefer active direct employer ATS application URL when available
            cand_apply = rec.get("application_url") or rec.get("url")
            if _is_direct_ats(cand_apply) and not _is_direct_ats(entry.get("application_url")):
                entry["application_url"] = cand_apply

        # A later JobAd Links match may refer to a Platsbanken ID already merged by URL.
        if rec.get("id"):
            by_id.setdefault(str(rec["id"]), idx)
        if req:
            by_req.setdefault(req, idx)
        for cu in norm_urls:
            by_url.setdefault(cu, idx)
        if emp_id and title_key:
            by_key.setdefault((emp_id, title_key), []).append(idx)

    return canonical
