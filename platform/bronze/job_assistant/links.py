"""Keep one Data/IT extract per day of JobTech's JobAd Links, the ads job boards share with
Arbetsförmedlingen, beside the JobStream store that ads.py keeps.

    python platform/bronze/job_assistant/links.py [--since 2026-11-01] [--max-days 31]

Source: https://data.arbetsformedlingen.se/annonser/jobtechlinks/<date>.tar.gz, a snapshot of
every current ad on that day (about 40,000 ads, 38 MB), published once a day. The search API
(links.api.jobtechdev.se) is not used: it stops at offset 2,000 and its pages overlap.

Incremental: a day is fetched once. A date whose extract has a provenance line in
raw/job_links/_manifest.jsonl is never fetched again (a snapshot does not change after its day),
so each run fetches only the days published since the last one, oldest first, at most --max-days.
Without --since the first run starts --max-days before today.

Each extract keeps the ads whose SSYK group belongs to the Data/IT field, one JSON object per line,
projected to the fields bronze reads. The archive itself is not kept; its URL, SHA-256, size and
row count are in the manifest line. A day with no Data/IT rows, or one under half the previous
stored day's, is refused: nothing is stored for it, the reason goes to raw/job_links/refused.json
so it is not fetched again, and the run goes on with the next day (2026-06-16 held 181 Data/IT
rows against 3,294 the day before). A server failure stops the run with exit 3, which the
pipeline tolerates; the next run starts from the last stored day. Silver (int_job_links_ads) turns the snapshots
into one row per ad and int_job_links_dedup ties each to the JobStream store.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import re
import sys
import tarfile
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
from helpers.core.io import write_json  # noqa: E402
from helpers.job_roles import role  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

SOURCE = "job_links"
DEGRADED = 3  # exit code when the server failed; the pipeline tolerates it
INDEX = "https://data.arbetsformedlingen.se/annonser/jobtechlinks/"
ARCHIVE_MEMBER = "jobtechdev/minio/arkiv/output.json"
# The SSYK 2012 groups of the occupation field Data/IT (apaJ_2ja_LuF) in JobTech's taxonomy.
DATA_IT = frozenset({"2511", "2512", "2513", "2514", "2515", "2516", "2519",
                     "3511", "3512", "3513", "3514", "3515"})
# Adjacent SSYK groups where Data/IT roles (Analytics Engineer, BI Developer, Data Scientist,
# junior Python developer, IT trainee) are frequently misclassified.
ADJACENT_SSYK = frozenset({"1330", "2120", "2141", "2149", "2151", "2152", "2413", "2422"})
ADJACENT_TITLE_RE = re.compile(
    r"\b(?:analytics.?engineer|data.?engineer|data.?scien\w*|bi[- ]?developer|business intelligence"
    r"|power bi|python|machine.?learning|mlops|\bml\b|software.?engineer|software.?developer"
    r"|full.?stack|back.?end|front.?end|devops|\bsre\b|cloud.?engineer|utvecklare|trainee.*(?:it|data|tech|software))\b",
    re.I,
)
PLATSBANKEN = re.compile(r"arbetsformedlingen\.se/platsbanken/annonser/(\d+)")
COMPETENCE = 0.5  # JobTech's enrichment prediction a competence needs to be kept
DAY = re.compile(r'jobtechlinks/(\d{4}-\d{2}-\d{2})\.tar\.gz"')


def relative(day: str) -> str:
    return f"data_it/{day}.jsonl.gz"


def published_days(html: str) -> list[str]:
    return sorted(set(DAY.findall(html)))


def stored_days() -> list[str]:
    folder = rawstore.RAW / SOURCE / "data_it"
    return sorted(p.name.removesuffix(".jsonl.gz") for p in folder.glob("*.jsonl.gz")
                  if rawstore.verified_record(SOURCE, relative(p.name.removesuffix(".jsonl.gz"))))


def to_fetch(published: list[str], stored: list[str], since: str, max_days: int) -> list[str]:
    have = set(stored)
    return [d for d in published if d >= since and d not in have][:max_days]


def project(row: dict, *, all_ssyk: bool = False) -> dict | None:
    """The fields bronze reads, or None when filtered out by SSYK scope."""
    ssyk = row.get("ssyk_lvl4")
    if type(ssyk) is int:
        ssyk = str(ssyk)
    posting = row.get("originalJobPosting") or {}
    headline = " ".join((posting.get("title") or "").split()) or None
    if not all_ssyk and ssyk not in DATA_IT:
        if ssyk not in ADJACENT_SSYK or not headline:
            return None
        if role(headline, row.get("brief_description") or "")[0] == "other" and not ADJACENT_TITLE_RE.search(headline):
            return None
    link_id = row.get("id")
    if type(link_id) not in (int, str) or not str(link_id).strip():
        raise ValueError("JobAd Links invalid id")
    employer = posting.get("hiringOrganization") or {}
    links = [{"site": link.get("displayName"), "url": link.get("link")} for link in row.get("sourceLinks") or []]
    places = row.get("workplace_addresses") or []
    first = places[0] if places else {}
    found = ((row.get("text_enrichments_results") or {}).get("enriched_result") or {}).get("enriched_candidates") or {}
    competencies = sorted({c["concept_label"] for c in found.get("competencies") or []
                           if c.get("concept_label") and (c.get("prediction") or 0) >= COMPETENCE})
    platsbanken = next((m.group(1) for link in links if (m := PLATSBANKEN.search(link["url"] or ""))), None)
    return {
        "link_id": str(link_id),
        "platsbanken_id": platsbanken,
        "headline": " ".join((posting.get("title") or "").split()) or None,
        "brief": row.get("brief_description"),
        # JobTech's text enrichment: the competences it found in the ad, and the experience asked.
        "competencies": competencies,
        "experience": posting.get("experienceRequirements") or None,
        "employer": employer.get("name"),
        "employer_url": employer.get("url"),
        "municipality": first.get("municipality"),
        "region": first.get("region"),
        "country": first.get("country"),
        "municipalities": sorted({p.get("municipality") for p in places if p.get("municipality")}),
        "ssyk": ssyk,
        "language": row.get("detected_language"),
        "employment_type": posting.get("employmentType"),
        "scraper": posting.get("scraper"),
        "links": links,
        "first_seen": row.get("firstSeen"),
        "published": row.get("date_to_display_as_publish_date"),
        "application_deadline": row.get("application_deadline"),
        "valid_through": posting.get("validThrough"),
        "content_hash": row.get("hashsum"),
    }


def _accumulate_discovery(raw: dict, discovery: dict) -> None:
    """Extract lightweight ATS board & employer domain metadata BEFORE occupational filtering."""
    from urllib.parse import urlparse
    from bronze.job_assistant import ats_discover

    posting = raw.get("originalJobPosting") or {}
    org = posting.get("hiringOrganization") or {}
    employer = (org.get("name") or "").strip() or None
    employer_url = org.get("url") if isinstance(org.get("url"), str) and org["url"].startswith("http") else None
    pb_id = None
    urls: list[str] = []
    if employer_url:
        urls.append(employer_url)
    for link in raw.get("sourceLinks") or ():
        if isinstance(link, dict) and isinstance(link.get("link"), str) and link["link"].startswith("http"):
            urls.append(link["link"])
            if not pb_id:
                m_pb = PLATSBANKEN.search(link["link"])
                if m_pb:
                    pb_id = m_pb.group(1)
    boards = discovery.setdefault("boards", {})
    domains = discovery.setdefault("domains", {})
    for u in urls:
        detected = ats_discover.detect_board_from_url(u)
        if detected:
            bkey = f"{detected[0]}/{detected[1]}"
            rec = boards.setdefault(bkey, {
                "system": detected[0],
                "slug": detected[1],
                "employer": employer,
                "ad_count": 0,
                "platsbanken_ids": [],
                "employer_urls": [],
            })
            rec["ad_count"] += 1
            if employer and not rec["employer"]:
                rec["employer"] = employer
            if pb_id and pb_id not in rec["platsbanken_ids"] and len(rec["platsbanken_ids"]) < 5:
                rec["platsbanken_ids"].append(pb_id)
            if employer_url and employer_url not in rec["employer_urls"] and len(rec["employer_urls"]) < 3:
                rec["employer_urls"].append(employer_url)
            continue
        host = (urlparse(u).hostname or "").lower().removeprefix("www.")
        if host and not ats_discover._is_non_company_host(host):
            drec = domains.setdefault(host, {"domain": host, "employer": employer, "ad_count": 0})
            drec["ad_count"] += 1
            if employer and not drec["employer"]:
                drec["employer"] = employer


def extract(archive: bytes, *, all_ssyk: bool = False, discovery: dict | None = None) -> tuple[list[dict], int]:
    """The projected rows of one day's archive, and the archive's row count."""
    rows, total, seen = [], 0, set()
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        member = tar.extractfile(ARCHIVE_MEMBER)
        if member is None:
            raise ValueError(f"{ARCHIVE_MEMBER} is missing from the archive")
        for line in member:
            if not line.strip():
                continue
            total += 1
            raw = json.loads(line)
            if discovery is not None:
                _accumulate_discovery(raw, discovery)
            row = project(raw, all_ssyk=all_ssyk)
            if row is None:
                continue
            if row["link_id"] in seen:
                raise ValueError("ad id occurs twice in one snapshot")
            seen.add(row["link_id"])
            rows.append(row)
    return sorted(rows, key=lambda r: r["link_id"]), total


def previous_rows(day: str) -> int | None:
    earlier = [d for d in stored_days() if d < day]
    if not earlier:
        return None
    with gzip.open(rawstore.RAW / SOURCE / relative(earlier[-1]), "rb") as handle:
        return sum(1 for _ in handle)


def check(rows: list[dict], previous: int | None, day: str) -> None:
    if not rows:
        raise ValueError(f"{day}: no Data/IT rows")
    # ponytail: a fixed half-of-yesterday floor; a per-weekday baseline if holidays trip it.
    if previous and len(rows) < previous / 2:
        raise ValueError(f"{day}: {len(rows)} Data/IT rows, under half of the day before ({previous})")


def ingest(day: str, http, *, all_ssyk: bool = False) -> Path:
    url = f"{INDEX}{day}.tar.gz"
    response = http.get(url, timeout=(5, 60))
    response.raise_for_status()
    if getattr(response, "status_code", 200) != 200:
        raise OSError("Incomplete JobAd Links transfer")
    archive = response.content
    discovery: dict = {"boards": {}, "domains": {}}
    rows, total = extract(archive, all_ssyk=all_ssyk, discovery=discovery)
    check(rows, previous_rows(day), day)
    payload = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    body = {"filter": "all_ssyk" if all_ssyk else "ssyk_lvl4 in Data/IT",
            "archive_sha256": hashlib.sha256(archive).hexdigest(),
            "archive_bytes": len(archive), "archive_rows": total, "rows": len(rows)}
    path = rawstore.store(SOURCE, relative(day), payload, url=url, body=body, served=response.headers)
    # Persist all-occupation employer & ATS discovery metadata (no descriptions) for ats.py / ats_discover.py.
    from helpers.core.io import write_json
    write_json(
        rawstore.RAW / SOURCE / "ats_discovery_latest.json",
        {
            "day": day,
            "archive_rows": total,
            "boards": list(discovery["boards"].values()),
            "domains": list(discovery["domains"].values()),
        },
        atomic=True,
    )
    print(f"{day}: {len(rows)} of {total} ads kept ({body['filter']}); "
          f"{len(discovery['boards'])} ATS boards & {len(discovery['domains'])} employer domains discovered", flush=True)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", help="First snapshot day to keep (YYYY-MM-DD)")
    parser.add_argument("--max-days", type=int, default=31, help="Most days fetched in one run")
    parser.add_argument("--all-ssyk", action="store_true",
                        default=os.environ.get("JOB_LINKS_SCOPE", "").lower() == "all",
                        help="Keep all SSYK occupations instead of Data/IT only (also via JOB_LINKS_SCOPE=all)")
    args = parser.parse_args()
    http = rawstore.session()
    index = http.get(INDEX, timeout=60)
    index.raise_for_status()
    published, stored = published_days(index.text), stored_days()
    if not published:
        raise ValueError("JobAd Links index has no snapshot dates")
    since = args.since or (stored[-1] if stored else (date.today() - timedelta(days=args.max_days)).isoformat())
    refused_path = rawstore.RAW / SOURCE / "refused.json"
    refused = json.loads(refused_path.read_text(encoding="utf-8")) if refused_path.exists() else {}
    days = to_fetch(published, stored + list(refused), since, args.max_days)
    print(f"JobAd Links: {len(stored)} days stored, {len(refused)} refused, {len(days)} to fetch from {since}",
          flush=True)
    run_id = ingest_run.new_run_id()
    started = ingest_run.utc_now()
    cp_before = (ingest_run.get_checkpoint("jobtech_links", legacy_value=stored[-1] if stored else None) or {}).get("checkpoint_value")
    latest_ok = cp_before
    fetched_days = 0
    failed = False
    err_code: str | None = None
    err_msg: str | None = None
    for day in days:
        try:
            ingest(day, http, all_ssyk=True) if args.all_ssyk else ingest(day, http)
        except ValueError as error:  # a broken snapshot: kept out for good, the next day is read
            err_code = type(error).__name__
            refused[day] = err_code
            write_json(refused_path, refused, indent=1, sort_keys=True, atomic=True)
            print(f"{day}: refused: {err_code}", flush=True)
        except Exception as error:  # the server: stop here, keep the stored days, try again next run
            err_code = type(error).__name__
            err_msg = str(error)
            print(f"{day}: failed: {err_code}", file=sys.stderr, flush=True)
            ingest_run.record_checkpoint_failure("jobtech_links", checkpoint_type="cursor", last_run_id=run_id, status="degraded")
            failed = True
            break
        else:
            fetched_days += 1
            latest_ok = max(latest_ok, day) if latest_ok else day
            ingest_run.commit_checkpoint(
                "jobtech_links", checkpoint_type="cursor", checkpoint_value=latest_ok, last_run_id=run_id, status="ok",
            )
    if days and not fetched_days:
        failed = True
    outcome = "degraded" if failed else ("succeeded" if fetched_days else "skipped_cached")
    ingest_run.record_source_run(
        run_id=run_id, source_id="jobtech_links", started_at=started, outcome=outcome,
        records_fetched=fetched_days, cursor_before=cp_before, cursor_after=latest_ok,
        error_code=err_code, error_message=err_msg,
    )
    if failed:
        sys.exit(DEGRADED)


if __name__ == "__main__":
    main()
