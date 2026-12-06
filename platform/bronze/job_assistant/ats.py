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

Each feed answer is kept as served under raw/job_ats/<system>/<slug>.json with its provenance line.
Per day, read once (the subject runs hourly):
    raw/job_ats/boards/<day>.jsonl.gz     one row per board: its organisation number, sources,
                                          status (ok or failed), positions and `truncated`
    raw/job_ats/positions/<day>.jsonl.gz  one row per position: title, location, country, remote,
                                          published, url, in Sweden, a Data/IT title
stg_ats_boards and stg_ats_positions read them (fct_org_career_positions). A board that fails is
logged in the manifest and marked failed. When no board answers, the failure goes to
raw/job_ats/status.json and the run exits 3, which the pipeline tolerates.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import html as html_lib
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from xml.etree import ElementTree

from bronze.job_assistant import history  # noqa: E402
from bronze.job_assistant.ads import load_ads, store_dir, write_atomic  # noqa: E402
from bronze.job_assistant.ats_discover import discover  # noqa: E402
from helpers.job_roles import role  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

SOURCE = "job_ats"
DEGRADED = 3  # exit code of a failed run; the pipeline tolerates it
HAND = Path(__file__).with_name("ats_boards.csv")
BOARD = re.compile(
    r"https://(?:(?P<teamtailor>[\w-]+)\.teamtailor\.com"
    r"|(?:boards|job-boards)(?:\.eu)?\.greenhouse\.io/(?:embed/job_board\?for=)?(?P<greenhouse>[\w-]+)"
    r"|jobs(?:\.eu)?\.lever\.co/(?P<lever>[\w-]+)"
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
})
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
SWEDEN = re.compile(r"\b(?:sweden|sverige|se)\b|stockholm|göteborg|gothenburg|malmö|uppsala|linköping|"
                    r"lund|umeå|västerås|örebro|norrköping|jönköping|helsingborg|luleå|karlstad|sundsvall", re.I)


def boards_in(text: str | None) -> tuple[str, str] | None:
    if not text:
        return None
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


def posting(title, location, country, remote, published, url, requisition_id=None) -> dict:
    where = " ".join(filter(None, [location, country]))
    row = {"title": " ".join((title or "").split()), "location": location or None, "country": country or None,
           "remote": remote, "published": (published or "")[:10] or None, "url": url,
           "sweden": bool(SWEDEN.search(where)) if where else None,
           "data_it": role(title or "", "")[0] != "other" or bool(IT_TITLE.search(title or ""))}
    if requisition_id:
        row["requisition_id"] = str(requisition_id)
    return row


def teamtailor(raw: bytes) -> list[dict]:
    root = ElementTree.fromstring(raw)
    out = []
    for item in root.iter("item"):
        place = item.find(f"{TT}locations/{TT}location")
        city = place.findtext(f"{TT}city") if place is not None else None
        country = place.findtext(f"{TT}country") if place is not None else None
        status = item.findtext("remoteStatus")
        out.append(posting(item.findtext("title"), city, country,
                           {"fully": True, "hybrid": False, "onsite": False}.get(status),
                           item.findtext("pubDate") and _rfc822(item.findtext("pubDate")), item.findtext("link"),
                           item.findtext("guid")))
    return out


def _rfc822(text: str) -> str:
    from email.utils import parsedate_to_datetime
    return parsedate_to_datetime(text).date().isoformat()


def greenhouse(raw: bytes) -> list[dict]:
    return [posting(j.get("title"), (j.get("location") or {}).get("name"), None, None,
                    j.get("first_published") or j.get("updated_at"), j.get("absolute_url"), j.get("id"))
            for j in json.loads(raw).get("jobs", [])]


def lever(raw: bytes) -> list[dict]:
    return [posting(j.get("text"), (j.get("categories") or {}).get("location"), j.get("country"),
                    {"remote": True, "hybrid": False, "on-site": False}.get(j.get("workplaceType")),
                    date.fromtimestamp(j["createdAt"] / 1000).isoformat() if j.get("createdAt") else None,
                    j.get("hostedUrl"), j.get("id")) for j in json.loads(raw)]


def ashby(raw: bytes) -> list[dict]:
    return [posting(j.get("title"), j.get("location"),
                    ((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry"),
                    True if j.get("workplaceType") == "Remote" else
                    False if j.get("workplaceType") in ("Hybrid", "OnSite") else j.get("isRemote"),
                    j.get("publishedAt"), j.get("jobUrl"), j.get("id"))
            for j in json.loads(raw).get("jobs", []) if j.get("isListed", True)]


def smartrecruiters(raw: bytes) -> list[dict]:
    return [posting(j.get("name"), (j.get("location") or {}).get("city"), (j.get("location") or {}).get("country"),
                    (j.get("location") or {}).get("remote"), j.get("releasedDate"),
                    f"https://jobs.smartrecruiters.com/{(j.get('company') or {}).get('identifier', '')}/{j.get('id')}",
                    j.get("id"))
            for j in json.loads(raw).get("content", [])]


def recruitee(raw: bytes) -> list[dict]:
    return [posting(o.get("title"), o.get("city") or o.get("location"), o.get("country"),
                    o.get("remote"), o.get("published_at") or o.get("created_at"),
                    o.get("careers_url"), o.get("id"))
            for o in json.loads(raw).get("offers", [])]


def workable(raw: bytes) -> list[dict]:
    return [posting(j.get("title"), j.get("city"), j.get("country"),
                    j.get("telecommuting"), j.get("published_on"),
                    j.get("url") or j.get("shortlink"), j.get("shortcode"))
            for j in json.loads(raw).get("jobs", [])]


def personio(raw: bytes) -> list[dict]:
    root = ElementTree.fromstring(raw)
    out = []
    for p in root.iter("position"):
        pid = p.findtext("id")
        out.append(posting(p.findtext("name"), p.findtext("office"), None, None,
                           p.findtext("createdAt"), p.findtext("url") or "", pid))
    return out


VARBI_LINK = re.compile(r'href="([^"]*what:job/jobID:(\d+)[^"]*)"[^>]*>([^<]+)<', re.I)
VARBI_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def varbi(raw: bytes) -> list[dict]:
    """Parse public static HTML job listings from <slug>.varbi.com/se/."""
    text = raw.decode("utf-8", errors="replace")
    grouped: dict[str, dict] = {}
    for href, jid, label in VARBI_LINK.findall(text):
        clean = " ".join(html_lib.unescape(label).split())
        if not clean:
            continue
        entry = grouped.setdefault(jid, {"url": href, "cells": []})
        if clean not in entry["cells"]:
            entry["cells"].append(clean)
    out = []
    for jid, info in grouped.items():
        cells = info["cells"]
        title = cells[0] if cells else ""
        if not title:
            continue
        location = next((c for c in cells[1:] if not VARBI_DATE.match(c)), None)
        out.append(posting(title, location, "Sweden", None, None, info["url"], jid))
    return out


FEEDS = {
    "teamtailor": ("https://{slug}.teamtailor.com/jobs.rss", teamtailor),
    "teamtailor_custom": ("https://{slug}/jobs.rss", teamtailor),
    "greenhouse": ("https://boards-api.greenhouse.io/v1/boards/{slug}/jobs", greenhouse),
    "lever": ("https://api.lever.co/v0/postings/{slug}?mode=json", lever),
    "ashby": ("https://api.ashbyhq.com/posting-api/job-board/{slug}", ashby),
    "smartrecruiters": ("https://api.smartrecruiters.com/v1/companies/{slug}/postings?country=se&limit=100",
                        smartrecruiters),
    "recruitee": ("https://{slug}.recruitee.com/api/offers/", recruitee),
    "workable": ("https://apply.workable.com/api/v1/widget/accounts/{slug}", workable),
    "personio": ("https://{slug}.jobs.personio.de/xml?language=en", personio),
    "varbi": ("https://{slug}.varbi.com/se/", varbi),
}
SR_MAX_PAGES = 10


def _get_with_retry(http, url: str):
    import time
    response = http.get(url, timeout=60)
    if getattr(response, "status_code", None) == 429:
        wait = min(int(response.headers.get("Retry-After", "2") or "2"), 5)
        time.sleep(wait)
        response = http.get(url, timeout=60)
    response.raise_for_status()
    return response


def read_board(http, system: str, slug: str) -> tuple[list[dict], bool]:
    """The board's positions and whether the feed held back some (pagination cap or partial page)."""
    template, parse = FEEDS[system]
    url = template.format(slug=slug)
    relative = f"{system}/{slug}.json"
    try:
        response = _get_with_retry(http, url)
        found = parse(response.content)
    except Exception as error:  # one board's failure is logged and leaves the others
        rawstore.record_error(SOURCE, relative, url, error)
        raise
    rawstore.store(SOURCE, relative, response.content, url=url, served=response.headers)
    if system != "smartrecruiters":
        return found, False
    total = json.loads(response.content).get("totalFound") or len(found)
    offset = len(found)
    pages = 1
    truncated = False
    while offset < total and pages < SR_MAX_PAGES:
        page_url = f"{url}&offset={offset}"
        try:
            page_resp = _get_with_retry(http, page_url)
            batch = parse(page_resp.content)
            if not batch:
                break
            found.extend(batch)
            offset += len(batch)
            pages += 1
        except Exception:
            truncated = True
            break
    return found, bool(truncated or total > len(found))


def add_discovered(found: dict, ads: dict, today: date, max_probes: int) -> None:
    """Boards found by trying open-ad employers' names (ats_discover.py), as the source "discovered"."""
    names: dict[str, str] = {}
    for ad in ads.values():
        number = history.legal(ad.get("organisation_number"))
        if number and not ad.get("removed_at") and ad.get("employer"):
            names.setdefault(number, ad["employer"])
    known = {b["organisation_number"] for b in found.values() if b["organisation_number"]}
    for number, entry in discover(names, known, today, max_probes).items():
        if entry["board"] and number not in known:
            system, slug = entry["board"].split("/", 1)
            found.setdefault((system, slug), {"organisation_number": number, "employer": entry["name"],
                                              "sources": ["discovered"]})


def rank(found: dict) -> list[tuple]:
    """Boards tied to an organisation number first, then those more sources name, so a cut by
    --max-boards drops the boards the panel could not use anyway."""
    return sorted(found, key=lambda k: (found[k]["organisation_number"] is None, -len(found[k]["sources"]), k))


def write_rows(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(data, mtime=0))
    tmp.replace(path)


def run(http=None, max_boards: int = 800, day: str | None = None, max_probes: int = 0) -> dict:
    """Read every found board once for the day; returns the day's counts. A day already read is
    not read again (the subject runs every hour). Tracks last_complete_at per board and carries
    forward recent complete snapshots on transient fetch failure so open vacancies are not closed."""
    day = day or date.today().isoformat()
    today_date = date.fromisoformat(day)
    folder = rawstore.RAW / SOURCE
    if (folder / "positions" / f"{day}.jsonl.gz").exists():
        return {"day": day, "skipped": "already read today"}
    http = http or rawstore.session()
    ads = load_ads(store_dir() / "ads.json")
    found = found_boards(ads, latest_links(), hand_list(), searched())
    if max_probes:
        add_discovered(found, ads, today_date, max_probes)
    state_path = folder / "board_state.json"
    board_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    order = rank(found)
    boards, positions = [], []
    carried = 0
    for system, slug in order[:max_boards]:
        info, key = found[(system, slug)], f"{system}/{slug}"
        prev_state = board_state.get(key) or {}
        row = {"day": day, "board": key, "system": system, "slug": slug,
               "last_complete_at": prev_state.get("last_complete_at"), **info}
        try:
            found_positions, truncated = read_board(http, system, slug)
            if not truncated:
                row["last_complete_at"] = day
                board_state[key] = {"last_complete_at": day, "positions": found_positions}
            row.update(status="ok", positions=len(found_positions), truncated=truncated)
            positions += [{"day": day, "board": key, "organisation_number": info["organisation_number"], **p}
                          for p in found_positions]
        except Exception as error:
            row.update(status="failed", positions=None, truncated=None, error=f"{type(error).__name__}"[:80])
            last_ok = prev_state.get("last_complete_at")
            prev_pos = prev_state.get("positions") or []
            if last_ok and prev_pos:
                try:
                    age = (today_date - date.fromisoformat(last_ok)).days
                except ValueError:
                    age = 999
                if 0 <= age <= CARRY_FORWARD_DAYS:
                    carried += len(prev_pos)
                    positions += [{"day": day, "board": key, "organisation_number": info["organisation_number"],
                                   "carried_forward": True, **p} for p in prev_pos]
        boards.append(row)
    ok = sum(1 for b in boards if b["status"] == "ok")
    if boards and not ok:
        raise RuntimeError(f"no career board answered ({len(boards)} tried)")
    if len(boards) >= 10 and ok * 2 < len(boards):
        raise RuntimeError(f"partial ATS outage: only {ok} of {len(boards)} career boards answered")
    write_atomic(state_path, board_state)
    write_rows(folder / "boards" / f"{day}.jsonl.gz", boards)
    write_rows(folder / "positions" / f"{day}.jsonl.gz", positions)
    result = {"day": day, "boards": len(boards), "failed": len(boards) - ok, "cut": max(0, len(order) - max_boards),
              "positions": len(positions)}
    if carried:
        result["carried_forward"] = carried
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--max-boards", type=int, default=800)
    ap.add_argument("--max-probes", type=int, default=150, help="name probes for boards no link points at")
    args = ap.parse_args()
    status_path = rawstore.RAW / SOURCE / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        found = run(max_boards=args.max_boards, max_probes=args.max_probes)
    except Exception as error:  # an optional source: record, keep earlier days, do not stop the subject
        write_atomic(status_path, {**status, "last_error": stamp, "error": f"{type(error).__name__}: {str(error)[:300]}"})
        print(f"career boards failed: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    if "skipped" not in found:
        write_atomic(status_path, {**status, "last_ok": stamp, **found})
    print(f"career boards: {found}", flush=True)


if __name__ == "__main__":
    main()
