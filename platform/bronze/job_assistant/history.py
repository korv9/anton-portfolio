"""The year of Data/IT ads before the JobStream store, from JobTech's historical archives, so the
feature catalogue and the employer facts (features.py) cover 365 days.

    python platform/bronze/job_assistant/history.py              # the archives the last 365 days need
    python platform/bronze/job_assistant/history.py --days 400

JobTech publishes a ZIP of JSON lines per finished year and per quarter of the current year
(https://data.arbetsformedlingen.se/annonser/historiska/), months after the period. Per year of the
window this takes the year's file, or its quarters while the year has none. Each archive is
downloaded to warehouse/jobtech/archives (not kept in raw), read once, and its Data/IT ads
published in the window are stored as public rows (ads.project: contact details redacted) in

    raw/job_assistant/history/<archive>.jsonl.gz

with the archive's size and Last-Modified in the manifest line, so an archive is read again only
when JobTech replaces it. Each row carries its `features` (helpers.job_skills) and `role` (helpers.job_roles), tagged
once here: the stored rows are tagged again, without a download, when the vocabulary changes
(`vocabulary` in the manifest line). Archives carry no removal date, so these rows are never open ads.
The same reading counts every Data/IT ad per employer (organisation number) and publication year,
for all archives from FIRST_YEAR, into raw/job_assistant/history/employer_years/<archive>.json:
counts only, no text, so the employer panel can show how many ads an employer posted each year.
An archive older than the window is read for its counts alone.
Between the last archive and the store's first run (2026-10-23) only the ads still open then
exist: JobStream returns an earlier window's removed ads without their text, and no stored stream
answer has one (features.json states the gap).
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
import zipfile
import zlib
from datetime import date, timedelta
from pathlib import Path

import hashlib  # noqa: E402
from bronze.job_assistant.ads import IT_FIELD, SOURCE, load_ads, project, store_dir  # noqa: E402
from helpers.job_roles import ROLE_PATTERNS, role  # noqa: E402
from helpers.job_skills import SKILLS, find_skills  # noqa: E402
from bronze.jobtech.ingest_history import archive_months, download  # noqa: E402
from bronze.jobtech.ingest_market import ARCHIVES, INDEX, first, published_archives, remote_stamp  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

FIRST_YEAR = 2021  # the first archive counted per employer: the 2020 archive has no organisation numbers


def organization_number(value: str) -> str:
    """Accept ten digits, the usual hyphen, or SCB's legal-person prefix 16; never a person's number."""
    text = str(value).strip()
    if re.fullmatch(r"16[0-9]{10}", text):
        text = text[2:]
    if not re.fullmatch(r"[0-9]{6}-?[0-9]{4}", text):
        raise ValueError("Invalid organization-number format")
    number = text.replace("-", "")
    if int(number[2]) < 2 or number[0] < "2":
        raise ValueError("Natural-person identifiers are excluded")
    products = [int(digit) * (2 if i % 2 == 0 else 1) for i, digit in enumerate(number)]
    if sum(n // 10 + n % 10 for n in products) % 10:
        raise ValueError("Invalid organization-number checksum")
    return number

# Taxonomy and nested values that some archives write as a list of objects.
NESTED = ("occupation_field", "occupation", "employer", "workplace_address", "employment_type",
          "working_hours_type", "application_details", "description", "must_have", "nice_to_have")


# The vocabulary and how it is matched (helpers.job_content.skill_match): a change to either tags
# the archives again.
VOCABULARY = hashlib.sha256(json.dumps([SKILLS, "lower-ascii", ROLE_PATTERNS], sort_keys=True).encode()).hexdigest()[:16]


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


def counted(name: str) -> str:
    return f"history/employer_years/{name}.json"


def legal(number) -> str | None:
    try:
        return organization_number(number) if number else None
    except ValueError:
        return None


def rows(path: Path, start: str, counts: dict | None = None) -> tuple[list[dict], int]:
    """(public rows of the Data/IT ads published from start, all ads read). counts, when given, gets
    {organisation number: {year: Data/IT ads}} of the whole archive, each ad id once; an empty start
    keeps no rows."""
    found, total, seen = {}, 0, set()
    with zipfile.ZipFile(path) as archive:
        for member in archive.infolist():
            with archive.open(member) as handle:
                for line in handle:
                    if not line.strip():
                        continue
                    total += 1
                    ad = json.loads(line)
                    ad.update({k: first(ad[k]) for k in NESTED if isinstance(ad.get(k), list)})
                    published = (ad.get("publication_date") or "")[:10]
                    if ad.get("occupation_field", {}).get("concept_id") != IT_FIELD:
                        continue
                    number = legal((ad.get("employer") or {}).get("organization_number"))
                    if counts is not None and number and published and str(ad["id"]) not in seen:
                        seen.add(str(ad["id"]))
                        years = counts.setdefault(number, {})
                        years[published[:4]] = years.get(published[:4], 0) + 1
                    if start and published >= start:
                        found[str(ad["id"])] = tag(project(ad, ad["publication_date"]))
    return [found[k] for k in sorted(found)], total


def counts_done(name: str, stamp: dict) -> bool:
    record = rawstore.verified_record(SOURCE, counted(name))
    return ((record or {}).get("body") or {}).get("archive") == stamp


def store_counts(name: str, counts: dict, url: str, stamp: dict) -> None:
    payload = json.dumps(counts, sort_keys=True, separators=(",", ":")).encode("utf-8")
    rawstore.store(SOURCE, counted(name), payload, url=url,
                   body={"filter": f"occupation_field {IT_FIELD}, per organisation number and year",
                         "archive": stamp, "employers": len(counts)})


def read_archive(name: str, stamp: dict, start: str) -> tuple[Path, str, list[dict], int, dict]:
    """Only resume bytes for the same archive revision. Discard corrupt downloads before retry."""
    revision = hashlib.sha256(json.dumps(stamp, sort_keys=True).encode()).hexdigest()[:16]
    directory = ARCHIVES / "job_assistant" / revision
    expected = int(stamp.get("content_length") or 0)
    partial = directory / f"{name}.jsonl.zip.part"
    if partial.exists() and (not any(stamp.values()) or (expected and partial.stat().st_size >= expected)):
        partial.unlink()
    try:
        path, url = download(name, directory)
    except ValueError:
        partial.unlink(missing_ok=True)
        raise
    counts: dict = {}
    try:
        if expected and path.stat().st_size != expected:
            raise ValueError(f"{name}: archive length mismatch")
        found, total = rows(path, start, counts)
        if not counts and int(name[:4]) >= FIRST_YEAR:
            raise ValueError(f"{name}: no Data/IT employers counted")
        if start and not found:
            raise ValueError(f"{name}: no Data/IT ads from {start} among {total} ads")
    except (ValueError, zipfile.BadZipFile, zlib.error, EOFError):
        path.unlink(missing_ok=True)
        raise
    return path, url, found, total, counts


def ingest_counts(name: str) -> None:
    """An archive outside the window: its employer counts only."""
    stamp = remote_stamp(name)
    if counts_done(name, stamp):
        print(f"{name}: counts unchanged since {stamp['last_modified']}", flush=True)
        return
    path, url, _, total, counts = read_archive(name, stamp, "")
    store_counts(name, counts, url, stamp)
    path.unlink()
    print(f"{name}: Data/IT ads of {len(counts)} employers counted among {total} ads", flush=True)


def employer_years() -> dict[str, dict[str, int]]:
    """{organisation number: {year: Data/IT ads}} over every counted archive."""
    out: dict[str, dict[str, int]] = {}
    for path in sorted((rawstore.RAW / SOURCE / "history/employer_years").glob("*.json")):
        if rawstore.verified_record(SOURCE, counted(path.name.removesuffix(".json"))):
            for number, years in json.loads(path.read_text(encoding="utf-8")).items():
                for year, n in years.items():
                    out.setdefault(number, {})[year] = out.get(number, {}).get(year, 0) + n
    return out


def ingest(name: str, start: str) -> None:
    stamp = remote_stamp(name)
    record = rawstore.verified_record(SOURCE, relative(name))
    body = (record or {}).get("body") or {}
    if body.get("archive") == stamp and body["from"] <= start and counts_done(name, stamp):
        if body.get("vocabulary") == VOCABULARY:
            print(f"{name}: unchanged since {stamp['last_modified']}", flush=True)
            return
        with gzip.open(rawstore.RAW / SOURCE / relative(name), "rt", encoding="utf-8") as handle:
            found = [tag(r) for r in map(json.loads, handle)]
        store(name, found, record["url"], {**body, "vocabulary": VOCABULARY})
        print(f"{name}: tagged again for vocabulary {VOCABULARY}", flush=True)
        return
    path, url, found, total, counts = read_archive(name, stamp, start)
    store_counts(name, counts, url, stamp)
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


def day(row: dict) -> str:
    """The ad's publication day, else the day the store first saw it."""
    return (row.get("published") or row["first_seen"])[:10]


def employers(start: str) -> dict[str, list[dict]]:
    """Per legal entity its ads in the window, newest first."""
    groups: dict[str, list] = {}
    for r in {**load(start), **load_ads(store_dir() / "ads.json")}.values():
        number = legal(r.get("organisation_number"))
        if number and day(r) >= start:
            groups.setdefault(number, []).append(r)
    for g in groups.values():
        g.sort(key=lambda r: r.get("published") or "", reverse=True)
    return groups


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--days", type=int, default=365)
    args = ap.parse_args()
    today = date.today()
    start = today - timedelta(days=args.days)
    published = published_archives()
    names = needed(published, start, today)
    print(f"Archives for {start} to {today} ({INDEX}): {', '.join(names)}", flush=True)
    for name in needed(published, date(FIRST_YEAR, 1, 1), today):
        if name not in names:
            ingest_counts(name)
    for name in names:
        ingest(name, str(start))


if __name__ == "__main__":
    main()
