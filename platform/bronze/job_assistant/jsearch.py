"""Data/IT positions in Sweden from JSearch (Google for Jobs through RapidAPI), once a day, to find
the career boards and employers the Swedish sources miss.

    python platform/bronze/job_assistant/jsearch.py

Needs JSEARCH_API_KEY (a RapidAPI key); without it the run says so and stores nothing. One request
per role word in QUERIES (/search-v2: the last week's postings in Sweden, the first ten), once a day
(a day jobs.json already holds is not asked again, including after a restart): six a day, about
180 a month, inside the free plan's 200. A failed run (quota, outage) is
recorded in raw/job_jsearch/status.json and exits 3, which the pipeline tolerates.

Each projected query is cached under raw/job_jsearch/queries/<day>/<query>.json with its provenance line
(the key is a header and is never stored). raw/job_jsearch/jobs.json holds the day's jobs,
projected to employer, title, place, remote, posted day, publisher and the apply links; ats.py
reads those links as a fourth source of career boards.
"""
from __future__ import annotations

import gzip
import json
import os
import re
import sys
from datetime import date, datetime, timezone

from bronze.job_assistant._store import load_ads, store_dir, write_atomic  # noqa: E402
from bronze.job_assistant.history import legal  # noqa: E402
from helpers.core.config import load_env  # noqa: E402
from helpers.core.io import write_jsonl_gz  # noqa: E402
from helpers.job_content import public_url, redact  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402
from helpers.vacancy_dedup import fold_employer  # noqa: E402

SOURCE = "job_jsearch"
HOST = "jsearch.p.rapidapi.com"
URL = f"https://{HOST}/search-v2"  # /search answered 404 from 2026-12-02
QUERIES = ["data engineer", "data scientist", "machine learning engineer", "analytics engineer",
           "python developer", "AI engineer"]
DEFAULT_MONTHLY_CAP = 200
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
        if isinstance(o, dict) and public_url(o.get("apply_link"))
    ]
    primary = public_url(job.get("job_apply_link"))
    links = [primary] + [o["apply_link"] for o in apply_options]
    raw_desc = (job.get("job_description") or "").strip()
    brief = redact(raw_desc)[0][:280] if raw_desc else None
    employer = job.get("employer_name")
    org_num = (org_by_name or {}).get(fold_employer(employer)) if employer else None
    stamped = retrieved_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "day": day or stamped[:10],
        "id": job.get("job_id"),
        "employer": employer,
        "employer_website": public_url(job.get("employer_website")),
        "organisation_number": org_num,
        "title": job.get("job_title"),
        "city": job.get("job_city"),
        "country": job.get("job_country"),
        "remote": job.get("job_is_remote"),
        "posted": (job.get("job_posted_at_datetime_utc") or "")[:10] or None,
        "retrieved_at": stamped,
        "publisher": job.get("job_publisher"),
        "publisher_url": primary,
        "apply_options": apply_options,
        "brief": brief,
        "links": sorted({u for u in links if u}),
    }


_LAST_SKIP_REASON: str | None = None
_LAST_BUDGET: dict[str, object] = {}


def _monthly_cap(override: int | None = None) -> int:
    raw = override if override is not None else os.environ.get("JSEARCH_MONTHLY_CAP")
    try:
        val = int(raw) if raw is not None and str(raw).strip() else DEFAULT_MONTHLY_CAP
    except (TypeError, ValueError):
        val = DEFAULT_MONTHLY_CAP
    return max(0, val)


def run(
    http=None,
    key: str | None = None,
    *,
    monthly_cap: int | None = None,
    today: str | None = None,
) -> list[dict] | None:
    global _LAST_SKIP_REASON, _LAST_BUDGET
    _LAST_SKIP_REASON = None
    _LAST_BUDGET = {}
    key = key or os.environ.get("JSEARCH_API_KEY")
    if not key:
        _LAST_SKIP_REASON = "missing_api_key"
        print("JSearch: no JSEARCH_API_KEY, nothing fetched", flush=True)
        return None
    day = today or date.today().isoformat()
    month = day[:7]
    month_key = f"monthly_budget:{month}"
    cap_month = _monthly_cap(monthly_cap)
    month_cp = ingest_run.get_checkpoint("jsearch", month_key)
    used_month = int((month_cp or {}).get("checkpoint_value") or 0)
    remaining = max(0, cap_month - used_month)
    _LAST_BUDGET = {
        "month": month,
        "monthly_cap": cap_month,
        "used_month": used_month,
        "remaining_budget": remaining,
        "requests_this_run": 0,
    }
    done = rawstore.RAW / SOURCE / "jobs.json"
    snapshot = rawstore.RAW / SOURCE / "positions" / f"{day}.jsonl.gz"
    if not rawstore.full_refresh():
        # Either file can arrive first during a partial R2 push. Repair the pair locally.
        stored = ingest_run.read_status(done)
        if snapshot.exists():
            with gzip.open(snapshot, "rt", encoding="utf-8") as rows:
                saved = [json.loads(row) for row in rows]
            if not saved or any(not row.get("id") or row.get("day") != day for row in saved):
                raise ValueError("Invalid JSearch daily snapshot")
            if stored.get("jobs") != saved or stored.get("day") != day:
                write_atomic(done, {"day": day, "jobs": saved})
        elif stored.get("day") == day and stored.get("jobs"):
            write_jsonl_gz(snapshot, stored["jobs"])
        if snapshot.exists():
            if (ingest_run.get_checkpoint("jsearch") or {}).get("checkpoint_value") != day:
                ingest_run.commit_checkpoint("jsearch", checkpoint_type="last_successful_run", checkpoint_value=day)
            _LAST_SKIP_REASON = "already_fetched_today"
            print("JSearch: already read today", flush=True)
            return None
    if remaining <= 0:
        _LAST_SKIP_REASON = "monthly_budget_exhausted"
        print(f"JSearch: monthly cap {cap_month} reached ({used_month} used)", flush=True)
        return None
    http = http or rawstore.session(retries=0)  # Each request consumes quota.
    orgs = org_by_employer()
    jobs: dict[str, dict] = {}
    requests_made = 0
    try:
        for query in QUERIES:
            params = {"query": f"{query} in Sweden", "country": "se", "date_posted": "week"}
            relative = f"queries/{day}/{re.sub(r'[^a-z0-9]+', '-', query.lower())}.json"
            cached = not rawstore.full_refresh() and rawstore.verified_record(SOURCE, relative)
            try:
                if cached:
                    for row in json.loads((rawstore.RAW / SOURCE / relative).read_bytes()):
                        jobs[row["id"]] = row
                    continue
                if used_month + requests_made >= cap_month:
                    print(f"JSearch: stopping mid-batch at monthly cap {cap_month}", flush=True)
                    break
                requests_made += 1
                response = http.get(URL, params=params, timeout=(5, 15),
                                    headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST})
                response.raise_for_status()
                if getattr(response, "status_code", 200) != 200:
                    raise ValueError("Incomplete JSearch response")
                answer = response.json()
                data = answer.get("data") if isinstance(answer, dict) else None
                if not isinstance(data, dict) or answer.get("status") != "OK" or not isinstance(data.get("jobs"), list):
                    raise ValueError("JSearch invalid response")
                rows = []
                for job in data["jobs"]:
                    if not isinstance(job, dict) or not isinstance(job.get("job_id"), str) or not job["job_id"].strip():
                        raise ValueError("JSearch invalid job_id")
                    row = project(job, day=day, org_by_name=orgs)
                    rows.append(row)
                    jobs[row["id"]] = row
                if rows:
                    rawstore.store(SOURCE, relative, json.dumps(rows, allow_nan=False).encode(), url=response.url)
            except Exception as error:
                rawstore.record_error(SOURCE, relative, URL, error)
                raise
    finally:
        new_used = used_month + requests_made
        _LAST_BUDGET = {
            "month": month,
            "monthly_cap": cap_month,
            "used_month": new_used,
            "remaining_budget": max(0, cap_month - new_used),
            "requests_this_run": requests_made,
        }
        if requests_made > 0:
            ingest_run.commit_checkpoint(
                "jsearch",
                partition_key=month_key,
                checkpoint_type="cursor",
                checkpoint_value=str(new_used),
                status="ok",
            )
    if not jobs:
        raise ValueError("JSearch returned no jobs across all searches")
    found = sorted(jobs.values(), key=lambda j: j["id"])
    write_jsonl_gz(snapshot, found)
    # Keep jobs.json alongside daily snapshots for ats.py board discovery compatibility.
    write_atomic(done, {"day": day, "jobs": found})
    ingest_run.commit_checkpoint(
        "jsearch", checkpoint_type="last_successful_run", checkpoint_value=day, status="ok",
    )
    print(f"JSearch: {len(found)} jobs from {len(QUERIES)} queries ({_LAST_BUDGET['remaining_budget']} monthly budget left)", flush=True)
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
        if _LAST_BUDGET:
            prev = ingest_run.read_status(status_path)
            prev.update(_LAST_BUDGET)
            write_atomic(status_path, prev)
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
        ingest_run.record_ok(status_path, {"jobs": len(found), **_LAST_BUDGET})
        ingest_run.record_source_run(
            run_id=run_id, source_id="jsearch", started_at=started, outcome="succeeded",
            records_fetched=len(found), records_new=len(found),
            cursor_before=cp_before, cursor_after=date.today().isoformat(),
        )
    else:
        if _LAST_BUDGET:
            prev = ingest_run.read_status(status_path)
            prev.update(_LAST_BUDGET)
            prev["skip_reason"] = _LAST_SKIP_REASON or "already_fetched_today"
            write_atomic(status_path, prev)
        ingest_run.record_source_run(
            run_id=run_id, source_id="jsearch", started_at=started, outcome="skipped_cached",
            cursor_before=cp_before, cursor_after=cp_before,
            cache_reason=_LAST_SKIP_REASON or "already_fetched_today",
        )


if __name__ == "__main__":
    main()
