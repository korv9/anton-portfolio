"""Additional deterministic public ATS adapters: Workday CXS, Jobylon and Breezy HR.

Kept separate from ats.py so each module stays compact and focused. All adapters use public
endpoints only (no authentication or CAPTCHA bypass), strip HTML to plain text, and redact
contact PII through helpers.job_content.redact().
"""
from __future__ import annotations

import html as html_lib
import json
import re
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin
from xml.etree import ElementTree

from helpers.job_content import redact

WORKDAY_MAX_PAGES = 25
WORKDAY_PAGE_SIZE = 20
WORKDAY_MAX_DETAILS = 25
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
WORKDAY_URL = re.compile(
    r"https://(?P<host>(?P<tenant>[\w-]+)\.(?P<wd>wd\d+)\.myworkdayjobs\.com)"
    r"(?:/[a-z]{2}(?:-[A-Z]{2})?)/(?P<site>[\w-]+)"
    r"|https://(?P<host2>(?P<tenant2>[\w-]+)\.(?P<wd2>wd\d+)\.myworkdayjobs\.com)"
    r"/(?P<site2>(?![a-z]{2}(?:-[A-Z]{2})?(?:/|[\"'<\s]|$))[\w-]+)",
    re.I,
)
JOBYLON_FEED_URL = re.compile(
    r"https://(?:developer|emp|app)\.jobylon\.com/feeds/(?P<slug>[A-Za-z0-9_-]+)",
    re.I,
)
BREEZY_URL = re.compile(r"https://(?P<slug>[\w-]+)\.breezy\.hr(?:/|$)", re.I)
REACHMEE_URL = re.compile(r"https://web\d*\.reachmee\.com/ext/(?P<slug>[A-Za-z0-9_-]+/\d+)", re.I)
PINPOINT_URL = re.compile(r"https://(?P<slug>[\w-]+)\.pinpointhq\.com(?:/|$)", re.I)
BAMBOOHR_URL = re.compile(r"https://(?P<slug>[\w-]+)\.bamboohr\.com/careers(?:/|$)", re.I)


def clean_description(raw: str | None, *, max_chars: int = 12_000) -> tuple[str | None, int]:
    """Strip HTML tags to plain text and redact contact PII; returns (text, redaction_count)."""
    if not raw:
        return None, 0
    plain = WS_RE.sub(" ", html_lib.unescape(TAG_RE.sub(" ", str(raw)))).strip()
    if not plain:
        return None, 0
    redacted, count = redact(plain[:max_chars])
    return redacted or None, count


def detect_extended_board(text: str | None) -> tuple[str, str] | None:
    """Detect Workday CXS, Jobylon, Breezy HR or ReachMee board keys from a URL."""
    if not text:
        return None
    wm = WORKDAY_URL.search(text)
    if wm:
        wd = (wm.group("wd") or wm.group("wd2")).lower()
        tenant = (wm.group("tenant") or wm.group("tenant2")).lower()
        site = wm.group("site") or wm.group("site2")
        if site.lower() not in ("wday", "cxs"):
            return ("workday", f"{wd}|{tenant}|{site}")
    jm = JOBYLON_FEED_URL.search(text)
    if jm:
        return ("jobylon", jm.group("slug"))
    bm = BREEZY_URL.search(text)
    if bm:
        slug = bm.group("slug").lower()
        if slug not in ("app", "www", "api"):
            return ("breezy", slug)
    rm = REACHMEE_URL.search(text)
    if rm:
        return ("reachmee", rm.group("slug"))
    pm = PINPOINT_URL.search(text)
    if pm:
        slug = pm.group("slug").lower()
        if slug not in ("app", "www", "api"):
            return ("pinpoint", slug)
    bhm = BAMBOOHR_URL.search(text)
    if bhm:
        slug = bhm.group("slug").lower()
        if slug not in ("app", "www", "api"):
            return ("bamboohr", slug)
    return None


def parse_workday_slug(slug: str) -> tuple[str, str, str]:
    """Parse 'wd3|tenant|External' or 'host|tenant|site' -> (host, tenant, site)."""
    parts = slug.split("|")
    if len(parts) != 3 or not all(parts):
        raise ValueError(f"Invalid Workday board slug: {slug!r}")
    first, tenant, site = parts
    host = first if "." in first else f"{tenant}.{first}.myworkdayjobs.com"
    return host, tenant, site


def feed_items(data, *keys: str) -> list:
    """An explicit empty collection is valid. An error envelope or missing field is not."""
    if isinstance(data, dict) and keys:
        if any(data.get(k) for k in ("error", "errors", "truncated", "hasMore", "next")):
            raise ValueError("Incomplete ATS feed")
        items = next((data[k] for k in keys if k in data), None)
        if isinstance(items, list) and "jobPostings" not in keys:
            total = (data.get("meta") or {}).get("total", data.get("total"))
            if total is not None and total != len(items):
                raise ValueError("ATS feed count mismatch")
    else:
        items = data if not keys else None
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise ValueError("Expected ATS listing array")
    return items


def parse_workday_list(raw: bytes, host: str, site: str, make_posting) -> tuple[list[dict], int]:
    """Parse one Workday CXS POST /jobs page into posting dicts and total count."""
    data = json.loads(raw)
    total = data["total"]
    if type(total) is not int or total < 0:
        raise ValueError("Invalid Workday total")
    out = []
    for item in feed_items(data, "jobPostings"):
        ext_path = item.get("externalPath") or ""
        if not ext_path.startswith("/"):
            raise ValueError("Missing Workday external path")
        url = f"https://{host}/{site}{ext_path}"
        bullets = [str(b) for b in (item.get("bulletFields") or []) if b]
        req_id = bullets[0] if bullets else None
        out.append(make_posting(
            item.get("title"),
            item.get("locationsText"),
            None,
            None,
            item.get("postedOn"),
            url,
            req_id,
            external_path=ext_path,
        ))
    return out, total


def enrich_workday_detail(row: dict, raw: bytes) -> dict:
    """Enrich a Workday posting dict with PII-redacted description and metadata from detail JSON."""
    info = (json.loads(raw).get("jobPostingInfo") or {})
    desc, redactions = clean_description(info.get("jobDescription"))
    if desc:
        row["description"] = desc
        row["text_origin"] = "ats_board"
        row["contact_redactions"] = redactions
    if info.get("timeType"):
        row["employment_type"] = str(info["timeType"])
    if info.get("startDate"):
        row["published"] = str(info["startDate"])[:10]
    if info.get("endDate"):
        row["application_deadline"] = str(info["endDate"])[:10]
    if info.get("remoteType"):
        rt = str(info["remoteType"]).lower()
        row["workplace_model"] = "remote" if "remote" in rt else ("hybrid" if "hybrid" in rt else "onsite")
        row["remote"] = row["workplace_model"] == "remote"
    return row


def _retry_after_seconds(headers, default: float = 2.0, cap: float = 15.0) -> float:
    raw = (headers or {}).get("Retry-After") or (headers or {}).get("retry-after")
    if not raw:
        return default
    try:
        return max(0.0, min(float(raw), cap))
    except (ValueError, TypeError):
        try:
            dt = parsedate_to_datetime(str(raw))
            return max(0.0, min(dt.timestamp() - time.time(), cap))
        except (ValueError, TypeError, OverflowError):
            return default


def fetch_workday(
    http,
    slug: str,
    make_posting,
    *,
    max_pages: int = WORKDAY_MAX_PAGES,
    fetch_details: bool = False,
) -> tuple[list[dict], bool, bytes]:
    """Paginate Workday CXS public POST /jobs endpoint; returns (postings, truncated, first_page_bytes)."""
    host, tenant, site = parse_workday_slug(slug)
    endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    all_rows: list[dict] = []
    first_raw = b"{}"
    total = 0
    for page in range(max_pages):
        if page > 0:
            time.sleep(0.25)
        offset = page * WORKDAY_PAGE_SIZE
        resp = None
        for attempt in range(3):
            resp = http.post(
                endpoint,
                json={"appliedFacets": {}, "limit": WORKDAY_PAGE_SIZE, "offset": offset, "searchText": ""},
                headers=headers,
                timeout=10,
            )
            code = getattr(resp, "status_code", None)
            if code == 429 and attempt < 2:
                time.sleep(_retry_after_seconds(getattr(resp, "headers", None), default=2.0 * (attempt + 1), cap=15.0))
                continue
            if code in (502, 503, 504) and attempt < 1:
                time.sleep(1.5)
                continue
            break
        resp.raise_for_status()
        if resp.status_code != 200:
            raise ValueError("Incomplete Workday response")
        if page == 0:
            first_raw = resp.content
        batch, page_total = parse_workday_list(resp.content, host, site, make_posting)
        if page == 0:
            total = page_total
        elif page_total not in (0, total):
            raise ValueError("Workday total changed")
        if not batch:
            break
        all_rows.extend(batch)
        if len(all_rows) >= total or len(batch) < WORKDAY_PAGE_SIZE:
            break
    truncated = len(all_rows) != total or len({r["url"] for r in all_rows}) != total

    if fetch_details:
        for row in all_rows[:WORKDAY_MAX_DETAILS]:
            ext_path = row.pop("external_path", None)
            if not ext_path:
                continue
            try:
                d_resp = http.get(f"https://{host}/wday/cxs/{tenant}/{site}{ext_path}", timeout=10)
                d_resp.raise_for_status()
                enrich_workday_detail(row, d_resp.content)
            except Exception:
                continue
    else:
        for row in all_rows:
            row.pop("external_path", None)
    return all_rows, truncated, first_raw


def parse_jobylon(raw: bytes, make_posting) -> list[dict]:
    """Parse Jobylon public Feed API (JSON or XML fallback)."""
    text = raw.decode("utf-8", errors="replace").lstrip()
    if text.startswith("<"):
        root = ElementTree.fromstring(raw)
        if root.tag != "jobs":
            raise ValueError("Invalid Jobylon XML")
        out = []
        for job in root.iter("job"):
            url = job.findtext("urls/ad") or job.findtext("url") or ""
            out.append(make_posting(
                job.findtext("title"),
                job.findtext("locations/location/city") or job.findtext("location"),
                job.findtext("locations/location/country"),
                None,
                job.findtext("from_date"),
                url,
                job.findtext("id"),
                description=job.findtext("descr"),
                department=job.findtext("department"),
                employment_type=job.findtext("employment_type"),
                application_deadline=job.findtext("to_date"),
            ))
        return out

    items = json.loads(raw)
    items = feed_items(items, "jobs", "data") if isinstance(items, dict) else feed_items(items)
    out = []
    for j in items:
        locs = j.get("locations") or []
        first_loc = (locs[0].get("location") if locs and isinstance(locs[0], dict) else None) or {}
        urls = j.get("urls") or {}
        url = urls.get("ad") or urls.get("apply") or j.get("url") or ""
        out.append(make_posting(
            j.get("title"),
            first_loc.get("city") or first_loc.get("text"),
            first_loc.get("country"),
            None,
            j.get("from_date"),
            url,
            j.get("id"),
            description=j.get("descr") or j.get("skills"),
            department=j.get("department"),
            employment_type=j.get("employment_type"),
            application_deadline=j.get("to_date"),
        ))
    return out


def parse_breezy(raw: bytes, make_posting) -> list[dict]:
    """Parse Breezy HR public JSON feed (https://<slug>.breezy.hr/json)."""
    items = json.loads(raw)
    items = feed_items(items, "jobs") if isinstance(items, dict) else feed_items(items)
    out = []
    for j in items:
        loc = j.get("location") or {}
        country_obj = loc.get("country") or {}
        country = country_obj.get("name") if isinstance(country_obj, dict) else country_obj
        is_remote = loc.get("is_remote")
        emp_type = (j.get("type") or {}).get("name") if isinstance(j.get("type"), dict) else j.get("type")
        out.append(make_posting(
            j.get("name") or j.get("title"),
            loc.get("city") or loc.get("name"),
            country,
            bool(is_remote) if is_remote is not None else None,
            j.get("published_date") or j.get("creation_date"),
            j.get("url") or "",
            j.get("friendly_id") or j.get("id"),
            description=j.get("description"),
            department=j.get("department"),
            employment_type=emp_type,
            workplace_model="remote" if is_remote else None,
            compensation=j.get("salary"),
        ))
    return out


JSONLD_SCRIPT_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.I | re.S,
)


def _iter_job_postings(obj) -> list[dict]:
    """Recursively collect schema.org JobPosting dicts from a JSON-LD block."""
    out: list[dict] = []
    if isinstance(obj, list):
        for item in obj:
            out.extend(_iter_job_postings(item))
    elif isinstance(obj, dict):
        t = obj.get("@type")
        types = [t] if isinstance(t, str) else (t if isinstance(t, list) else [])
        if any(str(x).lower() == "jobposting" for x in types):
            out.append(obj)
        graph = obj.get("@graph")
        if graph:
            out.extend(_iter_job_postings(graph))
        for key in ("itemListElement", "mainEntity", "item"):
            if key in obj:
                out.extend(_iter_job_postings(obj[key]))
    return out


def parse_pinpoint(raw: bytes, make_posting) -> list[dict]:
    """Parse Pinpoint public JSON feed (https://{slug}.pinpointhq.com/postings.json)."""
    data = json.loads(raw)
    items = feed_items(data, "data")
    out: list[dict] = []
    for j in items:
        if not isinstance(j, dict):
            continue
        title = j.get("title")
        url = j.get("url")
        if not title or not url:
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        city = loc.get("city") or loc.get("name")
        country = loc.get("country")
        wp = str(j.get("workplace_type") or "").lower()
        workplace_model = "remote" if "remote" in wp else ("hybrid" if "hybrid" in wp else ("onsite" if "onsite" in wp or "on_site" in wp else None))
        is_remote = True if workplace_model == "remote" else (False if workplace_model else None)
        out.append(make_posting(
            title,
            city,
            country,
            is_remote,
            j.get("published_at") or j.get("created_at"),
            url,
            j.get("id"),
            description=j.get("description"),
            department=(j.get("job") or {}).get("department", {}).get("name") if isinstance(j.get("job"), dict) and isinstance((j.get("job") or {}).get("department"), dict) else None,
            employment_type=j.get("employment_type_text") or j.get("employment_type"),
            workplace_model=workplace_model,
            application_deadline=j.get("deadline_at"),
        ))
    return out


def parse_bamboohr(raw: bytes, slug: str, make_posting) -> list[dict]:
    """Parse BambooHR public careers JSON list (https://{slug}.bamboohr.com/careers/list)."""
    data = json.loads(raw)
    items = feed_items(data, "result")
    out: list[dict] = []
    for j in items:
        if not isinstance(j, dict):
            continue
        title = j.get("jobOpeningName") or j.get("title")
        jid = j.get("id")
        if not title or not jid:
            continue
        loc = j.get("location") if isinstance(j.get("location"), dict) else {}
        city = loc.get("city") or loc.get("state")
        country = loc.get("country")
        is_remote = bool(j.get("isRemote")) if j.get("isRemote") is not None else None
        out.append(make_posting(
            title,
            city,
            country,
            is_remote,
            None,
            f"https://{slug}.bamboohr.com/careers/{jid}",
            jid,
            department=j.get("departmentLabel"),
            employment_type=j.get("employmentStatusLabel"),
            workplace_model="remote" if is_remote else None,
        ))
    return out


def parse_jsonld_career_page(raw: bytes, make_posting, *, page_url: str = "") -> list[dict]:
    """Extract schema.org JobPosting objects from a public career page's JSON-LD scripts."""
    html = raw.decode("utf-8", errors="replace")
    postings: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    for block in JSONLD_SCRIPT_RE.findall(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for jp in _iter_job_postings(data):
            title = jp.get("title") or jp.get("name")
            if not title:
                continue
            loc_obj = jp.get("jobLocation")
            if isinstance(loc_obj, list):
                loc_obj = loc_obj[0] if loc_obj else None
            addr = (loc_obj.get("address") if isinstance(loc_obj, dict) else None) or {}
            city = addr.get("addressLocality") or addr.get("addressRegion") if isinstance(addr, dict) else None
            country = addr.get("addressCountry") if isinstance(addr, dict) else None
            if isinstance(country, dict):
                country = country.get("name")
            loc_type = str(jp.get("jobLocationType") or "").upper()
            is_remote = True if "TELECOMMUTE" in loc_type else None
            emp_type = jp.get("employmentType")
            if isinstance(emp_type, list):
                emp_type = ", ".join(str(x) for x in emp_type if x)
            ident = jp.get("identifier")
            req_id = ident.get("value") if isinstance(ident, dict) else ident
            raw_url = jp.get("url") if isinstance(jp.get("url"), str) else ""
            url = urljoin(page_url, raw_url) if (raw_url and page_url) else (raw_url or page_url)
            if url and not str(url).lower().startswith(("http://", "https://")):
                url = page_url
            dedup_key = (str(title).strip().lower(), str(req_id or url or "").strip().lower())
            if dedup_key in seen_keys:
                continue
            seen_keys.add(dedup_key)
            postings.append(make_posting(
                title,
                city,
                country,
                is_remote,
                jp.get("datePosted"),
                url,
                req_id,
                description=jp.get("description"),
                employment_type=emp_type,
                workplace_model="remote" if is_remote else None,
                application_deadline=jp.get("validThrough"),
            ))
    return postings
