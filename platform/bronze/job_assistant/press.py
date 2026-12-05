"""Private-sector deal and expansion signals from public consultancy RSS/Atom pressrooms.

    python platform/bronze/job_assistant/press.py

Reads curated RSS/Atom feeds in press_feeds.csv (keyed by Luhn-validated Swedish organisation
number), filters for dated customer deals, expansions, renewals, and data/AI delivery announcements,
deduplicates republished items across feeds, and stores raw/job_assistant/press_deals.json with the
exact supporting quote, technologies, and inferred role profiles.
"""
from __future__ import annotations

import csv
import hashlib
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from email.utils import parsedate_to_datetime
from pathlib import Path

from bronze.job_assistant.ads import store_dir, write_atomic
from helpers.job_roles import contract_roles
from helpers.job_skills import find_skills
from helpers.storage import ingest_run, rawstore

FEEDS = Path(__file__).with_name("press_feeds.csv")

DEAL_CUE = re.compile(
    r"\b(?:tecknat\s+avtal|nytt\s+avtal|valt\s+som\s+leverantör|vunnit\s+uppdrag|ingått\s+avtal|"
    r"utökar\s+samarbetet|förlänger\s+avtal|nytt\s+uppdrag|strategiskt\s+avtal|ramavtal|"
    r"signed\s+(?:a\s+)?(?:new\s+)?(?:agreement|contract|deal)|selected\s+as\s+(?:partner|supplier)|"
    r"awarded\s+(?:a\s+)?contract|expands?\s+partnership)\b",
    re.I,
)
TECH_CUE = re.compile(
    r"\b(?:dataplattform|data\s*platform|datalager|data\s*warehouse|power\s*bi|analytics|business\s+intelligence|"
    r"databricks|snowflake|fabric|azure|aws|gcp|molnplattform|cloud|ai-?plattform|maskininlärning|"
    r"machine\s+learning|integration|systemutveckling|digitalisering|it-?tjänst\w*)\b",
    re.I,
)
EVENT_KINDS = (
    ("renewal", re.compile(r"\b(?:förlänger|förnyar|renews?|extension)\b", re.I)),
    ("expansion", re.compile(r"\b(?:utökar|skalar\s+upp|ny\s+fas|utrullning|expands?|rollout)\b", re.I)),
    ("case_study", re.compile(r"\b(?:kundcase|case\s+study|har\s+lanserat|lanserade)\b", re.I)),
    ("new_deal", DEAL_CUE),
)


def strip_html(text: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", text or "").split())


def parse_date(raw: str | None) -> str | None:
    if not raw:
        return None
    raw = raw.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}", raw):
        return raw[:10]
    try:
        return parsedate_to_datetime(raw).date().isoformat()
    except (TypeError, ValueError):
        return None


def classify_event(text: str) -> str | None:
    if not (DEAL_CUE.search(text) and TECH_CUE.search(text)):
        return None
    for kind, pattern in EVENT_KINDS:
        if pattern.search(text):
            return kind
    return "new_deal"


def evidence_quote(title: str, summary: str) -> str:
    for sentence in re.split(r"(?<=[.!?])\s+", f"{title}. {summary}"):
        s = sentence.strip()
        if len(s) >= 20 and (DEAL_CUE.search(s) or TECH_CUE.search(s)):
            return s[:220]
    return title[:220]


def parse_feed(xml_bytes: bytes, org_number: str, employer: str, feed_url: str) -> list[dict]:
    """Parse RSS 2.0 or Atom XML bytes into normalised private deal event candidates."""
    root = ET.fromstring(xml_bytes)
    items = root.findall(".//item")
    if not items:
        items = [el for el in root.iter() if el.tag.endswith("}entry") or el.tag == "entry"]
    out = []
    for item in items:
        def get_text(*tags: str) -> str:
            for el in item:
                local = el.tag.rsplit("}", 1)[-1]
                if local in tags:
                    if local == "link" and not (el.text or "").strip() and el.get("href"):
                        return el.get("href", "").strip()
                    if el.text:
                        return el.text.strip()
            return ""

        title = strip_html(get_text("title"))
        summary = strip_html(get_text("description", "summary", "content"))
        link = get_text("link")
        pub = parse_date(get_text("pubDate", "published", "updated"))
        full_text = f"{title}\n{summary}"
        kind = classify_event(full_text)
        if not kind or not title:
            continue
        fingerprint = hashlib.sha256(f"{org_number}:{title.casefold()}".encode()).hexdigest()[:16]
        out.append({
            "event_id": fingerprint,
            "organisation_number": org_number,
            "employer": employer,
            "kind": kind,
            "published": pub,
            "title": title,
            "quote": evidence_quote(title, summary),
            "skills": sorted({s for s, _ in find_skills(full_text)}),
            "roles": contract_roles(full_text),
            "url": link if link.startswith("https://") else None,
            "sources": [feed_url],
        })
    return out


def merge_events(existing: list[dict], incoming: list[dict]) -> list[dict]:
    """Deduplicate events by event_id, merging source lists when republished across feeds."""
    by_id: dict[str, dict] = {e["event_id"]: dict(e) for e in existing if e.get("event_id")}
    for ev in incoming:
        eid = ev["event_id"]
        if eid in by_id:
            merged_sources = sorted(set(by_id[eid].get("sources") or []) | set(ev.get("sources") or []))
            by_id[eid]["sources"] = merged_sources
        else:
            by_id[eid] = ev
    return sorted(by_id.values(), key=lambda e: (e.get("published") or "", e["event_id"]), reverse=True)


def load_feeds(path: Path = FEEDS) -> list[dict[str, str]]:
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def run(http=None, feeds_path: Path = FEEDS) -> dict:
    out_path = store_dir() / "press_deals.json"
    today = date.today().isoformat()
    if ingest_run.already_ran_today(out_path, today=today):
        print("press: already read today", flush=True)
        return ingest_run.read_status(out_path)
    http = http or rawstore.session()
    existing = ingest_run.read_status(out_path).get("events") or []
    incoming, ok, failed = [], 0, []
    for row in load_feeds(feeds_path):
        url = row["feed_url"].strip()
        try:
            resp = http.get(url, timeout=30)
            resp.raise_for_status()
            incoming.extend(parse_feed(resp.content, row["organisation_number"].strip(), row["employer"].strip(), url))
            ok += 1
        except Exception as error:
            failed.append({"employer": row["employer"], "url": url, "error": f"{type(error).__name__}: {str(error)[:120]}"})
    if ok == 0 and failed:
        raise RuntimeError(f"all {len(failed)} press feeds failed")
    merged = merge_events(existing, incoming)
    payload = {
        "schema_version": 1,
        "day": today,
        "updated_at": ingest_run.utc_now(),
        "feeds_ok": ok,
        "feeds_failed": len(failed),
        "events": merged,
    }
    write_atomic(out_path, payload)
    print(f"press: {len(merged)} deal events ({len(incoming)} matched today from {ok} feeds)", flush=True)
    return payload


def main() -> None:
    status_path = store_dir() / "press_status.json"
    try:
        payload = run()
    except Exception as error:
        ingest_run.record_error(status_path, error)
        print(f"press failed, stored events kept: {type(error).__name__}: {error}", file=sys.stderr, flush=True)
        sys.exit(ingest_run.DEGRADED)
    ingest_run.record_ok(status_path, {"events": len(payload.get("events") or []), "feeds_ok": payload.get("feeds_ok", 0)})


if __name__ == "__main__":
    main()
