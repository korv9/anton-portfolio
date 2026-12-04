"""Write the job assistant's public files from the gold marts, and check them before publication.

    python platform/gold/job_assistant/export.py                  # writes frontend/public/data/job-assistant/
    python platform/gold/job_assistant/export.py --check <root>   # the delivery check of the group

ads.json holds mart_job_assistant_ads (current ads and those removed in the last 30 days, without the
text). status.json holds what moves on every run: the cursor, the last fetch, the latency and the
last week of mart_job_assistant_runs_daily, which is the record of scheduled operation. Kept apart,
ads.json stays the same while no ad changes, so an unchanged release keeps its bytes.
time-to-close.json holds mart_job_assistant_time_to_close (days from
publication to removal of the removed ads, per occupation and outcome). texts-remaining.json comes
from export_texts.py. The
marts are built by `dbt build --select tag:job_assistant` (platform/{bronze,silver,gold}/job_assistant).
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bronze.job_assistant.ads import IT_FIELD, STREAM_URL, load_ads, store_dir, write_atomic  # noqa: E402
from gold.job_assistant import export_texts  # noqa: E402
from gold.job_assistant.export_texts import iso, rows  # noqa: E402
from helpers.core import db as warehouse_db  # noqa: E402
from helpers.job_content import PHONE, instant, redact  # noqa: E402
from helpers.job_roles import facts  # noqa: E402
from helpers.job_skills import find_skills  # noqa: E402
from helpers.storage import ingest_run  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
DATABASE = Path(os.environ.get("PORTFOLIO_DB", ROOT / "warehouse/portfolio.duckdb"))
OUT = ROOT / "frontend/public/data/job-assistant"
FIELDS = ("id", "headline", "employer", "organisation_number", "municipality", "region", "occupation",
          "employment_type", "working_hours", "workplace_model", "published", "changed", "first_seen",
          "application_deadline", "removed_at", "duplicate_of", "source_url", "application_url", "content_hash",
          "expired")
OPTIONAL_FIELDS = frozenset({"workplace_model"})
RUN_DAYS = 7
MIN_ADS = 20  # the dbt var time_to_close_min_ads: below it the mart publishes no median
MIN_EXPORT_ADS = 100


def _read_jsonl(path: Path) -> list[dict]:
    """Read a JSONL file, skipping any truncated or malformed lines."""
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                out.append(item)
        except ValueError:
            continue
    return out


def pipeline(state: dict, now: datetime) -> dict:
    """The last successful fetch, and the latency of the last day's uploaded publications, for the page.

    ads.py logs every run in runs.jsonl: the last ok run there is the last fetch. pipeline.json and
    realtime_runs.jsonl are what the retired Airflow flow left in the store (removed 2026-12-02); without
    them the flow reads "hourly" and there is no latency.
    ponytail: drop the realtime fields here and in the owner tab once no stored file carries them.
    """
    folder = store_dir()
    status = ingest_run.read_status(folder / "pipeline.json")
    collect = (status.get("collect") or {}).get("ok") or {}
    runs = _read_jsonl(folder / "runs.jsonl")
    last = next((r for r in reversed(runs) if r.get("outcome") == "ok"), None)
    fetch = last and {"at": last.get("finished"), "fetched_until": state.get("fetched_until")}
    since = (now - timedelta(days=1)).isoformat()
    day = [e for e in _read_jsonl(folder / "realtime_runs.jsonl") if (e.get("finished") or "") >= since]
    latencies = sorted(e["latency"]["max_minutes"] for e in day
                       if e["stage"] == "publish" and e["outcome"] == "ok" and e.get("mode") == "r2" and e.get("latency"))
    realtime = bool(collect) and collect.get("fetched_until") == state.get("fetched_until")
    return {"flow": "realtime" if realtime else "hourly", "last_fetch": fetch,
            "latency_minutes": {"median": latencies[len(latencies) // 2] if latencies else None,
                                "publications": len(latencies)},
            "last_day": last_day(day)}


def last_day(entries: list[dict]) -> dict:
    """The last day's stage runs from realtime_runs.jsonl: cycles (collects), publications, failed
    stages, changes collected, the median seconds from collect to publish of the cycles that published
    changes (a cycle without changes publishes nothing and would only dilute it) and Workers AI neurons."""
    cycles, seconds = [], 0.0
    for e in entries:
        seconds = (0.0 if e["stage"] == "collect" else seconds) + e.get("seconds", 0)
        if e["stage"] == "publish" and e["outcome"] == "ok" and (e.get("latency") or {}).get("changes"):
            cycles.append(seconds)
    cycles.sort()
    return {"runs": sum(1 for e in entries if e["stage"] == "collect" and e["outcome"] == "ok"),
            "published": sum(1 for e in entries if e["stage"] == "publish" and e["outcome"] == "ok"),
            "failed": sum(1 for e in entries if e["outcome"].startswith("failed")),
            "changes": sum(e.get("new", 0) + e.get("changed", 0) + e.get("removed", 0)
                           for e in entries if e["stage"] == "collect" and e["outcome"] == "ok"),
            "run_seconds_median": round(cycles[len(cycles) // 2], 1) if cycles else None,
            "workers_ai_neurons": round(sum(e.get("workers_ai_neurons") or 0 for e in entries), 2)}


def status(db, state: dict, now: datetime) -> dict:
    """status.json: the cursor, the pipeline's freshness and the last week of runs."""
    since = (now - timedelta(days=RUN_DAYS)).date()
    runs = [{k: iso(v) for k, v in r.items()}
            for r in rows(db, f"select * from gold.mart_job_assistant_runs_daily where day >= '{since}' order by day")]
    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
            "fetched_until": state.get("fetched_until"), "pipeline": pipeline(state, now), "runs": runs}


def build(db, now: datetime) -> dict:
    ads = [{"id" if k == "ad_id" else k: iso(v) for k, v in r.items()}
           for r in rows(db, "select * from gold.mart_job_assistant_ads order by published desc nulls last, ad_id desc")]
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "source": {"name": "Arbetsförmedlingen JobTech, JobSearch and JobStream", "url": STREAM_URL,
                   "licence": "CC0 1.0", "occupation_field": {"id": IT_FIELD, "label": "Data/IT"}},
        "counts": {"current": sum(1 for r in ads if not r["removed_at"] and not r["expired"]),
                   "removed": sum(1 for r in ads if r["removed_at"]),
                   "duplicates": sum(1 for r in ads if r["duplicate_of"])},
        "ads": ads,
    }


def time_to_close(db, now: datetime) -> dict:
    """Days from publication to removal, per occupation ('all' for every one) and outcome."""
    found = rows(db, """select occupation, outcome, ads, median_days_open
        from gold.mart_job_assistant_time_to_close
        order by occupation = 'all' desc, ads desc, occupation, outcome""")
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "source": "gold.mart_job_assistant_time_to_close (JobTech JobStream, Data/IT ads)",
        "window_days": 30,
        "min_ads": MIN_ADS,
        "method": ("The Data/IT ads JobTech removed in the last 30 days, each counted once (later "
                   "copies left out): days from the publication day to the removal day, Stockholm "
                   "time. before_deadline: removed before the application deadline, which usually "
                   "means filled or withdrawn; to_deadline: removed at or after it; no_deadline: no "
                   "deadline given. The median is shown only over at least 20 ads. Ads removed "
                   "earlier than 30 days ago are not in the window, so long-running ads weigh more "
                   "than in a full cohort."),
        "rows": found,
    }


def links_only(db, now: datetime) -> dict:
    """links.json: the current ads only other job boards carry (mart_job_links_only), with JobTech's
    short summary (contact details redacted) but not the ad's text; each links to the boards that
    hold it, as JobTech asks of JobAd Links users. features and facts come from the headline, the
    summary and the enrichment's competences, as the board's own ads get them from their text."""
    found = []
    for r in rows(db, "select * from gold.mart_job_links_only order by published desc nulls last, link_id"):
        brief = redact(r.get("brief") or "")[0] or None
        said = "\n".join([r["headline"] or "", brief or "", *(r.get("competencies") or [])])
        found.append({**{k: iso(v) for k, v in r.items() if k not in ("links", "brief", "competencies", "experience")},
                      "brief": brief, "features": sorted({s for s, _ in find_skills(said)}),
                      "facts": facts(r["headline"] or "", "\n".join([brief or "", r.get("experience") or ""])),
                      "links": [{"site": x["site"], "url": x["url"]} for x in (r["links"] or [])
                                if str(x.get("url") or "").startswith("https://")]})
    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
            "source": {"name": "Arbetsförmedlingen JobTech, JobAd Links", "licence": "CC0 1.0"},
            "ads": [a for a in found if a["links"]]}


def links_problems(data: dict) -> list[str]:
    out = []
    ids = [a["link_id"] for a in data.get("ads", [])]
    if len(ids) != len(set(ids)):
        out.append("links.json: duplicate link ids")
    if any(not a["links"] for a in data.get("ads", [])):
        out.append("links.json: an ad without an https link")
    if re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", json.dumps(data, ensure_ascii=False), re.I):
        out.append("links.json: an e-mail address is present")
    if any(re.search(PHONE, a.get("brief") or "") for a in data.get("ads", [])):
        out.append("links.json: a phone number in a summary")
    return out


def problems(data: dict, now: datetime, *, min_ads: int = MIN_EXPORT_ADS) -> list[str]:
    out = []
    if data.get("schema_version") != 1 or not isinstance(data.get("ads"), list):
        return ["ads.json: schema_version 1 with an ads list is required"]
    generated = instant(data.get("generated_at") or "")
    if not generated or not timedelta(0) <= now - generated <= timedelta(days=2):
        out.append("ads.json: generated_at is missing or older than two days")
    if not data["ads"]:
        out.append("ads.json: no ads")
    else:
        if len(data["ads"]) < min_ads:
            out.append(f"ads.json: too few ads ({len(data['ads'])} < {min_ads})")
        if not any(not a.get("removed_at") and not a.get("expired") for a in data["ads"]):
            out.append("ads.json: no current open ads")
    ids = [a.get("id") for a in data["ads"]]
    id_set = set(ids)
    if len(ids) != len(id_set):
        out.append("ads.json: duplicate ad ids")
    required = set(FIELDS) - OPTIONAL_FIELDS
    allowed = set(FIELDS)
    for a in data["ads"]:
        if not (required <= set(a) <= allowed):
            out.append(f"ad {a.get('id')}: fields differ from the contract")
            break
        if not str(a["source_url"]).startswith("https://"):
            out.append(f"ad {a['id']}: source_url is not https")
        if a["duplicate_of"] and a["duplicate_of"] not in id_set:
            out.append(f"ad {a['id']}: duplicate_of points at a missing ad")
    if re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", json.dumps(data["ads"], ensure_ascii=False), re.I):
        out.append("ads.json: an e-mail address is present")
    return out


def status_problems(status: dict) -> list[str]:
    out = []
    if not ((status.get("pipeline") or {}).get("last_fetch") or {}).get("at"):
        out.append("status.json: pipeline.last_fetch is missing")
    if not any(r["runs_ok"] for r in status.get("runs") or []):
        out.append("status.json: no successful run in the last week")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=Path, help="delivery root to check instead of writing")
    args = ap.parse_args()
    now = datetime.now(timezone.utc)
    if args.check:
        def read(name):
            return json.loads((args.check / "job-assistant" / name).read_text(encoding="utf-8"))
        data = read("ads.json")
        found = (problems(data, now) + status_problems(read("status.json"))
                 + export_texts.problems(read("texts-remaining.json"), data) + links_problems(read("links.json")))
        print("\n".join(found) or "job-assistant: valid")
        sys.exit(1 if found else 0)
    state = json.loads((store_dir() / "state.json").read_text(encoding="utf-8"))
    store = load_ads(store_dir() / "ads.json")
    with warehouse_db.connect(DATABASE) as db:
        data = build(db, now)
        current = status(db, state, now)
        closing = time_to_close(db, now)
        others = links_only(db, now)
        remaining = export_texts.build(db, data["generated_at"],
                                       {k for k, r in store.items() if r.get("names_checked") != r["content_hash"]})
    found = (problems(data, now) + status_problems(current) + export_texts.problems(remaining, data)
             + links_problems(others))
    if found:
        sys.exit("\n".join(found))
    for name, value in (("texts-remaining.json", remaining), ("time-to-close.json", closing), ("links.json", others),
                        ("ads.json", data), ("status.json", current)):
        write_atomic(OUT / name, value)
    print(f"{OUT}: {len(data['ads'])} ads, {len(remaining['texts'])} texts, "
          f"{data['counts']}")


if __name__ == "__main__":
    main()
