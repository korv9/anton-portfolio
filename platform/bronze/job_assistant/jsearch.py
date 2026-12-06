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

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from helpers.core.config import load_env  # noqa: E402
from helpers.job_content import redact  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

SOURCE = "job_jsearch"
HOST = "jsearch.p.rapidapi.com"
URL = f"https://{HOST}/search-v2"  # /search answered 404 from 2026-12-02
QUERIES = ["data engineer", "data scientist", "machine learning engineer", "analytics engineer",
           "python developer", "AI engineer"]
DEGRADED = ingest_run.DEGRADED


def project(job: dict, retrieved_at: str | None = None) -> dict:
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
    return {
        "id": job.get("job_id"),
        "employer": job.get("employer_name"),
        "title": job.get("job_title"),
        "city": job.get("job_city"),
        "country": job.get("job_country"),
        "remote": job.get("job_is_remote"),
        "posted": (job.get("job_posted_at_datetime_utc") or "")[:10] or None,
        "retrieved_at": retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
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
    if ingest_run.already_ran_today(done, today=day):
        print("JSearch: already read today", flush=True)
        return None
    http = http or rawstore.session()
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
                jobs[job["job_id"]] = project(job)
    found = sorted(jobs.values(), key=lambda j: j["id"])
    write_atomic(rawstore.RAW / SOURCE / "jobs.json", {"day": day, "jobs": found})
    print(f"JSearch: {len(found)} jobs from {len(QUERIES)} queries", flush=True)
    return found


def main() -> None:
    load_env()
    status_path = rawstore.RAW / SOURCE / "status.json"
    try:
        found = run()
    except Exception as error:  # quota or outage: record it, keep yesterday's jobs.json, go on
        ingest_run.record_error(status_path, error)
        print(f"JSearch failed: {type(error).__name__}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    if found is not None:
        ingest_run.record_ok(status_path, {"jobs": len(found)})


if __name__ == "__main__":
    main()
