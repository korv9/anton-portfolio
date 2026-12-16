"""Count every job ad in JobTech's historical archives, for the whole labour market.

    python platform/bronze/jobtech/ingest_market.py                 # every archive from 2020
    python platform/bronze/jobtech/ingest_market.py --archives 2025 2026-Q1
    python platform/bronze/jobtech/ingest_market.py --keep          # keep the downloads

The IT report (ingest_history.py) keeps whole ads, but only for four roles. This keeps no
ads at all: it streams each archive once and counts ads and vacancies, so every occupation
fits in a few megabytes. Per archive, under warehouse/raw/jobtech/market/:

    ads_<archive>.parquet         ads and vacancies per publication month, occupation field,
                                  occupation group (SSYK 4) and county
    conditions_<archive>.parquet  the same per month and occupation field, by employment
                                  type, working hours and whether experience is required
    manifest_<archive>.json       source URL, SHA-256 of the archive, ads read, duplicates

JobTech publishes one archive per year and, for the current year, one per quarter
(https://data.arbetsformedlingen.se/annonser/historiska/). An archive already counted is
skipped without downloading when the server reports the same size and date for it, and
after downloading when the file has the same SHA-256. Labels are kept as the archive writes them; dbt
harmonises the older upper-case codes (2020-2021) with the later labels.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import time
import zipfile
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import requests

from helpers.core.io import write_bytes_retrying, write_json
from helpers.storage.rawstore import RAW
from helpers.archive_tls import VERIFY
from bronze.jobtech.ingest_history import download

REPO = Path(__file__).resolve().parents[3]
OUT = RAW / "jobtech/market"  # the same root as the stream and dbt (PORTFOLIO_RAW)
ARCHIVES = REPO / "warehouse/jobtech/archives"
INDEX = "https://data.arbetsformedlingen.se/annonser/historiska/"
FIRST_YEAR = 2020


def published_archives() -> list[str]:
    """Every archive from FIRST_YEAR in JobTech's listing: '2024', '2026-Q1', ..."""
    response = requests.get(INDEX, timeout=60, verify=VERIFY)
    response.raise_for_status()
    names = set(re.findall(r'historiska/(\d{4}(?:-Q[1-4])?)\.jsonl\.zip', response.text))
    available = sorted(n for n in names if int(n[:4]) >= FIRST_YEAR)
    if not available:
        raise ValueError("JobTech returned no historical archives")
    return available


def remote_stamp(name: str) -> dict:
    """Size and date of an archive as the server reports them, to skip unchanged files."""
    response = requests.head(f"{INDEX}{name}.jsonl.zip", timeout=60, allow_redirects=True, verify=VERIFY)
    response.raise_for_status()
    return {"content_length": response.headers.get("Content-Length"),
            "last_modified": response.headers.get("Last-Modified")}


def first(value) -> dict:
    """A taxonomy value is an object, or in some archives a list of them."""
    if isinstance(value, list):
        return next((v for v in value if isinstance(v, dict) and v), {})
    return value if isinstance(value, dict) else {}


def text(value) -> str | None:
    """Keep scalar taxonomy values. Older archives can supply numeric codes."""
    if isinstance(value, str):
        return value.strip() or None
    return str(value) if type(value) is int else None


def ad_id(ad: dict) -> str:
    key = text(ad.get("id")) if isinstance(ad, dict) else None
    if not key:
        raise ValueError("JobTech ad missing a valid id")
    return key


def publication_day(ad: dict) -> str:
    value = ad.get("publication_date")
    if isinstance(value, str):
        try:
            return date.fromisoformat(value[:10]).isoformat()
        except ValueError:
            pass
    raise ValueError("JobTech ad missing a valid publication_date")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


ADS_COLUMNS = ["publication_month", "field_id", "field", "group_id", "ssyk",
               "occupation_group", "region"]
CONDITIONS_COLUMNS = ["publication_month", "field_id", "employment_type", "working_hours",
                      "experience_required"]


def cells(ad: dict) -> tuple[tuple, tuple, int]:
    """The two cells an ad counts in (ADS_COLUMNS, CONDITIONS_COLUMNS) and its vacancies.

    The archives and the daily stream (ingest_stream.py) write ads in the same shape, so both
    count with this.
    """
    month = publication_day(ad)[:7]
    count = text(ad.get("number_of_vacancies"))
    vacancies = int(count) if count and len(count) <= 3 and count.isdecimal() else 1
    field = first(ad.get("occupation_field"))
    field_id = text(field.get("concept_id"))
    group = first(ad.get("occupation_group"))
    place = first(ad.get("workplace_address"))
    experience = ad.get("experience_required")
    return (
        (month, field_id, text(field.get("label")), text(group.get("concept_id")),
         text(group.get("legacy_ams_taxonomy_id")), text(group.get("label")), text(place.get("region"))),
        (month, field_id, text(first(ad.get("employment_type")).get("label")),
         text(first(ad.get("working_hours_type")).get("label")),
         experience if isinstance(experience, bool) else None),
        vacancies or 1,
    )


def count(path: Path) -> tuple[dict, dict, dict]:
    # key -> [ads, vacancies]
    ads: dict = defaultdict(lambda: [0, 0])
    conditions: dict = defaultdict(lambda: [0, 0])
    seen: set[str] = set()
    read = duplicates = 0
    with zipfile.ZipFile(path) as archive:
        members = [n for n in archive.namelist() if n.endswith(".jsonl")]
        if len(members) != 1:
            raise ValueError("Expected one JobTech JSONL archive member")
        with archive.open(members[0]) as lines:
            for line in lines:
                if not line.strip():
                    continue
                ad = json.loads(line)
                read += 1
                key = ad_id(ad)
                if key in seen:
                    duplicates += 1
                    continue
                seen.add(key)
                ads_key, conditions_key, vacancies = cells(ad)
                ads[ads_key][0] += 1
                ads[ads_key][1] += vacancies
                conditions[conditions_key][0] += 1
                conditions[conditions_key][1] += vacancies
    if not seen:
        raise ValueError("JobTech archive contains no ads")
    return ads, conditions, {"ads_read": read, "duplicates": duplicates, "ads": len(seen)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archives", nargs="+", help="Default: every published archive from 2020")
    parser.add_argument("--keep", action="store_true", help="Keep the downloaded archives")
    parser.add_argument("--force", action="store_true", help="Count again even if unchanged")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    for name in args.archives or published_archives():
        started = time.monotonic()
        manifest_path = OUT / f"manifest_{name}.json"
        stamp = remote_stamp(name)
        previous = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        reusable = not args.force and previous.get("sha256") and all(
            (OUT / f"{kind}_{name}.parquet").is_file() for kind in ("ads", "conditions"))
        if reusable and all(v and previous.get(k) == v for k, v in stamp.items()):
            print(f"{name}: unchanged on the server, skipped", flush=True)
            continue
        path, url = download(name, ARCHIVES)
        digest = sha256(path)
        if reusable and previous["sha256"] == digest:
            write_json(manifest_path, {**previous, **stamp}, indent=2, atomic=True)
            print(f"{name}: unchanged, skipped", flush=True)
            if not args.keep:
                path.unlink()
            continue
        ads, conditions, stats = count(path)
        write(ads, ADS_COLUMNS, OUT / f"ads_{name}.parquet")
        write(conditions, CONDITIONS_COLUMNS, OUT / f"conditions_{name}.parquet")
        write_json(manifest_path, {
            "archive": name, "source_url": url, "sha256": digest, **stamp, **stats,
            "counted_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }, indent=2, atomic=True)
        print(f"{name}: {stats['ads']:,} ads, {len(ads):,} cells, "
              f"{time.monotonic() - started:.0f}s", flush=True)
        if not args.keep:
            path.unlink()


def write(counter: dict, columns: list[str], path: Path) -> None:
    rows = [(*key, n, v) for key, (n, v) in counter.items()]
    types = {"experience_required": pa.bool_(), "ads": pa.int64(), "vacancies": pa.int64()}
    # Even an empty window or all-null occupation column must match the archive schema.
    table = pa.table({name: pa.array([r[i] for r in rows], type=types.get(name, pa.string()))
                      for i, name in enumerate(columns + ["ads", "vacancies"])})
    buffer = pa.BufferOutputStream()
    pq.write_table(table, buffer, compression="zstd")
    write_bytes_retrying(path, buffer.getvalue().to_pybytes())


if __name__ == "__main__":
    main()
