"""Data/IT positions in Sweden from JSearch (Google for Jobs through RapidAPI), once a day, to find
the career boards and employers the Swedish sources miss.

    python platform/bronze/job_assistant/jsearch.py

Needs JSEARCH_API_KEY (a RapidAPI key); without it the run says so and stores nothing. One request
per role word in QUERIES (/search-v2: the last week's postings in Sweden, the first ten), once a day
(a day jobs.json already holds is not asked again, though the subject runs hourly): six a day, about
180 a month, inside the free plan's 200. A failed run (quota, outage) is
recorded in raw/job_jsearch/status.json and exits 3, which the pipeline tolerates.

Each answer is kept as served under raw/job_jsearch/<day>/<query>.json with its provenance line
(the key is a header and is never stored). raw/job_jsearch/jobs.json holds the day's jobs,
projected to employer, title, place, remote, posted day, publisher and the apply links; ats.py
reads those links as a fourth source of career boards.
"""
from __future__ import annotations

import os
import re
import sys
from datetime import date, datetime, timezone

from bronze.job_assistant._store import load_ads, store_dir, write_atomic  # noqa: E402
from bronze.job_assistant.history import legal  # noqa: E402
from helpers.core.config import load_env  # noqa: E402
from helpers.core.io import write_jsonl_gz  # noqa: E402
from helpers.job_content import redact  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402
from helpers.vacancy_dedup import fold_employer  # noqa: E402

SOURCE = "job_jsearch"
HOST = "jsearch.p.rapidapi.com"
URL = f"https://{HOST}/search-v2"  # /search answered 404 from 2026-12-02
QUERIES = ["data engineer", "data scientist", "machine learning engineer", "analytics engineer",
           "python developer", "AI engineer"]
DEGRADED = ingest_run.DEGRADED


def org_by_employer() -> dict[str, str]:
    """Unambiguous folded employer name -> 10-digit legal organisation number from ads.json."""
    by_name: dict[str, set[str]] = {}
    for row in load_ads(store_dir() / "ads.json").values():
        key = fold_employer(row.get("employer"))
        number = legal(row.get("organisation_number"))
        if key and number:
            by_name.setdefault(key, set()).add(number)
    return {k: next(iter(v)) for k, v in by_name.items() if len(v) == 1}


def project(
    job: dict,
    retrieved_at: str | None = None,
    *,
    day: str | None = None,
    org_by_name: dict[str, str] | None = None,
) -> dict:
    apply_options = [
        {
            "publisher": o.get("publisher"),
            "apply_link": o.get("apply_link"),
            "is_direct": bool(o.get("is_direct")),
        }
        for o in (job.get("apply_options") or [])
        if isinstance(o, dict) and str(o.get("apply_link") or "").startswith("https://")
    ]
    primary = job.get("job_apply_link")
    links = [primary] + [o["apply_link"] for o in apply_options]
    raw_desc = (job.get("job_description") or "").strip()
    brief = redact(raw_desc[:320])[0][:280] if raw_desc else None
    employer = job.get("employer_name")
    org_num = (org_by_name or {}).get(fold_employer(employer)) if employer else None
    stamped = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "day": day or stamped[:10],
        "id": job.get("job_id"),
        "employer": employer,
        "organisation_number": org_num,
        "title": job.get("job_title"),
        "city": job.get("job_city"),
        "country": job.get("job_country"),
        "remote": job.get("job_is_remote"),
        "posted": (job.get("job_posted_at_datetime_utc") or "")[:10] or None,
        "retrieved_at": stamped,
        "publisher": job.get("job_publisher"),
        "publisher_url": primary if str(primary or "").startswith("https://") else None,
        "apply_options": apply_options,
        "brief": brief,
        "links": sorted({u for u in links if u and str(u).startswith("https://")}),
    }


def run(http=None, key: str | None = None) -> list[dict] | None:
    key = key or os.environ.get("JSEARCH_API_KEY")
    if not key:
        print("JSearch: no JSEARCH_API_KEY, nothing fetched", flush=True)
        return None
    day = date.today().isoformat()
    done = rawstore.RAW / SOURCE / "jobs.json"
    snapshot = rawstore.RAW / SOURCE / "positions" / f"{day}.jsonl.gz"
    if (snapshot.exists() and not os.environ.get("PORTFOLIO_FULL_REFRESH")) or ingest_run.already_ran_today(done, today=day):
        print("JSearch: already read today", flush=True)
        return None
    http = http or rawstore.session()
    orgs = org_by_employer()
    jobs: dict[str, dict] = {}
    for query in QUERIES:
        params = {"query": f"{query} in Sweden", "country": "se", "date_posted": "week"}
        relative = f"{day}/{re.sub(r'[^a-z0-9]+', '-', query.lower())}.json"
        response = http.get(URL, params=params, timeout=120,
                            headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST})
        try:
            response.raise_for_status()
            answer = response.json()
            jobs_found = (answer.get("data") or {}).get("jobs") if isinstance(answer.get("data"), dict) else None
            if answer.get("status") != "OK" or not isinstance(jobs_found, list):
                raise ValueError(f"JSearch answered status {answer.get('status')!r}")
        except Exception as error:
            rawstore.record_error(SOURCE, relative, URL, error)
            raise
        rawstore.store(SOURCE, relative, response.content, url=response.url)
        for job in jobs_found:
            if job.get("job_id"):
                jobs[job["job_id"]] = project(job, day=day, org_by_name=orgs)
    found = sorted(jobs.values(), key=lambda j: j["id"])
    write_jsonl_gz(snapshot, found)
    # Keep jobs.json alongside daily snapshots for ats.py board discovery compatibility.
    write_atomic(done, {"day": day, "jobs": found})
    ingest_run.commit_checkpoint(
        "jsearch", checkpoint_type="last_successful_run", checkpoint_value=day, status="ok",
    )
    print(f"JSearch: {len(found)} jobs from {len(QUERIES)} queries", flush=True)
    return found


def main() -> None:
    load_env()
    status_path = rawstore.RAW / SOURCE / "status.json"
    run_id = ingest_run.new_run_id()
    started = ingest_run.utc_now()
    cp_before = (ingest_run.get_checkpoint("jsearch") or {}).get("checkpoint_value")
    try:
        found = run()
    except Exception as error:  # quota or outage: record it, keep yesterday's jobs.json, go on
        ingest_run.record_error(status_path, error)
        ingest_run.record_checkpoint_failure("jsearch", checkpoint_type="last_successful_run", last_run_id=run_id, status="degraded")
        ingest_run.record_source_run(
            run_id=run_id, source_id="jsearch", started_at=started, outcome="degraded",
            cursor_before=cp_before, cursor_after=cp_before,
            error_code=type(error).__name__, error_message=str(error),
        )
        print(f"JSearch failed: {type(error).__name__}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    if found is not None:
        ingest_run.record_ok(status_path, {"jobs": len(found)})
        ingest_run.record_source_run(
            run_id=run_id, source_id="jsearch", started_at=started, outcome="succeeded",
            records_fetched=len(found), records_new=len(found),
            cursor_before=cp_before, cursor_after=date.today().isoformat(),
        )
    else:
        ingest_run.record_source_run(
            run_id=run_id, source_id="jsearch", started_at=started, outcome="skipped_cached",
            cursor_before=cp_before, cursor_after=cp_before,
        )


if __name__ == "__main__":
    main()
