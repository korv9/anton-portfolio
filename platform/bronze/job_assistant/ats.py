"""Read the open positions on employers' own career boards (ATS), once a day: Teamtailor,
Greenhouse, Lever, Ashby and SmartRecruiters, through each system's public job feed.

    python platform/bronze/job_assistant/ats.py [--max-boards 400]

Which boards: three sources, each tied to an organisation number where it can be.
- the store's ads (ads.py) whose application or source link points at a board: the ad's number;
- the latest JobAd Links extract (links.py): links to a board, tied by the employer's name to a
  number the store has for that name;
- ats_boards.csv beside this file: boards added by hand (system, slug, organisation_number, employer);
- JSearch's apply links (jsearch.py, only where its key is set), tied by name like JobAd Links;
- open-ad employers' names tried as Teamtailor or Greenhouse boards (ats_discover.py), kept only
  when the feed names the same company.

Each feed answer is kept as served under local raw/job_ats/raw/<system>/<slug>.json (.html for web pages) with its provenance line.
Per day, read once (the subject runs hourly):
    raw/job_ats/boards/<day>.jsonl.gz     one row per board: its organisation number, sources,
                                          status (ok or failed), positions and `truncated`
    raw/job_ats/positions/<day>.jsonl.gz  one row per position: title, location, country, remote,
                                          published, url, in Sweden, a Data/IT title
stg_ats_boards and stg_ats_positions read them (int_org_career_positions / fact_job_ad). A board that fails is
logged in the manifest and marked failed. When no board answers, the failure goes to
raw/job_ats/status.json and the run exits 3, which the pipeline tolerates.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import html as html_lib
import json
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urljoin
from urllib.robotparser import RobotFileParser
from xml.etree import ElementTree

from bronze.job_assistant import ats_adapters, history
from bronze.job_assistant._store import load_ads, store_dir, write_atomic
from bronze.job_assistant.ats_adapters import feed_items
from bronze.job_assistant.ats_discover import (
    DEFAULT_MAX_ORGS,
    validate_public_url,
    collect_org_candidates,
    discover,
    load_discover_state,
    last_sweep_stats,
    robots_allowed,
    safe_get,
    sweep_organisations,
)
from helpers.job_roles import role
from helpers.storage import ingest_run, rawstore

SOURCE = "job_ats"
DEGRADED = 3  # exit code of a failed run; the pipeline tolerates it
HAND = Path(__file__).with_name("ats_boards.csv")
BOARD = re.compile(
    r"https://(?:(?P<teamtailor>[\w-]+)\.teamtailor\.com"
    r"|(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?(?P<greenhouse>[\w-]+)"
    r"|jobs\.eu\.lever\.co/(?P<lever_eu>[\w-]+)"
    r"|jobs\.lever\.co/(?P<lever>[\w-]+)"
    r"|jobs\.ashbyhq\.com/(?P<ashby>[\w.-]+)"
    r"|(?:jobs|careers)\.smartrecruiters\.com/(?P<smartrecruiters>[\w-]+)"
    r"|(?P<recruitee>[\w-]+)\.recruitee\.com"
    r"|apply\.workable\.com/(?P<workable>[\w-]+)"
    r"|(?P<personio>[\w-]+)\.jobs\.personio\.(?:de|com)"
    r"|(?P<varbi>[\w-]+)\.varbi\.com/(?:se|en)/)", re.I)
CUSTOM_TEAMTAILOR = re.compile(
    r"https://(?P<host>[\w.-]+)/jobs/\d+-[\w-]+(?:/applications/new)?(?:\?.*)?$", re.I)
NON_CUSTOM_ATS_HOSTS = frozenset({
    "arbetsformedlingen.se", "studentjob.se", "thehub.io", "ingenjorsjobb.se",
    "ledigajobb.se", "offentligajobb.se", "linkedin.com", "indeed.com",
    "glassdoor.com", "monster.se", "jobbsafari.se", "careerbuilder.se",
    "onecruiter.com", "soknytt.se", "jappa.jobs", "captohr.se",
})
UNSUPPORTED_POLL_PROVIDERS = frozenset({"reachmee"})
# Providers whose robots.txt closes the job feed: SmartRecruiters for every robot but LinkedIn's, Pinpoint for some
# employers (read 2026-12-23). Each host is asked before its feed, so a board comes back when its robots.txt opens.
ROBOTS_CHECKED = frozenset({"smartrecruiters", "pinpoint", "personio"})
GONE_RECHECK_DAYS = 30
CARRY_FORWARD_DAYS = 3
NOT_A_BOARD = {"app", "www", "career", "careers", "jobs", "api"}
TT = "{https://teamtailor.com/locations}"
# Data/IT titles role() leaves as "other": a developer, a software, cloud or test-automation engineer,
# an IT architect or technician. A bare engineer, tester or security title is not enough (a mechanical
# engineer, a security guard).
IT_TITLE = re.compile(
    r"\b(?:(?:software|mjukvaru|system|cloud|platform|data|devops|backend|frontend|it)[- ]?"
    r"(?:engineer|ingenjör|utvecklare|developer|architect|arkitekt|tekniker|technician|specialist)"
    r"|utvecklare|developer|devops|sre|test ?automation|testautomatisering|cyber ?security|"
    r"informationssäkerhet|it[- ](?:support|säkerhet|security))", re.I)
SWEDEN_COUNTRIES = frozenset({"se", "swe", "sweden", "sverige"})
SWEDEN = re.compile(
    r"\b(?:"
    r"sweden|sverige|se|gothenburg|stockholm|göteborg|malmö|uppsala|linköping|lund|umeå|västerås|"
    r"örebro|norrköping|jönköping|helsingborg|luleå|karlstad|sundsvall|solna|sundbyberg|kista|"
    r"nacka|täby|järfälla|södertälje|huddinge|lidingö|sollentuna|danderyd|bromma|botkyrka|haninge|"
    r"tyresö|upplands väsby|vallentuna|värmdö|österåker|nynäshamn|ekerö|salem|sigtuna|märsta|"
    r"norrtälje|knivsta|mölndal|partille|kungälv|kungsbacka|lerum|alingsås|borås|trollhättan|"
    r"vänersborg|uddevalla|skövde|lidköping|stenungsund|halmstad|varberg|falkenberg|växjö|"
    r"kalmar|västervik|oskarshamn|visby|gotland|karlskrona|karlshamn|kristianstad|hässleholm|"
    r"landskrona|trelleborg|ängelholm|ystad|eslöv|staffanstorp|lomma|kävlinge|höganäs|båstad|"
    r"gävle|sandviken|hudiksvall|bollnäs|söderhamn|eskilstuna|nyköping|katrineholm|strängnäs|"
    r"enköping|köping|arboga|sala|borlänge|falun|ludvika|avesta|mora|östersund|örnsköldsvik|"
    r"härnösand|kramfors|sollefteå|timrå|skellefteå|piteå|boden|kalix|kiruna|gällivare|motala|"
    r"mjölby|finspång|kumla|karlskoga|lindesberg|arvika|kristinehamn|värnamo|nässjö|vetlanda|"
    r"tranås|älmhult|ljungby|skåne|västra götaland|östergötland|västmanland|södermanland|"
    r"halland|blekinge|kronoberg|dalarna|värmland|västernorrland|jämtland|västerbotten|norrbotten"
    r")\b",
    re.I,
)


MULTI_LOCATION_PLACEHOLDER = re.compile(r"^\d+\s+locations?$", re.I)


def is_sweden(location: str | None, country: str | None) -> bool | None:
    """Structured country takes precedence over text matching; returns None when both are missing or ambiguous."""
    c = (country or "").strip()
    if c:
        return c.casefold() in SWEDEN_COUNTRIES
    loc = (location or "").strip()
    if not loc or MULTI_LOCATION_PLACEHOLDER.match(loc):
        return None
    return bool(SWEDEN.search(loc))


def boards_in(text: str | None) -> tuple[str, str] | None:
    if not text:
        return None
    ext = ats_adapters.detect_extended_board(text)
    if ext:
        return ext
    m = BOARD.search(text)
    if m:
        system, slug = next((k, v) for k, v in m.groupdict().items() if v)
        # Teamtailor and Greenhouse slugs are case-insensitive; SmartRecruiters' company ids are not.
        slug = slug if system == "smartrecruiters" else slug.lower()
        return None if slug.lower() in NOT_A_BOARD else (system, slug)
    cm = CUSTOM_TEAMTAILOR.search(text)
    if cm:
        host = cm.group("host").lower()
        if not host.endswith(".teamtailor.com") and not any(
            host == d or host.endswith(f".{d}") for d in NON_CUSTOM_ATS_HOSTS
        ):
            return ("teamtailor_custom", host)
    return None


def found_boards(ads: dict, links: list[dict], hand: list[dict], searched: list[dict] = ()) -> dict[tuple, dict]:
    """(system, slug) -> {organisation_number, employer, sources}."""
    out: dict[tuple, dict] = {}

    def add(key, number, employer, source):
        entry = out.setdefault(key, {"organisation_number": None, "employer": None, "sources": []})
        entry["organisation_number"] = entry["organisation_number"] or number
        entry["employer"] = entry["employer"] or employer
        if source not in entry["sources"]:
            entry["sources"].append(source)

    by_name = {}
    for ad in ads.values():
        number = history.legal(ad.get("organisation_number"))
        if number:
            by_name.setdefault(fold(ad.get("employer")), number)
        for url in (ad.get("application_url"), ad.get("source_url")):
            if key := boards_in(url):
                add(key, number, ad.get("employer"), "store")
    for row in links:
        for link in row.get("links") or []:
            if key := boards_in(link.get("url")):
                add(key, by_name.get(fold(row.get("employer"))), row.get("employer"), "job_links")
    for job in searched:
        for url in job.get("links") or []:
            if key := boards_in(url):
                add(key, by_name.get(fold(job.get("employer"))), job.get("employer"), "jsearch")
    for row in hand:
        add((row["system"], row["slug"]), history.legal(row.get("organisation_number")), row.get("employer"), "hand")
    return out


def fold(name: str | None) -> str:
    return re.sub(r"\b(ab|publ|aktiebolag)\b|[^\w]", "", (name or "").casefold())


def latest_links() -> list[dict]:
    files = sorted((rawstore.RAW / "job_links" / "data_it").glob("*.jsonl.gz"))
    if not files:
        return []
    with gzip.open(files[-1], "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def searched() -> list[dict]:
    path = rawstore.RAW / "job_jsearch" / "jobs.json"
    return json.loads(path.read_text(encoding="utf-8"))["jobs"] if path.exists() else []


def hand_list() -> list[dict]:
    if not HAND.exists():
        return []
    with HAND.open(encoding="utf-8", newline="") as handle:
        return [r for r in csv.DictReader(handle) if r.get("system") and r.get("slug")]


def web_candidates() -> list[dict]:
    """ATS board candidates discovered by web_discovery.py (raw/job_ats/web_candidates.json)."""
    path = rawstore.RAW / SOURCE / "web_candidates.json"
    if not path.exists():
        return []
    try:
        items = json.loads(path.read_text(encoding="utf-8")).get("candidates") or []
        return [c for c in items if isinstance(c, dict) and c.get("system") and c.get("slug")]
    except (OSError, ValueError):
        return []


def posting(
    title,
    location,
    country,
    remote,
    published,
    url,
    requisition_id=None,
    *,
    description: str | None = None,
    department: str | None = None,
    employment_type: str | None = None,
    workplace_model: str | None = None,
    application_deadline: str | None = None,
    compensation: str | None = None,
    external_path: str | None = None,
) -> dict:
    desc, redactions = ats_adapters.clean_description(description)
    clean_title = " ".join((title or "").split())
    row: dict = {
        "title": clean_title,
        "location": location or None,
        "country": country or None,
        "remote": remote,
        "published": (published or "")[:10] or None,
        "url": url,
        "sweden": is_sweden(location, country),
        "data_it": role(clean_title, desc or "")[0] != "other" or bool(IT_TITLE.search(clean_title)),
    }
    if requisition_id:
        row["requisition_id"] = str(requisition_id)
    if desc:
        row["description"] = desc
        row["text_origin"] = "ats_board"
        row["contact_redactions"] = redactions
    if department:
        row["department"] = str(department).strip()
    if employment_type:
        row["employment_type"] = str(employment_type).strip()
    if workplace_model:
        row["workplace_model"] = str(workplace_model).strip().lower()
    if application_deadline:
        row["application_deadline"] = str(application_deadline)[:10]
    if compensation:
        row["compensation"] = str(compensation).strip()[:200]
    if external_path:
        row["external_path"] = external_path
    return row


def teamtailor(raw: bytes) -> list[dict]:
    root = ElementTree.fromstring(raw)
    out = []
    if root.tag != "rss" or root.find("channel") is None:
        raise ValueError("Invalid Teamtailor RSS")
    for item in root.iter("item"):
        place = item.find(f"{TT}locations/{TT}location")
        city = place.findtext(f"{TT}city") if place is not None else None
        country = place.findtext(f"{TT}country") if place is not None else None
        status = item.findtext("remoteStatus")
        mode = {"hybrid": "hybrid", "onsite": "onsite"}.get(status)
        out.append(posting(
            item.findtext("title"), city, country,
            {"fully": True, "hybrid": False, "onsite": False}.get(status),
            item.findtext("pubDate") and _rfc822(item.findtext("pubDate")), item.findtext("link"),
            item.findtext("guid"),
            description=item.findtext("description"),
            department=item.findtext("department"),
            workplace_model=mode,
        ))
    return out


def _rfc822(text: str) -> str:
    from email.utils import parsedate_to_datetime
    return parsedate_to_datetime(text).date().isoformat()


def greenhouse(raw: bytes) -> list[dict]:
    out = []
    for j in feed_items(json.loads(raw), "jobs"):
        depts = j.get("departments") or []
        dept = depts[0].get("name") if depts and isinstance(depts[0], dict) else None
        out.append(posting(
            j.get("title"), (j.get("location") or {}).get("name"), None, None,
            j.get("first_published") or j.get("updated_at"), j.get("absolute_url"), j.get("id"),
            description=j.get("content"),
            department=dept,
        ))
    return out


def lever(raw: bytes) -> list[dict]:
    out = []
    for j in feed_items(json.loads(raw)):
        cats = j.get("categories") or {}
        wt = j.get("workplaceType")
        mode = {"remote": "remote", "hybrid": "hybrid", "on-site": "onsite"}.get(wt)
        out.append(posting(
            j.get("text"), cats.get("location"), j.get("country"),
            {"remote": True, "hybrid": False, "on-site": False}.get(wt),
            date.fromtimestamp(j["createdAt"] / 1000).isoformat() if j.get("createdAt") else None,
            j.get("hostedUrl"), j.get("id"),
            description=j.get("descriptionPlain") or j.get("description"),
            department=cats.get("department") or cats.get("team"),
            employment_type=cats.get("commitment"),
            workplace_model=mode,
        ))
    return out


def ashby(raw: bytes) -> list[dict]:
    out = []
    for j in feed_items(json.loads(raw), "jobs"):
        if not j.get("isListed", True):
            continue
        wt = j.get("workplaceType")
        mode = {"Remote": "remote", "Hybrid": "hybrid", "OnSite": "onsite"}.get(wt)
        comp = (j.get("compensation") or {}).get("compensationTierSummary")
        out.append(posting(
            j.get("title"), j.get("location"),
            ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry"),
            True if wt == "Remote" else False if wt in ("Hybrid", "OnSite") else j.get("isRemote"),
            j.get("publishedAt"), j.get("jobUrl"), j.get("id"),
            description=j.get("descriptionPlain") or j.get("descriptionHtml"),
            department=j.get("department") or j.get("team"),
            employment_type=j.get("employmentType"),
            workplace_model=mode,
            compensation=comp,
        ))
    return out


def smartrecruiters(raw: bytes) -> list[dict]:
    out = []
    for j in feed_items(json.loads(raw), "content"):
        if not j.get("id") or not (j.get("company") or {}).get("identifier"):
            raise ValueError("Invalid SmartRecruiters posting")
        loc = j.get("location") or {}
        out.append(posting(
            j.get("name"), loc.get("city"), loc.get("country"), loc.get("remote"), j.get("releasedDate"),
            f"https://jobs.smartrecruiters.com/{(j.get('company') or {}).get('identifier', '')}/{j.get('id')}",
            j.get("id"),
            department=(j.get("department") or {}).get("label"),
            employment_type=(j.get("typeOfEmployment") or {}).get("label"),
            workplace_model="remote" if loc.get("remote") else ("hybrid" if loc.get("hybrid") else None),
        ))
    return out


def recruitee(raw: bytes) -> list[dict]:
    return [posting(
        o.get("title"), o.get("city") or o.get("location"), o.get("country"),
        o.get("remote"), o.get("published_at") or o.get("created_at"),
        o.get("careers_url"), o.get("id"),
        description=o.get("description"),
        department=o.get("department"),
        employment_type=o.get("employment_type_code"),
        workplace_model="remote" if o.get("remote") else ("hybrid" if o.get("hybrid") else None),
    ) for o in feed_items(json.loads(raw), "offers")]


def workable(raw: bytes) -> list[dict]:
    return [posting(
        j.get("title"), j.get("city"), j.get("country"),
        j.get("telecommuting"), j.get("published_on"),
        j.get("url") or j.get("shortlink"), j.get("shortcode"),
        department=j.get("department"),
        employment_type=j.get("employment_type"),
        workplace_model="remote" if j.get("telecommuting") else None,
    ) for j in feed_items(json.loads(raw), "jobs")]


def personio(raw: bytes) -> list[dict]:
    root = ElementTree.fromstring(raw)
    out = []
    if root.tag != "workzag-jobs":
        raise ValueError("Invalid Personio XML")
    for p in root.iter("position"):
        pid = p.findtext("id")
        out.append(posting(p.findtext("name"), p.findtext("office"), None, None,
                           p.findtext("createdAt"), p.findtext("url") or "", pid))
    return out


VARBI_LINK = re.compile(r'href="([^"]*what:job/jobID:(\d+)[^"]*)"[^>]*>([^<]+)<', re.I)
VARBI_SEO_ROW = re.compile(
    r'class="[^"]*position-list-row[^"]*"(.*?)(?=class="[^"]*position-list-row[^"]*"|</section>|</main>|$)',
    re.I | re.S,
)
VARBI_SEO_LINK = re.compile(
    r'href="([^"]*/job/[^"\s]+?-(\d+)\.html(?:\?[^"]*)?)"[^>]*>\s*([^<]+?)\s*<',
    re.I,
)
VARBI_TOWN = re.compile(r'class="[^"]*\btown\b[^"]*"[^>]*>\s*([^<]+?)\s*<', re.I)
VARBI_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def varbi(raw: bytes) -> list[dict]:
    """Parse public static HTML job listings from <slug>.varbi.com/se/ (both SEO /job/...-<id>.html and legacy)."""
    text = raw.decode("utf-8", errors="replace")
    out: list[dict] = []
    seen_ids: set[str] = set()

    # 1. Current Varbi HTML layout (position-list-row with /job/<town>/<slug>-<id>.html)
    for block in VARBI_SEO_ROW.findall(text):
        m = VARBI_SEO_LINK.search(block)
        if not m:
            continue
        href, jid, raw_title = m.group(1), m.group(2), m.group(3)
        title = " ".join(html_lib.unescape(raw_title).split())
        if not title or jid in seen_ids:
            continue
        seen_ids.add(jid)
        tm = VARBI_TOWN.search(block)
        location = " ".join(html_lib.unescape(tm.group(1)).split()) if tm else None
        out.append(posting(title, location, "Sweden", None, None, href, jid))

    # 1b. Direct SEO link fallback if position-list-row wrapper is absent
    if not out:
        for href, jid, raw_title in VARBI_SEO_LINK.findall(text):
            title = " ".join(html_lib.unescape(raw_title).split())
            if not title or jid in seen_ids:
                continue
            seen_ids.add(jid)
            out.append(posting(title, None, "Sweden", None, None, href, jid))

    # 2. Legacy Varbi layout (what:job/jobID:<id>)
    if not out:
        grouped: dict[str, dict] = {}
        for href, jid, label in VARBI_LINK.findall(text):
            clean = " ".join(html_lib.unescape(label).split())
            if not clean:
                continue
            entry = grouped.setdefault(jid, {"url": href, "cells": []})
            if clean not in entry["cells"]:
                entry["cells"].append(clean)
        for jid, info in grouped.items():
            cells = info["cells"]
            title = cells[0] if cells else ""
            if not title:
                continue
            location = next((c for c in cells[1:] if not VARBI_DATE.match(c)), None)
            out.append(posting(title, location, "Sweden", None, None, info["url"], jid))
    return out


def jobylon(raw: bytes) -> list[dict]:
    return ats_adapters.parse_jobylon(raw, posting)


def breezy(raw: bytes) -> list[dict]:
    return ats_adapters.parse_breezy(raw, posting)


def pinpoint(raw: bytes) -> list[dict]:
    return ats_adapters.parse_pinpoint(raw, posting)


def bamboohr(raw: bytes, slug: str = "") -> list[dict]:
    return ats_adapters.parse_bamboohr(raw, slug, posting)


FEEDS = {
    "teamtailor": ("https://{slug}.teamtailor.com/jobs.rss", teamtailor),
    "teamtailor_custom": ("https://{slug}/jobs.rss", teamtailor),
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true", greenhouse),
    "lever": ("https://api.lever.co/v0/postings/{slug}?mode=json", lever),
    "lever_eu": ("https://api.eu.lever.co/v0/postings/{slug}?mode=json", lever),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true", ashby),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings?country=se&limit=100",
                        smartrecruiters),
    "recruitee": ("https://{slug}.recruitee.com/api/offers/", recruitee),
    "workable": ("https://apply.workable.com/api/v1/widget/accounts/{slug}", workable),
    "personio": ("https://{slug}.jobs.personio.de/xml?language=en", personio),
    "varbi": ("https://{slug}.varbi.com/se/", varbi),
    "jobylon": ("https://developer.jobylon.com/feeds/{slug}/?format=json", jobylon),
    "breezy": ("https://{slug}.breezy.hr/json", breezy),
    "pinpoint": ("https://{slug}.pinpointhq.com/postings.json", pinpoint),
    "bamboohr": ("https://{slug}.bamboohr.com/careers/list", bamboohr),
    "workday": ("workday://{slug}", None),
    "jsonld_career_page": ("jsonld://{slug}", None),
    "rss_career_feed": ("rss://{slug}", None),
    "sitemap_job_list": ("sitemap://{slug}", None),
}
SR_MAX_PAGES = 10
TEAMTAILOR_PAGE_SIZE = 100
TEAMTAILOR_MAX_PAGES = 10


def _get_with_retry(http, url: str, *, etag: str | None = None, last_modified: str | None = None):
    current = validate_public_url(url, resolve_dns=False)
    headers: dict[str, str] = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    def _fetch(target: str):
        base_kw = {"timeout": 10, **({"headers": headers} if headers else {})}
        hop_url = target
        for _ in range(4):
            try:
                resp = http.get(hop_url, allow_redirects=False, **base_kw)
            except TypeError:
                resp = http.get(hop_url, **base_kw)
            loc = (getattr(resp, "headers", None) or {}).get("Location") or (getattr(resp, "headers", None) or {}).get("location")
            if getattr(resp, "status_code", None) in (301, 302, 303, 307, 308) and loc:
                hop_url = validate_public_url(urljoin(hop_url, loc), resolve_dns=False)
                continue
            return resp
        raise ValueError(f"Too many redirects for {target}")

    response = _fetch(current)
    code = getattr(response, "status_code", None)
    if code == 429:
        wait = ats_adapters._retry_after_seconds(getattr(response, "headers", None), default=2.0, cap=5.0)
        time.sleep(wait)
        response = _fetch(current)
    elif code in (502, 503, 504):
        time.sleep(1.5)
        response = _fetch(current)
    if response.status_code == 304 and headers:
        return response
    response.raise_for_status()
    if response.status_code != 200:
        raise ValueError(f"Unexpected board HTTP {response.status_code}")
    return response


def _resp_cache_headers(response) -> tuple[str | None, str | None]:
    hdrs = getattr(response, "headers", None) or {}
    etag = hdrs.get("ETag") or hdrs.get("etag")
    lm = hdrs.get("Last-Modified") or hdrs.get("last-modified")
    return etag, lm


def _is_valid_empty_varbi(raw: bytes) -> bool:
    """Confirm a 0-job Varbi 200 OK page is genuinely empty, not an unparsed active board or error page."""
    text = raw.decode("utf-8", errors="ignore").lower()
    if "position-list-row" in text or VARBI_SEO_LINK.search(text) or VARBI_LINK.search(text):
        return False
    return "varbi" in text and any(
        tok in text for tok in ("lediga", "vacancies", "inga lediga", "inga tjänster", "mynetwork", "recruit")
    )


def _board_completeness(system: str, positions_count: int, truncated: bool) -> str:
    if truncated:
        if system in ("teamtailor", "teamtailor_custom") and positions_count == TEAMTAILOR_PAGE_SIZE:
            return "likely_truncated"
        return "partial"
    if system in ("varbi", "jsonld_career_page", "rss_career_feed", "sitemap_job_list"):
        return "unknown"
    return "complete"


def _completeness_evidence(system: str, positions_count: int, truncated: bool, comp: str) -> str:
    if comp == "failed":
        return "incomplete_response"
    if comp == "likely_truncated":
        return "repeated_page"
    if comp == "partial":
        return "response_limit_reached"
    if comp == "unknown":
        if system == "varbi" and positions_count == 0:
            return "explicit_empty_inventory"
        return "reference_unavailable"
    if positions_count == 0:
        return "explicit_empty_inventory"
    if system in ("workday", "smartrecruiters", "greenhouse"):
        return "provider_reported_total"
    return "pagination_exhausted"


def classify_board_error(error: Exception) -> str:
    """Classify any ATS fetch/parse exception into a concise 16-label safe error taxonomy."""
    import json as _json
    import socket
    import ssl
    from xml.etree import ElementTree as _ET
    import requests as _req

    msg = str(error or "")
    low = msg.lower()
    if isinstance(error, ats_adapters.RateLimitCooldownError):
        return "rate_limited"
    if isinstance(error, RobotsDisallowed):
        return "access_restricted"
    resp = getattr(error, "response", None)
    code = getattr(resp, "status_code", None)
    if "suspected transient empty" in low:
        return "transient_empty_guard"
    if "suspected partial ats drop" in low:
        return "partial_drop_guard"
    if code == 429:
        return "rate_limited"
    if code in (401, 403):
        return "access_restricted"
    if code in (404, 410) or "invalid workday board slug" in low:
        return "invalid_tenant"
    if isinstance(code, int) and 500 <= code < 600:
        return "server_5xx"
    if isinstance(error, _req.TooManyRedirects) or "too many redirects" in low:
        return "redirect_error"
    if "byte limit" in low:
        return "oversized_response"
    if isinstance(error, (_req.exceptions.SSLError, ssl.SSLError)) or "ssl" in low or "certificate" in low:
        return "tls_error"
    if isinstance(error, _req.exceptions.ConnectTimeout):
        return "connect_timeout"
    if isinstance(error, (_req.exceptions.ReadTimeout, TimeoutError, socket.timeout)):
        return "read_timeout"
    if isinstance(error, socket.gaierror) or any(
        tok in low for tok in ("nameresolutionerror", "could not resolve host", "name or service not known", "getaddrinfo")
    ):
        return "dns_error"
    if isinstance(error, _json.JSONDecodeError):
        doc_snip = (getattr(error, "doc", "") or "")[:64].lstrip().lower()
        if doc_snip.startswith(("<html", "<!doctype")):
            return "unexpected_html"
        return "invalid_json"
    if isinstance(error, _ET.ParseError):
        return "invalid_xml"
    if any(tok in low for tok in ("invalid teamtailor rss", "invalid personio xml", "invalid jobylon xml", "invalid rss/atom xml")):
        return "invalid_xml"
    if isinstance(error, KeyError) or any(
        tok in low
        for tok in (
            "expected ats listing array",
            "missing workday external path",
            "invalid workday total",
            "invalid smartrecruiters",
            "incomplete ats feed",
            "ats feed count mismatch",
            "invalid ats positions",
            "unverifiable ats listings",
            "no verifiable jobposting list",
            "single-job detail page",
        )
    ):
        return "missing_field"
    if isinstance(error, _req.RequestException):
        return "connect_timeout"
    return "missing_field"


def interleave_boards(selected: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Round-robin boards across provider/cluster buckets so Workday clusters are never burst back-to-back."""
    buckets: dict[str, list[tuple[str, str]]] = {}
    for item in selected:
        system, slug = item
        if system == "workday":
            try:
                host, _t, _s = ats_adapters.parse_workday_slug(slug)
                bkey = ats_adapters.ProviderRequestManager.bucket_for("workday", f"https://{host}/")
            except ValueError:
                bkey = "workday:default"
        else:
            bkey = system
        buckets.setdefault(bkey, []).append(item)
    ordered_keys = list(buckets.keys())
    out: list[tuple[str, str]] = []
    idx = 0
    while True:
        added = False
        for k in ordered_keys:
            lst = buckets[k]
            if idx < len(lst):
                out.append(lst[idx])
                added = True
        if not added:
            break
        idx += 1
    return out


def _canonical_discovery_method(sources: list[str] | tuple[str, ...], disc_method: str | None = None) -> str:
    """Map raw board sources / discovery method to the canonical attribution taxonomy."""
    dm = (disc_method or "").strip().lower()
    if dm in ("homepage_html", "homepage_link", "career_path_fallback", "sitemap", "jsonld_career_page", "employer_website_career_probe"):
        return "employer_website_career_probe"
    if dm in ("slug_probe", "slug_probe_fallback"):
        return "slug_probe_fallback"
    if dm in ("web_discovery", "tavily_web_discovery"):
        return "tavily_web_discovery"
    if dm in ("offline_ad_url", "existing_ad_evidence"):
        return "existing_ad_evidence"
    srcs = set(sources or ())
    if srcs & {"hand", "store", "job_links", "jsearch", "job_links_all"}:
        return "existing_ad_evidence"
    if "discovered" in srcs or "employer_discovery" in srcs:
        return "employer_website_career_probe"
    if "web_discovery" in srcs:
        return "tavily_web_discovery"
    return "legacy_pre_ledger"


def _valid_positions(rows) -> bool:
    return isinstance(rows, list) and all(
        isinstance(row, dict) and isinstance(row.get("title"), str) and row["title"].strip()
        and isinstance(row.get("url"), str) and row["url"].strip()
        for row in rows
    )


_ACTIVE_REQ_MGR: ats_adapters.ProviderRequestManager | None = None
_ROBOTS: dict = {}  # robots.txt per host, for one run


class RobotsDisallowed(ValueError):
    """The provider's robots.txt closes the feed to us, or could not be read."""


def feed_open(http, url: str, *, resolve_dns: bool = True) -> bool:
    """Whether robots.txt lets us read the feed. Unlike robots_allowed, a robots.txt that cannot be read closes
    it: these hosts are known to have a rule. Only a missing file means no rule."""
    origin = "/".join(url.split("/")[:3])
    if origin not in _ROBOTS:
        try:
            answer = safe_get(http, f"{origin}/robots.txt", timeout=8, resolve_dns=resolve_dns)
            rules = RobotFileParser()
            rules.parse(answer.text.splitlines() if answer.status_code == 200 else [])
            _ROBOTS[origin] = rules if answer.status_code in (200, 404, 410) else None
        except Exception:
            _ROBOTS[origin] = None
    rules = _ROBOTS[origin]
    return rules is not None and rules.can_fetch("*", url)


def read_board_conditional(
    http,
    system: str,
    slug: str,
    *,
    prev_state: dict | None = None,
    resolve_dns: bool = True,
    req_mgr: ats_adapters.ProviderRequestManager | None = None,
) -> tuple[list[dict], bool, bool, str | None, str | None]:
    """Conditional board read -> (positions, truncated, not_modified, etag, last_modified).

    Sends If-None-Match / If-Modified-Since when cached headers exist; on HTTP 304 Not Modified,
    reuses prev_state['positions'] without reparsing the feed.
    """
    prev = prev_state or {}
    # A first-page validator cannot vouch for later pages.
    tt_multi = system in ("teamtailor", "teamtailor_custom") and len(prev.get("positions") or ()) >= TEAMTAILOR_PAGE_SIZE
    if (system == "smartrecruiters" or tt_multi or prev.get("verified") is not True or not prev.get("last_complete_at")
            or prev.get("gone") or not _valid_positions(prev.get("positions"))):
        prev = {}
    safe_slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", slug)[:120]
    # The name tells the raw contract what to expect: it refuses a web page in a .json file.
    suffix = "html" if system in ("varbi", "jsonld_career_page") else "json"
    relative = f"raw/{system}/{safe_slug}.{suffix}"
    if system == "workday":
        host, tenant, site = ats_adapters.parse_workday_slug(slug)
        url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        try:
            found, truncated, first_raw = ats_adapters.fetch_workday(http, slug, posting, req_mgr=req_mgr or _ACTIVE_REQ_MGR)
        except Exception as error:
            rawstore.record_error(SOURCE, relative, url, error)
            raise
        rawstore.store(SOURCE, relative, first_raw, url=url)
        return found, truncated, False, None, None
    if system == "jsonld_career_page":
        page_url = unquote(slug)
        try:
            response = safe_get(http, page_url, timeout=10, resolve_dns=resolve_dns)
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Incomplete career page")
            found = ats_adapters.parse_jsonld_career_page(response.content, posting, page_url=page_url)
            if not found or not _valid_positions(found):
                raise ValueError("No verifiable JobPosting list")
        except Exception as error:
            rawstore.record_error(SOURCE, relative, page_url, error)
            raise
        rawstore.store(SOURCE, relative, response.content, url=page_url, served=getattr(response, "headers", None))
        etag, lm = _resp_cache_headers(response)
        return found, False, False, etag, lm
    if system == "rss_career_feed":
        feed_url = unquote(slug)
        try:
            response = safe_get(http, feed_url, timeout=10, resolve_dns=resolve_dns)
            response.raise_for_status()
            if response.status_code != 200:
                raise ValueError("Incomplete career feed")
            found = ats_adapters.parse_rss_or_atom_career_feed(response.content, posting, page_url=feed_url)
            if not _valid_positions(found):
                raise ValueError("Unverifiable ATS listings")
        except Exception as error:
            rawstore.record_error(SOURCE, relative, feed_url, error)
            raise
        rawstore.store(SOURCE, relative, response.content, url=feed_url, served=getattr(response, "headers", None))
        etag, lm = _resp_cache_headers(response)
        return found, False, False, etag, lm
    if system == "sitemap_job_list":
        sm_url = unquote(slug)
        try:
            found, truncated, raw_sm = ats_adapters.fetch_sitemap_job_list(
                http, sm_url, posting, safe_get_fn=safe_get, resolve_dns=resolve_dns
            )
            if not found or not _valid_positions(found):
                raise ValueError("No verifiable JobPosting list")
        except Exception as error:
            rawstore.record_error(SOURCE, relative, sm_url, error)
            raise
        rawstore.store(SOURCE, relative, raw_sm, url=sm_url)
        return found, truncated, False, None, None
    if system not in FEEDS or FEEDS[system][1] is None:
        raise ValueError(f"Unsupported ATS provider: {system}")
    template, parse = FEEDS[system]
    url = template.format(slug=slug)
    try:
        if system in ROBOTS_CHECKED and not feed_open(http, url, resolve_dns=resolve_dns):
            raise RobotsDisallowed("robots.txt disallows this feed")
        try:
            response = _get_with_retry(
                http,
                url,
                etag=prev.get("etag"),
                last_modified=prev.get("last_modified"),
            )
        except Exception as first_err:
            # Legacy Lever boards discovered before EU split may be stored as lever/<slug>;
            # retry Lever EU automatically when US returns 404.
            if system == "lever" and getattr(getattr(first_err, "response", None), "status_code", None) == 404:
                url = FEEDS["lever_eu"][0].format(slug=slug)
                response = _get_with_retry(http, url)
            else:
                raise
        if getattr(response, "status_code", None) == 304:
            etag, lm = _resp_cache_headers(response)
            if etag and prev.get("etag") and etag != prev["etag"]:
                raise ValueError("Conflicting board ETag")
            return (
                list(prev.get("positions") or ()),
                False,
                True,
                etag or prev.get("etag"),
                lm or prev.get("last_modified"),
            )
        found = parse(response.content, slug) if system == "bamboohr" else parse(response.content)
        if not _valid_positions(found) or (system == "varbi" and not found and not _is_valid_empty_varbi(response.content)):
            raise ValueError("Unverifiable ATS listings")
    except Exception as error:  # one board's failure is logged and leaves the others
        rawstore.record_error(SOURCE, relative, url, error)
        raise
    rawstore.store(SOURCE, relative, response.content, url=url, served=response.headers)
    etag, lm = _resp_cache_headers(response)
    if system in ("teamtailor", "teamtailor_custom") and len(found) == TEAMTAILOR_PAGE_SIZE:
        seen_keys = {(p.get("requisition_id") or p.get("url")) for p in found}
        truncated = False
        for page in range(1, TEAMTAILOR_MAX_PAGES):
            time.sleep(0.2)
            sep = "&" if "?" in url else "?"
            page_url = f"{url}{sep}offset={page * TEAMTAILOR_PAGE_SIZE}&per_page={TEAMTAILOR_PAGE_SIZE}"
            try:
                page_resp = _get_with_retry(http, page_url)
                batch = parse(page_resp.content)
                if not _valid_positions(batch):
                    truncated = True
                    break
            except Exception:
                truncated = True
                break
            if not batch:
                break
            new_rows = []
            for p in batch:
                pk = p.get("requisition_id") or p.get("url")
                if pk not in seen_keys:
                    seen_keys.add(pk)
                    new_rows.append(p)
            if not new_rows:
                # Host ignored offset= and repeated page 1; treat as likely truncated.
                truncated = True
                break
            found.extend(new_rows)
            if len(batch) < TEAMTAILOR_PAGE_SIZE:
                break
        else:
            # Exhausted TEAMTAILOR_MAX_PAGES with a full final page.
            truncated = True
        return found, truncated, False, None, None
    if system != "smartrecruiters":
        return found, False, False, etag, lm
    total = json.loads(response.content)["totalFound"]
    if type(total) is not int or total < 0:
        raise ValueError("Invalid SmartRecruiters total")
    offset = len(found)
    pages = 1
    truncated = False
    while offset < total and pages < SR_MAX_PAGES:
        page_url = f"{url}&offset={offset}"
        try:
            page_resp = _get_with_retry(http, page_url)
            batch = parse(page_resp.content)
            if not batch or not _valid_positions(batch) or json.loads(page_resp.content)["totalFound"] != total:
                break
            found.extend(batch)
            offset += len(batch)
            pages += 1
        except Exception:
            truncated = True
            break
    truncated = truncated or len(found) != total or len({p["url"] for p in found}) != total
    return found, truncated, False, None, None


def read_board(http, system: str, slug: str) -> tuple[list[dict], bool]:
    """The board's positions and whether the feed held back some (pagination cap or partial page)."""
    found, truncated, _nm, _etag, _lm = read_board_conditional(http, system, slug)
    return found, truncated


def rank(found: dict) -> list[tuple]:
    """Boards tied to an organisation number first, then those more sources name, so a cut by
    --max-boards drops the boards the panel could not use anyway."""
    return sorted(found, key=lambda k: (found[k]["organisation_number"] is None, -len(found[k]["sources"]), k))


ACTIVE_WINDOW_DAYS = 14
INACTIVE_THRESHOLD_DAYS = 60
INACTIVE_POLL_INTERVAL_DAYS = 3


def adaptive_rank(
    found: dict,
    board_state: dict,
    today_date: date,
    *,
    signal_orgs: set[str] | frozenset[str] = frozenset(),
    ted_orgs: set[str] | frozenset[str] = frozenset(),
) -> tuple[list[tuple], list[tuple]]:
    """Prioritize boards adaptively:
    - Tier 0: hiring signals / recent TED awards or active postings within 14d (poll every run).
    - Tier 1: normal / newly discovered boards (poll daily).
    - Throttled: 0 postings for >60d and polled within last 3 days (skip to save CI runtime).
    """
    hot_orgs = set(signal_orgs) | set(ted_orgs)
    to_poll: list[tuple[tuple, tuple]] = []
    throttled: list[tuple] = []

    def _days_since(iso_day: str | None) -> int | None:
        if not iso_day:
            return None
        try:
            return (today_date - date.fromisoformat(iso_day[:10])).days
        except ValueError:
            return None

    for key_tuple in found:
        if key_tuple[0] in UNSUPPORTED_POLL_PROVIDERS:
            throttled.append(key_tuple)
            continue
        info = found[key_tuple]
        bkey = f"{key_tuple[0]}/{key_tuple[1]}"
        st = board_state.get(bkey) or {}
        org = info.get("organisation_number")
        is_hot = bool(org and org in hot_orgs)
        active_age = _days_since(st.get("last_active_at"))
        inactive_age = _days_since(st.get("inactive_since"))
        last_ok_age = _days_since(st.get("last_complete_at"))
        last_checked_age = _days_since(st.get("last_checked_at"))
        consec_fail = int(st.get("consecutive_failures") or 0)

        # Cooldown permanently dead (404/410) or repeatedly failing boards to prevent chronic noise.
        if st.get("gone"):
            if st.get("last_complete_at") is None and consec_fail >= 3:
                throttled.append(key_tuple)
                continue
            if last_checked_age is not None and last_checked_age < GONE_RECHECK_DAYS:
                throttled.append(key_tuple)
                continue
        elif consec_fail >= 3 and last_checked_age is not None:
            cooldown_days = min(14, 2 ** min(consec_fail - 2, 4))
            if last_checked_age < cooldown_days:
                throttled.append(key_tuple)
                continue

        if (not is_hot and inactive_age is not None and inactive_age >= INACTIVE_THRESHOLD_DAYS
                and last_ok_age is not None and last_ok_age < INACTIVE_POLL_INTERVAL_DAYS):
            throttled.append(key_tuple)
            continue

        if is_hot or (active_age is not None and active_age <= ACTIVE_WINDOW_DAYS):
            tier = 0
        else:
            tier = 1
        sort_key = (tier, org is None, -len(info.get("sources") or ()), key_tuple)
        to_poll.append((sort_key, key_tuple))

    to_poll.sort(key=lambda item: item[0])
    return [k for _, k in to_poll], sorted(throttled)


def _priority_orgs(today_date: date) -> tuple[set[str], set[str]]:
    """Read high-priority Tier 0 orgs: strong 60d signal (>=70%), short-horizon spike
    (7d >= 45% or 14d >= 55%), strong contract-job matches, or recent TED awards."""
    from helpers.core import db as warehouse_db
    from helpers.core.config import DATABASE, PUBLIC
    signal_orgs: set[str] = set()
    ted_orgs: set[str] = set()
    sig_path = PUBLIC / "job-assistant" / "signals.json"
    if sig_path.is_file():
        try:
            emps = json.loads(sig_path.read_text(encoding="utf-8")).get("employers") or {}
            for org, v in emps.items():
                if not isinstance(v, dict):
                    continue
                h = v.get("horizons") or {}
                if ((v.get("percent") or 0) >= 70
                        or (h.get("7d") or 0) >= 45
                        or (h.get("14d") or 0) >= 55):
                    signal_orgs.add(org)
        except (OSError, ValueError):
            pass
    if DATABASE.is_file():
        try:
            with warehouse_db.connect(DATABASE) as con:
                for (org,) in con.execute(
                    "select distinct organisation_number from gold.fact_contract_job_match "
                    "where evidence_tier in ('verified_reference', 'strong_inferred')"
                ).fetchall():
                    if org:
                        ted_orgs.add(str(org))
        except Exception:
            pass
    cutoff = (today_date - timedelta(days=30)).isoformat()
    ted_dir = rawstore.RAW / "ted" / "results"
    if ted_dir.is_dir():
        for p in ted_dir.glob("*.json"):
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                if (doc.get("published_date") or "") >= cutoff:
                    for org in (doc.get("organisations") or {}).values():
                        num = history.legal(org.get("company_id"))
                        if num:
                            ted_orgs.add(num)
            except (OSError, ValueError):
                continue
    return signal_orgs, ted_orgs


DETAIL_REQUESTS = 300  # ad pages read per day, over all boards; the backlog of 640 took three days
DETAIL_SECONDS = 420
TEXT_FIELDS = ("description", "text_origin", "contact_redactions")


class DetailReader:
    """Fills in the text of Data/IT ads whose provider lists titles only (ats_adapters.DETAIL_ELEMENTS).

    A text already read is kept while the ad's title and date are the same, so an ad is asked for once.
    robots.txt is obeyed per host, and a provider that refuses is left alone for the rest of the run.
    A page that fails leaves the ad as it was: listed, without a text."""

    def __init__(self, http, *, limit: int = DETAIL_REQUESTS, seconds: float = DETAIL_SECONDS, resolve_dns: bool = True):
        self.http, self.limit, self.resolve_dns = http, limit, resolve_dns
        self.deadline = time.monotonic() + seconds
        self.manager = ats_adapters.ProviderRequestManager()
        self.robots: dict = {}
        self.refused: set[str] = set()
        self.stats = dict.fromkeys(("requests", "kept", "recovered", "failed", "no_text", "robots", "left"), 0)

    def fill(self, system: str, positions: list[dict], previous: list[dict]) -> None:
        if system not in ats_adapters.DETAIL_ELEMENTS:
            return
        before = {p.get("url"): p for p in previous if p.get("description")}
        for row in positions:
            if row.get("description") or not row.get("data_it") or row.get("sweden") is False:
                continue
            old = before.get(row["url"])
            if old and (old.get("title"), old.get("published")) == (row["title"], row.get("published")):
                row.update({k: old[k] for k in TEXT_FIELDS if k in old})
                self.stats["kept"] += 1
            elif system in self.refused or self.stats["requests"] >= self.limit or time.monotonic() > self.deadline:
                self.stats["left"] += 1
            else:
                self.stats[self._read(system, row)] += 1

    def _read(self, system: str, row: dict) -> str:
        url = row["url"]
        try:
            if not robots_allowed(self.http, url, self.robots, resolve_dns=self.resolve_dns):
                return "robots"
            self.manager.wait_slot(system, self.manager.bucket_for(system))
            self.stats["requests"] += 1
            response = safe_get(self.http, url, timeout=10, resolve_dns=self.resolve_dns)
            if response.status_code in (401, 403, 429):
                self.refused.add(system)
            if response.status_code != 200:
                return "failed"
            text, redactions = ats_adapters.detail_description(system, response.content)
        except Exception as error:  # one ad's failure leaves the others
            print(f"career boards: ad text not read ({type(error).__name__})", file=sys.stderr, flush=True)
            return "failed"
        if not text:
            return "no_text"
        row.update(description=text, text_origin="ats_board", contact_redactions=redactions)
        return "recovered"


def write_rows(path: Path, rows: list[dict]) -> None:
    from helpers.core.io import write_jsonl_gz
    write_jsonl_gz(path, rows, sort_keys=True, ensure_ascii=False, allow_nan=False, atomic=True)


def _read_rows(path: Path) -> list[dict]:
    if not path.is_file():
        return []
    rows: list[dict] = []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def _load_board_state(folder: Path) -> tuple[Path, dict]:
    state_file = rawstore.RAW / "_state" / "board_state.json"
    legacy_file = folder / "board_state.json"
    if state_file.exists():
        return state_file, json.loads(state_file.read_text(encoding="utf-8"))
    if legacy_file.exists():
        return state_file, json.loads(legacy_file.read_text(encoding="utf-8"))
    return state_file, {}


def run(
    http=None,
    max_boards: int = 3000,
    day: str | None = None,
    max_probes: int = 0,
    max_orgs: int = 0,
    discover_only: bool = False,
) -> dict:
    """Read every found board once for the day using HTTP conditional requests (ETag / If-Modified-Since).
    Supports `--discover-only --max-orgs N` for catch-up organisation sweeps."""
    started = time.monotonic()
    if min(max_boards, max_orgs, max_probes) < 0:
        raise ValueError("ATS budgets must be non-negative")
    day = day or date.today().isoformat()
    today_date = date.fromisoformat(day)
    folder = rawstore.RAW / SOURCE
    # Boards are read once a day, except newly discovered unpolled boards which are appended same-day.
    read_today = all((folder / kind / f"{day}.jsonl.gz").is_file() for kind in ("boards", "positions"))
    http = http or rawstore.session(retries=0)
    ads = load_ads(store_dir() / "ads.json")
    links_rows = latest_links()
    jsearch_rows = searched()
    found = found_boards(ads, links_rows, hand_list(), jsearch_rows)
    for cand in web_candidates():
        key_tuple = (cand["system"], cand["slug"])
        entry = found.setdefault(key_tuple, {
            "organisation_number": history.legal(cand.get("organisation_number")),
            "employer": cand.get("employer"),
            "sources": [],
        })
        if "web_discovery" not in entry["sources"]:
            entry["sources"].append("web_discovery")
    # Also register ATS boards discovered across all-occupation JobAd Links snapshots.
    links_disc = rawstore.RAW / "job_links" / "ats_discovery_latest.json"
    if links_disc.is_file():
        try:
            for b in json.loads(links_disc.read_text(encoding="utf-8")).get("boards") or []:
                if isinstance(b, dict) and b.get("system") and b.get("slug"):
                    key_tuple = (b["system"], b["slug"])
                    entry = found.setdefault(key_tuple, {
                        "organisation_number": None,
                        "employer": b.get("employer"),
                        "sources": [],
                    })
                    if "job_links_all" not in entry["sources"]:
                        entry["sources"].append("job_links_all")
        except (OSError, ValueError):
            pass
    # Also register offline-detected boards from employer_discovery.json for same-run verification.
    emp_disc_path = rawstore.RAW / "_state" / "employer_discovery.json"
    emp_disc_methods: dict[str, str] = {}
    if emp_disc_path.is_file():
        try:
            emp_disc_emps = (json.loads(emp_disc_path.read_text(encoding="utf-8")).get("employers") or {})
            for org_nr, rec in emp_disc_emps.items():
                if not isinstance(rec, dict) or not rec.get("ats_board") or "/" not in str(rec["ats_board"]):
                    continue
                b_sys, b_slug = str(rec["ats_board"]).split("/", 1)
                if b_sys in UNSUPPORTED_POLL_PROVIDERS:
                    continue
                if rec.get("discovery_method"):
                    emp_disc_methods[f"{b_sys}/{b_slug}"] = str(rec["discovery_method"])
                entry = found.setdefault((b_sys, b_slug), {
                    "organisation_number": history.legal(org_nr),
                    "employer": rec.get("name"),
                    "sources": [],
                })
                if not entry.get("organisation_number"):
                    entry["organisation_number"] = history.legal(org_nr)
                if "employer_discovery" not in entry["sources"]:
                    entry["sources"].append("employer_discovery")
        except (OSError, ValueError):
            pass
    state_path, board_state = _load_board_state(folder)
    prior_disc = load_discover_state()
    failed_orgs = {
        info["organisation_number"]
        for (sys_name, sl), info in found.items()
        if info.get("organisation_number") and (board_state.get(f"{sys_name}/{sl}") or {}).get("gone")
    } | {
        num
        for num, entry in prior_disc.items()
        if entry.get("board") and (board_state.get(str(entry["board"])) or {}).get("gone")
    }
    known_orgs = {b["organisation_number"] for b in found.values() if b["organisation_number"]}
    sweep_stats: dict = {}
    if max_orgs > 0:
        org_cands = collect_org_candidates(ads, links_rows, jsearch_rows)
        disc_state = sweep_organisations(
            org_cands,
            known_orgs,
            today_date,
            max_orgs=max_orgs,
            max_probes=max_probes,
            failed_orgs=failed_orgs,
            http=http,
        )
        sweep_stats = last_sweep_stats()
    elif max_probes:
        names = {}
        for ad in ads.values():
            number = history.legal(ad.get("organisation_number"))
            if number and not ad.get("removed_at") and ad.get("employer"):
                names.setdefault(number, ad["employer"])
        disc_state = discover(names, known_orgs, today_date, max_probes, http=http)
    else:
        disc_state = load_discover_state()
    if discover_only or (read_today and (max_orgs > 0 or max_probes > 0)):
        found_count = sum(1 for e in disc_state.values() if e.get("board"))
        result = {"day": day, "orgs_tracked": len(disc_state), "boards_discovered": found_count, **sweep_stats}
        return {**result, "discover_only": True} if discover_only else {**result, "skipped": "already read today"}
    if not max_boards:
        return {"day": day, "skipped": "polling disabled"}
    for number, entry in disc_state.items():
        if entry.get("board"):
            system, slug = entry["board"].split("/", 1)
            existing = found.get((system, slug))
            if existing is None:
                found[(system, slug)] = {
                    "organisation_number": number,
                    "employer": entry.get("name"),
                    "sources": ["discovered"],
                }
            else:
                if not existing.get("organisation_number"):
                    existing["organisation_number"] = number
                if "discovered" not in existing["sources"]:
                    existing["sources"].append("discovered")
    existing_boards: list[dict] = []
    existing_positions: list[dict] = []
    already_polled: set[str] = set()
    if read_today:
        existing_boards = _read_rows(folder / "boards" / f"{day}.jsonl.gz")
        existing_positions = _read_rows(folder / "positions" / f"{day}.jsonl.gz")
        already_polled = {str(r.get("board")) for r in existing_boards if r.get("board")}
    signal_orgs, ted_orgs = _priority_orgs(today_date)
    order, _ = adaptive_rank(found, board_state, today_date, signal_orgs=signal_orgs, ted_orgs=ted_orgs)
    if read_today:
        order = [k for k in order if f"{k[0]}/{k[1]}" not in already_polled]
        if not order:
            return {"day": day, "skipped": "already read today"}
    if not order:
        return {"day": day, "skipped": "no boards due"}
    boards, positions = [], []
    carried = 0
    not_modified_count = 0
    # Keep partial progress separate from the published daily snapshot. Check older boards
    # first within the selected set so late runs can continue across midnight.
    global _ACTIVE_REQ_MGR
    selected = order[:max_boards]
    selected.sort(key=lambda k: board_state.get("/".join(k), {}).get("last_checked_at") or "")
    selected = interleave_boards(selected)
    _ACTIVE_REQ_MGR = ats_adapters.ProviderRequestManager()
    step_env = os.environ.get("PORTFOLIO_STEP_TIMEOUT_SECONDS")
    poll_budget = max(120, int(step_env.strip()) - 90) if (step_env and step_env.strip().isdigit()) else 2400
    saved = started
    details = DetailReader(http)
    for system, slug in selected:
        now = time.monotonic()
        if now - saved >= 90 or now - started >= poll_budget:
            write_atomic(state_path, board_state)
            saved = now
            if now - started >= poll_budget:
                raise TimeoutError(f"ATS polling paused after {len(boards)} boards")

        info, key = found[(system, slug)], f"{system}/{slug}"
        prev_state = board_state.get(key) or {}
        row = {"day": day, "board": key, "system": system, "slug": slug,
               "last_complete_at": prev_state.get("last_complete_at"), **info}
        try:
            if prev_state.get("last_checked_at") == day and prev_state.get("pending_error"):
                row["truncated"] = prev_state.get("pending_truncated")
                raise ValueError("Previously failed during this poll")
            if prev_state.get("pending_success") and prev_state.get("last_complete_at") == day:
                found_positions = prev_state["positions"]
                truncated = bool(prev_state.get("pending_truncated"))
                not_mod = prev_state.get("not_modified", False)
                etag, lm = prev_state.get("etag"), prev_state.get("last_modified")
            else:
                found_positions, truncated, not_mod, etag, lm = read_board_conditional(
                    http, system, slug, prev_state=prev_state,
                )
            allow_partial_systems = ("teamtailor", "teamtailor_custom", "sitemap_job_list")
            if truncated and not (system in allow_partial_systems and len(found_positions) > 0):
                row["truncated"] = True
                raise ValueError("Truncated ATS feed")
            if not _valid_positions(found_positions):
                raise ValueError("Invalid ATS positions")
            details.fill(system, found_positions, prev_state.get("positions") or [])
            # Guard against transient empty 200 OK responses wiping active boards (>=5 jobs)
            # and sudden >=75% partial drops on larger boards (>=10 jobs).
            prev_pos_count = len(prev_state.get("positions") or [])
            if not found_positions and prev_pos_count >= 5 and not prev_state.get("suspected_empty"):
                prev_state = {**prev_state, "suspected_empty": True}
                raise ValueError("Suspected transient empty ATS feed")
            if found_positions and prev_pos_count >= 10 and len(found_positions) < prev_pos_count * 0.25 and not prev_state.get("suspected_drop"):
                prev_state = {**prev_state, "suspected_drop": True}
                raise ValueError("Suspected partial ATS drop")
            if not_mod:
                not_modified_count += 1
            row["last_complete_at"] = day
            has_jobs = len(found_positions) > 0
            comp_label = _board_completeness(system, len(found_positions), truncated)
            comp_ev = (
                prev_state.get("completeness_evidence")
                if (not_mod and prev_state.get("completeness_evidence"))
                else _completeness_evidence(system, len(found_positions), truncated, comp_label)
            )
            disc_entry_method = emp_disc_methods.get(key)
            current_method = _canonical_discovery_method(info.get("sources") or [], disc_entry_method)
            first_method = prev_state.get("first_discovery_method") or current_method
            first_at = prev_state.get("first_discovered_at") or prev_state.get("last_complete_at") or day
            corrob = list(dict.fromkeys([*(prev_state.get("corroborating_methods") or []), first_method, current_method]))
            board_state[key] = {
                "last_complete_at": day,
                "last_checked_at": day,
                "last_active_at": day if has_jobs else prev_state.get("last_active_at"),
                "inactive_since": None if has_jobs else (prev_state.get("inactive_since") or day),
                "etag": etag,
                "last_modified": lm,
                "gone": False,
                "consecutive_failures": 0,
                "last_error_status": None,
                "error_category": None,
                "verified": True,
                "health_state": "active" if has_jobs else "valid_empty",
                "completeness": comp_label,
                "completeness_evidence": comp_ev,
                "suspected_empty": False,
                "suspected_drop": False,
                "not_modified": not_mod,
                "pending_success": True,
                "pending_truncated": truncated,
                "first_discovered_at": first_at,
                "first_discovery_method": first_method,
                "corroborating_methods": corrob,
                "positions": found_positions,
            }
            row.update(
                status="ok",
                positions=len(found_positions),
                truncated=truncated,
                not_modified=not_mod,
                completeness=comp_label,
                completeness_evidence=comp_ev,
            )
            positions += [{"day": day, "board": key, "organisation_number": info["organisation_number"], **p}
                          for p in found_positions]
        except Exception as error:
            status_code = getattr(getattr(error, "response", None), "status_code", None)
            err = prev_state.get("pending_error") if prev_state.get("last_checked_at") == day else None
            err_cat = (
                prev_state.get("pending_error_category")
                if prev_state.get("last_checked_at") == day and prev_state.get("pending_error_category")
                else classify_board_error(error)
            )
            fail_comp = _board_completeness(system, 0, True) if row.get("truncated") else "failed"
            fail_ev = _completeness_evidence(system, 0, bool(row.get("truncated")), fail_comp)
            row.update(
                status="failed",
                positions=None,
                truncated=row.get("truncated"),
                completeness=fail_comp,
                completeness_evidence=fail_ev,
                error=err or type(error).__name__,
                error_category=err_cat,
            )
            is_gone = status_code in (404, 410) or prev_state.get("gone", False)
            if is_gone:
                h_state = "gone"
            elif status_code == 429 or err_cat == "rate_limited":
                h_state = "rate_limited"
            elif status_code in (401, 403) or err_cat == "access_restricted":
                h_state = "access_restricted"
            else:
                h_state = "failed"
            disc_entry_method = emp_disc_methods.get(key)
            current_method = _canonical_discovery_method(info.get("sources") or [], disc_entry_method)
            first_method = prev_state.get("first_discovery_method") or current_method
            first_at = prev_state.get("first_discovered_at") or prev_state.get("last_complete_at") or day
            corrob = list(dict.fromkeys([*(prev_state.get("corroborating_methods") or []), first_method, current_method]))
            board_state[key] = {
                **prev_state, "last_checked_at": day, "pending_error": row["error"],
                "pending_error_category": err_cat,
                "pending_truncated": row["truncated"],
                "gone": is_gone,
                "health_state": h_state,
                "error_category": err_cat,
                "completeness": fail_comp,
                "completeness_evidence": fail_ev,
                "first_discovered_at": first_at,
                "first_discovery_method": first_method,
                "corroborating_methods": corrob,
                "consecutive_failures": int(prev_state.get("consecutive_failures") or 0) + 1,
                "last_error_status": status_code,
            }
            last_ok = prev_state.get("last_complete_at")
            prev_pos = prev_state.get("positions") or []
            if not is_gone and last_ok and prev_pos and _valid_positions(prev_pos):
                try:
                    age = (today_date - date.fromisoformat(last_ok)).days
                except ValueError:
                    age = 999
                if 0 <= age <= CARRY_FORWARD_DAYS:
                    carried += len(prev_pos)
                    positions += [{"day": day, "board": key, "organisation_number": info["organisation_number"],
                                   "carried_forward": True, **p} for p in prev_pos]
        boards.append(row)
    _ACTIVE_REQ_MGR = None
    ok = sum(1 for b in boards if b["status"] == "ok")
    # Only interrupted polls reuse same-day attempts. Retry every board after an outage.
    for state in board_state.values():
        state.pop("pending_success", None)
        state.pop("pending_error", None)
        state.pop("pending_error_category", None)
        state.pop("pending_truncated", None)
    write_atomic(state_path, board_state)
    if not existing_boards:
        if not ok:
            raise RuntimeError(f"no career board answered ({len(boards)} tried)")
        if len(boards) >= 10 and ok * 2 < len(boards):
            raise RuntimeError(f"partial ATS outage: only {ok} of {len(boards)} career boards answered")
    merged_boards = existing_boards + boards
    merged_positions = existing_positions + positions
    merged_ok = sum(1 for b in merged_boards if b.get("status") == "ok")
    merged_not_mod = sum(1 for b in merged_boards if b.get("not_modified"))
    merged_carried = sum(1 for p in merged_positions if p.get("carried_forward"))
    write_atomic(folder / "board_state.json", board_state)
    write_rows(folder / "boards" / f"{day}.jsonl.gz", merged_boards)
    write_rows(folder / "positions" / f"{day}.jsonl.gz", merged_positions)
    result = {
        "day": day,
        "boards": len(merged_boards),
        "failed": len(merged_boards) - merged_ok,
        "not_modified": merged_not_mod,
        "cut": max(0, len(order) - max_boards),
        "positions": len(merged_positions),
    }
    if existing_boards:
        result["new_boards_polled"] = len(boards)
    if closed := sum(b.get("error") == "RobotsDisallowed" for b in merged_boards):
        result["robots_closed"] = closed
    if merged_carried:
        result["carried_forward"] = merged_carried
    if details.stats["requests"] or details.stats["kept"]:
        result["ad_texts"] = details.stats
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-boards", type=int, default=3000)
    ap.add_argument("--max-probes", type=int, help="fallback slug probes per sweep (default 150)")
    ap.add_argument("--max-orgs", type=int, default=DEFAULT_MAX_ORGS, help="max organisations per discovery sweep")
    ap.add_argument("--discover-only", action="store_true", help="run organisation ATS discovery sweep without polling boards")
    args = ap.parse_args()
    source = "ats_discovery" if args.discover_only else "ats_boards"
    status_path = rawstore.RAW / SOURCE / ("discovery_status.json" if args.discover_only else "status.json")
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    run_id = ingest_run.new_run_id()
    started = ingest_run.utc_now()
    cp_before = (ingest_run.get_checkpoint(source) or {}).get("checkpoint_value")
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        found = run(
            max_boards=args.max_boards,
            max_probes=args.max_probes if args.max_probes is not None else (150 if args.max_orgs else 0),
            max_orgs=args.max_orgs,
            discover_only=args.discover_only,
        )
    except Exception as error:  # an optional source: record, keep earlier days, do not stop the subject
        ingest_run.record_error(status_path, error, stamp=stamp)
        ingest_run.record_checkpoint_failure(source, checkpoint_type="last_successful_run", last_run_id=run_id, status="degraded")
        ingest_run.record_source_run(
            run_id=run_id, source_id=source, started_at=started, outcome="degraded",
            cursor_before=cp_before, cursor_after=cp_before,
            error_code=type(error).__name__, error_message=str(error),
        )
        print(f"career boards failed: {type(error).__name__}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    if "skipped" not in found:
        merged_status = {**status, "last_ok": stamp, **found}
        if "new_boards_polled" not in found:
            merged_status.pop("new_boards_polled", None)
        write_atomic(status_path, merged_status)
        # A board that robots.txt closes is left alone on purpose; it is no sign of a sick source.
        failed_cnt = int(found.get("failed") or 0) - int(found.get("robots_closed") or 0)
        boards_cnt = int(found.get("boards") or 0)
        degraded_boards = failed_cnt > max(3, int(boards_cnt * 0.05))
        ingest_run.commit_checkpoint(
            source, checkpoint_type="last_successful_run",
            checkpoint_value=found.get("day"), last_run_id=run_id,
            status="degraded" if degraded_boards else "ok",
        )
        ingest_run.record_source_run(
            run_id=run_id, source_id=source, started_at=started,
            outcome="partial_success" if found.get("failed") else "succeeded",
            records_fetched=found.get("positions", 0),
            cursor_before=cp_before, cursor_after=found.get("day"),
        )
    else:
        skip_map = {
            "already read today": "already_polled_today",
            "no boards due": "no_boards_due",
            "polling disabled": "polling_disabled",
        }
        ingest_run.record_source_run(
            run_id=run_id, source_id=source, started_at=started, outcome="skipped_cached",
            cursor_before=cp_before, cursor_after=cp_before,
            cache_reason=skip_map.get(str(found.get("skipped") or ""), "already_polled_today"),
        )
    print(f"career boards: {found}", flush=True)


if __name__ == "__main__":
    main()
