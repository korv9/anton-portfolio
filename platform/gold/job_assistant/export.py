"""Write the job assistant's public files from the gold marts, and check them before publication.

    python platform/gold/job_assistant/export.py                  # writes frontend/public/data/job-assistant/
    python platform/gold/job_assistant/export.py --check <root>   # the delivery check of the group

ads.json holds Platsbanken store ads from fact_job_ad (current ads and those removed in the last 30 days, without the
text). status.json holds what moves on every run: the cursor, the last fetch, the latency and the
last week of fact_source_run, which is the record of scheduled operation. Kept apart,
ads.json stays the same while no ad changes, so an unchanged release keeps its bytes.
preview.json is its newest open ads, a few kilobytes a phone shows while the full files load.
time-to-close.json holds mart_job_ad_time_to_close (days from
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

import duckdb

from bronze.job_assistant.ads import IT_FIELD, STREAM_URL, load_ads, store_dir, write_atomic  # noqa: E402
from gold.job_assistant import export_texts  # noqa: E402
from gold.job_assistant.export_texts import iso, rows  # noqa: E402
from gold.job_assistant.places import matcher  # noqa: E402
from helpers.core import db as warehouse_db  # noqa: E402
from helpers import early_career  # noqa: E402
from helpers.job_content import PHONE, instant, public_url, redact  # noqa: E402
from helpers.job_roles import facts  # noqa: E402
from helpers.job_skills import find_skills  # noqa: E402
from helpers.storage import rawstore  # noqa: E402
from helpers.vacancy_dedup import safe_external_id  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
DATABASE = Path(os.environ.get("PORTFOLIO_DB", ROOT / "warehouse/portfolio.duckdb"))
OUT = ROOT / "frontend/public/data/job-assistant"
FIELDS = ("id", "headline", "employer", "organisation_number", "municipality", "region", "occupation",
          "employment_type", "working_hours", "workplace_model", "published", "changed", "first_seen",
          "application_deadline", "removed_at", "duplicate_of", "source_url", "application_url", "content_hash",
          "expired", "review_aliases")
# content_hash is no longer exported (a third of the download, never read by the page); releases
# published before that still carry it and have to pass --check.
OPTIONAL_FIELDS = frozenset({"workplace_model", "review_aliases", "content_hash"})
PREVIEW_FIELDS = ("id", "headline", "employer", "municipality", "region", "occupation", "published")
PREVIEW_ADS = 150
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


def pipeline(state: dict) -> dict:
    """The last successful fetch from _state/source_runs.jsonl (falling back to runs.jsonl)."""
    source_runs = _read_jsonl(rawstore.RAW / "_state" / "source_runs.jsonl")
    last_sr = next(
        (r for r in reversed(source_runs)
         if r.get("source_id") == "jobtech_jobstream" and r.get("outcome") == "succeeded"),
        None,
    )
    if last_sr:
        fetch = {"at": last_sr.get("finished_at"), "fetched_until": last_sr.get("cursor_after") or state.get("fetched_until")}
    else:
        runs = _read_jsonl(store_dir() / "runs.jsonl")
        last = next((r for r in reversed(runs) if r.get("outcome") == "ok"), None)
        fetch = last and {"at": last.get("finished"), "fetched_until": state.get("fetched_until")}
    return {
        "flow": "hourly",
        "last_fetch": fetch,
        "latency_minutes": {"median": None, "publications": 0},
    }


def status(db, state: dict, now: datetime) -> dict:
    """status.json: the cursor, the pipeline's freshness and the last week of runs."""
    since = (now - timedelta(days=RUN_DAYS)).date()
    runs = [{k: iso(v) for k, v in r.items()}
            for r in rows(db, f"""
                select
                    date_day as day,
                    count(*)::integer as runs,
                    count(*) filter (where outcome in ('succeeded', 'partial_success', 'skipped_cached', 'skipped_disabled'))::integer as runs_ok,
                    count(*) filter (where outcome in ('failed', 'degraded'))::integer as runs_failed,
                    coalesce(sum(records_new), 0)::integer as ads_new,
                    coalesce(sum(records_updated), 0)::integer as ads_changed,
                    coalesce(sum(records_closed), 0)::integer as ads_removed,
                    max(finished_at) as last_finished
                from gold.fact_source_run
                where source = 'jobtech_jobstream' and date_day >= '{since}'
                group by 1
                order by 1
            """)]
    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
            "fetched_until": state.get("fetched_until"), "pipeline": pipeline(state), "runs": runs}


def build(db, now: datetime) -> dict:
    canonical_apply: dict[str, str] = {}
    try:
        for r in rows(db, """select canonical_job_id, application_url
                             from gold.dim_job
                             where canonical_source = 'platsbanken' and application_url is not null"""):
            canonical_apply[r["canonical_job_id"]] = r["application_url"]
    except duckdb.CatalogException as exc:
        print(f"export: gold.dim_job unavailable ({exc}); skipping canonical_apply", file=sys.stderr)
    ads = []
    for r in rows(db, """
        select
            external_job_id as ad_id,
            title as headline,
            employer_as_written as employer,
            organisation_number,
            municipality,
            region,
            occupation,
            employment_type,
            working_hours,
            workplace_model,
            published_at as published,
            source_updated_at as changed,
            first_seen_at as first_seen,
            application_deadline_at as application_deadline,
            removed_at,
            duplicate_of,
            source_url,
            application_url,
            is_expired as expired
        from gold.fact_job_ad
        where source = 'platsbanken'
          and source_origin = 'store'
          and (removed_at is null or removed_at >= now() - interval 30 days)
        order by published_at desc nulls last, external_job_id desc
    """):
        item = {"id" if k == "ad_id" else k: iso(v) for k, v in r.items()}
        if not item.get("application_url") and item["id"] in canonical_apply:
            item["application_url"] = canonical_apply[item["id"]]
        ads.append(item)
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "source": {"name": "Arbetsförmedlingen JobTech, JobSearch and JobStream", "url": STREAM_URL,
                   "licence": "CC0 1.0", "occupation_field": {"id": IT_FIELD, "label": "Data/IT"}},
        "counts": {"current": sum(1 for r in ads if not r["removed_at"] and not r["expired"] and not r["duplicate_of"]),
                   "removed": sum(1 for r in ads if r["removed_at"]),
                   "duplicates": sum(1 for r in ads if r["duplicate_of"])},
        "ads": ads,
    }


def preview(data: dict) -> dict:
    """preview.json: the newest open ads of ads.json, what a phone shows while the full files load."""
    newest = [a for a in data["ads"] if a["headline"] and not (a["removed_at"] or a["expired"] or a["duplicate_of"])]
    return {"schema_version": 1, "generated_at": data["generated_at"],
            "ads": [{k: a[k] for k in PREVIEW_FIELDS} for a in newest[:PREVIEW_ADS]]}


def preview_problems(shown: dict, data: dict) -> list[str]:
    """A preview never shows an ad its own release does not have open."""
    known = {a["id"] for a in data["ads"] if not (a["removed_at"] or a["expired"] or a["duplicate_of"])}
    stray = [a["id"] for a in shown["ads"] if a["id"] not in known]
    return [f"preview.json: {len(stray)} ads are not open in ads.json, e.g. {stray[0]}"] if stray else []


def time_to_close(db, now: datetime) -> dict:
    """Days from publication to removal, per occupation ('all' for every one) and outcome."""
    found = rows(db, """select occupation, outcome, ad_count as ads, median_days_open
        from gold.mart_job_ad_time_to_close
        order by occupation = 'all' desc, ad_count desc, occupation, outcome""")
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "source": "gold.mart_job_ad_time_to_close (JobTech JobStream, Data/IT ads)",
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


def _safe_brief(text: str | None, limit: int = 280) -> str | None:
    """Redact contact details and truncate at a word boundary without slicing long numbers into phone-like tails."""
    if not text:
        return None
    cleaned = redact(text)[0]
    if len(cleaned) > limit:
        head = cleaned[:limit]
        # Avoid cutting mid-token (e.g. a 14-digit reference ID sliced to 10 digits at char 280).
        cut = head.rsplit(None, 1)[0] if any(ch.isspace() for ch in head) else head
        cleaned = redact(cut)[0]
    return cleaned or None


def _ats_listings(db, where) -> list[dict]:
    """Current open Swedish Data/IT career-board positions from fact_job_ad."""
    import hashlib
    try:
        pos_rows = rows(db, """
            with org_names as (
                select organisation_number, name
                from gold.dim_organisation
                where organisation_number is not null
            )
            select p.organisation_number, coalesce(o.name, p.board) as employer, p.board,
                   p.title, p.location_raw as location, p.source_url as url,
                   p.published_date as published, p.first_seen_date as first_seen,
                   p.description, p.employment_type, p.application_deadline_date as application_deadline
            from gold.fact_job_ad as p
            left join org_names as o using (organisation_number)
            where p.source = 'ats'
              and p.is_open
              and p.is_data_it
            order by p.published_date desc nulls last, p.first_seen_date desc, p.title""")
    except duckdb.CatalogException as exc:
        print(f"export: _ats_listings table missing ({exc}); returning empty", file=sys.stderr)
        return []
    out = []
    for r in pos_rows:
        url = str(r.get("url") or "")
        if not url.startswith("https://"):
            continue
        place = where(r.get("location"))
        raw_sys = str(r.get("board") or "ats").split("/", 1)[0].lower()
        site = {
            "teamtailor": "Teamtailor",
            "teamtailor_custom": "Teamtailor",
            "greenhouse": "Greenhouse",
            "lever": "Lever",
            "ashby": "Ashby",
            "smartrecruiters": "SmartRecruiters",
            "recruitee": "Recruitee",
            "workable": "Workable",
            "personio": "Personio",
            "varbi": "Varbi",
            "workday": "Workday",
            "jobylon": "Jobylon",
            "breezy": "Breezy HR",
            "reachmee": "ReachMee",
            "pinpoint": "Pinpoint",
            "bamboohr": "BambooHR",
            "jsonld_career_page": "Career page",
        }.get(raw_sys, raw_sys.capitalize())
        title = r.get("title") or ""
        desc = redact(r.get("description") or "")[0] if r.get("description") else ""
        brief = _safe_brief(desc, 280) if desc else None
        said = "\n".join([title, desc]) if desc else title
        ad_facts_obj = facts(title, desc)
        if ad_facts_obj.get("experience_level") != "junior":
            if ec := early_career.compact_public_summary(title, desc, existing_facts=ad_facts_obj):
                ad_facts_obj["early_career"] = ec
        out.append({
            "link_id": "ats-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16],
            "source_kind": "ats",
            "headline": title,
            "employer": r.get("employer"),
            "organisation_number": r.get("organisation_number"),
            "municipality": place[0] if place else None,
            "region": place[1] if place else None,
            "employment_type": r.get("employment_type"),
            "published": iso(r.get("published")),
            "first_seen": iso(r.get("first_seen")),
            "application_deadline": iso(r.get("application_deadline")),
            "brief": brief,
            "features": sorted({s for s, _ in find_skills(said)}),
            "facts": ad_facts_obj,
            "links": [{"site": site, "url": url}],
        })
    return out


def _jsearch_listings(where) -> list[dict]:
    """Eligible Swedish Data/IT vacancies from raw/job_jsearch/jobs.json, with redacted briefs."""
    path = rawstore.RAW / "job_jsearch" / "jobs.json"
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return []
    day = payload.get("day")
    out = []
    for j in payload.get("jobs") or []:
        if (j.get("country") or "").upper() != "SE":
            continue
        links = [u for u in (j.get("links") or []) if str(u).startswith("https://")]
        if not links or not j.get("id"):
            continue
        title = j.get("title") or ""
        brief = redact(j.get("brief") or "")[0] or None
        said = "\n".join([title, brief or ""])
        place = where(j.get("city"))
        pub_site = j.get("publisher") or "JSearch"
        # Prefer direct employer apply_options first, then publisher URL, then remaining links
        apply_opts = sorted(
            [o for o in (j.get("apply_options") or []) if isinstance(o, dict) and str(o.get("apply_link") or "").startswith("https://")],
            key=lambda o: not bool(o.get("is_direct")),
        )
        link_objs: list[dict] = []
        seen_u: set[str] = set()
        for opt in apply_opts:
            u = opt["apply_link"]
            if u not in seen_u:
                seen_u.add(u)
                label = opt.get("publisher") or ("Direct" if opt.get("is_direct") else pub_site)
                link_objs.append({"site": label, "url": u})
        for u in links:
            if u not in seen_u:
                seen_u.add(u)
                link_objs.append({"site": pub_site, "url": u})
        out.append({
            "link_id": safe_external_id("jsearch-", str(j["id"])),
            "source_kind": "jsearch",
            "headline": title,
            "employer": j.get("employer"),
            "organisation_number": j.get("organisation_number"),
            "municipality": place[0] if place else (j.get("city") or None),
            "region": place[1] if place else None,
            "employment_type": None,
            "published": j.get("posted"),
            "first_seen": day,
            "application_deadline": None,
            "brief": brief,
            "features": sorted({s for s, _ in find_skills(said)}),
            "facts": facts(title, brief or ""),
            "links": link_objs[:4],
        })
    return out


def links_only(db, now: datetime) -> dict:
    """links.json: canonical external vacancies from JobAd Links, ATS boards and JSearch,
    deduplicated against Platsbanken and each other via gold.dim_job."""
    where = matcher(dict(db.execute(
        "select municipality, any_value(region) from gold.dim_location "
        "where municipality is not null and region is not null group by 1").fetchall()))
    by_ext_id: dict[str, dict] = {}
    for r in rows(db, """
        select
            raw_external_id as link_id,
            title as headline,
            employer_as_written as employer,
            municipality,
            region,
            employment_type,
            published_date as published,
            first_seen_date as first_seen,
            application_deadline_date as application_deadline,
            brief,
            competencies,
            experience,
            links_json,
            organisation_number
        from gold.fact_job_ad
        where source = 'job_links' and is_links_only
        order by published_date desc nulls last, raw_external_id
    """):
        brief = redact(r.get("brief") or "")[0] or None
        said = "\n".join([r["headline"] or "", brief or "", *(r.get("competencies") or [])])
        raw_links = json.loads(r["links_json"]) if r.get("links_json") else []
        item = {**{k: iso(v) for k, v in r.items() if k not in ("links_json", "brief", "competencies", "experience")},
                "source_kind": "job_links",
                "brief": brief, "features": sorted({s for s, _ in find_skills(said)}),
                "facts": facts(r["headline"] or "", "\n".join([brief or "", r.get("experience") or ""])),
                "links": [{"site": x.get("site"), "url": x["url"]} for x in raw_links
                          if isinstance(x, dict) and public_url(x.get("url"))]}
        by_ext_id[safe_external_id("links-", str(r["link_id"]))] = item
    for extra in _ats_listings(db, where) + _jsearch_listings(where):
        by_ext_id.setdefault(extra["link_id"], extra)

    canonical_rows = rows(db, """
        select canonical_job_id, canonical_source, organisation_number,
               employer_name as employer, title as headline,
               municipality, region,
               published_date as published_at,
               first_seen_date as first_seen_at,
               application_deadline_date as application_deadline,
               source_url, application_url, merged_ids_json
        from gold.dim_job
        where canonical_source <> 'platsbanken' and current_status = 'open' and is_data_it
        order by published_date desc nulls last, canonical_job_id
    """)
    refs_by_cid: dict[str, list[dict]] = {}
    for ref in rows(db, """
        select canonical_job_id, source, source_url, application_url
        from gold.fact_job_ad
        where canonical_job_id is not null and is_open
    """):
        refs_by_cid.setdefault(ref["canonical_job_id"], []).append(ref)

    found = []
    for c in canonical_rows:
        cid = c["canonical_job_id"]
        base = by_ext_id.get(cid)
        merged_ids = json.loads(c["merged_ids_json"]) if c.get("merged_ids_json") else [cid]
        if base:
            item = dict(base)
            item["canonical_id"] = cid
            if not item.get("organisation_number") and c.get("organisation_number"):
                item["organisation_number"] = c["organisation_number"]
            # A JSearch listing carries the day of its snapshot, which moves with every fetch.
            if item["source_kind"] == "jsearch" and c.get("first_seen_at"):
                item["first_seen"] = iso(c["first_seen_at"])
            if len(merged_ids) > 1:
                item["merged_ids"] = merged_ids
        else:
            title = c.get("headline") or ""
            links_list = []
            seen_u: set[str] = set()
            for ref in refs_by_cid.get(cid, []):
                u = ref.get("application_url") or ref.get("source_url")
                if u and str(u).startswith("https://") and u not in seen_u:
                    seen_u.add(u)
                    links_list.append({"site": ref.get("source") or c["canonical_source"], "url": u})
            item = {
                "link_id": cid.removeprefix("links-") if c["canonical_source"] == "job_links" else cid,
                "canonical_id": cid,
                "source_kind": c["canonical_source"],
                "headline": title,
                "employer": c.get("employer"),
                "organisation_number": c.get("organisation_number"),
                "municipality": c.get("municipality"),
                "region": c.get("region"),
                "employment_type": None,
                "published": iso(c.get("published_at")),
                "first_seen": iso(c.get("first_seen_at")),
                "application_deadline": iso(c.get("application_deadline")),
                "brief": None,
                "features": sorted({s for s, _ in find_skills(title)}),
                "facts": facts(title, ""),
                "links": links_list,
            }
            if len(merged_ids) > 1:
                item["merged_ids"] = merged_ids
        if item.get("links"):
            found.append(item)

    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
            "source": {"name": "Arbetsförmedlingen JobTech (JobAd Links), employer ATS boards and JSearch", "licence": "CC0 1.0"},
            "ads": found}


def attach_review_aliases(db, ads: list[dict], external: list[dict]) -> None:
    """Expose previous client keys only for explicit, unambiguous cross-source matches."""
    winners = {row["id"]: row for row in ads}
    occupied = set(winners)
    for row in external:
        key = row["link_id"]
        occupied.add("links-" + key)
        winners[safe_external_id("links-", key) if row["source_kind"] == "job_links" else key] = row
    claims: dict[str, set[str]] = {}
    for cid, source, source_id in db.execute("""
        select canonical_job_id, source, external_job_id
        from gold.fact_job_ad
        where canonical_job_id is not null
          and source <> 'platsbanken'
          and match_rule in ('platsbanken_id', 'ats_requisition_id', 'application_url')
    """).fetchall():
        # Clients have always prefixed every links.json key, including ATS and JSearch.
        alias = source_id if source == "job_links" else "links-" + source_id
        if alias not in occupied and re.fullmatch(r"links-[0-9A-Za-z_-]{1,74}", alias):
            claims.setdefault(alias, set()).add(cid)
    for alias, owners in sorted(claims.items()):
        if len(owners) == 1 and (row := winners.get(next(iter(owners)))):
            row.setdefault("review_aliases", []).append(alias)


def links_problems(data: dict) -> list[str]:
    out = []
    ids = [a["link_id"] for a in data.get("ads", [])]
    if len(ids) != len(set(ids)):
        out.append("links.json: duplicate link ids")
    if any(not a["links"] for a in data.get("ads", [])):
        out.append("links.json: an ad without an https link")
    if re.search(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", json.dumps(data, ensure_ascii=False), re.I):
        out.append("links.json: an e-mail address is present")
    phone_sources = sorted({
        str(a.get("source_kind") or "unknown")
        for a in data.get("ads", [])
        if re.search(PHONE, a.get("brief") or "")
    })
    if phone_sources:
        out.append(f"links.json: a phone number in a summary (sources: {', '.join(phone_sources)})")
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


def source_intelligence(db, now: datetime) -> dict:
    """source-intelligence.json: per-source coverage, exclusivity, overlap, latency and gaps."""
    sources = []
    for r in rows(db, "select * from gold.mart_source_performance"):
        item = {k: v for k, v in r.items() if k != "overlap_matrix_json"}
        item["overlap_matrix"] = json.loads(r.get("overlap_matrix_json") or "{}")
        sources.append(item)
    gaps = [
        r for r in rows(db, "select * from gold.mart_source_coverage_gap")
        if str(r.get("dimension_key") or "").strip()
    ]
    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "sources": sources,
        "coverage_gaps": gaps,
    }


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
        # Releases before 2026-12-23 have no preview.json.
        if (args.check / "job-assistant" / "preview.json").exists():
            found += preview_problems(read("preview.json"), data)
        print("\n".join(found) or "job-assistant: valid")
        sys.exit(1 if found else 0)
    state = json.loads((store_dir() / "state.json").read_text(encoding="utf-8"))
    store = load_ads(store_dir() / "ads.json")
    with warehouse_db.connect(DATABASE) as db:
        data = build(db, now)
        current = status(db, state, now)
        closing = time_to_close(db, now)
        others = links_only(db, now)
        attach_review_aliases(db, data["ads"], others["ads"])
        intel = source_intelligence(db, now)
        unchecked = {k for k, r in store.items() if r.get("names_checked") != r["content_hash"]}
        checked_hashes = {k: r["names_checked"] for k, r in store.items() if r.get("names_checked") == r["content_hash"]}
        remaining = export_texts.build(db, data["generated_at"], unchecked, checked_hashes=checked_hashes)
    found = (problems(data, now) + status_problems(current) + export_texts.problems(remaining, data)
             + links_problems(others))
    if found:
        sys.exit("\n".join(found))
    for name, value in (("texts-remaining.json", remaining), ("time-to-close.json", closing), ("links.json", others),
                        ("source-intelligence.json", intel), ("ads.json", data),
                        ("preview.json", preview(data)), ("status.json", current)):
        write_atomic(OUT / name, value)
    print(f"{OUT}: {len(data['ads'])} ads, {len(remaining['texts'])} texts, "
          f"{data['counts']}")


if __name__ == "__main__":
    main()
