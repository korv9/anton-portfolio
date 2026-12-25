"""Full-organisation incremental ATS & career-page discovery queue.

Systematically sweeps all organisations in the warehouse (`dim_organisation`, `organisations.json`,
`ads.json`, `links`, `jsearch`, `ted`, `signals.json`) without a verified career board in strict
priority order:
  - Priority 1: Orgs with active/historical ads (especially with observed employer/apply URLs)
                or listed in `ats_boards.csv`.
  - Priority 2: Orgs with TED/eForms contract awards or high hiring signals (`signals.json`).
  - Priority 3: Remaining orgs in `dim_organisation`, ordered by employees / revenue descending.

Three-step detection per organisation (all outbound HTTP passes SSRF validation & robots.txt):
  1. Observed ad URLs (`application_url` / `source_url` / `employer_url`) matched against known ATS patterns.
  2. Organisation's main domain & internal career pages (`/karriar`, `/jobb`, `/careers`, `/jobs`, ...)
     inspected for ATS links/iframes/scripts, RSS feeds, or schema.org `JobPosting` JSON-LD.
  3. Normalized slug probing against public ATS feeds (fallback).

State is persisted in `_state/ats_discover_state.json` (synced via warehouse_store.py) and mirrored
to `raw/job_ats/discovered.json` for backwards compatibility.
"""
from __future__ import annotations

import ipaddress
import json
import os
import re
import socket
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote, urljoin, urlparse
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from bronze.job_assistant import ats_adapters  # noqa: E402
from bronze.job_assistant._store import write_atomic  # noqa: E402
from helpers.employer_resolution import is_non_company_host as _shared_is_non_company_host, root_domain  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

PAUSE = 0.2  # seconds between probes per host
RETRY = 30  # days before an employer without a found board is tried again
RETRY_FOUND = 90  # days before a verified board is re-probed unless 404/410
RETRY_FAILED = 14  # days before a gone/failed board org is re-probed after a no_board attempt
DEFAULT_MAX_ORGS = int(os.environ.get("ATS_DISCOVER_MAX_ORGS", "500") or "500")
MAX_REDIRECTS = 3
MAX_CAREER_LINKS = 3
MAX_RESPONSE_BYTES = 2_000_000  # 2 MB cap on fetched HTML/XML/JSON during discovery
FALLBACK_CAREER_PATHS = ("/careers", "/karriar", "/jobs", "/jobb")
SITEMAP_LOC_RE = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>", re.I)
ROBOTS_SITEMAP_RE = re.compile(r"^sitemap:\s*(\S+)", re.I | re.M)
LEGAL = re.compile(
    r"\b(ab|publ|aktiebolag|sverige|sweden|svenska|scandinavia|nordic|group|holding|"
    r"i|och|&|ltd|as|oy|gmbh|inc)\b"
)
PROBES = {
    "teamtailor": "https://{slug}.teamtailor.com/jobs.rss",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}",
    "recruitee": "https://{slug}.recruitee.com/api/offers/",
    "breezy": "https://{slug}.breezy.hr/json",
}
KNOWN_ATS_URL_RE = re.compile(
    r"https://(?:(?P<teamtailor>[\w-]+)\.teamtailor\.com"
    r"|(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?(?P<greenhouse>[\w-]+)"
    r"|jobs\.eu\.lever\.co/(?P<lever_eu>[\w-]+)"
    r"|jobs\.lever\.co/(?P<lever>[\w-]+)"
    r"|jobs\.ashbyhq\.com/(?P<ashby>[\w.-]+)"
    r"|(?:jobs|careers)\.smartrecruiters\.com/(?P<smartrecruiters>[\w-]+)"
    r"|(?P<recruitee>[\w-]+)\.recruitee\.com"
    r"|apply\.workable\.com/(?P<workable>[\w-]+)"
    r"|(?P<personio>[\w-]+)\.jobs\.personio\.(?:de|com)"
    r"|(?P<varbi>[\w-]+)\.varbi\.com/(?:se|en)/)",
    re.I,
)
CUSTOM_TEAMTAILOR_RE = re.compile(
    r"https://(?P<host>[\w.-]+)/jobs/\d+-[\w-]+(?:/applications/new)?(?:\?.*)?$",
    re.I,
)
NON_COMPANY_HOSTS = frozenset({
    "arbetsformedlingen.se", "platsbanken.se", "studentjob.se", "thehub.io",
    "ingenjorsjobb.se", "ledigajobb.se", "offentligajobb.se", "linkedin.com",
    "indeed.com", "glassdoor.com", "monster.se", "jobbsafari.se",
    "careerbuilder.se", "facebook.com", "instagram.com", "x.com", "twitter.com",
})
NOT_A_SLUG = frozenset({
    "app", "www", "career", "careers", "jobs", "api", "tt",
    "cdn", "static", "assets", "media", "images", "files",
    "help", "support", "docs", "blog", "login", "auth", "admin", "status",
})
LINK_TAG_RE = re.compile(r"<link\b[^>]+>", re.I)
ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*["\']([^"\']+)["\']')
RSS_LINK_RE = re.compile(
    r'<link[^>]+rel=["\']alternate["\'][^>]+type=["\']application/rss\+xml["\'][^>]+href=["\']([^"\']+)["\']',
    re.I,
)
SINGLE_JOB_LEAF_RE = re.compile(
    r"/(?:karri(?:a|ä)r|jobb|lediga[-_]?jobb|careers?|jobs|positions?|vacancies|openings|annons|tjanst(?:er)?|rekrytering|ad)/[^/?#]{3,}(?:/[^/?#]+)*/?$",
    re.I,
)
SINGLE_JOB_QUERY_RE = re.compile(r"(?:^|&)(?:job|id|ad|position|vacancy|jobid|annons)=", re.I)
CAREER_HUB_EXACT_RE = re.compile(
    r"^/(?:[a-z]{2}(?:-[a-z]{2})?/)?(?:karri(?:a|ä)r|jobb|lediga[-_]?jobb|careers?|jobs|vacancies|positions?|openings|tjanster|work[-_]?with[-_]?us|join[-_]?us)/?$",
    re.I,
)
TEAMTAILOR_ASSET_RE = re.compile(r"cdn\.teamtailor\.com|teamtailor-production", re.I)
VARBI_HTML_RE = re.compile(r"https://([\w-]+)\.varbi\.com/(?:se|en)/", re.I)
CAREER_HREF_RE = re.compile(r'<a[^>]+href=["\']([^"\'#]+)["\']', re.I)
CAREER_PATH_RE = re.compile(
    r"/(?:karri(?:a|ä)r|jobb|lediga[-_]?jobb|careers?|jobs|work[-_]?with[-_]?us|join[-_]?us|vacancies|positions?|openings|tjanster|rekrytering)(?:/|$|\?)",
    re.I,
)
BLOCKED_HOSTS = frozenset({"localhost", "metadata.google.internal", "169.254.169.254"})


class UnsafeUrlError(ValueError):
    """Raised when a URL fails SSRF validation (bad scheme or non-public IP)."""


def _check_ip(addr: str) -> None:
    ip = ipaddress.ip_address(addr)
    if (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast
            or ip.is_reserved or ip.is_unspecified):
        raise UnsafeUrlError(f"Non-public IP address blocked: {addr}")


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    """Allow only public http/https URLs; block loopback, private, link-local and metadata IPs."""
    parsed = urlparse((url or "").strip())
    if parsed.scheme.lower() not in ("http", "https"):
        raise UnsafeUrlError(f"Disallowed URL scheme: {parsed.scheme!r}")
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host in BLOCKED_HOSTS or host.endswith(".local") or host.endswith(".internal"):
        raise UnsafeUrlError(f"Blocked host: {host!r}")
    ip_obj = None
    try:
        ip_obj = ipaddress.ip_address(host)
    except ValueError:
        pass
    if ip_obj is not None:
        _check_ip(host)
        return url
    if resolve_dns:
        try:
            infos = socket.getaddrinfo(
                host,
                parsed.port or (443 if parsed.scheme == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except OSError as exc:
            raise UnsafeUrlError(f"Could not resolve host {host!r}: {exc}") from exc
        for info in infos:
            _check_ip(info[4][0])
    return url


def _read_bounded_body(resp, max_bytes: int = MAX_RESPONSE_BYTES) -> None:
    """Enforce a hard byte limit on responses when streaming is supported."""
    headers = getattr(resp, "headers", None) or {}
    cl = headers.get("Content-Length") or headers.get("content-length")
    if cl is not None:
        try:
            cl_int = int(cl)
        except ValueError:
            cl_int = None
        if cl_int is not None and cl_int > max_bytes:
            if hasattr(resp, "close"):
                resp.close()
            raise UnsafeUrlError(f"Response exceeds {max_bytes} byte limit ({cl})")
    iter_content = getattr(resp, "iter_content", None)
    if callable(iter_content) and getattr(resp, "_content", False) is False:
        chunks: list[bytes] = []
        total = 0
        try:
            for chunk in iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > max_bytes:
                    raise UnsafeUrlError(f"Response stream exceeded {max_bytes} byte limit")
                chunks.append(chunk)
            resp._content = b"".join(chunks)
        finally:
            if hasattr(resp, "close"):
                resp.close()


def safe_get(
    http,
    url: str,
    *,
    timeout: int = 20,
    max_redirects: int = MAX_REDIRECTS,
    resolve_dns: bool = True,
    max_bytes: int = MAX_RESPONSE_BYTES,
):
    """HTTP GET with SSRF validation on the initial URL and every redirect hop + response-size cap."""
    current = validate_public_url(url, resolve_dns=resolve_dns)
    for _ in range(max_redirects + 1):
        try:
            resp = http.get(current, timeout=timeout, allow_redirects=False, stream=True)
        except TypeError:
            # Lightweight test doubles may not accept stream=True.
            resp = http.get(current, timeout=timeout, allow_redirects=False)
        loc = (getattr(resp, "headers", None) or {}).get("Location") or (getattr(resp, "headers", None) or {}).get("location")
        if getattr(resp, "status_code", 0) in (301, 302, 303, 307, 308) and loc:
            if hasattr(resp, "close"):
                resp.close()
            current = validate_public_url(urljoin(current, loc), resolve_dns=resolve_dns)
            continue
        _read_bounded_body(resp, max_bytes=max_bytes)
        try:
            resp.final_url = current
        except AttributeError:
            pass
        return resp
    raise UnsafeUrlError(f"Too many redirects (>{max_redirects}) for {url}")


def _is_non_company_host(host: str) -> bool:
    h = host.lower().rstrip(".")
    return _shared_is_non_company_host(h) or any(h == d or h.endswith(f".{d}") for d in NON_COMPANY_HOSTS)


def detect_board_from_url(url: str | None) -> tuple[str, str] | None:
    """Step 1 detector: match an observed URL against all supported public ATS patterns."""
    if not url:
        return None
    ext = ats_adapters.detect_extended_board(url)
    if ext:
        return ext
    m = KNOWN_ATS_URL_RE.search(url)
    if m:
        system, slug = next((k, v) for k, v in m.groupdict().items() if v)
        slug = slug if system == "smartrecruiters" else slug.lower()
        return None if slug.lower() in NOT_A_SLUG else (system, slug)
    cm = CUSTOM_TEAMTAILOR_RE.search(url)
    if cm:
        host = cm.group("host").lower()
        if not host.endswith(".teamtailor.com") and not _is_non_company_host(host):
            return ("teamtailor_custom", host)
    return None


def _find_rss_jobs_href(html: str, page_url: str) -> str | None:
    """Attribute-order-independent lookup of <link rel="alternate" type="application/rss+xml" href=".../jobs.rss">."""
    for tag in LINK_TAG_RE.findall(html or ""):
        attrs = {k.lower(): v.strip() for k, v in ATTR_RE.findall(tag)}
        if "alternate" in attrs.get("rel", "").lower() and "rss+xml" in attrs.get("type", "").lower():
            href = attrs.get("href")
            if href:
                full = urljoin(page_url, href)
                if urlparse(full).path.rstrip("/").endswith("/jobs.rss"):
                    return full
    rss = RSS_LINK_RE.search(html or "")
    if rss:
        full = urljoin(page_url, rss.group(1))
        if urlparse(full).path.rstrip("/").endswith("/jobs.rss"):
            return full
    return None


def verify_teamtailor_custom(http, host: str, *, resolve_dns: bool = True, timeout: int = 8) -> bool:
    """Verify that a candidate custom Teamtailor host actually serves a valid /jobs.rss XML feed."""
    clean = (host or "").strip().lower().rstrip("/")
    if not clean or _is_non_company_host(clean):
        return False
    try:
        resp = safe_get(http, f"https://{clean}/jobs.rss", timeout=timeout, resolve_dns=resolve_dns)
    except Exception:
        return False
    if getattr(resp, "status_code", 0) != 200:
        return False
    text = (getattr(resp, "text", None) or "").lstrip()
    if not text or ("<rss" not in text[:500].lower() and "<channel" not in text[:800].lower()):
        return False
    try:
        root = ElementTree.fromstring(text.encode("utf-8"))
        return root.find("channel") is not None
    except ElementTree.ParseError:
        return False


def _is_single_job_leaf_url(page_url: str) -> bool:
    parsed = urlparse(page_url or "")
    path = parsed.path or ""
    if SINGLE_JOB_QUERY_RE.search(parsed.query or ""):
        return True
    return bool(SINGLE_JOB_LEAF_RE.search(path))


def classify_jsonld_html(html: str, page_url: str) -> tuple[str, int]:
    """Distinguish a multi-job listing page from an individual job detail page in JSON-LD."""
    postings: list[dict] = []
    has_collection_type = False
    for block in ats_adapters.extract_jsonld_blocks(html or ""):
        if "jobposting" not in block.lower():
            continue
        try:
            data = json.loads(block.strip())
        except ValueError:
            continue
        low = block.lower()
        if any(t in low for t in ('"itemlist"', '"collectionpage"', '"searchresultspage"')):
            has_collection_type = True
        postings.extend(ats_adapters._iter_job_postings(data))
    if not postings:
        return "none", 0
    # Deduplicate by (title, url) so @graph duplicates don't masquerade as 2 jobs
    distinct = {
        (str(p.get("title") or p.get("name") or "").strip().lower(), str(p.get("url") or "").strip().lower())
        for p in postings
        if p.get("title") or p.get("name")
    }
    count = len(distinct)
    if count >= 2 or (has_collection_type and count >= 1 and not _is_single_job_leaf_url(page_url)):
        return "listing", count
    if _is_single_job_leaf_url(page_url):
        return "single_job_detail", count
    path = urlparse(page_url or "").path or ""
    if CAREER_HUB_EXACT_RE.match(path):
        return "listing", count
    return "single_job_detail", count


def _has_valid_jsonld_jobposting(block: str) -> bool:
    try:
        data = json.loads(block.strip())
    except ValueError:
        return False
    return bool(ats_adapters._iter_job_postings(data))


def detect_ats_from_html(
    html: str,
    page_url: str,
    *,
    allow_teamtailor_asset_only: bool = True,
    require_listing_jsonld: bool = False,
) -> tuple[str, str] | None:
    """Deterministically detect ATS providers or schema.org JobPosting JSON-LD from career HTML."""
    if not html:
        return None
    ext = ats_adapters.detect_extended_board(html)
    if ext:
        return ext
    known = KNOWN_ATS_URL_RE.search(html)
    if known:
        system, slug = next((k, v) for k, v in known.groupdict().items() if v)
        slug = slug if system == "smartrecruiters" else slug.lower()
        if slug.lower() not in NOT_A_SLUG:
            return (system, slug)
    vm = VARBI_HTML_RE.search(html)
    if vm:
        return ("varbi", vm.group(1).lower())
    rss_href = _find_rss_jobs_href(html, page_url)
    if rss_href:
        host = (urlparse(rss_href).hostname or "").lower()
        if host:
            if host.endswith(".teamtailor.com"):
                slug = host.removesuffix(".teamtailor.com")
                if slug not in NOT_A_SLUG:
                    return ("teamtailor", slug)
            elif not _is_non_company_host(host):
                return ("teamtailor_custom", host)
    if allow_teamtailor_asset_only and TEAMTAILOR_ASSET_RE.search(html):
        host = (urlparse(page_url).hostname or "").lower()
        if host and not _is_non_company_host(host):
            return ("teamtailor_custom", host)
    for block in ats_adapters.extract_jsonld_blocks(html):
        if "jobposting" in block.lower():
            ext_ld = ats_adapters.detect_extended_board(block)
            if ext_ld:
                return ext_ld
            if _has_valid_jsonld_jobposting(block):
                if require_listing_jsonld:
                    kind, _cnt = classify_jsonld_html(html, page_url)
                    if kind != "listing":
                        return None
                encoded_url = quote(page_url, safe="")
                return ("jsonld_career_page", encoded_url)
    # Generic public RSS/Atom career feeds linked from a career page (reject generic homepage blog feeds)
    for _ctype, feed_url in ats_adapters.extract_alternate_feed_links(html, page_url):
        fpath = (urlparse(feed_url).path or "").lower()
        fhost = (urlparse(feed_url).hostname or "").lower()
        if not fhost or _is_non_company_host(fhost):
            continue
        if fpath.endswith("/jobs.rss"):
            continue
        if CAREER_PATH_RE.search(fpath) and not any(tok in fpath for tok in ("/comments", "/news", "/nyheter", "/blog", "/press")):
            return ("rss_career_feed", quote(feed_url, safe=""))
    return None


def robots_allowed(http, url: str, robots_cache: dict[str, RobotFileParser | None], *, resolve_dns: bool = True) -> bool:
    parsed = urlparse(url)
    if not parsed.hostname:
        return False
    origin = f"{parsed.scheme}://{parsed.hostname}"
    if origin not in robots_cache:
        rp = RobotFileParser()
        try:
            resp = safe_get(http, f"{origin}/robots.txt", timeout=8, resolve_dns=resolve_dns)
            if getattr(resp, "status_code", 0) == 200 and getattr(resp, "text", None):
                rp.parse(resp.text.splitlines())
                rp._raw_sitemaps = ROBOTS_SITEMAP_RE.findall(resp.text)[:3]  # type: ignore[attr-defined]
                robots_cache[origin] = rp
            else:
                robots_cache[origin] = None
        except Exception:
            robots_cache[origin] = None
    cached = robots_cache[origin]
    if cached is None:
        return True
    return cached.can_fetch("*", url)


def _url_depth(url: str) -> tuple[int, int, str]:
    parsed = urlparse(url)
    segs = [s for s in (parsed.path or "").split("/") if s]
    # Prefer non-leaf hub paths (0) over leaf job-detail paths (1), then shallowest depth.
    return (1 if _is_single_job_leaf_url(url) else 0, len(segs), url)


def _extract_career_links(html: str, base_url: str) -> list[str]:
    base_host = (urlparse(base_url).hostname or "").lower()
    base_root = root_domain(base_host) or base_host
    found: list[str] = []
    seen: set[str] = set()
    for href in CAREER_HREF_RE.findall(html or ""):
        full = urljoin(base_url, href.strip())
        parsed = urlparse(full)
        if parsed.scheme not in ("http", "https"):
            continue
        link_host = (parsed.hostname or "").lower()
        same_org_host = link_host == base_host or (base_root and root_domain(link_host) == base_root)
        if not same_org_host:
            continue
        subdomain_is_career = link_host != base_host and any(
            link_host.startswith(p) for p in ("career.", "careers.", "jobs.", "jobb.", "karriar.", "work.")
        )
        if (CAREER_PATH_RE.search(parsed.path or "") or subdomain_is_career) and full not in seen:
            seen.add(full)
            found.append(full)
    found.sort(key=_url_depth)
    return found[:MAX_CAREER_LINKS]


def discover_sitemap_career_urls(
    http,
    base_url: str,
    robots_cache: dict[str, RobotFileParser | None],
    *,
    resolve_dns: bool = True,
    max_urls: int = MAX_CAREER_LINKS,
) -> list[str]:
    """Bounded XML sitemap inspection (max 1 root sitemap + 1 child sitemap) for career hub URLs."""
    parsed = urlparse(base_url)
    if not parsed.hostname:
        return []
    origin = f"{parsed.scheme}://{parsed.hostname}"
    base_root = root_domain(parsed.hostname) or parsed.hostname.lower()
    cached_rp = robots_cache.get(origin)
    sitemap_urls: list[str] = list(getattr(cached_rp, "_raw_sitemaps", None) or [])
    if not sitemap_urls:
        sitemap_urls = [f"{origin}/sitemap.xml"]

    career_urls: list[str] = []
    seen: set[str] = set()
    child_checked = 0

    def _scan_xml(xml_text: str) -> list[str]:
        nested: list[str] = []
        for loc in SITEMAP_LOC_RE.findall(xml_text or ""):
            u = loc.strip()
            p = urlparse(u)
            if p.scheme not in ("http", "https") or not p.hostname:
                continue
            if root_domain(p.hostname) != base_root:
                continue
            if u.lower().endswith(".xml") and "sitemap" in u.lower():
                nested.append(u)
            elif CAREER_PATH_RE.search(p.path or "") and u not in seen:
                seen.add(u)
                career_urls.append(u)
                if len(career_urls) >= max_urls * 6:
                    break
        return nested

    for sm_url in sitemap_urls[:1]:
        try:
            resp = safe_get(http, sm_url, timeout=8, resolve_dns=resolve_dns)
        except Exception:
            continue
        if getattr(resp, "status_code", 0) != 200 or not getattr(resp, "text", None):
            continue
        nested = _scan_xml(resp.text)
        if len(career_urls) < max_urls and nested and child_checked < 1:
            child_checked += 1
            # Prioritize career-named child sitemaps before generic nested[0]
            career_child = next(
                (u for u in nested if any(tok in u.lower() for tok in ("job", "career", "karriar", "vacanc", "position", "tjanst"))),
                nested[0],
            )
            try:
                c_resp = safe_get(http, career_child, timeout=8, resolve_dns=resolve_dns)
                if getattr(c_resp, "status_code", 0) == 200 and getattr(c_resp, "text", None):
                    _scan_xml(c_resp.text)
            except Exception:
                pass
    career_urls.sort(key=_url_depth)
    return career_urls[:max_urls]


def plain(name: str | None) -> str:
    text = unicodedata.normalize("NFKD", (name or "").casefold()).encode("ascii", "ignore").decode()
    return " ".join(LEGAL.sub(" ", re.sub(r"[^a-z0-9& ]+", " ", text)).split())


def slugs(name: str) -> list[str]:
    words = plain(name).split()
    if not words:
        return []
    found = ["".join(words), "-".join(words), words[0]]
    return [s for i, s in enumerate(found) if len(s) >= 3 and s not in found[:i]]


def same(employer: str, board_name: str | None) -> bool:
    a, b = plain(employer).replace(" ", ""), plain(board_name).replace(" ", "")
    return bool(a and b) and (a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a))))


def board_name(system: str, content: bytes) -> str | None:
    if system == "teamtailor":
        channel = ElementTree.fromstring(content).find("channel")
        if channel is None or channel.find("item") is None:
            return None
        return channel.findtext("title")
    if system == "recruitee":
        offers = json.loads(content).get("offers")
        if isinstance(offers, list) and offers:
            return offers[0].get("company_name")
        return None
    if system == "breezy":
        items = json.loads(content)
        if isinstance(items, list) and items and isinstance(items[0], dict):
            return (items[0].get("company") or {}).get("name")
        return None
    return json.loads(content).get("name")


class Throttled(Exception):
    """The board host asked us to slow down (429): stop trying names for today."""


def probe(http, system: str, slug: str) -> str | None:
    """The company name the board gives, or None when there is no such board."""
    time.sleep(PAUSE)
    try:
        response = http.get(PROBES[system].format(slug=slug), timeout=20)
    except Exception:
        return None
    if response.status_code == 429:
        raise Throttled(system)
    if response.status_code != 200:
        return None
    try:
        return board_name(system, response.content)
    except Exception:
        return None


def state_path() -> Path:
    return rawstore.RAW / "_state" / "ats_discover_state.json"


def load_discover_state() -> dict[str, dict]:
    sp = state_path()
    legacy = rawstore.RAW / "job_ats" / "discovered.json"
    state = json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}
    if not state and legacy.exists():
        raw_legacy = json.loads(legacy.read_text(encoding="utf-8"))
        for num, entry in raw_legacy.items():
            board = entry.get("board")
            prov = board.split("/", 1)[0] if isinstance(board, str) and "/" in board else None
            state[num] = {
                "last_probed_at": entry.get("tried"),
                "probe_status": "found" if board else "no_board",
                "detected_provider": prov,
                "detected_url": None,
                "board": board,
                "tried": entry.get("tried"),
                "name": entry.get("name"),
            }
    return state


def _save_state(state: dict[str, dict]) -> None:
    write_atomic(state_path(), state)
    # Mirror compact legacy format to raw/job_ats/discovered.json for backwards compatibility.
    legacy_out = {
        num: {
            "tried": e.get("last_probed_at") or e.get("tried"),
            "board": e.get("board"),
            "name": e.get("name"),
        }
        for num, e in state.items()
    }
    write_atomic(rawstore.RAW / "job_ats" / "discovered.json", legacy_out)


def compute_next_eligible_at(
    today: date,
    probe_status: str,
    *,
    failure_category: str | None = None,
    career_page_pattern: str | None = None,
    attempt_count: int = 1,
) -> str:
    """Adaptive deterministic revisit date based on outcome, failure type, and attempt count."""
    attempts = max(1, int(attempt_count or 1))
    if probe_status == "found":
        days = RETRY_FOUND
    elif failure_category in ("rate_limited", "network_error"):
        days = min(14, 2 * attempts)
    elif failure_category in ("access_restricted", "robots_disallowed", "unsafe_url") or (
        failure_category and failure_category.startswith("http_4")
    ):
        days = min(60, 21 * attempts)
    elif career_page_pattern in ("custom_html_no_ats", "single_job_detail", "unsupported_portal"):
        days = min(90, 30 * attempts)
    else:
        days = min(90, RETRY * attempts)
    return (today + timedelta(days=days)).isoformat()


def is_due_for_probe(
    entry: dict | None,
    today: date,
    *,
    force_reprobe: bool = False,
    current_domain: str | None = None,
) -> bool:
    """Return True if an organisation should be probed today based on adaptive revisit intervals."""
    if not entry:
        return True
    # Domain change invalidates negative caching for unresolved orgs.
    prev_domain = (entry.get("last_probed_domain") or "").strip().lower()
    cur_domain = (current_domain or "").strip().lower()
    if cur_domain and prev_domain and cur_domain != prev_domain and not entry.get("board"):
        return True
    next_str = entry.get("next_eligible_at")
    if next_str and not force_reprobe:
        try:
            return date.fromisoformat(str(next_str)[:10]) <= today
        except ValueError:
            pass
    last_str = entry.get("last_probed_at") or entry.get("last_attempt_at") or entry.get("tried")
    if not last_str:
        return True
    try:
        last_day = date.fromisoformat(str(last_str)[:10])
    except ValueError:
        return True
    status = entry.get("probe_status") or ("found" if entry.get("board") else "no_board")
    if force_reprobe:
        # Prevent infinite 6-hour re-probe loops on gone/failed boards: if we already probed and
        # found no replacement board, wait RETRY_FAILED days before probing again.
        if status == "no_board":
            return last_day + timedelta(days=RETRY_FAILED) <= today
        return True
    window = RETRY_FOUND if status == "found" else RETRY
    return last_day + timedelta(days=window) <= today


def build_org_queue(
    candidates: list[dict],
    known_orgs: set[str],
    state: dict[str, dict],
    today: date,
    *,
    failed_orgs: set[str] = frozenset(),
) -> list[dict]:
    """Deterministically order due organisations: domain-ready non-intermediaries first, starvation-free."""
    due: list[dict] = []
    for c in candidates:
        num = c.get("organisation_number")
        if not num:
            continue
        force = num in failed_orgs
        if num in known_orgs and not force:
            continue
        entry = state.get(num)
        if not is_due_for_probe(entry, today, force_reprobe=force, current_domain=c.get("domain")):
            continue
        due.append(c)

    def _sort_key(c: dict) -> tuple:
        num = c.get("organisation_number") or ""
        entry = state.get(num) or {}
        has_domain = 0 if (c.get("domain") or "").strip() else 1
        is_interm = 1 if c.get("is_intermediary") else 0
        # Starvation-free: never-attempted orgs sort ahead of retries; older retries go first.
        attempts = int(entry.get("attempt_count") or (1 if entry.get("last_probed_at") or entry.get("tried") else 0))
        is_urgent = attempts == 0 or num in failed_orgs
        next_elig = str(entry.get("next_eligible_at") or "0000-00-00")[:10]
        score = float(c.get("priority_score") or 0.0)
        return (
            is_interm,
            has_domain,
            0 if is_urgent else 1,
            next_elig if not is_urgent else "0000-00-00",
            -score,
            int(c.get("priority", 3)),
            0 if c.get("ad_urls") else 1,
            -(float(c.get("employees") or 0)),
            -(float(c.get("revenue") or 0)),
            num,
        )

    due.sort(key=_sort_key)
    return due


def detect_org_board_detailed(
    candidate: dict,
    http,
    *,
    robots_cache: dict[str, RobotFileParser | None] | None = None,
    resolve_dns: bool = True,
    allow_slug_probe: bool = True,
    allow_fallback_paths: bool = True,
    allow_sitemap: bool = True,
    probe_budget: list[int] | None = None,
    timeout: int = 12,
) -> dict:
    """Deterministic multi-stage discovery returning board, URL, status, method, and diagnostics."""
    rcache = robots_cache if robots_cache is not None else {}
    career_page_found = False
    failure_category: str | None = None
    page_classification: str | None = None

    def _result(board: str | None, url: str | None, status: str, method: str | None = None) -> dict:
        pattern = page_classification
        if board is not None:
            provider = board.split("/", 1)[0] if "/" in board else ""
            if provider == "jsonld_career_page":
                pattern = "jsonld_listing"
            elif provider == "reachmee":
                pattern = "unsupported_portal"
            else:
                pattern = pattern or "ats_feed"
        elif pattern == "single_job_detail_page":
            pattern = "single_job_detail"
        elif career_page_found:
            pattern = pattern or "custom_html_no_ats"
        elif failure_category in ("network_error", "rate_limited", "access_restricted", "robots_disallowed", "unsafe_url") or (
            failure_category and failure_category.startswith("http_")
        ):
            pattern = "unreachable"
        else:
            pattern = "none"
        return {
            "board": board,
            "detected_url": url,
            "probe_status": status,
            "discovery_method": method,
            "career_page_found": career_page_found or (board is not None),
            "failure_category": failure_category if board is None else None,
            "page_classification": page_classification,
            "career_page_pattern": pattern,
        }

    def _inspect_html(html: str, page_url: str, default_method: str) -> dict | None:
        nonlocal page_classification
        # 1. Strong corroborated detection (direct ATS URLs, Varbi, explicit /jobs.rss link, multi-job JSON-LD)
        hit = detect_ats_from_html(
            html,
            page_url,
            allow_teamtailor_asset_only=False,
            require_listing_jsonld=True,
        )
        if hit:
            method = "jsonld_career_page" if hit[0] == "jsonld_career_page" else default_method
            page_classification = "listing_page" if hit[0] == "jsonld_career_page" else "ats_feed"
            return _result(f"{hit[0]}/{hit[1]}", page_url, "found", method)
        # 2. Teamtailor widget/CDN asset hint: corroborate live /jobs.rss on this host before accepting
        if TEAMTAILOR_ASSET_RE.search(html or ""):
            host = (urlparse(page_url).hostname or "").lower()
            if host and verify_teamtailor_custom(http, host, resolve_dns=resolve_dns, timeout=min(timeout, 8)):
                page_classification = "ats_feed"
                return _result(f"teamtailor_custom/{host}", f"https://{host}/jobs.rss", "found", default_method)
        # 3. Record single-job JSON-LD leaf pages honestly without registering them as whole boards
        j_kind, _j_cnt = classify_jsonld_html(html, page_url)
        if j_kind == "single_job_detail":
            page_classification = "single_job_detail_page"
        return None

    # Step 1: Observed ad URLs
    for url in candidate.get("ad_urls") or ():
        hit = detect_board_from_url(url)
        if hit:
            return _result(f"{hit[0]}/{hit[1]}", url, "found", "offline_ad_url")

    # Step 2: Company domain & career pages (homepage -> links -> fallback paths -> XML sitemap)
    domain = (candidate.get("domain") or "").strip().lower()
    if not domain:
        for url in candidate.get("ad_urls") or ():
            host = (urlparse(url).hostname or "").lower()
            if host and not _is_non_company_host(host):
                domain = host
                break
    if domain:
        base_url = domain if domain.startswith(("http://", "https://")) else f"https://{domain}/"
        career_links: list[str] = []
        effective_base = base_url
        try:
            if not robots_allowed(http, base_url, rcache, resolve_dns=resolve_dns):
                failure_category = "robots_disallowed"
            else:
                resp = safe_get(http, base_url, timeout=timeout, resolve_dns=resolve_dns)
                effective_base = getattr(resp, "final_url", None) or base_url
                code = getattr(resp, "status_code", 0)
                if code == 429:
                    failure_category = "rate_limited"
                elif code in (401, 403):
                    failure_category = "access_restricted"
                elif code >= 400:
                    failure_category = f"http_{code}"
                elif code == 200 and getattr(resp, "text", None):
                    found = _inspect_html(resp.text, effective_base, "homepage_html")
                    if found:
                        return found
                    career_links = _extract_career_links(resp.text, effective_base)
                    if career_links:
                        career_page_found = True
                    for link in career_links:
                        if not robots_allowed(http, link, rcache, resolve_dns=resolve_dns):
                            continue
                        try:
                            c_resp = safe_get(http, link, timeout=timeout, resolve_dns=resolve_dns)
                        except (UnsafeUrlError, Exception):
                            continue
                        final_link = getattr(c_resp, "final_url", None) or link
                        redir_hit = detect_board_from_url(final_link)
                        if redir_hit:
                            return _result(f"{redir_hit[0]}/{redir_hit[1]}", final_link, "found", "homepage_link")
                        if getattr(c_resp, "status_code", 0) == 200 and getattr(c_resp, "text", None):
                            c_found = _inspect_html(c_resp.text, final_link, "homepage_link")
                            if c_found:
                                return c_found
        except UnsafeUrlError:
            failure_category = "unsafe_url"
        except Exception:
            failure_category = "network_error"

        _stop_failures = ("robots_disallowed", "unsafe_url", "rate_limited", "access_restricted", "network_error")
        # Step 2b: Bounded fallback career paths if homepage yielded no career link
        if allow_fallback_paths and not career_links and failure_category not in _stop_failures:
            parsed_base = urlparse(effective_base)
            if parsed_base.hostname:
                origin = f"{parsed_base.scheme}://{parsed_base.hostname}"
                for path in FALLBACK_CAREER_PATHS:
                    fb_url = f"{origin}{path}"
                    if not robots_allowed(http, fb_url, rcache, resolve_dns=resolve_dns):
                        continue
                    try:
                        fb_resp = safe_get(http, fb_url, timeout=timeout, resolve_dns=resolve_dns)
                    except (UnsafeUrlError, Exception):
                        continue
                    final_fb = getattr(fb_resp, "final_url", None) or fb_url
                    redir_hit = detect_board_from_url(final_fb)
                    if redir_hit:
                        return _result(f"{redir_hit[0]}/{redir_hit[1]}", final_fb, "found", "career_path_fallback")
                    if getattr(fb_resp, "status_code", 0) == 200 and getattr(fb_resp, "text", None):
                        career_page_found = True
                        fb_found = _inspect_html(fb_resp.text, final_fb, "career_path_fallback")
                        if fb_found:
                            return fb_found
                        break  # Found a valid career page without ATS; avoid hammering remaining paths

        # Step 2c: Bounded XML sitemap discovery if still nothing found
        if allow_sitemap and failure_category not in _stop_failures:
            for sm_link in discover_sitemap_career_urls(http, effective_base, rcache, resolve_dns=resolve_dns):
                if sm_link in career_links or not robots_allowed(http, sm_link, rcache, resolve_dns=resolve_dns):
                    continue
                try:
                    sm_resp = safe_get(http, sm_link, timeout=timeout, resolve_dns=resolve_dns)
                except (UnsafeUrlError, Exception):
                    continue
                final_sm = getattr(sm_resp, "final_url", None) or sm_link
                redir_hit = detect_board_from_url(final_sm)
                if redir_hit:
                    return _result(f"{redir_hit[0]}/{redir_hit[1]}", final_sm, "found", "sitemap")
                if getattr(sm_resp, "status_code", 0) == 200 and getattr(sm_resp, "text", None):
                    career_page_found = True
                    sm_found = _inspect_html(sm_resp.text, final_sm, "sitemap")
                    if sm_found:
                        return sm_found

    # Step 3: Normalized slug probing (fallback)
    name = candidate.get("name") or ""
    if allow_slug_probe and name:
        for slug in slugs(name):
            for system in PROBES:
                if probe_budget is not None:
                    if probe_budget[0] <= 0:
                        return _result(None, None, "no_board")
                    probe_budget[0] -= 1
                if same(name, probe(http, system, slug)):
                    return _result(f"{system}/{slug}", PROBES[system].format(slug=slug), "found", "slug_probe")

    return _result(None, None, "no_board")


def detect_org_board(
    candidate: dict,
    http,
    *,
    robots_cache: dict[str, RobotFileParser | None] | None = None,
    resolve_dns: bool = True,
    allow_slug_probe: bool = True,
    probe_budget: list[int] | None = None,
) -> tuple[str | None, str | None, str | None]:
    """Three-step detection for one organisation -> (board_key, detected_url, probe_status)."""
    res = detect_org_board_detailed(
        candidate,
        http,
        robots_cache=robots_cache,
        resolve_dns=resolve_dns,
        allow_slug_probe=allow_slug_probe,
        probe_budget=probe_budget,
    )
    return res["board"], res["detected_url"], res["probe_status"]


def collect_org_candidates(
    ads: dict | None = None,
    links: list[dict] | None = None,
    searched: list[dict] | None = None,
) -> list[dict]:
    """Gather all organisations from dim_organisation, organisations.json, ads, links, jsearch & signals."""
    from helpers.core import db as warehouse_db
    from helpers.core.config import DATABASE, PUBLIC

    by_org: dict[str, dict] = {}

    def ensure(num: str, name: str | None = None) -> dict:
        rec = by_org.setdefault(num, {
            "organisation_number": num,
            "name": name or num,
            "priority": 3,
            "employees": 0,
            "revenue": 0,
            "domain": None,
            "ad_urls": [],
        })
        if name and (not rec["name"] or rec["name"] == num):
            rec["name"] = name
        return rec

    # 1. Load dim_organisation from DuckDB (best-effort)
    if DATABASE.is_file():
        try:
            with warehouse_db.connect(DATABASE) as con:
                rows = con.execute(
                    "select d.organisation_number, d.name, d.domain, d.employees, d.revenue, "
                    "coalesce(m.ad_count, 0), coalesce(m.ted_award_count, 0) "
                    "from gold.dim_organisation as d "
                    "left join gold.mart_organisation_current as m using (organisation_sk) "
                    "where d.organisation_number is not null"
                ).fetchall()
                for num, name, domain, emp_cnt, rev, ad_cnt, ted_cnt in rows:
                    rec = ensure(str(num), name)
                    if domain:
                        rec["domain"] = str(domain)
                    rec["employees"] = max(rec["employees"], float(emp_cnt or 0))
                    rec["revenue"] = max(rec["revenue"], float(rev or 0))
                    if (ad_cnt or 0) > 0:
                        rec["priority"] = min(rec["priority"], 1)
                    elif (ted_cnt or 0) > 0:
                        rec["priority"] = min(rec["priority"], 2)
        except Exception:
            pass

    # 2. Supplement from public organisations.json if present
    orgs_path = PUBLIC / "job-assistant" / "organisations.json"
    if orgs_path.is_file():
        try:
            orgs_doc = json.loads(orgs_path.read_text(encoding="utf-8")).get("organisations") or {}
            for num, o in orgs_doc.items():
                if not isinstance(o, dict):
                    continue
                rec = ensure(str(num), o.get("name"))
                if o.get("domain") and not rec["domain"]:
                    rec["domain"] = str(o["domain"])
                if (o.get("open") or {}).get("ads", 0) > 0:
                    rec["priority"] = min(rec["priority"], 1)
                elif o.get("awards"):
                    rec["priority"] = min(rec["priority"], 2)
        except (OSError, ValueError):
            pass

    # 3. Signals -> Priority 2
    sig_path = PUBLIC / "job-assistant" / "signals.json"
    if sig_path.is_file():
        try:
            emps = json.loads(sig_path.read_text(encoding="utf-8")).get("employers") or {}
            for num, v in emps.items():
                if isinstance(v, dict) and (v.get("percent") or 0) >= 50:
                    rec = ensure(str(num), v.get("name"))
                    rec["priority"] = min(rec["priority"], 2)
        except (OSError, ValueError):
            pass

    # 4. Ads -> Priority 1 + observed URLs
    for ad in (ads or {}).values():
        num = ad.get("organisation_number")
        if not num:
            continue
        num = re.sub(r"\D", "", str(num))
        if len(num) != 10:
            continue
        rec = ensure(num, ad.get("employer"))
        rec["priority"] = 1
        for u in (ad.get("application_url"), ad.get("source_url"), ad.get("employer_url")):
            if isinstance(u, str) and u.startswith("http") and u not in rec["ad_urls"]:
                rec["ad_urls"].append(u)

    # 5. Links & JSearch -> observed URLs for matching orgs
    name_to_org = {plain(r["name"]): num for num, r in by_org.items() if plain(r["name"])}
    for row in links or ():
        num = name_to_org.get(plain(row.get("employer")))
        if not num:
            continue
        rec = by_org[num]
        rec["priority"] = 1
        for lk in row.get("links") or ():
            u = lk.get("url")
            if isinstance(u, str) and u.startswith("http") and u not in rec["ad_urls"]:
                rec["ad_urls"].append(u)
    for job in searched or ():
        num = job.get("organisation_number") or name_to_org.get(plain(job.get("employer")))
        if not num or num not in by_org:
            continue
        rec = by_org[num]
        rec["priority"] = 1
        for u in job.get("links") or ():
            if isinstance(u, str) and u.startswith("http") and u not in rec["ad_urls"]:
                rec["ad_urls"].append(u)

    # 6. Domain-only candidates from web_discovery.py (previously dropped by ats.web_candidates())
    web_path = rawstore.RAW / "job_ats" / "web_candidates.json"
    if web_path.is_file():
        try:
            web_items = json.loads(web_path.read_text(encoding="utf-8")).get("candidates") or []
            for c in web_items:
                if not isinstance(c, dict) or c.get("system"):
                    continue
                num = c.get("organisation_number") or name_to_org.get(plain(c.get("employer")))
                if not num or num not in by_org:
                    continue
                rec = by_org[num]
                rec["priority"] = 1
                if c.get("domain") and not rec["domain"]:
                    rec["domain"] = str(c["domain"])
                u = c.get("url")
                if isinstance(u, str) and u.startswith("http") and u not in rec["ad_urls"]:
                    rec["ad_urls"].append(u)
        except (OSError, ValueError):
            pass

    # 7. All-occupation employer domains extracted from JobAd Links before SSYK filtering
    links_disc_path = rawstore.RAW / "job_links" / "ats_discovery_latest.json"
    if links_disc_path.is_file():
        try:
            for d in json.loads(links_disc_path.read_text(encoding="utf-8")).get("domains") or []:
                if not isinstance(d, dict) or not d.get("domain"):
                    continue
                num = name_to_org.get(plain(d.get("employer")))
                if num and num in by_org and not by_org[num]["domain"]:
                    by_org[num]["domain"] = str(d["domain"])
        except (OSError, ValueError):
            pass

    # 8. Persisted offline employer discovery inventory (works even on raw-only CI runners!)
    inv_path = rawstore.RAW / "_state" / "employer_discovery.json"
    if inv_path.is_file():
        try:
            inv_emps = (json.loads(inv_path.read_text(encoding="utf-8")).get("employers") or {})
            for num, info in inv_emps.items():
                if not isinstance(info, dict):
                    continue
                if info.get("is_intermediary"):
                    if str(num) in by_org:
                        by_org[str(num)]["is_intermediary"] = True
                    continue
                if info.get("next_step") not in ("probe_career_page", "verify_ats_board"):
                    continue
                rec = ensure(str(num), info.get("name"))
                rec["is_intermediary"] = False
                rec["priority_score"] = max(float(rec.get("priority_score") or 0.0), float(info.get("priority_score") or 0.0))
                rec["open_ads"] = max(int(rec.get("open_ads") or 0), int(info.get("open_ads") or 0))
                if info.get("domain") and not rec["domain"]:
                    rec["domain"] = str(info["domain"])
                tier = info.get("priority_tier")
                if tier == "high":
                    rec["priority"] = min(rec["priority"], 1)
                elif tier == "medium":
                    rec["priority"] = min(rec["priority"], 2)
        except (OSError, ValueError):
            pass

    return list(by_org.values())


def sweep_organisations_with_stats(
    candidates: list[dict],
    known_orgs: set[str],
    today: date,
    *,
    max_orgs: int = DEFAULT_MAX_ORGS,
    max_probes: int | None = None,
    failed_orgs: set[str] = frozenset(),
    http=None,
    resolve_dns: bool = True,
    max_seconds: float | None = None,
) -> tuple[dict[str, dict], dict]:
    """Incrementally sweep due organisations with adaptive cooldowns, isolated slug throttling, and stats."""
    import os
    import time as _time

    http = http or rawstore.session(retries=0)
    state = load_discover_state()
    queue = build_org_queue(candidates, known_orgs, state, today, failed_orgs=failed_orgs)
    robots_cache: dict[str, RobotFileParser | None] = {}
    budget = [max_probes] if max_probes is not None else [max_orgs * 4]
    slug_enabled = True
    processed = 0
    found_this_run = 0
    failure_breakdown: dict[str, int] = {}
    pattern_breakdown: dict[str, int] = {}

    if max_seconds is None:
        env_timeout = os.environ.get("PORTFOLIO_STEP_TIMEOUT_SECONDS")
        if env_timeout:
            try:
                max_seconds = max(30.0, float(env_timeout) - 45.0)
            except ValueError:
                max_seconds = None
    started = _time.monotonic()
    stopped_by_budget = False

    try:
        for cand in queue:
            if processed >= max_orgs:
                break
            if max_seconds is not None and (_time.monotonic() - started) >= max_seconds:
                stopped_by_budget = True
                break
            num = cand["organisation_number"]
            prev = state.get(num) or {}
            try:
                res = detect_org_board_detailed(
                    cand,
                    http,
                    robots_cache=robots_cache,
                    resolve_dns=resolve_dns,
                    allow_slug_probe=slug_enabled,
                    probe_budget=budget,
                )
            except Throttled as host:
                # Isolate ATS slug-probe throttling so domain/career-page probing continues.
                slug_enabled = False
                print(f"board discovery: slug probe throttled by {host} after {processed} orgs; continuing domain probes", flush=True)
                res = detect_org_board_detailed(
                    cand,
                    http,
                    robots_cache=robots_cache,
                    resolve_dns=resolve_dns,
                    allow_slug_probe=False,
                    probe_budget=budget,
                )
            board = res["board"]
            det_url = res["detected_url"]
            status = res["probe_status"]
            provider = board.split("/", 1)[0] if board and "/" in board else None
            fail_cat = res.get("failure_category")
            pattern = res.get("career_page_pattern") or "none"
            prev_domain = (prev.get("last_probed_domain") or "").strip().lower()
            cur_domain = (cand.get("domain") or "").strip().lower() or None
            if board or (cur_domain and prev_domain and cur_domain != prev_domain):
                attempts = 1
            else:
                attempts = int(prev.get("attempt_count") or (1 if prev.get("last_probed_at") or prev.get("tried") else 0)) + 1
            next_elig = compute_next_eligible_at(
                today,
                status,
                failure_category=fail_cat,
                career_page_pattern=pattern,
                attempt_count=attempts,
            )
            now_iso = today.isoformat()
            state[num] = {
                "last_probed_at": now_iso,
                "last_attempt_at": now_iso,
                "next_eligible_at": next_elig,
                "attempt_count": attempts,
                "last_probed_domain": cur_domain,
                "probe_status": status,
                "detected_provider": provider,
                "detected_url": det_url,
                "board": board,
                "discovered_board_id": board,
                "discovery_method": res.get("discovery_method"),
                "career_page_found": bool(res.get("career_page_found")),
                "career_page_pattern": pattern,
                "failure_category": fail_cat,
                "tried": now_iso,
                "name": cand.get("name") or num,
            }
            processed += 1
            if board:
                found_this_run += 1
            if fail_cat:
                failure_breakdown[fail_cat] = failure_breakdown.get(fail_cat, 0) + 1
            pattern_breakdown[pattern] = pattern_breakdown.get(pattern, 0) + 1
            # A long backfill keeps its progress if the job is stopped.
            if processed % 5 == 0:
                _save_state(state)
    finally:
        _save_state(state)

    stats = {
        "queue_due_before": len(queue),
        "orgs_probed": processed,
        "boards_found_this_run": found_this_run,
        "remaining_eligible": max(0, len(queue) - processed),
        "slug_probe_throttled": not slug_enabled,
        "stopped_by_budget": stopped_by_budget,
        "duration_seconds": round(_time.monotonic() - started, 2),
        "failure_breakdown": failure_breakdown,
        "pattern_breakdown": pattern_breakdown,
    }
    return state, stats


_LAST_SWEEP_STATS: dict = {}


def last_sweep_stats() -> dict:
    return dict(_LAST_SWEEP_STATS)


def sweep_organisations(
    candidates: list[dict],
    known_orgs: set[str],
    today: date,
    *,
    max_orgs: int = DEFAULT_MAX_ORGS,
    max_probes: int | None = None,
    failed_orgs: set[str] = frozenset(),
    http=None,
    resolve_dns: bool = True,
) -> dict[str, dict]:
    """Incrementally sweep due organisations in priority order using 3-step detection."""
    global _LAST_SWEEP_STATS
    state, stats = sweep_organisations_with_stats(
        candidates,
        known_orgs,
        today,
        max_orgs=max_orgs,
        max_probes=max_probes,
        failed_orgs=failed_orgs,
        http=http,
        resolve_dns=resolve_dns,
    )
    _LAST_SWEEP_STATS = stats
    return state


def discover(employers: dict[str, str], known: set[str], today: date, max_probes: int, http=None) -> dict:
    """Backwards-compatible entry point: employers (org_number -> name), known org set, max_probes."""
    http = http or rawstore.session(retries=0)
    state = load_discover_state()
    due = [
        n for n in sorted(employers)
        if n not in known and is_due_for_probe(state.get(n), today)
    ]
    probes = 0
    try:
        for number in due:
            if probes >= max_probes:
                break
            found = None
            det_url = None
            for slug in slugs(employers[number]):
                for system in PROBES:
                    if probes >= max_probes:
                        break
                    probes += 1
                    if same(employers[number], probe(http, system, slug)):
                        found = f"{system}/{slug}"
                        det_url = PROBES[system].format(slug=slug)
                        break
                if found:
                    break
            provider = found.split("/", 1)[0] if found and "/" in found else None
            state[number] = {
                "last_probed_at": today.isoformat(),
                "probe_status": "found" if found else "no_board",
                "detected_provider": provider,
                "detected_url": det_url,
                "board": found,
                "tried": today.isoformat(),
                "name": employers[number],
            }
    except Throttled as host:
        print(f"board discovery: {host} throttled after {probes} probes; the rest wait", flush=True)
    _save_state(state)
    return state


if __name__ == "__main__":
    assert slugs("Cambio Healthcare Systems AB") == ["cambiohealthcaresystems", "cambio-healthcare-systems", "cambio"]
    assert slugs("Mentimeter AB (publ)") == ["mentimeter"]
    assert same("Mentimeter AB (publ)", "Mentimeter") and same("Cambio Healthcare Systems AB", "Cambio")
    assert not same("Nexer Group AB", "Nexus") and not same("AB", "AB")
    assert plain("Försäkringskassan") == "forsakringskassan"
    print("ok")
