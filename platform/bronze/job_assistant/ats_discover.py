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

import json
import re
import time
import unicodedata
from datetime import date, timedelta
from xml.etree import ElementTree

import requests

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

PAUSE = 0.2  # seconds between probes
RETRY = 30  # days before an employer without a found board is tried again
LEGAL = re.compile(r"\b(ab|publ|aktiebolag|sverige|sweden|svenska|scandinavia|nordic|group|holding|"
                   r"i|och|&|ltd|as|oy|gmbh|inc)\b")
PROBES = {
    "teamtailor": "https://{slug}.teamtailor.com/jobs.rss",
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{slug}",
    "recruitee": "https://{slug}.recruitee.com/api/offers/",
}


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
