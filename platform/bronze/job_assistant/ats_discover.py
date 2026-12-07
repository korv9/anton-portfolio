"""Find career boards the ads do not link to: try an employer's name as a Teamtailor or Greenhouse
board and keep the board only when the feed's own company name is the employer's.

Called by ats.py before it reads the boards. Which employers: those with an open ad in the store
and a legal organisation number but no board found from links. Candidate slugs come from the name
(legal-form words dropped, å ä ö folded): joined, hyphenated and the first word. A Teamtailor
feed names the company in its channel title, a Greenhouse board in its `name`; the board is kept
when that name, folded, equals the employer's or one starts with the other (at least four
letters), so a slug another company owns is not taken.

raw/job_ats/discovered.json keeps per organisation number the day it was tried and the board found
(or null), so an employer is tried again only after RETRY days, and a run tries at most --max-probes
requests (the rest wait for the next day).
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import time
import unicodedata
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree

import requests

from bronze.job_assistant import ats_adapters  # noqa: E402
from bronze.job_assistant.ads import write_atomic  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

PAUSE = 0.2  # seconds between probes
RETRY = 30  # days before an employer without a found board is tried again
MAX_REDIRECTS = 3
LEGAL = re.compile(r"\b(ab|publ|aktiebolag|sverige|sweden|svenska|scandinavia|nordic|group|holding|"
                   r"i|och|&|ltd|as|oy|gmbh|inc)\b")
PROBES = {
    "teamtailor": "https://{slug}.teamtailor.com/jobs.rss",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}",
    "recruitee": "https://{slug}.recruitee.com/api/offers/",
    "breezy": "https://{slug}.breezy.hr/json",
}
RSS_LINK_RE = re.compile(
    r'<link[^>]+rel=["\']alternate["\'][^>]+type=["\']application/rss\+xml["\'][^>]+href=["\']([^"\']+)["\']',
    re.I,
)
JSONLD_RE = re.compile(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', re.I | re.S)
TEAMTAILOR_ASSET_RE = re.compile(r"cdn\.teamtailor\.com|teamtailor-production", re.I)
VARBI_HTML_RE = re.compile(r"https://([\w-]+)\.varbi\.com/(?:se|en)/", re.I)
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
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as exc:
            raise UnsafeUrlError(f"Could not resolve host {host!r}: {exc}") from exc
        for info in infos:
            _check_ip(info[4][0])
    return url


def safe_get(http, url: str, *, timeout: int = 20, max_redirects: int = MAX_REDIRECTS, resolve_dns: bool = True):
    """HTTP GET with SSRF validation on the initial URL and every redirect hop."""
    current = validate_public_url(url, resolve_dns=resolve_dns)
    for _ in range(max_redirects + 1):
        resp = http.get(current, timeout=timeout, allow_redirects=False)
        loc = (getattr(resp, "headers", None) or {}).get("Location") or (getattr(resp, "headers", None) or {}).get("location")
        if getattr(resp, "status_code", 0) in (301, 302, 303, 307, 308) and loc:
            current = validate_public_url(urljoin(current, loc), resolve_dns=resolve_dns)
            continue
        return resp
    raise UnsafeUrlError(f"Too many redirects (>{max_redirects}) for {url}")


def detect_ats_from_html(html: str, page_url: str) -> tuple[str, str] | None:
    """Deterministically detect Workday, Jobylon, Breezy, Teamtailor, Varbi or ReachMee from career HTML."""
    if not html:
        return None
    ext = ats_adapters.detect_extended_board(html)
    if ext:
        return ext
    vm = VARBI_HTML_RE.search(html)
    if vm:
        return ("varbi", vm.group(1).lower())
    rss = RSS_LINK_RE.search(html)
    if rss:
        href = urljoin(page_url, rss.group(1))
        parsed = urlparse(href)
        if parsed.path.rstrip("/").endswith("/jobs.rss") and parsed.hostname:
            host = parsed.hostname.lower()
            if host.endswith(".teamtailor.com"):
                return ("teamtailor", host.removesuffix(".teamtailor.com"))
            return ("teamtailor_custom", host)
    if TEAMTAILOR_ASSET_RE.search(html):
        host = (urlparse(page_url).hostname or "").lower()
        if host:
            return ("teamtailor_custom", host)
    for block in JSONLD_RE.findall(html):
        if '"JobPosting"' in block or "'JobPosting'" in block:
            ext_ld = ats_adapters.detect_extended_board(block)
            if ext_ld:
                return ext_ld
    return None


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
        return channel.findtext("title") if channel is not None else None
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


def discover(employers: dict[str, str], known: set[str], today: date, max_probes: int, http=None) -> dict:
    """employers: organisation number -> name. known: numbers that already have a board.
    Returns the cache: number -> {"tried": day, "board": "system/slug" | None}. A plain session
    without retries: a missing board is a quick 404, and a 429 ends the day's tries."""
    http = http or requests.Session()
    path = rawstore.RAW / "job_ats" / "discovered.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    due = [n for n in sorted(employers) if n not in known and (
        n not in cache or (not cache[n]["board"] and date.fromisoformat(cache[n]["tried"]) + timedelta(RETRY) <= today))]
    probes = 0
    try:
        for number in due:
            if probes >= max_probes:
                break
            found = None
            for slug in slugs(employers[number]):
                for system in PROBES:
                    probes += 1
                    if same(employers[number], probe(http, system, slug)):
                        found = f"{system}/{slug}"
                        break
                if found:
                    break
            cache[number] = {"tried": today.isoformat(), "board": found, "name": employers[number]}
    except Throttled as host:
        print(f"board discovery: {host} throttled after {probes} probes; the rest wait", flush=True)
    write_atomic(path, cache)
    return cache


if __name__ == "__main__":
    assert slugs("Cambio Healthcare Systems AB") == ["cambiohealthcaresystems", "cambio-healthcare-systems", "cambio"]
    assert slugs("Mentimeter AB (publ)") == ["mentimeter"]
    assert same("Mentimeter AB (publ)", "Mentimeter") and same("Cambio Healthcare Systems AB", "Cambio")
    assert not same("Nexer Group AB", "Nexus") and not same("AB", "AB")
    assert plain("Försäkringskassan") == "forsakringskassan"
    print("ok")
