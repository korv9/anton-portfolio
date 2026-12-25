"""Additional deterministic public ATS adapters: Workday CXS, Jobylon and Breezy HR.

Kept separate from ats.py so each module stays compact and focused. All adapters use public
endpoints only (no authentication or CAPTCHA bypass), strip HTML to plain text, and redact
contact PII through helpers.job_content.redact().
"""
from __future__ import annotations

import html as html_lib
import json
import random
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse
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


def _retry_after_seconds(headers, default: float = 2.0, cap: float = 30.0) -> float:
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


WORKDAY_CLUSTER_RE = re.compile(r"\.(wd\d+)\.myworkdayjobs\.com$", re.I)


class RateLimitCooldownError(RuntimeError):
    """Raised when a provider/cluster bucket is in active 429 cooldown (no extra HTTP call sent)."""

    def __init__(self, bucket: str, remaining_seconds: float):
        super().__init__(f"Provider bucket {bucket} in cooldown ({remaining_seconds:.1f}s remaining)")
        self.bucket = bucket
        self.remaining_seconds = remaining_seconds


class ProviderRequestManager:
    """Lightweight provider/cluster request pacing, Retry-After backoff, and circuit-breaker cooldowns."""

    MIN_SPACING = {
        "workday": 2.0,
        "default": 0.15,
    }
    JITTER_MAX = {
        "workday": 0.35,
        "default": 0.05,
    }

    def __init__(self, *, sleep_fn=None, clock_fn=None, cooldown_seconds: float = 60.0):
        self._sleep = sleep_fn or time.sleep
        self._clock = clock_fn or time.monotonic
        self._cooldown_seconds = cooldown_seconds
        self._last_req: dict[str, float] = {}
        self._consec_429: dict[str, int] = {}
        self._cooldown_until: dict[str, float] = {}

    @staticmethod
    def bucket_for(system: str, url: str = "") -> str:
        host = (urlparse(url).hostname or "").lower() if url else ""
        if system == "workday":
            m = WORKDAY_CLUSTER_RE.search(host)
            if m:
                return f"workday:{m.group(1).lower()}"
            return "workday:default"
        return f"{system}:{host}" if host else system

    def cooldown_remaining(self, bucket: str) -> float:
        until = self._cooldown_until.get(bucket, 0.0)
        return max(0.0, until - self._clock())

    def is_cooling_down(self, bucket: str) -> bool:
        return self.cooldown_remaining(bucket) > 0.0

    def wait_slot(self, system: str, bucket: str) -> None:
        rem = self.cooldown_remaining(bucket)
        if rem > 0.0:
            raise RateLimitCooldownError(bucket, rem)
        spacing = self.MIN_SPACING.get(system, self.MIN_SPACING["default"])
        jitter = random.uniform(0.0, self.JITTER_MAX.get(system, self.JITTER_MAX["default"]))
        last = self._last_req.get(bucket)
        now = self._clock()
        if last is not None:
            wait = (last + spacing + jitter) - now
            if wait > 0.0:
                self._sleep(wait)
        self._last_req[bucket] = self._clock()

    def record_response(self, bucket: str, status_code: int | None, headers=None) -> float | None:
        if status_code == 429:
            cnt = self._consec_429.get(bucket, 0) + 1
            self._consec_429[bucket] = cnt
            ra = _retry_after_seconds(headers, default=min(30.0, 2.5 * (2 ** min(cnt - 1, 3))), cap=30.0)
            if cnt >= 2:
                cd = min(180.0, max(self._cooldown_seconds, ra))
                self._cooldown_until[bucket] = self._clock() + cd
            return ra + random.uniform(0.0, 0.4)
        self._consec_429[bucket] = 0
        return None


def _find_sweden_facet(raw: bytes) -> dict[str, list[str]] | None:
    """Inspect Workday CXS /jobs response facets for a Sweden country/location filter."""
    try:
        data = json.loads(raw)
    except Exception:
        return None
    facets = data.get("facets") if isinstance(data, dict) else None
    if not isinstance(facets, list):
        return None
    preferred = ("locationCountry", "country", "locations")
    ordered = sorted(
        (f for f in facets if isinstance(f, dict)),
        key=lambda f: preferred.index(f.get("facetParameter")) if f.get("facetParameter") in preferred else len(preferred),
    )
    for facet in ordered:
        param = facet.get("facetParameter")
        if param not in preferred:
            continue
        values = facet.get("values")
        if not isinstance(values, list):
            continue
        for val in values:
            if not isinstance(val, dict):
                continue
            desc = str(val.get("descriptor") or "").strip().casefold()
            fid = val.get("id")
            if fid and desc in ("sweden", "sverige", "se"):
                return {str(param): [str(fid)]}
    return None


def fetch_workday(
    http,
    slug: str,
    make_posting,
    *,
    max_pages: int = WORKDAY_MAX_PAGES,
    fetch_details: bool = False,
    req_mgr: ProviderRequestManager | None = None,
) -> tuple[list[dict], bool, bytes]:
    """Paginate Workday CXS public POST /jobs endpoint; returns (postings, truncated, first_page_bytes)."""
    host, tenant, site = parse_workday_slug(slug)
    endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    bucket = ProviderRequestManager.bucket_for("workday", endpoint)

    def _run_pages(applied_facets: dict[str, list[str]]) -> tuple[list[dict], int, bytes]:
        rows: list[dict] = []
        raw0 = b"{}"
        expected_total = 0
        for page in range(max_pages):
            if req_mgr is not None:
                req_mgr.wait_slot("workday", bucket)
            elif page > 0:
                time.sleep(0.25)
            offset = page * WORKDAY_PAGE_SIZE
            resp = None
            for attempt in range(3):
                resp = http.post(
                    endpoint,
                    json={"appliedFacets": applied_facets, "limit": WORKDAY_PAGE_SIZE, "offset": offset, "searchText": ""},
                    headers=headers,
                    timeout=12,
                )
                code = getattr(resp, "status_code", None)
                if req_mgr is not None:
                    backoff = req_mgr.record_response(bucket, code, getattr(resp, "headers", None))
                    if code == 429:
                        if req_mgr.is_cooling_down(bucket) or attempt >= 2:
                            break
                        req_mgr._sleep(backoff or 3.0)
                        req_mgr._last_req[bucket] = req_mgr._clock()
                        continue
                elif code == 429 and attempt < 2:
                    time.sleep(_retry_after_seconds(getattr(resp, "headers", None), default=2.0 * (attempt + 1), cap=30.0) + random.uniform(0.0, 0.4))
                    continue
                if code in (502, 503, 504) and attempt < 1:
                    (req_mgr._sleep if req_mgr is not None else time.sleep)(1.5)
                    continue
                break
            resp.raise_for_status()
            if resp.status_code != 200:
                raise ValueError("Incomplete Workday response")
            if page == 0:
                raw0 = resp.content
            batch, page_total = parse_workday_list(resp.content, host, site, make_posting)
            if page == 0:
                expected_total = page_total
                # Large global Workday boards (>500 jobs) would truncate without a Sweden facet:
                # switch to Sweden-scoped pagination before fetching remaining global pages.
                if not applied_facets and expected_total > WORKDAY_PAGE_SIZE * max_pages:
                    se_facets = _find_sweden_facet(raw0)
                    if se_facets:
                        return _run_pages(se_facets)
            elif page_total not in (0, expected_total):
                raise ValueError("Workday total changed")
            if not batch:
                break
            rows.extend(batch)
            if len(rows) >= expected_total or len(batch) < WORKDAY_PAGE_SIZE:
                break
        return rows, expected_total, raw0

    all_rows, total, first_raw = _run_pages({})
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
    r'<script[^>]+type=["\']?application/ld\+json(?:;[^"\'>\s]*)?["\']?[^>]*>(.*?)</script>',
    re.I | re.S,
)


class _CareerHTMLParser(HTMLParser):
    """Stdlib HTMLParser extracting JSON-LD script bodies and alternate RSS/Atom feed links."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.jsonld_blocks: list[str] = []
        self.feed_links: list[tuple[str, str]] = []
        self._in_jsonld = False
        self._buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        if t == "script":
            ctype = amap.get("type", "").split(";", 1)[0].strip().lower()
            if ctype == "application/ld+json":
                self._in_jsonld = True
                self._buf = []
        elif t == "link":
            rel = amap.get("rel", "").lower().split()
            ctype = amap.get("type", "").split(";", 1)[0].strip().lower()
            href = amap.get("href", "").strip()
            if "alternate" in rel and href and ctype in ("application/rss+xml", "application/atom+xml", "application/xml", "text/xml"):
                self.feed_links.append((ctype, href))

    def handle_data(self, data: str) -> None:
        if self._in_jsonld:
            self._buf.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "script" and self._in_jsonld:
            raw_block = "".join(self._buf).strip()
            raw_block = re.sub(r"^\s*(?:<!--|/\*\s*<!\[CDATA\[\s*\*/|//\s*<!\[CDATA\[)", "", raw_block)
            raw_block = re.sub(r"(?:-->|/\*\s*\]\]>\s*\*/|//\s*\]\]>)\s*$", "", raw_block)
            if raw_block:
                self.jsonld_blocks.append(raw_block.strip())
            self._in_jsonld = False
            self._buf = []


class _DetailText(HTMLParser):
    """Text of the elements whose id or class is in `wanted`, without scripts and styles."""

    VOID = frozenset("area base br col embed hr img input link meta source track wbr".split())

    def __init__(self, wanted: frozenset[str]) -> None:
        super().__init__(convert_charrefs=True)
        self.wanted, self.parts = wanted, []
        self._open: list[str] = []  # the elements from the wanted one inwards

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self.VOID:
            return
        a = dict(attrs)
        if self._open or self.wanted & {a.get("id") or "", *(a.get("class") or "").split()}:
            self._open.append(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in self._open:  # an unclosed <p> or <li> ends with its parent
            while self._open.pop() != tag:
                pass

    def handle_data(self, data: str) -> None:
        if self._open and not {"script", "style"} & set(self._open):
            self.parts.append(data)


# Providers whose list leaves out the text, and the elements of the public ad page that hold it.
DETAIL_ELEMENTS = {
    "varbi": frozenset({"job-desc"}),
    "smartrecruiters": frozenset({"st-jobDescription", "st-qualifications", "st-additionalInformation"}),
}


def detail_description(system: str, raw: bytes) -> tuple[str | None, int]:
    """(plain text, redactions) of a public ad page; (None, 0) when the page does not hold the ad."""
    parser = _DetailText(DETAIL_ELEMENTS[system])
    parser.feed(raw.decode("utf-8", errors="replace"))
    # clean_description strips tags, so text that quotes "<" must not look like one.
    text, redactions = clean_description(" ".join(parser.parts).replace("<", " "))
    return (text, redactions) if text and len(text) >= 200 else (None, 0)


def extract_jsonld_blocks(html: str) -> list[str]:
    """Extract application/ld+json script blocks using stdlib HTMLParser with regex fallback."""
    parser = _CareerHTMLParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        pass
    if parser.jsonld_blocks:
        return parser.jsonld_blocks
    return [b.strip() for b in JSONLD_SCRIPT_RE.findall(html or "") if b.strip()]


def extract_alternate_feed_links(html: str, page_url: str) -> list[tuple[str, str]]:
    """Extract resolved <link rel="alternate" type="application/rss+xml|atom+xml"> hrefs."""
    parser = _CareerHTMLParser()
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        return []
    out: list[tuple[str, str]] = []
    seen: set[str] = set()
    for ctype, href in parser.feed_links:
        resolved = urljoin(page_url, html_lib.unescape(href)) if page_url else html_lib.unescape(href)
        if resolved.lower().startswith(("http://", "https://")) and resolved not in seen:
            seen.add(resolved)
            out.append((ctype, resolved))
    return out


def _is_job_posting_type(val) -> bool:
    types = [val] if isinstance(val, str) else (val if isinstance(val, list) else [])
    for x in types:
        s = str(x).strip().lower()
        if s == "jobposting" or s.endswith(":jobposting") or s.endswith("/jobposting"):
            return True
    return False


def _iter_job_postings(obj, *, parent_url: str | None = None) -> list[dict]:
    """Recursively collect schema.org JobPosting dicts from JSON-LD (@graph, ItemList, nested)."""
    out: list[dict] = []
    if isinstance(obj, list):
        for item in obj:
            out.extend(_iter_job_postings(item, parent_url=parent_url))
    elif isinstance(obj, dict):
        cur_url = obj.get("url") if isinstance(obj.get("url"), str) else parent_url
        if _is_job_posting_type(obj.get("@type")):
            if parent_url and not obj.get("url"):
                out.append({**obj, "url": parent_url})
            else:
                out.append(obj)
        graph = obj.get("@graph")
        if graph:
            out.extend(_iter_job_postings(graph, parent_url=cur_url))
        for key in ("itemListElement", "mainEntity", "item", "hasPart", "mainEntityOfPage"):
            if key in obj:
                out.extend(_iter_job_postings(obj[key], parent_url=cur_url))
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


_SWEDEN_HINTS = ("se", "swe", "sweden", "sverige")


def _extract_jsonld_location(jp: dict) -> tuple[str | None, str | None]:
    """Extract best (city, country) across all jobLocation entries, preferring Sweden when present."""
    loc_raw = jp.get("jobLocation")
    locs = loc_raw if isinstance(loc_raw, list) else ([loc_raw] if loc_raw is not None else [])
    parsed: list[tuple[str | None, str | None]] = []
    for loc_obj in locs:
        if isinstance(loc_obj, str) and loc_obj.strip():
            parsed.append((loc_obj.strip(), None))
            continue
        if not isinstance(loc_obj, dict):
            continue
        addr = loc_obj.get("address")
        if isinstance(addr, str) and addr.strip():
            parsed.append((addr.strip(), None))
            continue
        if isinstance(addr, dict):
            city = addr.get("addressLocality") or addr.get("addressRegion")
            country = addr.get("addressCountry")
            if isinstance(country, dict):
                country = country.get("name") or country.get("identifier")
            parsed.append((str(city).strip() if city else None, str(country).strip() if country else None))
    for city, country in parsed:
        if country and country.lower() in _SWEDEN_HINTS:
            return city, country
    if parsed:
        return parsed[0]
    # Fallback for remote-in-Sweden postings using applicantLocationRequirements
    req = jp.get("applicantLocationRequirements")
    reqs = req if isinstance(req, list) else ([req] if req is not None else [])
    for r in reqs:
        name = r.get("name") if isinstance(r, dict) else (str(r) if isinstance(r, str) else None)
        if name and name.strip().lower() in _SWEDEN_HINTS:
            return None, name.strip()
    return None, None


def parse_jsonld_career_page(
    raw: bytes,
    make_posting,
    *,
    page_url: str = "",
    today_str: str | None = None,
) -> list[dict]:
    """Extract schema.org JobPosting objects from a public career page's JSON-LD scripts."""
    html = raw.decode("utf-8", errors="replace")
    check_day = today_str or datetime.now(timezone.utc).date().isoformat()
    postings: list[dict] = []
    seen_keys: set[tuple[str, str]] = set()
    for block in extract_jsonld_blocks(html):
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        for jp in _iter_job_postings(data):
            title = jp.get("title") or jp.get("name")
            if not title:
                continue
            valid_through = str(jp.get("validThrough") or "")[:10]
            if len(valid_through) == 10 and valid_through[4:5] == "-" and valid_through < check_day:
                continue
            city, country = _extract_jsonld_location(jp)
            lt_raw = jp.get("jobLocationType")
            loc_type = " ".join(str(x) for x in (lt_raw if isinstance(lt_raw, list) else [lt_raw]) if x).upper()
            is_remote = True if "TELECOMMUTE" in loc_type else (False if any(k in loc_type for k in ("ONSITE", "ON_SITE")) else None)
            wp_model = "remote" if is_remote else ("hybrid" if "HYBRID" in loc_type else ("onsite" if is_remote is False else None))
            emp_type = jp.get("employmentType")
            if isinstance(emp_type, list):
                emp_type = ", ".join(str(x) for x in emp_type if x)
            ident = jp.get("identifier")
            req_id = ident.get("value") if isinstance(ident, dict) else ident
            raw_url = ""
            for cand_key in ("url", "@id", "sameAs"):
                val = jp.get(cand_key)
                if isinstance(val, str) and val.strip():
                    raw_url = val.strip()
                    break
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
                workplace_model=wp_model,
                application_deadline=jp.get("validThrough"),
            ))
    return postings


def parse_rss_or_atom_career_feed(raw: bytes, make_posting, *, page_url: str = "") -> list[dict]:
    """Parse public RSS 2.0 or Atom 1.0 career feeds via stdlib ElementTree."""
    root = ElementTree.fromstring(raw)
    tag = root.tag.lower()
    postings: list[dict] = []
    seen: set[str] = set()
    if tag.endswith("feed"):
        # Atom 1.0
        ns = "{http://www.w3.org/2005/Atom}" if root.tag.startswith("{") else ""
        for entry in root.findall(f"{ns}entry"):
            title = (entry.findtext(f"{ns}title") or "").strip()
            link = ""
            for lk in entry.findall(f"{ns}link"):
                href = (lk.attrib.get("href") or "").strip()
                if href and (lk.attrib.get("rel") in (None, "", "alternate") or not link):
                    link = urljoin(page_url, href) if page_url else href
            if not title or not link or link in seen:
                continue
            seen.add(link)
            pub = entry.findtext(f"{ns}published") or entry.findtext(f"{ns}updated")
            eid = entry.findtext(f"{ns}id") or link
            desc = entry.findtext(f"{ns}content") or entry.findtext(f"{ns}summary")
            postings.append(make_posting(title, None, "Sweden", None, pub, link, eid, description=desc))
        return postings

    # RSS 2.0 (require explicit <rss>/<rdf> or <channel> so XHTML error pages never pass as valid_empty)
    if not (tag.endswith("rss") or tag.endswith("rdf") or root.find("channel") is not None):
        raise ValueError("Invalid RSS/Atom XML")
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if link and page_url:
            link = urljoin(page_url, link)
        if not title or not link or link in seen:
            continue
        seen.add(link)
        pub_raw = item.findtext("pubDate")
        pub = None
        if pub_raw:
            try:
                pub = parsedate_to_datetime(pub_raw).date().isoformat()
            except (ValueError, TypeError):
                pub = str(pub_raw)[:10]
        guid = item.findtext("guid") or link
        desc = item.findtext("description")
        postings.append(make_posting(title, None, "Sweden", None, pub, link, guid, description=desc))
    return postings


SITEMAP_JOB_LEAF_RE = re.compile(
    r"/(?:jobs?|jobb|lediga[-_]jobb|karriar|careers?|vacancies|positions?|openings?|tjanster|annons)/[^/?#]{3,}",
    re.I,
)


def extract_sitemap_job_urls(raw: bytes, *, max_urls: int = 50) -> list[str]:
    """Extract job-detail leaf URLs from a public XML sitemap, newest <lastmod> first."""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return []
    entries: list[tuple[str, str]] = []
    for elem in root.iter():
        if elem.tag.lower().endswith("}url") or elem.tag.lower() == "url":
            loc = ""
            lastmod = ""
            for child in elem:
                ct = child.tag.lower()
                if ct.endswith("}loc") or ct == "loc":
                    loc = (child.text or "").strip()
                elif ct.endswith("}lastmod") or ct == "lastmod":
                    lastmod = (child.text or "").strip()
            if loc.startswith(("http://", "https://")) and SITEMAP_JOB_LEAF_RE.search(urlparse(loc).path or ""):
                entries.append((lastmod, loc))
    entries.sort(key=lambda pair: (pair[0], pair[1]), reverse=True)
    seen: set[str] = set()
    out: list[str] = []
    for _lm, loc in entries:
        if loc not in seen:
            seen.add(loc)
            out.append(loc)
            if len(out) >= max_urls:
                break
    return out


def fetch_sitemap_job_list(
    http,
    sitemap_url: str,
    make_posting,
    *,
    safe_get_fn,
    max_detail_pages: int = 15,
    resolve_dns: bool = True,
) -> tuple[list[dict], bool, bytes]:
    """Bounded sitemap -> job-detail JSON-LD extraction (never crawls general website pages)."""
    resp = safe_get_fn(http, sitemap_url, timeout=10, resolve_dns=resolve_dns)
    resp.raise_for_status()
    if getattr(resp, "status_code", 0) != 200:
        raise ValueError("Incomplete sitemap response")
    raw_sitemap = getattr(resp, "content", b"") or b""
    leaf_urls = extract_sitemap_job_urls(raw_sitemap, max_urls=max_detail_pages + 5)
    truncated = len(leaf_urls) > max_detail_pages
    postings: list[dict] = []
    seen_urls: set[str] = set()
    for idx, leaf in enumerate(leaf_urls[:max_detail_pages]):
        if idx > 0:
            time.sleep(0.2)
        try:
            d_resp = safe_get_fn(http, leaf, timeout=10, resolve_dns=resolve_dns)
            if getattr(d_resp, "status_code", 0) != 200:
                continue
            found = parse_jsonld_career_page(getattr(d_resp, "content", b"") or b"", make_posting, page_url=leaf)
            for p in found:
                pu = p.get("url") or leaf
                if pu not in seen_urls:
                    seen_urls.add(pu)
                    postings.append(p)
        except Exception:
            continue
    return postings, truncated, raw_sitemap
