"""Keep the job assistant's Data/IT ads current from JobTech's JobStream, every four hours.

    python platform/bronze/job_assistant/ads.py [--stream-only | --reconcile-only] [--until 2026-10-23T14:00]

The first run reads every current Data/IT ad from JobSearch, one publication day at a time over the
last 190 days, longer than an ad stays open (JobStream's snapshot ignores the occupation filter);
later runs ask the stream for every change since the stored cursor, in windows of at most six hours.
JobStream indexes some ads well after their timestamp, past any overlap, so the first run of each
day repeats the JobSearch sweep and adds the current ads the store lacks (`reconciled` in the run
log); ads it already holds are left to the stream. Before the sweep, 8 % of current ads were missing
(2026-12-01: 2,414 of 2,633), found by comparing the store with JobAd Links (links.py). Each answer is kept as
served, with its provenance line (platform/helpers/storage/rawstore.py), under warehouse/raw/job_assistant/. The store:

    ads.json     a JSON array, one row per JobTech ad id: headline, employer, place, full public text, source
                 links, dates, content hash, removed time, duplicate group and change history
    state.json   the cursor: the local time fetched up to
    runs.jsonl   one row per run: windows, counts and outcome

A changed ad replaces its row only when its content hash differs; the old hash goes to its history.
A removed ad keeps its row with `removed_at`, so the owner's status still points at something.
ads.json is written atomically before the cursor moves, so a run stopped halfway asks for the same
window again, and the id plus hash rule makes the repeat harmless.

Each run starts `overlap` before the stored cursor (JOB_STREAM_OVERLAP_MINUTES, default 10 on the
command line), so an event JobStream indexes late is still read. An event is applied only when its
source time (the ad's `timestamp`, or `removed_date`) is not older than the one stored in
`source_updated`, so a repeated or late answer never undoes a newer state. JobStream allows one
request a minute: windows after the first wait `SPACING`. An answer that is not a JSON list is an
error and stops the run before the cursor moves; an empty list is a valid answer with no changes.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests
from urllib3.util.retry import Retry

from helpers.storage import checkpoints, rawstore  # noqa: E402
from bronze.job_assistant._store import (  # noqa: E402
    SOURCE,
    load_ads,
    save_ads,
    store_dir,
    write_atomic,
)
from bronze.jobtech.ingest_jobs import API as SEARCH_URL, fetch_search  # noqa: E402
from helpers.job_content import instant, public_text, public_url, redact  # noqa: E402

STREAM_URL = "https://jobstream.api.jobtechdev.se"
IT_FIELD = "apaJ_2ja_LuF"  # JobTech's occupation field Data/IT
LOCAL = ZoneInfo("Europe/Stockholm")
WINDOW = timedelta(hours=6)
STAMP = "%Y-%m-%dT%H:%M:%S"
ATTEMPTS = 3
BOOTSTRAP_DAYS = 190
SPACING = 61  # seconds between JobStream requests; its rate limit is one a minute
pause = time.sleep


def _to_local_stamp(value: str) -> str:
    """Normalize an ISO timestamp string to Stockholm local time (matching JobTech's STAMP format)."""
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone(LOCAL)
    return parsed.strftime(STAMP)


def fold(text: str) -> str:
    return " ".join((text or "").split()).casefold()


def object_field(value) -> dict:
    """Optional JobTech objects can arrive as null or a one-element list."""
    if isinstance(value, list):
        value = value[0] if value else None
    if value is None or value == "":
        return {}
    if not isinstance(value, dict):
        raise ValueError("JobTech expected an object")
    return value


def skills(value) -> list[str]:
    items = object_field(value).get("skills") or []
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list):
        raise ValueError("JobTech invalid skills")
    return [s["label"] for s in items if isinstance(s, dict) and isinstance(s.get("label"), str) and s["label"]]


def project(ad: dict, seen: str) -> dict:
    """The public row of one JobStream ad: what the review list shows, nothing else."""
    text, origin, redactions = public_text(ad)
    place = object_field(ad.get("workplace_address"))
    employer = object_field(ad.get("employer"))
    number = employer.get("organization_number")
    if type(number) is int:
        number = str(number)
    row = {
        "id": str(ad["id"]),
        "headline": ad.get("headline") or "",
        "employer": employer.get("name") or employer.get("workplace") or "",
        "organisation_number": number,
        "municipality": place.get("municipality"),
        "region": place.get("region"),
        "country_code": place.get("country_code"),
        "occupation": object_field(ad.get("occupation")).get("label"),
        "employment_type": object_field(ad.get("employment_type")).get("label"),
        "working_hours": object_field(ad.get("working_hours_type")).get("label"),
        # Distansarbete, Hybridarbete or Arbete på plats: JobSearch answers carry it, JobStream's do not.
        "workplace_model": object_field(ad.get("workplace_model")).get("label"),
        "description": text,
        "text_origin": origin,
        "contact_redactions": redactions,
        "must_have": skills(ad.get("must_have")),
        "nice_to_have": skills(ad.get("nice_to_have")),
        "source_url": public_url(ad.get("webpage_url")) or f"https://arbetsformedlingen.se/platsbanken/annonser/{ad['id']}",
        "application_url": public_url(object_field(ad.get("application_details")).get("url")),
        "employer_url": public_url(employer.get("url")),
        "application_deadline": ad.get("application_deadline") or None,
        "published": ad.get("publication_date"),
        "changed": source_time(ad),
    }
    for key in ("headline", "employer", "organisation_number", "municipality", "region", "country_code",
                "occupation", "employment_type", "working_hours", "workplace_model"):
        if row[key] is not None and not isinstance(row[key], str):
            raise ValueError(f"JobTech invalid {key}")
    hashes(row)
    row["first_seen"] = seen
    return row


def hashes(row: dict) -> None:
    """Set the content hash (what the review list shows) and the duplicate key of a public row."""
    shown = {k: row[k] for k in ("headline", "employer", "municipality", "region", "description",
                                 "application_deadline", "employment_type", "working_hours",
                                 "must_have", "nice_to_have", "application_url")}
    row["content_hash"] = hashlib.sha256(json.dumps(shown, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    row["duplicate_key"] = hashlib.sha256(
        "\n".join(map(fold, (row["employer"], row["headline"], row["description"]))).encode()).hexdigest()


def reredact(ads: dict) -> int:
    """Apply the current e-mail and phone redaction to stored texts; returns how many rows changed.

    A wider pattern (job_content.PHONE) then also covers ads stored before it, without a refetch.
    """
    changed = 0
    for row in ads.values():
        text, n = redact(row.get("description") or "")
        if n:
            row.update(description=text, contact_redactions=(row.get("contact_redactions") or 0) + n)
            hashes(row)
            changed += 1
    return changed


def source_time(ad: dict) -> str | None:
    """When the source changed this ad, as a local STAMP: removed_date, or the ad's timestamp."""
    if ad.get("removed"):
        when = instant(ad.get("removed_date"))
        if not when:
            raise ValueError("JobTech invalid removed_date")
        return when.astimezone(LOCAL).strftime(STAMP)
    stamp = ad.get("timestamp")
    if stamp is None:
        return None
    if not str(stamp).isdecimal() or len(str(stamp)) != 13:
        raise ValueError("JobTech expected timestamp in milliseconds")
    return datetime.fromtimestamp(int(stamp) / 1000, LOCAL).strftime(STAMP)


def apply(ads: dict, items: list[dict], seen: str) -> dict:
    """Fold one JobStream answer into the store; returns counts. Repeating an answer changes nothing,
    and an event older than the stored state of its ad is counted as stale and skipped."""
    counts = {"new": 0, "changed": 0, "removed": 0, "unchanged": 0, "other_field": 0, "stale": 0}
    times = []  # source times of the events that changed the store, for the latency measure
    for ad in items:
        if not isinstance(ad, dict) or not str(ad.get("id")).isascii() or not str(ad.get("id")).isdigit():
            raise ValueError("JobTech invalid ad id")
        if type(ad.get("removed", False)) is not bool:
            raise ValueError("JobTech invalid removed flag")
        field = ad.get("occupation_field")
        if not isinstance(field, str):
            field = object_field(field).get("concept_id")
        if field is not None and not isinstance(field, str):
            raise ValueError("JobTech invalid occupation_field")
        key = str(ad["id"])
        old = ads.get(key)
        at = source_time(ad)
        if old and at and at < (old.get("source_updated") or old.get("changed") or ""):
            counts["stale"] += 1
            continue
        if old and at:
            old["source_updated"] = at
        if field and field != IT_FIELD:
            # An ad moved out of Data/IT is no longer current here; without removed_at it would stay forever.
            if old and not old.get("removed_at"):
                old["removed_at"] = _to_local_stamp(seen)
                old["history"].append({"at": seen, "event": "left_field"})
                counts["removed"] += 1
                times.append(at)
            counts["other_field"] += 1
            continue
        if ad.get("removed"):
            if old and not old.get("removed_at"):
                old["removed_at"] = at
                old["history"].append({"at": seen, "event": "removed"})
                counts["removed"] += 1
                times.append(at)
            continue
        if not isinstance(ad.get("headline"), str) or not ad["headline"].strip():
            raise ValueError("JobTech missing headline")
        if not instant(ad.get("publication_date")) or not at:
            raise ValueError("JobTech invalid publication_date or timestamp")
        if ad.get("application_deadline") not in (None, "") and not instant(ad["application_deadline"]):
            raise ValueError("JobTech invalid application_deadline")
        row = project(ad, seen)
        row["source_updated"] = at
        if old and not row["workplace_model"]:
            row["workplace_model"] = old.get("workplace_model")
        if old is None:
            ads[key] = {**row, "removed_at": None, "history": [{"at": seen, "event": "new", "hash": row["content_hash"]}]}
            counts["new"] += 1
            times.append(at)
        # names.py rewrites a checked text; source_hash keeps the hash JobTech's text had.
        elif (old.get("source_hash") or old["content_hash"]) != row["content_hash"] or old.get("removed_at"):
            history = old["history"] + [{"at": seen, "event": "changed", "hash": row["content_hash"]}]
            ads[key] = {**row, "first_seen": old["first_seen"], "removed_at": None, "history": history}
            counts["changed"] += 1
            times.append(at)
        else:
            counts["unchanged"] += 1
    times = sorted(t for t in times if t)
    if times:
        counts["earliest"], counts["latest"] = times[0], times[-1]
    return counts


def workplace_models(ads: dict, found: list[dict]) -> int:
    """Set the workplace model of held ads from the day's JobSearch sweep; returns how many changed.
    It is not part of the content hash, so no ad counts as changed for it."""
    changed = 0
    for ad in found:
        label = object_field(ad.get("workplace_model")).get("label")
        row = ads.get(str(ad["id"]))
        if row and label and row.get("workplace_model") != label:
            row["workplace_model"] = label
            changed += 1
    return changed


def duplicates(ads: dict) -> None:
    """Rows with the same employer, headline and text under several ids point at the lowest id.
    Removed ads preserve any previously recorded duplicate_of so historical counts do not double-count."""
    first: dict[str, str] = {}
    for key in sorted(ads, key=lambda k: (len(k), k)):
        row = ads[key]
        if row.get("removed_at"):
            row.setdefault("duplicate_of", None)
            continue
        row["duplicate_of"] = first.setdefault(row["duplicate_key"], key)
        if row["duplicate_of"] == key:
            row["duplicate_of"] = None


def fetch(http, path: str, params: dict, name: str) -> list[dict]:
    url = f"{STREAM_URL}/{path}?" + "&".join(f"{k}={v}" for k, v in params.items())
    relative = f"raw/{name}.json.gz"
    for attempt in range(1, ATTEMPTS + 1):
        try:
            response = http.get(url, timeout=(5, 60))
            response.raise_for_status()
            if getattr(response, "status_code", 200) != 200:
                raise ValueError("JobStream expected a complete response")
            items = json.loads(response.content)
            if not isinstance(items, list):
                raise ValueError(f"{name}: JobStream answered {type(items).__name__}, not a list")
        except (requests.RequestException, ConnectionError, TimeoutError, ValueError) as error:
            rawstore.record_error(SOURCE, relative, url, error)
            failed = getattr(error, "response", None)
            if attempt == ATTEMPTS or isinstance(error, ValueError):
                raise
            if failed is not None and failed.status_code not in (429, 500, 502, 503, 504):
                raise
            delay = Retry().get_retry_after(failed) if failed is not None else None
            if delay and delay > 120:
                raise  # Leave a long Retry-After to a later scheduled run.
            print(f"JobStream retry {attempt}: {type(error).__name__}", flush=True)
            pause(max(SPACING, delay or 0))
            continue
        rawstore.store(SOURCE, relative, response.content, url=url)
        return items
    raise AssertionError("unreachable")


def bootstrap(http, until: datetime) -> list[dict]:
    """Every current Data/IT ad, from JobSearch one publication day at a time (JobStream's snapshot
    ignores the occupation filter and returns the whole country)."""
    found: dict[str, dict] = {}
    for day in range(BOOTSTRAP_DAYS, -1, -1):
        day_lo = datetime.combine((until - timedelta(days=day)).date(), datetime.min.time())
        day_hi = min(day_lo + timedelta(days=1), until)
        pages = []

        def collect(lo: datetime, hi: datetime) -> list[dict]:
            params = {"occupation-field": IT_FIELD, "published-after": lo.strftime(STAMP),
                      "published-before": hi.strftime(STAMP), "sort": "pubdate-asc"}

            def observe(response, query):
                pages.append(response.content)
                rawstore.store(SOURCE, f"raw/search-{day_lo:%Y-%m-%d}-{len(pages)}.json", response.content,
                               url=SEARCH_URL + "?" + "&".join(f"{k}={v}" for k, v in query.items()))

            ads, coverage = fetch_search(http, params, 20, observe=observe, sleep=pause, allow_window_split=True)
            if coverage["requires_window_split"]:
                half = int((hi - lo).total_seconds()) // 2
                if half <= 0:
                    raise ValueError(f"JobSearch window {lo.strftime(STAMP)}..{hi.strftime(STAMP)} cannot be split")
                mid = lo + timedelta(seconds=half)
                return collect(lo, mid) + collect(mid, hi)
            if not coverage["complete"]:
                raise ValueError(f"JobSearch day {lo:%Y-%m-%d} was not read completely: {coverage}")
            return ads

        for ad in collect(day_lo, day_hi):
            found.setdefault(str(ad["id"]), ad)
    return list(found.values())


def run(until: datetime, http=None, now=None, overlap: timedelta = timedelta(0), *,
        mode: str = "both") -> dict:
    """Bring the store up to `until` (Stockholm local time, naive), reading from `overlap` before the
    cursor. Returns this run's record."""
    now = now or (lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    if mode not in ("stream", "reconcile", "both") or overlap < timedelta(0):
        raise ValueError("Invalid JobStream mode or overlap")
    # The stream has its own one-request-per-minute policy. JobSearch can use adapter retries.
    stream = http or rawstore.session(retries=0)
    folder = store_dir()
    ads_path, state_path = folder / "ads.json", folder / "state.json"
    ads = load_ads(ads_path)
    legacy = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    cp_stream = checkpoints.get_checkpoint(
        "jobtech_jobstream", "default", legacy_value=legacy.get("fetched_until"), checkpoint_type="stream_date",
    )
    cp_reconcile = checkpoints.get_checkpoint(
        "jobtech_jobstream", "reconcile", legacy_value=legacy.get("reconciled_on"), checkpoint_type="last_successful_run",
    )
    state: dict[str, str] = {}
    if cp_stream and cp_stream.get("checkpoint_value"):
        state["fetched_until"] = cp_stream["checkpoint_value"]
    if cp_reconcile and cp_reconcile.get("checkpoint_value"):
        state["reconciled_on"] = cp_reconcile["checkpoint_value"]
    run_id = checkpoints.new_run_id()
    reconcile = mode == "reconcile"
    cursor_key = "reconciled_on" if reconcile else "fetched_until"
    cursor_before = state.get(cursor_key)
    if reconcile and cursor_before == until.date().isoformat() and ads and state.get("fetched_until"):
        checkpoints.record_source_run(source_id="jobtech_jobsearch", run_id=run_id, started_at=now(),
                                      finished_at=now(), outcome="skipped_cached",
                                      cache_reason="already_reconciled_today")
        return {"outcome": "skipped_cached", "windows": [], "ads": len(ads),
                "current": sum(1 for r in ads.values() if not r.get("removed_at"))}
    record = {"run_id": run_id, "started": now(), "windows": [], "outcome": "running"}
    err_code: str | None = None
    try:
        if state.get("fetched_until") and not ads:
            raise ValueError("JobStream cursor has no ad store, restore the verified pair")
        if reconcile and not state.get("fetched_until"):
            raise ValueError("JobSearch reconciliation needs the initial JobStream store")
        record["re_redacted"] = 0 if reconcile else reredact(ads)
        if record["re_redacted"]:
            duplicates(ads)
            save_ads(ads_path, ads)
        if not state.get("fetched_until"):
            # The search has no cursor of its own: the stream starts a little before it was asked.
            start = until - timedelta(minutes=10)
            items = bootstrap(http or rawstore.session(retries=2), until)
            counts = apply(ads, items, now())
            if not items or not any(not row.get("removed_at") for row in ads.values()):
                raise ValueError("JobSearch bootstrap produced no current ads")
            duplicates(ads)
            save_ads(ads_path, ads)
            state = {"fetched_until": start.strftime(STAMP), "reconciled_on": until.date().isoformat()}
            write_atomic(state_path, state)
            checkpoints.commit_checkpoint(
                "jobtech_jobstream", checkpoint_type="stream_date",
                checkpoint_value=state["fetched_until"], last_run_id=run_id, status="ok",
            )
            checkpoints.commit_checkpoint(
                "jobtech_jobstream", partition_key="reconcile", checkpoint_type="last_successful_run",
                checkpoint_value=state["reconciled_on"], last_run_id=run_id, status="ok",
            )
            record["windows"].append({"snapshot": until.strftime(STAMP), "items": len(items), **counts})
        cursor = datetime.strptime(state["fetched_until"], STAMP)
        if cursor > datetime.now(LOCAL).replace(tzinfo=None):
            raise ValueError("Stored JobStream cursor is in the future")
        start = cursor - overlap
        while not reconcile and start < until:
            if record["windows"] and "from" in record["windows"][-1]:
                pause(SPACING)
            end = min(start + WINDOW, until)
            params = {"date": start.strftime(STAMP), "updated-before-date": end.strftime(STAMP),
                      "occupation-concept-id": IT_FIELD}
            items = fetch(stream, "stream", params, f"stream-{start:%Y-%m-%dT%H%M}")
            counts = apply(ads, items, now())
            duplicates(ads)
            save_ads(ads_path, ads)
            # The overlap reads behind the cursor; the cursor itself never moves back.
            cursor = max(cursor, end)
            state = {**state, "fetched_until": cursor.strftime(STAMP)}
            write_atomic(state_path, state)
            checkpoints.commit_checkpoint(
                "jobtech_jobstream", checkpoint_type="stream_date",
                checkpoint_value=state["fetched_until"], last_run_id=run_id, status="ok",
            )
            record["windows"].append({"from": start.strftime(STAMP), "to": end.strftime(STAMP),
                                      "items": len(items), **counts})
            start = end
        if mode != "stream" and state.get("reconciled_on") != until.date().isoformat():
            found = bootstrap(http or rawstore.session(retries=2), until)
            if not found:
                raise ValueError("JobSearch reconciliation produced no current ads")
            record["workplace_models"] = workplace_models(ads, found)
            missing = [ad for ad in found if str(ad["id"]) not in ads]
            counts = apply(ads, missing, now())
            duplicates(ads)
            save_ads(ads_path, ads)
            state = {**state, "reconciled_on": until.date().isoformat()}
            write_atomic(state_path, state)
            checkpoints.commit_checkpoint(
                "jobtech_jobstream", partition_key="reconcile", checkpoint_type="last_successful_run",
                checkpoint_value=state["reconciled_on"], last_run_id=run_id, status="ok",
            )
            record["windows"].append({"reconciled": until.date().isoformat(), "items": len(found), **counts})
        record["outcome"] = "ok"
    except Exception as error:
        err_code = type(error).__name__
        record["outcome"] = f"failed: {err_code}"
        checkpoints.record_checkpoint_failure(
            "jobtech_jobstream", partition_key="reconcile" if reconcile else "default",
            checkpoint_type="last_successful_run" if reconcile else "stream_date",
            fallback_value=cursor_before, last_run_id=run_id, status="failed",
        )
        raise
    finally:
        record["finished"] = now()
        record["ads"] = len(ads)
        record["current"] = sum(1 for r in ads.values() if not r.get("removed_at"))
        if not reconcile:
            rawstore.append_jsonl(folder / "runs.jsonl", record)
        checkpoints.record_source_run(
            run_id=run_id,
            source_id="jobtech_jobsearch" if reconcile else "jobtech_jobstream",
            started_at=record["started"],
            finished_at=record["finished"],
            outcome="succeeded" if record["outcome"] == "ok" else "failed",
            records_fetched=sum(w.get("items", 0) for w in record["windows"]),
            records_new=sum(w.get("new", 0) for w in record["windows"]),
            records_updated=sum(w.get("changed", 0) for w in record["windows"]),
            records_closed=sum(w.get("removed", 0) for w in record["windows"]),
            records_unchanged=sum(w.get("unchanged", 0) for w in record["windows"]),
            cursor_before=cursor_before,
            cursor_after=state.get(cursor_key),
            error_code=err_code,
        )
    return record


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--until", help="Stockholm local time to fetch up to (default: five minutes ago)")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--stream-only", dest="mode", action="store_const", const="stream")
    mode.add_argument("--reconcile-only", dest="mode", action="store_const", const="reconcile")
    args = ap.parse_args()
    until = (datetime.strptime(args.until, "%Y-%m-%dT%H:%M") if args.until
             else datetime.now(LOCAL).replace(tzinfo=None, second=0, microsecond=0) - timedelta(minutes=5))
    record = run(until, mode=args.mode or "both", overlap=timedelta(minutes=int(os.environ.get("JOB_STREAM_OVERLAP_MINUTES", "10"))))
    print(json.dumps({k: record[k] for k in ("outcome", "ads", "current")}), len(record["windows"]), "windows")


if __name__ == "__main__":
    main()
