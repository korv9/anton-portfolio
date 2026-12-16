"""Swedish public IT contract awards from TED, the EU's tender journal, per month.

    python platform/bronze/job_assistant/ted.py [--since 2024-01]

A supplier that wins a public IT contract often hires for it in the months after. TED's search API
(api.ted.europa.eu/v3, no key) is asked for contract award notices (can-standard) with a Swedish
buyer under CPV 72000000 (IT services) or 48000000 (software); the CPV term also matches every
code below them (on 2026-12-02, 647 of 2,120 matched notices named only a sub-code). One file per
publication month, raw/ted/awards/<YYYY-MM>.json: a JSON array, one object per notice with the
fields in FIELDS, kept with its provenance line (the exact query and pages). A month is fetched
again until it has been complete for a week, then never.

Silver and gold read the files (stg_ted_awards, fct_org_ted_awards): one row per notice and winner,
keyed by the winner's organisation number. winner-identifier is as TED gives it: a Swedish
organisation number with or without its hyphen, or a VAT number SE<number>01.

A failure (TED down, a month not read completely) is recorded in raw/ted/status.json and the run
exits 3, which the pipeline tolerates: the months already stored stay, and the ad board is not held
up by an optional source.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone

from bronze.job_assistant._store import write_atomic  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

SOURCE = "ted"
URL = "https://api.ted.europa.eu/v3/notices/search"
# The procedure's and the lots' titles and descriptions: what the contract is for, read for the
# technologies the job search's vocabulary names (stg_ted_awards, int_ted_notice_skills).
FIELDS = ["publication-number", "publication-date", "winner-identifier", "winner-name", "buyer-identifier",
          "buyer-name", "classification-cpv", "result-value-notice", "result-value-cur-notice", "ojs-number",
          "title-proc", "description-proc", "title-lot", "description-lot"]
QUERY = ("organisation-country-buyer=SWE AND classification-cpv IN (72000000 48000000) "
         "AND notice-type=can-standard AND publication-date>={lo} AND publication-date<{hi}")
PAGE = 250
SETTLED = timedelta(days=7)
DEGRADED = ingest_run.DEGRADED


def months(since: str, today: date) -> list[str]:
    y, m = map(int, since.split("-"))
    out = []
    while (y, m) <= (today.year, today.month):
        out.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def bounds(month: str) -> tuple[date, date]:
    lo = date.fromisoformat(f"{month}-01")
    return lo, (lo + timedelta(days=32)).replace(day=1)


def settled(month: str, today: date) -> bool:
    return bounds(month)[1] + SETTLED <= today


def query(month: str) -> str:
    lo, hi = bounds(month)
    return QUERY.format(lo=lo.strftime("%Y%m%d"), hi=hi.strftime("%Y%m%d"))


def fetch_month(http, month: str) -> tuple[list[dict], int]:
    """The month's notices, projected to FIELDS, and the pages read."""
    notices, pages = [], 0
    seen = set()
    total = None
    while True:
        pages += 1
        response = http.post(URL, json={"query": query(month), "fields": FIELDS, "limit": PAGE, "page": pages},
                             timeout=(10, 30))
        response.raise_for_status()
        answer = response.json()
        if not isinstance(answer.get("notices"), list):
            raise ValueError(f"TED {month}: no notices list in the answer")
        count = answer.get("totalNoticeCount")
        if type(count) is not int or count < 0 or (total is not None and count != total):
            raise ValueError(f"TED {month}: missing, invalid or changed totalNoticeCount")
        total = count
        for notice in answer["notices"]:
            number = notice.get("publication-number")
            if not isinstance(number, str) or not number.strip() or number in seen:
                raise ValueError(f"TED {month}: missing or duplicate publication number")
            seen.add(number)
            notices.append({k: notice.get(k) for k in FIELDS})
        if len(notices) >= total or len(answer["notices"]) < PAGE:
            break
        time.sleep(1)
    if total != len(notices):
        raise ValueError(f"TED {month}: {len(notices)} notices read of {total}")
    return notices, pages


def run(since: str, http=None, today: date | None = None) -> dict:
    http = http or rawstore.session()
    today = today or date.today()
    fetched = kept = count = 0
    for month in months(since, today):
        relative = f"awards/{month}.json"
        record = rawstore.verified_record(SOURCE, relative)
        # A month stored with other fields is read again, once, with these.
        if settled(month, today) and record and (record.get("body") or {}).get("fields") == FIELDS:
            kept += 1
            continue
        notices, pages = fetch_month(http, month)
        if not notices and record and json.loads((rawstore.RAW / SOURCE / relative).read_text(encoding="utf-8")):
            raise ValueError(f"TED {month}: empty response for a previously populated month")
        payload = json.dumps(notices, ensure_ascii=False, sort_keys=True).encode("utf-8")
        rawstore.store(SOURCE, relative, payload, url=URL, method="POST",
                       body={"query": query(month), "fields": FIELDS, "limit": PAGE, "pages": pages})
        fetched += 1
        count += len(notices)
        time.sleep(1)
    return {"months_fetched": fetched, "months_kept": kept, "notices": count}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--since", default=f"{date.today().year - 2}-01", help="first month, YYYY-MM")
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    status_path = rawstore.RAW / SOURCE / "status.json"
    status = json.loads(status_path.read_text(encoding="utf-8")) if status_path.exists() else {}
    run_id = ingest_run.new_run_id()
    started = ingest_run.utc_now()
    cp_before = (ingest_run.get_checkpoint("ted_awards") or {}).get("checkpoint_value")
    try:
        found = run(args.since)
    except Exception as error:  # an optional source: record, keep what is stored, do not stop the subject
        ingest_run.record_error(status_path, error, stamp=stamp)
        ingest_run.record_checkpoint_failure("ted_awards", checkpoint_type="cursor", last_run_id=run_id, status="degraded")
        ingest_run.record_source_run(
            run_id=run_id, source_id="ted_awards", started_at=started, outcome="degraded",
            cursor_before=cp_before, cursor_after=cp_before,
            error_code=type(error).__name__, error_message=str(error),
        )
        print(f"TED failed, stored months kept: {type(error).__name__}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    write_atomic(status_path, {**status, "last_ok": stamp, **found})
    cp_after = date.today().strftime("%Y-%m")
    ingest_run.commit_checkpoint("ted_awards", checkpoint_type="cursor", checkpoint_value=cp_after, last_run_id=run_id, status="ok")
    ingest_run.record_source_run(
        run_id=run_id, source_id="ted_awards", started_at=started, outcome="succeeded",
        records_fetched=found.get("notices", 0), cursor_before=cp_before, cursor_after=cp_after,
    )
    print(f"TED: {found}", flush=True)


if __name__ == "__main__":
    main()
