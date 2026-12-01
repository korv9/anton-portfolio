"""The year of Data/IT ads before the JobStream store, from JobTech's historical archives, so the
feature catalogue and the employer facts (features.py) cover 365 days.

    python platform/job_assistant/history.py              # the archives the last 365 days need
    python platform/job_assistant/history.py --days 400

JobTech publishes a ZIP of JSON lines per finished year and per quarter of the current year
(https://data.arbetsformedlingen.se/annonser/historiska/), months after the period. Per year of the
window this takes the year's file, or its quarters while the year has none. Each archive is
downloaded to warehouse/jobtech/archives (not kept in raw), read once, and its Data/IT ads
published in the window are stored as public rows (ads.project: contact details redacted) in

    raw/job_assistant/history/<archive>.jsonl.gz

with the archive's size and Last-Modified in the manifest line, so an archive is read again only
when JobTech replaces it. Each row carries its `features` (skills.py) and `role` (match.py), tagged
once here: the stored rows are tagged again, without a download, when the vocabulary changes
(`vocabulary` in the manifest line). Archives carry no removal date, so these rows are never open ads.
Between the last archive and the store's first run (2026-10-23) only the ads still open then
exist: JobStream returns an earlier window's removed ads without their text, and no stored stream
answer has one (features.json states the gap).
"""
from __future__ import annotations

import argparse
import gzip
import json
import sys
import zipfile
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingest/jobtech"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import hashlib  # noqa: E402
from ads import IT_FIELD, SOURCE, project  # noqa: E402
from match import role  # noqa: E402
from skills import SKILLS, find_skills  # noqa: E402
from ingest_history import archive_months, download  # noqa: E402
from ingest_market import ARCHIVES, INDEX, first, published_archives, remote_stamp  # noqa: E402
from portfolio.storage import rawstore  # noqa: E402

# Taxonomy and nested values that some archives write as a list of objects.
NESTED = ("occupation_field", "occupation", "employer", "workplace_address", "employment_type",
          "working_hours_type", "application_details", "description", "must_have", "nice_to_have")


VOCABULARY = hashlib.sha256(json.dumps(SKILLS, sort_keys=True).encode()).hexdigest()[:16]


def tag(row: dict) -> dict:
    text = row.get("description") or ""
    return {**row, "features": sorted({s for s, _ in find_skills(f"{row['headline']}\n{text}")}),
            "role": role(row["headline"], text)[0]}


def relative(name: str) -> str:
    return f"history/{name}.jsonl.gz"


def needed(names: list[str], start: date, today: date) -> list[str]:
    """Per year from start to today: the year's archive, else its quarters; only those that reach
    into the window."""
    out = []
    for year in range(start.year, today.year + 1):
        chosen = [str(year)] if str(year) in names else sorted(n for n in names if n.startswith(f"{year}-Q"))
        out += [n for n in chosen if archive_months(n)[-1] + timedelta(days=31) > start]
    return out


def rows(path: Path, start: str) -> tuple[list[dict], int]:
    """(public rows of the Data/IT ads published from start, all ads read)."""
    found, total = {}, 0
    with zipfile.ZipFile(path) as archive:
        for member in archive.namelist():
            with archive.open(member) as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    total += 1
                    ad = json.loads(line)
                    ad.update({k: first(ad[k]) for k in NESTED if isinstance(ad.get(k), list)})
                    published = (ad.get("publication_date") or "")[:10]
                    if ad.get("occupation_field", {}).get("concept_id") == IT_FIELD and published >= start:
                        found[str(ad["id"])] = tag(project(ad, ad["publication_date"]))
    return [found[k] for k in sorted(found)], total


def ingest(name: str, start: str) -> None:
    stamp = remote_stamp(name)
    record = rawstore.verified_record(SOURCE, relative(name))
    body = (record or {}).get("body") or {}
    if body.get("archive") == stamp and body["from"] <= start:
        if body.get("vocabulary") == VOCABULARY:
            print(f"{name}: unchanged since {stamp['last_modified']}", flush=True)
            return
        with gzip.open(rawstore.RAW / SOURCE / relative(name), "rt", encoding="utf-8") as handle:
            found = [tag(r) for r in map(json.loads, handle)]
        store(name, found, record["url"], {**body, "vocabulary": VOCABULARY})
        print(f"{name}: tagged again for vocabulary {VOCABULARY}", flush=True)
        return
    path, url = download(name, ARCHIVES)
    found, total = rows(path, start)
    if not found:
        raise ValueError(f"{name}: no Data/IT ads from {start} among {total} ads")
    store(name, found, url, {"filter": f"occupation_field {IT_FIELD}, published from {start}", "from": start,
                             "archive": stamp, "archive_rows": total, "rows": len(found), "vocabulary": VOCABULARY})
    path.unlink()
    print(f"{name}: {len(found)} of {total} ads are Data/IT from {start}", flush=True)


def store(name: str, found: list[dict], url: str, body: dict) -> None:
    payload = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in found).encode("utf-8")
    rawstore.store(SOURCE, relative(name), payload, url=url, body=body)


def load(start: str) -> dict:
    """Every stored archive row published from start, by ad id (a later archive wins)."""
    out = {}
    for path in sorted((rawstore.RAW / SOURCE / "history").glob("*.jsonl.gz")):
        if rawstore.verified_record(SOURCE, relative(path.name.removesuffix(".jsonl.gz"))):
            with gzip.open(path, "rt", encoding="utf-8") as handle:
                out.update((r["id"], r) for r in map(json.loads, handle) if (r.get("published") or "")[:10] >= start)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=365)
    args = ap.parse_args()
    today = date.today()
    start = today - timedelta(days=args.days)
    names = needed(published_archives(), start, today)
    print(f"Archives for {start} to {today} ({INDEX}): {', '.join(names)}", flush=True)
    for name in names:
        ingest(name, str(start))


if __name__ == "__main__":
    main()
