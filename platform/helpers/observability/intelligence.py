"""Public Data Platform intelligence projection: reconciliation, source overlap, Tavily funnel,
employer coverage, ATS board health, annual-report multi-year matrix, and data quality indicators.

Strictly allowlisted aggregates and safe identifiers only. Never copy free text, URLs, raw
error messages, credentials, or personal contact information.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import unquote, urlparse

import duckdb

from helpers.core.config import RAW

SAFE_ID = re.compile(r"^[a-zA-Z0-9_./:-]{1,120}$")
SAFE_ORG = re.compile(r"^[0-9]{10}$")
SAFE_TOKEN = re.compile(r"^[a-z0-9_:]{1,48}$")
SAFE_DOMAIN = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+$")
AD_SOURCES = ("platsbanken", "job_links", "ats", "jsearch")

SOURCE_CATALOG = (
    {"id": "platsbanken", "name": "Platsbanken (JobStream)", "kind": "ad_source"},
    {"id": "job_links", "name": "JobAd Links", "kind": "ad_source"},
    {"id": "ats", "name": "Direct ATS Boards", "kind": "ad_source"},
    {"id": "jsearch", "name": "JSearch", "kind": "ad_source"},
    {"id": "web_discovery", "name": "Tavily Web Discovery", "kind": "discovery"},
    {"id": "ats_discovery", "name": "Employer ATS Discovery", "kind": "discovery"},
    {"id": "register", "name": "SCB Company Register", "kind": "employer_enrichment"},
    {"id": "annual_reports", "name": "Bolagsverket Annual Reports (Public Bulk)", "kind": "employer_enrichment"},
    {"id": "companies", "name": "Bolagsverket Company API (Optional)", "kind": "employer_enrichment"},
    {"id": "varsel", "name": "Arbetsförmedlingen Varsel", "kind": "employer_enrichment"},
    {"id": "ted", "name": "TED Public Procurement", "kind": "contract"},
    {"id": "industry", "name": "Industry AI Classification", "kind": "ai_classification"},
    {"id": "seniority", "name": "Seniority AI Classification", "kind": "ai_classification"},
    {"id": "ted_nlp", "name": "TED Contract NLP", "kind": "ai_classification"},
)


def _read_json(path: Path) -> dict:
    try:
        if path.is_file():
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        pass
    return {}


def _safe_str(val: object, limit: int = 120) -> str | None:
    if not isinstance(val, str):
        return None
    cleaned = " ".join(val.split()).strip()
    return cleaned[:limit] if cleaned else None


def _reconciliation(db) -> dict:
    """Stage-by-stage reconciliation from fact_job_ad -> dim_job -> expected published JSON."""
    by_source = []
    rows = db.execute("""
        with canonical_open as (
            select canonical_job_id, canonical_source, source_count, is_data_it, current_status
            from gold.dim_job
        ),
        source_stats as (
            select
                f.source,
                count(*)::bigint as total_rows,
                count(*) filter (where f.source_origin = 'archive')::bigint as archive_rows,
                count(*) filter (where f.source_origin = 'store')::bigint as store_rows,
                count(*) filter (where f.source_origin = 'store' and f.is_duplicate)::bigint as duplicate_exact,
                count(*) filter (where f.source_origin = 'store' and not f.is_duplicate and not f.is_open)::bigint as expired_or_removed,
                count(*) filter (where f.source_origin = 'store' and not f.is_duplicate and f.is_open)::bigint as open_rows,
                count(*) filter (where f.source_origin = 'store' and not f.is_duplicate and f.is_open and not coalesce(f.is_in_sweden_active, true))::bigint as unsupported_location,
                count(*) filter (where f.source_origin = 'store' and not f.is_duplicate and f.is_open and coalesce(f.is_in_sweden_active, true) and not coalesce(f.is_data_it, false))::bigint as excluded_occupation,
                count(*) filter (where f.source_origin = 'store' and not f.is_duplicate and f.is_open and coalesce(f.is_in_sweden_active, true) and coalesce(f.is_data_it, false))::bigint as open_relevant_rows,
                count(distinct f.canonical_job_id) filter (where c.current_status = 'open' and c.is_data_it and f.source_origin = 'store' and not f.is_duplicate and f.is_open)::bigint as canonical_open_it,
                count(distinct f.canonical_job_id) filter (where c.current_status = 'open' and c.is_data_it and c.canonical_source = f.source and f.source_origin = 'store' and not f.is_duplicate and f.is_open)::bigint as canonical_primary_owner,
                count(distinct f.canonical_job_id) filter (where c.current_status = 'open' and c.is_data_it and c.source_count = 1 and f.source_origin = 'store' and not f.is_duplicate and f.is_open)::bigint as exclusive_open_it
            from gold.fact_job_ad as f
            left join canonical_open as c on c.canonical_job_id = f.canonical_job_id
            where f.source in ('platsbanken', 'job_links', 'ats', 'jsearch')
            group by 1
        )
        select * from source_stats order by source
    """).fetchall()
    cols = [
        "source", "total_rows", "archive_rows", "store_rows", "duplicate_exact",
        "expired_or_removed", "open_rows", "unsupported_location", "excluded_occupation",
        "open_relevant_rows", "canonical_open_it", "canonical_primary_owner", "exclusive_open_it",
    ]
    for row in rows:
        rec = dict(zip(cols, row))
        merged_same_or_other = max(0, rec["open_relevant_rows"] - rec["canonical_primary_owner"])
        by_source.append({
            "source": rec["source"],
            "total_rows": int(rec["total_rows"]),
            "store_rows": int(rec["store_rows"]),
            "open_rows": int(rec["open_rows"]),
            "open_relevant_rows": int(rec["open_relevant_rows"]),
            "canonical_open_it": int(rec["canonical_open_it"]),
            "canonical_primary_owner": int(rec["canonical_primary_owner"]),
            "exclusive_open_it": int(rec["exclusive_open_it"]),
            "reasons": {
                "archive_history": int(rec["archive_rows"]),
                "duplicate_exact": int(rec["duplicate_exact"]),
                "expired_or_removed": int(rec["expired_or_removed"]),
                "unsupported_location": int(rec["unsupported_location"]),
                "excluded_occupation": int(rec["excluded_occupation"]),
                "merged_to_canonical": int(merged_same_or_other),
            },
        })

    # Reconcile dim_job open Data/IT vs published ads.json + links.json grain
    summary_row = db.execute("""
        select
            (select count(*) from gold.dim_job where current_status = 'open' and is_data_it)::bigint as dim_job_open_it,
            (select count(*) from gold.dim_job where current_status = 'open' and is_data_it and canonical_source = 'platsbanken')::bigint as dim_pb_open_it,
            (select count(*) from gold.dim_job where current_status = 'open' and is_data_it and canonical_source <> 'platsbanken')::bigint as dim_ext_open_it,
            (select count(*) from gold.fact_job_ad where source = 'platsbanken' and source_origin = 'store' and is_open and not is_duplicate)::bigint as pb_store_open_non_dup,
            (select count(*) from gold.fact_job_ad where source = 'platsbanken' and source_origin = 'store' and is_open and is_duplicate)::bigint as pb_store_open_dup
    """).fetchone()
    dim_open, dim_pb, dim_ext, pb_store_open, pb_store_dup = [int(x or 0) for x in summary_row]
    return {
        "sources": by_source,
        "summary": {
            "dim_job_open_it": dim_open,
            "dim_platsbanken_open_it": dim_pb,
            "dim_external_only_open_it": dim_ext,
            "platsbanken_store_open_non_dup": pb_store_open,
            "platsbanken_same_source_canonical_merges": max(0, pb_store_open - dim_pb),
            "platsbanken_open_exact_duplicates": pb_store_dup,
            "expected_published_total": pb_store_open + dim_ext,
        },
    }


def _source_intelligence(db, raw_root: Path) -> dict:
    """Pairwise overlap matrix, marginal loss, first-discovery attribution, and Tavily funnel."""
    # Exact pairwise overlap on active Data/IT canonical jobs
    pair_rows = db.execute("""
        with active_refs as (
            select distinct r.canonical_job_id, r.source
            from gold.fact_job_ad as r
            join gold.dim_job as j using (canonical_job_id)
            where j.current_status = 'open' and j.is_data_it
              and r.source_origin = 'store' and not r.is_duplicate and r.is_open
              and r.source in ('platsbanken', 'job_links', 'ats', 'jsearch')
        ),
        totals as (
            select source, count(*)::bigint as jobs from active_refs group by 1
        )
        select
            a.source as source_a,
            b.source as source_b,
            count(*)::bigint as shared_jobs,
            round(count(*)::double / nullif(ta.jobs, 0), 4) as pct_of_a
        from active_refs as a
        join active_refs as b on a.canonical_job_id = b.canonical_job_id
        join totals as ta on ta.source = a.source
        group by 1, 2, ta.jobs
        order by 1, 2
    """).fetchall()
    overlap_matrix = [
        {"source_a": r[0], "source_b": r[1], "shared_jobs": int(r[2]), "pct_of_a": float(r[3] or 0.0)}
        for r in pair_rows
    ]

    # Windowed metrics from mart_source_performance (7d, 30d, all)
    windows: dict[str, list[dict]] = {}
    try:
        perf_rows = db.execute("""
            select window_label, source, total_listings, unique_canonical_jobs, exclusive_jobs,
                   first_finder_count, first_finder_share, median_discovery_latency_hours,
                   data_quality_avg, run_success_rate, error_rate
            from gold.mart_source_performance
            where source in ('platsbanken', 'job_links', 'ats', 'jsearch')
            order by window_label, unique_canonical_jobs desc
        """).fetchall()
        for r in perf_rows:
            windows.setdefault(r[0], []).append({
                "source": r[1],
                "total_listings": int(r[2] or 0),
                "unique_canonical_jobs": int(r[3] or 0),
                "exclusive_jobs": int(r[4] or 0),
                "first_finder_count": int(r[5] or 0),
                "first_finder_share": round(float(r[6]), 4) if r[6] is not None else None,
                "median_latency_hours": round(float(r[7]), 2) if r[7] is not None else None,
                "data_quality_avg": round(float(r[8]), 3) if r[8] is not None else None,
                "run_success_rate": round(float(r[9]), 4) if r[9] is not None else None,
                "error_rate": round(float(r[10]), 4) if r[10] is not None else None,
            })
    except duckdb.Error:
        pass

    # Tavily conversion funnel: status.json + web_candidates.json + fact_career_board_daily + fact_job_ad + dim_job
    wd_status_path = raw_root / "web_discovery" / "status.json"
    wd_cands_path = raw_root / "job_ats" / "web_candidates.json"
    status_exists = wd_status_path.exists()
    cands_exists = wd_cands_path.exists()
    wd_status = _read_json(wd_status_path)
    wd_cands_doc = _read_json(wd_cands_path)
    wd_cands = wd_cands_doc.get("candidates") or []
    wd_boards = {c.get("board") for c in wd_cands if isinstance(c, dict) and c.get("board")}

    if not status_exists and not cands_exists:
        wd_availability = "artifact_missing"
    elif status_exists and (
        not wd_status.get("day") or str(wd_status.get("provider") or "").lower() == "disabled"
    ):
        wd_availability = "not_run"
    elif status_exists and isinstance(wd_status.get("remaining_budget"), int) and wd_status["remaining_budget"] <= 0:
        wd_availability = "budget_exhausted"
    else:
        wd_availability = "available"

    verified_wd, active_wd, net_new_wd, canon_wd, excl_wd = 0, 0, 0, 0, 0
    if wd_boards:
        try:
            board_list = sorted(b for b in wd_boards if isinstance(b, str) and SAFE_ID.match(b))
            if board_list:
                placeholders = ",".join("?" for _ in board_list)
                # Separate net-new web_discovery-only boards from pre-existing boards already known via
                # Platsbanken/Links/hand-list so pre-existing jobs are never credited as incremental Tavily yield.
                b_rows = db.execute(f"""
                    with latest as (select max(date_day) as d from gold.fact_career_board_daily)
                    select board, status, position_count, sources
                    from gold.fact_career_board_daily, latest
                    where date_day = latest.d and board in ({placeholders})
                """, board_list).fetchall()
                net_new_boards = []
                for b_id, b_status, b_pos, b_sources in b_rows:
                    src_list = list(b_sources or [])
                    is_net_new = (src_list == ["web_discovery"]) or (not src_list)
                    if is_net_new:
                        net_new_boards.append(b_id)
                    if b_status == "ok":
                        verified_wd += 1
                        if (b_pos or 0) > 0:
                            active_wd += 1
                net_new_wd = len(net_new_boards)
                if net_new_boards:
                    nn_ph = ",".join("?" for _ in net_new_boards)
                    j_row = db.execute(f"""
                        with wd_jobs as (
                            select distinct r.canonical_job_id, j.source_count
                            from gold.fact_job_ad as r
                            join gold.dim_job as j using (canonical_job_id)
                            where j.current_status = 'open' and j.is_data_it
                              and r.source = 'ats' and r.is_open and not r.is_duplicate
                              and r.board in ({nn_ph})
                        )
                        select count(*)::bigint, count(*) filter (where source_count = 1)::bigint from wd_jobs
                    """, net_new_boards).fetchone()
                    canon_wd, excl_wd = int(j_row[0] or 0), int(j_row[1] or 0)
        except duckdb.Error:
            pass

    discovery_funnel = {
        "availability": wd_availability,
        "provider": _safe_str(wd_status.get("provider"), 32) or ("tavily" if status_exists else None),
        "day": _safe_str(wd_status.get("day"), 16),
        "queries_last_run": int(wd_status["queries"]) if isinstance(wd_status.get("queries"), int) else None,
        "used_month": int(wd_status["used_month"]) if isinstance(wd_status.get("used_month"), int) else None,
        "monthly_cap": int(wd_status["monthly_cap"]) if isinstance(wd_status.get("monthly_cap"), int) else 400,
        "remaining_budget": int(wd_status["remaining_budget"]) if isinstance(wd_status.get("remaining_budget"), int) else None,
        "total_candidates": len(wd_cands) if cands_exists else None,
        "detected_boards": len(wd_boards) if cands_exists else None,
        "net_new_boards": net_new_wd if cands_exists else None,
        "verified_boards": verified_wd if cands_exists else None,
        "active_boards": active_wd if cands_exists else None,
        "canonical_open_it_jobs": canon_wd if cands_exists else None,
        "exclusive_open_it_jobs": excl_wd if cands_exists else None,
    }
    # JSearch monthly API budget (Sprint 3.4 safeguard)
    js_status_path = raw_root / "job_jsearch" / "status.json"
    js_status = _read_json(js_status_path)
    js_cap = int(js_status["monthly_cap"]) if isinstance(js_status.get("monthly_cap"), int) else 200
    js_used = int(js_status["used_month"]) if isinstance(js_status.get("used_month"), int) else None
    js_rem = int(js_status["remaining_budget"]) if isinstance(js_status.get("remaining_budget"), int) else (
        max(0, js_cap - js_used) if js_used is not None else None
    )
    if not js_status_path.exists():
        js_avail = "artifact_missing"
    elif js_rem is not None and js_rem <= 0:
        js_avail = "budget_exhausted"
    elif js_used is None:
        js_avail = "not_tracked_yet"
    else:
        js_avail = "available"
    jsearch_budget = {
        "availability": js_avail,
        "month": _safe_str(js_status.get("month"), 16),
        "monthly_cap": js_cap,
        "used_month": js_used,
        "remaining_budget": js_rem,
        "requests_last_run": int(js_status["requests_this_run"]) if isinstance(js_status.get("requests_this_run"), int) else None,
        "skip_reason": _safe_str(js_status.get("skip_reason"), 48),
    }
    return {
        "catalog": list(SOURCE_CATALOG),
        "overlap_matrix": overlap_matrix,
        "windows": windows,
        "discovery_funnel": discovery_funnel,
        "jsearch_budget": jsearch_budget,
    }


def _employer_coverage(db) -> dict:
    """Eligibility-aware employer coverage metrics and top 200 actionable missing-enrichment targets."""
    sector_rows = db.execute("""
        select
            coalesce(d.sector, 'unknown') as sector,
            count(*)::bigint as total,
            count(*) filter (where d.organisation_number is not null)::bigint as with_org_num,
            count(*) filter (where d.legal_name is not null)::bigint as with_scb,
            count(*) filter (where d.sni_code is not null)::bigint as with_sni,
            count(*) filter (where d.domain is not null)::bigint as with_domain,
            count(*) filter (where coalesce(m.career_board_count, 0) > 0)::bigint as with_ats,
            count(*) filter (where coalesce(m.open_ad_count, 0) > 0 or coalesce(m.career_board_open_count, 0) > 0 or coalesce(m.open_elsewhere_count, 0) > 0)::bigint as with_active_jobs,
            count(*) filter (where coalesce(m.ad_count, 0) > 0 or coalesce(m.link_ad_count, 0) > 0)::bigint as with_historical_jobs,
            count(*) filter (where d.report_year_end is not null)::bigint as with_annual_reports,
            count(*) filter (where coalesce(m.ted_award_count, 0) > 0)::bigint as with_ted
        from gold.dim_organisation as d
        left join gold.mart_organisation_current as m using (organisation_sk)
        where not d.is_unknown
        group by 1
        order by 2 desc
    """).fetchall()
    by_sector = []
    totals = Counter()
    corp_total = 0
    corp_ar = 0
    public_total = 0
    for r in sector_rows:
        sec = {
            "sector": r[0], "total": int(r[1]), "with_org_num": int(r[2]), "with_scb": int(r[3]),
            "with_sni": int(r[4]), "with_domain": int(r[5]), "with_ats": int(r[6]),
            "with_active_jobs": int(r[7]), "with_historical_jobs": int(r[8]),
            "with_annual_reports": int(r[9]), "with_ted": int(r[10]),
        }
        by_sector.append(sec)
        for k, v in sec.items():
            if k != "sector":
                totals[k] += v
        if r[0] == "company":
            corp_total, corp_ar = int(r[1]), int(r[9])
        elif r[0] == "public":
            public_total = int(r[1])

    summary = {
        "total_registered": totals["total"],
        "verified_org_number": totals["with_org_num"],
        "unresolved_name_only": totals["total"] - totals["with_org_num"],
        "corporate_eligible": corp_total,
        "public_sector": public_total,
        "with_scb": totals["with_scb"],
        "with_sni": totals["with_sni"],
        "with_domain": totals["with_domain"],
        "with_ats_board": totals["with_ats"],
        "with_active_jobs": totals["with_active_jobs"],
        "with_historical_jobs": totals["with_historical_jobs"],
        "with_annual_reports": totals["with_annual_reports"],
        "corporate_annual_report_pct": round(100.0 * corp_ar / corp_total, 1) if corp_total else None,
        "with_ted_contracts": totals["with_ted"],
    }

    # Actionable opportunity list: verified orgs missing domain or ATS, ranked by transparent hiring + contract signal
    opp_rows = db.execute("""
        select
            d.organisation_number,
            d.name,
            coalesce(d.sector, 'other') as sector,
            d.sni_text,
            d.hq_city,
            coalesce(m.open_ad_count, 0)::int as open_ads,
            coalesce(m.ad_count, 0)::int as historical_ads,
            coalesce(m.ted_award_count, 0)::int as ted_awards,
            (d.domain is not null) as has_domain,
            (coalesce(m.career_board_count, 0) > 0) as has_ats,
            (d.report_year_end is not null) as has_annual_report,
            (coalesce(m.open_ad_count, 0) * 10 + coalesce(m.ad_count, 0) + coalesce(m.ted_award_count, 0) * 5)::int as priority_score
        from gold.dim_organisation as d
        join gold.mart_organisation_current as m using (organisation_sk)
        where d.organisation_number is not null
          and d.name is not null
          and (d.domain is null or coalesce(m.career_board_count, 0) = 0)
        order by priority_score desc, d.name asc
        limit 200
    """).fetchall()
    opportunities = []
    for r in opp_rows:
        if not SAFE_ORG.match(str(r[0])):
            continue
        missing = []
        if not r[8]:
            missing.append("domain")
        if not r[9]:
            missing.append("ats")
        if r[2] == "company" and not r[10]:
            missing.append("annual_report")
        opportunities.append({
            "org_number": str(r[0]),
            "name": _safe_str(r[1], 100),
            "sector": str(r[2]),
            "sni_text": _safe_str(r[3], 80),
            "hq_city": _safe_str(r[4], 60),
            "open_ads": int(r[5]),
            "historical_ads": int(r[6]),
            "ted_awards": int(r[7]),
            "has_domain": bool(r[8]),
            "has_ats": bool(r[9]),
            "has_annual_report": bool(r[10]),
            "missing": missing,
            "priority_score": int(r[11]),
        })
    # Sprint 3.4: Employer Identity Quality & ATS Board Resolution Outcomes
    from helpers.employer_resolution import classify_intermediary, classify_org_number, load_employer_overrides

    luhn_valid = 0
    malformed_org = 0
    try:
        org_nums = db.execute("""
            select organisation_number
            from gold.dim_organisation
            where not is_unknown and organisation_number is not null
        """).fetchall()
        for (org_num,) in org_nums:
            if classify_org_number(str(org_num)).get("status") == "valid_legal_entity":
                luhn_valid += 1
            else:
                malformed_org += 1
    except duckdb.Error:
        pass

    overrides = load_employer_overrides()
    ats_total = 0
    ats_linked = 0
    ats_unlinked = 0
    unlinked_outcomes: Counter[str] = Counter()
    try:
        b_rows = db.execute("""
            with latest as (select max(date_day) as d from gold.fact_career_board_daily)
            select board, employer_as_written, organisation_number
            from gold.fact_career_board_daily, latest
            where date_day = latest.d
        """).fetchall()
        for b_id, emp_name, org_num in b_rows:
            ats_total += 1
            if org_num:
                ats_linked += 1
            else:
                ats_unlinked += 1
                ov = overrides.get(str(b_id or ""))
                ov_type = ov.get("override_type") if ov else None
                if ov_type == "mark_foreign":
                    unlinked_outcomes["foreign_or_aggregator"] += 1
                elif ov_type == "mark_corporate_group":
                    unlinked_outcomes["corporate_group"] += 1
                elif ov_type == "mark_intermediary" or classify_intermediary(name=emp_name)[0]:
                    unlinked_outcomes["recruitment_intermediary"] += 1
                else:
                    unlinked_outcomes["unresolved_no_org_evidence"] += 1
    except duckdb.Error:
        pass

    identity_quality = {
        "verified_org_number": int(summary["verified_org_number"]),
        "luhn_valid_org_number": luhn_valid,
        "malformed_org_number": malformed_org,
        "unresolved_name_only": int(summary["unresolved_name_only"]),
        "ats_boards_total": ats_total,
        "ats_boards_linked": ats_linked,
        "ats_boards_unlinked": ats_unlinked,
        "ats_link_rate_pct": round(100.0 * ats_linked / ats_total, 1) if ats_total else None,
        "active_overrides": len(overrides),
        "ats_unlinked_outcomes": dict(unlinked_outcomes),
    }

    # Sprint 3.6: Mutually exclusive 8-bucket Cross-Domain Employer Coverage Matrix + inclusive intersections
    bucket_defs = [
        ("all_three", "Jobs + Financials + Contracts", True, True, True),
        ("jobs_and_fin_only", "Jobs + Financials only", True, True, False),
        ("jobs_and_ted_only", "Jobs + Contracts only", True, False, True),
        ("fin_and_ted_only", "Financials + Contracts only", False, True, True),
        ("jobs_only", "Jobs only", True, False, False),
        ("fin_only", "Financials only", False, True, False),
        ("ted_only", "Contracts only", False, False, True),
        ("registry_only_none", "Registry / ATS only (none of the 3)", False, False, False),
    ]
    bucket_counts: dict[str, int] = {b[0]: 0 for b in bucket_defs}
    try:
        m_rows = db.execute("""
            with base as (
                select
                    d.organisation_number,
                    (coalesce(m.ad_count, 0) + coalesce(m.link_ad_count, 0) + coalesce(m.career_board_open_count, 0) > 0) as has_jobs,
                    (d.report_year_end is not null) as has_fin,
                    (coalesce(m.ted_award_count, 0) > 0) as has_ted
                from gold.dim_organisation as d
                left join gold.mart_organisation_current as m using (organisation_sk)
                where not d.is_unknown and d.organisation_number is not null
            )
            select
                case
                    when has_jobs and has_fin and has_ted then 'all_three'
                    when has_jobs and has_fin and not has_ted then 'jobs_and_fin_only'
                    when has_jobs and not has_fin and has_ted then 'jobs_and_ted_only'
                    when not has_jobs and has_fin and has_ted then 'fin_and_ted_only'
                    when has_jobs and not has_fin and not has_ted then 'jobs_only'
                    when not has_jobs and has_fin and not has_ted then 'fin_only'
                    when not has_jobs and not has_fin and has_ted then 'ted_only'
                    else 'registry_only_none'
                end as bucket,
                count(*)::bigint
            from base
            group by 1
        """).fetchall()
        for b_id, cnt in m_rows:
            if b_id in bucket_counts:
                bucket_counts[b_id] = int(cnt or 0)
    except duckdb.Error:
        pass

    resolved_total = sum(bucket_counts.values())
    buckets_out = [
        {
            "id": b_id,
            "label": b_lbl,
            "has_jobs": hj,
            "has_financials": hf,
            "has_contracts": ht,
            "count": bucket_counts[b_id],
            "pct_of_resolved": round(100.0 * bucket_counts[b_id] / resolved_total, 1) if resolved_total else None,
        }
        for b_id, b_lbl, hj, hf, ht in bucket_defs
    ]
    jobs_fin_inc = bucket_counts["all_three"] + bucket_counts["jobs_and_fin_only"]
    jobs_ted_inc = bucket_counts["all_three"] + bucket_counts["jobs_and_ted_only"]
    fin_ted_inc = bucket_counts["all_three"] + bucket_counts["fin_and_ted_only"]
    intersections_out = [
        {"id": "jobs_and_financials", "label": "Jobs ∩ Financials", "count": jobs_fin_inc, "pct_of_resolved": round(100.0 * jobs_fin_inc / resolved_total, 1) if resolved_total else None},
        {"id": "jobs_and_contracts", "label": "Jobs ∩ Contracts", "count": jobs_ted_inc, "pct_of_resolved": round(100.0 * jobs_ted_inc / resolved_total, 1) if resolved_total else None},
        {"id": "financials_and_contracts", "label": "Financials ∩ Contracts", "count": fin_ted_inc, "pct_of_resolved": round(100.0 * fin_ted_inc / resolved_total, 1) if resolved_total else None},
        {"id": "all_three", "label": "Jobs ∩ Financials ∩ Contracts", "count": bucket_counts["all_three"], "pct_of_resolved": round(100.0 * bucket_counts["all_three"] / resolved_total, 1) if resolved_total else None},
    ]
    cross_domain_matrix = {
        "total_registered": int(summary["total_registered"]),
        "resolved_total": resolved_total,
        "unresolved_name_only": int(summary["unresolved_name_only"]),
        "buckets": buckets_out,
        "intersections": intersections_out,
    }
    brick_availability = _employer_brick_availability(db)
    classification_quality = _employer_classification_quality(db)
    identity_review_queue = _employer_identity_review_queue(db)
    return {
        "summary": summary,
        "by_sector": by_sector,
        "opportunities": opportunities,
        "identity_quality": identity_quality,
        "cross_domain_matrix": cross_domain_matrix,
        "brick_availability": brick_availability,
        "classification_quality": classification_quality,
        "identity_review_queue": identity_review_queue,
    }


def _employer_brick_availability(db) -> dict:
    """Sprint 3.8: How many open canonical Data/IT ads have a valid org.nr and Employer Brick profile."""
    by_source = []
    tot_open = 0
    tot_org = 0
    tot_profile = 0
    try:
        rows = db.execute("""
            select
                coalesce(j.canonical_source, 'unknown') as source,
                count(*)::bigint as open_jobs,
                count(*) filter (
                    where j.organisation_number is not null
                      and regexp_matches(j.organisation_number, '^[0-9]{10}$')
                )::bigint as with_org_number,
                count(*) filter (
                    where m.organisation_number is not null
                )::bigint as with_employer_brick
            from gold.dim_job as j
            left join gold.mart_employer_intelligence as m
              on m.organisation_number = j.organisation_number
            where j.current_status = 'open' and j.is_data_it
            group by 1
            order by 2 desc
        """).fetchall()
        for src, oj, wo, wb in rows:
            oj_i, wo_i, wb_i = int(oj or 0), int(wo or 0), int(wb or 0)
            tot_open += oj_i
            tot_org += wo_i
            tot_profile += wb_i
            by_source.append({
                "source": str(src),
                "open_jobs": oj_i,
                "with_org_number": wo_i,
                "with_employer_brick": wb_i,
                "coverage_pct": round(100.0 * wb_i / oj_i, 1) if oj_i else None,
            })
    except duckdb.Error:
        pass
    return {
        "open_jobs": tot_open,
        "with_org_number": tot_org,
        "with_employer_brick": tot_profile,
        "coverage_pct": round(100.0 * tot_profile / tot_open, 1) if tot_open else None,
        "by_source": by_source,
    }


def _employer_classification_quality(db) -> dict:
    """Sprint 3.9: Multidimensional employer classification coverage & provenance breakdown."""
    total = 0
    biz_classified = 0
    ind_classified = 0
    size_classified = 0
    caps_observed = 0
    by_biz: dict[str, int] = {}
    by_src: dict[str, int] = {}
    try:
        r = db.execute("""
            select
                count(*)::bigint,
                count(*) filter (where business_model <> 'unknown')::bigint,
                count(*) filter (where industry_group <> 'Unknown')::bigint,
                count(*) filter (where workforce_size_band <> 'unknown')::bigint,
                count(*) filter (where observed_capabilities_json is not null)::bigint
            from gold.mart_employer_intelligence
        """).fetchone()
        if r:
            total, biz_classified, ind_classified, size_classified, caps_observed = [int(x or 0) for x in r]
        for k, v in db.execute(
            "select business_model, count(*)::bigint from gold.mart_employer_intelligence group by 1 order by 2 desc"
        ).fetchall():
            by_biz[str(k)] = int(v or 0)
        for k, v in db.execute(
            "select business_model_source, count(*)::bigint from gold.mart_employer_intelligence group by 1 order by 2 desc"
        ).fetchall():
            by_src[str(k)] = int(v or 0)
    except duckdb.Error:
        pass
    pct = lambda n: round(100.0 * n / total, 1) if total else None  # noqa: E731
    return {
        "total_employers": total,
        "business_model_classified": biz_classified,
        "business_model_pct": pct(biz_classified),
        "industry_classified": ind_classified,
        "industry_pct": pct(ind_classified),
        "size_band_classified": size_classified,
        "size_band_pct": pct(size_classified),
        "capabilities_observed": caps_observed,
        "capabilities_pct": pct(caps_observed),
        "by_business_model": by_biz,
        "by_business_model_source": by_src,
    }


def _employer_identity_review_queue(db) -> list[dict]:
    """Sprint 3.9: Privacy-safe read-only queue of unresolved open-job employers ranked by open vacancies.

    Strictly excludes `platsbanken` (where missing org.nr is typically a natural-person sole trader /
    enskild firma) and rejects any string containing URLs, emails, or "Last, First" personal-name
    patterns so PII can never enter public `intelligence.json`.
    """
    queue: list[dict] = []
    personal_comma_re = re.compile(r"^[A-ZÅÄÖ][a-zåäö-]+,\s+[A-ZÅÄÖ][a-zåäö-]+$")
    try:
        rows = db.execute("""
            select
                coalesce(canonical_source, 'unknown') as source,
                coalesce(nullif(trim(employer_name), ''), '(unnamed)') as employer_name,
                count(*)::bigint as open_jobs,
                min(canonical_job_id) as sample_job_id
            from gold.dim_job
            where current_status = 'open'
              and is_data_it
              and coalesce(canonical_source, '') <> 'platsbanken'
              and (organisation_number is null or not regexp_matches(organisation_number, '^[0-9]{10}$'))
            group by 1, 2
            order by open_jobs desc, source asc, employer_name asc
            limit 80
        """).fetchall()
        for src, emp_name, oj, sample_id in rows:
            src_s = str(src)
            clean_name = _safe_str(emp_name, 100) or "(unnamed)"
            lower_n = clean_name.lower()
            if "http://" in lower_n or "https://" in lower_n or "@" in clean_name or personal_comma_re.match(clean_name):
                continue
            if src_s == "ats":
                reason = "unlinked_ats_board"
                action = "Verify domain or add employer_overrides.csv entry"
            elif src_s == "job_links":
                reason = "ambiguous_or_unregistered_name"
                action = "Review corporate group / brand alias or verify domain"
            else:
                reason = "missing_org_evidence"
                action = "Verify legal entity or mark foreign/intermediary"
            queue.append({
                "source": src_s,
                "employer_name": clean_name,
                "open_jobs": int(oj or 0),
                "sample_job_id": str(sample_id) if sample_id and SAFE_ID.match(str(sample_id)) else None,
                "reason": reason,
                "suggested_action": action,
            })
    except duckdb.Error:
        pass
    return queue


def _contract_intelligence(db) -> dict:
    """Sprint 3.8: Procurement DQ inventory, contract-to-job match distribution, and PIT event study."""
    from helpers.contract_event_study import run_event_study

    inv = {
        "resolved_awards": 0,
        "distinct_notices": 0,
        "distinct_suppliers": 0,
        "eforms_pct": None,
        "with_decision_date_pct": None,
        "with_signed_date_pct": None,
        "with_value_count": 0,
        "framework_pct": None,
        "single_winner_direct_count": 0,
    }
    try:
        r = db.execute("""
            select
                count(*)::bigint,
                count(distinct publication_number)::bigint,
                count(distinct organisation_number)::bigint,
                count(*) filter (where result_source = 'eforms')::bigint,
                count(*) filter (where winner_decision_date is not null)::bigint,
                count(*) filter (where contract_signed_date is not null)::bigint,
                count(*) filter (where awarded_value is not null)::bigint,
                count(*) filter (where is_framework_agreement)::bigint,
                count(*) filter (where not coalesce(is_framework_agreement, false) and coalesce(winners_on_notice, 1) = 1)::bigint
            from gold.fact_ted_award
        """).fetchone()
        if r and int(r[0] or 0) > 0:
            n = int(r[0])
            inv = {
                "resolved_awards": n,
                "distinct_notices": int(r[1] or 0),
                "distinct_suppliers": int(r[2] or 0),
                "eforms_pct": round(100.0 * int(r[3] or 0) / n, 1),
                "with_decision_date_pct": round(100.0 * int(r[4] or 0) / n, 1),
                "with_signed_date_pct": round(100.0 * int(r[5] or 0) / n, 1),
                "with_value_count": int(r[6] or 0),
                "framework_pct": round(100.0 * int(r[7] or 0) / n, 1),
                "single_winner_direct_count": int(r[8] or 0),
            }
    except duckdb.Error:
        pass

    tiers = {"verified_reference": 0, "strong_inferred": 0, "weak_inferred": 0, "pre_award": 0}
    total_matches = 0
    strong_with_skills_pct = None
    avg_competing = None
    try:
        t_rows = db.execute("""
            select evidence_tier, count(*)::bigint
            from gold.fact_contract_job_match
            group by 1
        """).fetchall()
        for t_name, cnt in t_rows:
            if t_name in tiers:
                tiers[t_name] = int(cnt or 0)
            total_matches += int(cnt or 0)
        s_row = db.execute("""
            select
                count(*) filter (where evidence_tier = 'strong_inferred' and skill_overlap_score > 0)::bigint,
                count(*) filter (where evidence_tier = 'strong_inferred')::bigint,
                round(avg(competing_contracts_count), 2)
            from gold.fact_contract_job_match
            where not is_pre_award
        """).fetchone()
        if s_row:
            if int(s_row[1] or 0) > 0:
                strong_with_skills_pct = round(100.0 * int(s_row[0] or 0) / int(s_row[1]), 1)
            avg_competing = float(s_row[2]) if s_row[2] is not None else None
    except duckdb.Error:
        pass

    top_suppliers = []
    try:
        sup_rows = db.execute("""
            with m_agg as (
                select
                    organisation_number,
                    count(*) filter (where evidence_tier in ('verified_reference', 'strong_inferred'))::bigint as strong_matches
                from gold.fact_contract_job_match
                group by 1
            )
            select
                d.organisation_number,
                d.name,
                coalesce(c.ted_award_count, 0)::bigint as awards,
                coalesce(c.open_ad_count, 0)::bigint as active_it_jobs,
                coalesce(c.ad_count, 0)::bigint as historical_it_jobs,
                coalesce(ma.strong_matches, 0)::bigint as strong_matches,
                (d.report_year_end is not null) as has_financials
            from gold.dim_organisation as d
            join gold.mart_organisation_current as c using (organisation_sk)
            left join m_agg as ma on ma.organisation_number = d.organisation_number
            where d.organisation_number is not null
              and coalesce(c.ted_award_count, 0) > 0
            order by awards desc, active_it_jobs desc, d.name asc
            limit 15
        """).fetchall()
        for org_num, name, aw, act, hist, sm, fin in sup_rows:
            if not SAFE_ORG.match(str(org_num)):
                continue
            top_suppliers.append({
                "org_number": str(org_num),
                "name": _safe_str(name, 100),
                "awards": int(aw or 0),
                "active_it_jobs": int(act or 0),
                "historical_it_jobs": int(hist or 0),
                "strong_matches": int(sm or 0),
                "has_financials": bool(fin),
            })
    except duckdb.Error:
        pass

    try:
        event_study = run_event_study(db)
    except Exception:
        event_study = {"status": "error"}

    return {
        "inventory": inv,
        "match_distribution": {
            "total_matches": total_matches,
            "tiers": tiers,
            "strong_with_skills_pct": strong_with_skills_pct,
            "avg_competing_contracts": avg_competing,
        },
        "event_study": event_study,
        "top_suppliers": top_suppliers,
    }


def _geographic_quality(db) -> dict:
    """Sprint 3.4: Active Data/IT geographic normalization quality by source."""
    from helpers.geography import normalize_location

    by_src: dict[str, Counter[str]] = {}
    totals: Counter[str] = Counter()
    try:
        rows = db.execute("""
            select
                f.source,
                f.location_raw,
                l.municipality,
                l.region,
                f.workplace_model
            from gold.fact_job_ad as f
            left join gold.dim_location as l using (location_sk)
            where f.is_open and f.is_data_it and not f.is_duplicate
        """).fetchall()
        for src, loc_raw, muni, reg, wp in rows:
            s = str(src or "unknown")
            _, _, scope = normalize_location(
                location_raw=loc_raw,
                municipality=muni,
                region=reg,
                workplace_model=wp,
            )
            bucket = by_src.setdefault(s, Counter())
            bucket["active_ads"] += 1
            bucket[scope] += 1
            totals["active_ads"] += 1
            totals[scope] += 1
    except duckdb.Error:
        pass

    def _row(src_name: str, counts: Counter[str]) -> dict:
        total = int(counts["active_ads"])
        muni_res = int(counts["municipality_resolved"])
        return {
            "source": src_name,
            "active_ads": total,
            "municipality_resolved": muni_res,
            "municipality_pct": round(100.0 * muni_res / total, 1) if total else 0.0,
            "county_only": int(counts["county_only"]),
            "remote": int(counts["remote"]),
            "nationwide": int(counts["nationwide"]),
            "unresolved": int(counts["unresolved"]),
        }

    source_rows = sorted(
        [_row(src, counts) for src, counts in by_src.items()],
        key=lambda r: (-r["active_ads"], r["source"]),
    )
    summary = _row("all", totals)
    summary.pop("source", None)
    return {"summary": summary, "by_source": source_rows}


def _classify_board(status: str, positions: int | None, truncated: bool | None, state: dict) -> str:
    if truncated:
        return "truncated"
    if status == "ok":
        return "active" if (positions or 0) > 0 else "empty"
    code = state.get("last_error_status")
    if code in (404, 410) or state.get("gone"):
        return "invalid_tenant_404_410"
    if code == 429:
        return "rate_limited_429"
    if code in (401, 403):
        return "auth_restricted_401_403"
    if isinstance(code, int) and 500 <= code < 600:
        return "server_5xx"
    return "network_or_parse_error"


def _sanitize_board_id(board_id: str) -> str:
    """Return a URL-free, safe public identifier for any ATS board (including workday & jsonld)."""
    if SAFE_ID.match(board_id) and "http" not in board_id.lower():
        return board_id
    digest = hashlib.sha256(board_id.encode("utf-8", errors="ignore")).hexdigest()[:8]
    if board_id.startswith("workday/") and "http" not in board_id.lower():
        cleaned = re.sub(r"[^a-zA-Z0-9_./:-]+", "/", board_id)
        return cleaned[:120]
    for prefix in ("jsonld_career_page/", "rss_career_feed/", "sitemap_job_list/"):
        if board_id.startswith(prefix):
            raw_slug = board_id.split("/", 1)[1]
            host = (urlparse(unquote(raw_slug)).hostname or "site").lower()
            host = re.sub(r"[^a-z0-9.-]+", "", host)[:64] or "site"
            return f"{prefix}{host}#{digest}"
    sys_prefix = re.sub(r"[^a-z0-9_]+", "", board_id.split("/", 1)[0].lower())[:24] or "board"
    return f"{sys_prefix}/id#{digest}"


def _normalize_completeness(raw_comp: str | None, *, status: str, system: str, positions: int | None, truncated: bool | None) -> str:
    if status != "ok":
        return "partial" if truncated else "failed"
    if raw_comp in ("complete", "partial", "likely_truncated", "unknown", "failed"):
        return str(raw_comp)
    if raw_comp == "likely_truncated_100":
        return "likely_truncated"
    if raw_comp == "truncated" or truncated:
        if system in ("teamtailor", "teamtailor_custom") and int(positions or 0) == 100:
            return "likely_truncated"
        return "partial"
    if system in ("teamtailor", "teamtailor_custom") and int(positions or 0) == 100:
        return "likely_truncated"
    if system in ("varbi", "jsonld_career_page", "rss_career_feed", "sitemap_job_list"):
        return "unknown"
    return "complete"


COMPLETENESS_EVIDENCE_TOKENS = frozenset({
    "provider_reported_total",
    "pagination_exhausted",
    "explicit_empty_inventory",
    "response_limit_reached",
    "repeated_page",
    "incomplete_response",
    "reference_unavailable",
})


def _normalize_completeness_evidence(
    raw_ev: object,
    *,
    comp: str,
    system: str,
    positions: int | None,
) -> str:
    if isinstance(raw_ev, str) and raw_ev in COMPLETENESS_EVIDENCE_TOKENS:
        return raw_ev
    if comp == "failed":
        return "incomplete_response"
    if comp == "likely_truncated":
        return "repeated_page"
    if comp == "partial":
        return "response_limit_reached"
    if comp == "unknown":
        return "explicit_empty_inventory" if (system == "varbi" and (positions or 0) == 0) else "reference_unavailable"
    if (positions or 0) == 0:
        return "explicit_empty_inventory"
    if system in ("workday", "smartrecruiters", "greenhouse"):
        return "provider_reported_total"
    return "pagination_exhausted"


def _recovery_strategy(status: str, fail_cat: str | None) -> str | None:
    if status == "ok":
        return None
    if fail_cat in ("rate_limited", "rate_limited_429"):
        return "provider_cluster_pacing"
    if fail_cat in ("invalid_tenant", "invalid_tenant_404_410"):
        return "reprobe_career_page"
    if fail_cat in ("unexpected_html", "invalid_json", "invalid_xml", "missing_field"):
        return "parser_verification"
    if fail_cat in ("transient_empty_guard", "partial_drop_guard"):
        return "carry_forward_confirm_next_poll"
    return "cooldown_retry"


def _ats_health(db, raw_root: Path) -> dict:
    """Per-provider summary, failure root-cause buckets, grain counts, and bounded per-board health inventory."""
    board_state = _read_json(raw_root / "_state" / "board_state.json") or _read_json(raw_root / "job_ats" / "board_state.json")
    rows = db.execute("""
        with latest as (select max(date_day) as d from gold.fact_career_board_daily),
        board_jobs as (
            select
                r.board,
                count(*) filter (where r.is_open and r.is_data_it and not r.is_duplicate)::bigint as relevant_positions,
                count(distinct r.canonical_job_id) filter (where r.is_open and not r.is_duplicate and j.current_status = 'open' and j.is_data_it and j.source_count = 1)::bigint as exclusive_jobs
            from gold.fact_job_ad as r
            left join gold.dim_job as j using (canonical_job_id)
            where r.source = 'ats' and r.board is not null
            group by 1
        )
        select
            b.board, b.system, b.employer_as_written, b.organisation_number, b.sources,
            b.status, b.position_count, b.is_truncated,
            coalesce(bj.relevant_positions, 0)::bigint,
            coalesce(bj.exclusive_jobs, 0)::bigint
        from gold.fact_career_board_daily as b, latest
        left join board_jobs as bj on bj.board = b.board
        where b.date_day = latest.d
        order by (b.status <> 'ok') desc, coalesce(bj.exclusive_jobs, 0) desc, coalesce(b.position_count, 0) desc, b.board asc
    """).fetchall()

    categories = Counter()
    providers: dict[str, dict] = {}
    completeness_counts: Counter[str] = Counter()
    evidence_counts: Counter[str] = Counter()
    boards = []
    boards_with_org = 0
    employers_with_current_ats: set[str] = set()
    for r in rows:
        board_id = str(r[0] or "")
        if not board_id:
            continue
        safe_board_id = _sanitize_board_id(board_id)
        sys_name = str(r[1] or "unknown")[:40]
        st = board_state.get(board_id) or {}
        status_str = str(r[5] or "failed")
        cat = _classify_board(status_str, r[6], r[7], st)
        categories[cat] += 1
        comp = _normalize_completeness(
            st.get("completeness"),
            status=status_str,
            system=sys_name,
            positions=r[6],
            truncated=r[7],
        )
        completeness_counts[comp] += 1
        comp_ev = _normalize_completeness_evidence(
            st.get("completeness_evidence"),
            comp=comp,
            system=sys_name,
            positions=r[6],
        )
        evidence_counts[comp_ev] += 1
        raw_err_cat = _safe_token(st.get("error_category")) if status_str != "ok" else None
        fail_cat = raw_err_cat or (cat if status_str != "ok" else None)
        prev_valid_pos = len(st.get("positions") or []) if (status_str != "ok" and isinstance(st.get("positions"), list)) else None
        org_num = str(r[3]) if r[3] and SAFE_ORG.match(str(r[3])) else None
        if org_num:
            boards_with_org += 1
            employers_with_current_ats.add(org_num)
        p = providers.setdefault(sys_name, {
            "system": sys_name, "monitored": 0, "verified": 0, "active": 0, "empty": 0,
            "failed": 0, "complete": 0, "partial": 0, "likely_truncated": 0, "unknown": 0,
            "positions": 0, "relevant_positions": 0, "exclusive_jobs": 0,
        })
        p["monitored"] += 1
        if status_str == "ok":
            p["verified"] += 1
            if (r[6] or 0) > 0:
                p["active"] += 1
            else:
                p["empty"] += 1
        else:
            p["failed"] += 1
        if comp in ("complete", "partial", "likely_truncated", "unknown"):
            p[comp] += 1
        p["positions"] += int(r[6] or 0)
        p["relevant_positions"] += int(r[8] or 0)
        p["exclusive_jobs"] += int(r[9] or 0)
        raw_sources = r[4] if isinstance(r[4], (list, tuple)) else []
        safe_sources = [s for s in raw_sources if isinstance(s, str) and re.fullmatch(r"[a-z0-9_]{1,32}", s)]
        limitation = None
        if comp == "likely_truncated":
            limitation = "feed_capped_at_100"
        elif comp == "partial":
            limitation = "pagination_cap_or_partial_page"
        elif comp == "unknown":
            limitation = "html_no_provider_total"
        elif comp == "failed":
            limitation = cat
        boards.append({
            "board": safe_board_id,
            "system": sys_name,
            "employer": _safe_str(r[2], 90),
            "org_number": org_num,
            "sources": safe_sources,
            "status": "ok" if status_str == "ok" else "failed",
            "category": cat,
            "failure_category": fail_cat,
            "completeness": comp,
            "completeness_evidence": comp_ev,
            "limitation_reason": limitation,
            "recovery_strategy": _recovery_strategy(status_str, fail_cat),
            "positions": int(r[6]) if r[6] is not None else None,
            "previous_valid_positions": prev_valid_pos,
            "relevant_positions": int(r[8] or 0),
            "exclusive_jobs": int(r[9] or 0),
            "consecutive_failures": int(st.get("consecutive_failures") or 0),
            "last_error_status": st.get("last_error_status") if isinstance(st.get("last_error_status"), int) else None,
            "last_complete_at": _safe_str(st.get("last_complete_at"), 16),
            "last_checked_at": _safe_str(st.get("last_checked_at"), 16),
        })
    monitored_total = sum(categories.values())
    verified_total = int(categories.get("active", 0)) + int(categories.get("empty", 0))
    return {
        "categories": dict(categories),
        "completeness": dict(completeness_counts),
        "completeness_evidence": dict(evidence_counts),
        "grain_summary": {
            "polled_boards": monitored_total,
            "verified_boards": verified_total,
            "active_boards": int(categories.get("active", 0)),
            "empty_boards": int(categories.get("empty", 0)),
            "failed_boards": max(0, monitored_total - verified_total),
            "boards_with_org_number": boards_with_org,
            "employers_with_current_ats_board": len(employers_with_current_ats),
        },
        "providers": sorted(providers.values(), key=lambda x: (-x["exclusive_jobs"], -x["monitored"])),
        "boards": boards[:1200],
    }


def _annual_reports(db, raw_root: Path) -> dict:
    """Archive progress, multi-year financial completeness, and employer x year coverage matrix."""
    ar_status = _read_json(raw_root / "job_assistant" / "annual_reports_status.json")
    ar_data = _read_json(raw_root / "job_assistant" / "annual_reports.json")
    read_map = ar_data.get("read") or {}
    companies = ar_data.get("companies") or {}

    year_stats: dict[int, dict] = {}
    org_years: dict[str, set[int]] = {}
    for org_num, periods in companies.items():
        if not SAFE_ORG.match(str(org_num)) or not isinstance(periods, dict):
            continue
        for end_date, fig in periods.items():
            if not isinstance(end_date, str) or len(end_date) < 4 or not end_date[:4].isdigit() or not isinstance(fig, dict):
                continue
            yr = int(end_date[:4])
            if yr < 2020 or yr > 2030:
                continue
            org_years.setdefault(str(org_num), set()).add(yr)
            ys = year_stats.setdefault(yr, {"year": yr, "organisations": 0, "revenue_count": 0, "profit_count": 0, "employees_count": 0})
            ys["organisations"] += 1
            if fig.get("revenue") is not None:
                ys["revenue_count"] += 1
            if fig.get("profit") is not None:
                ys["profit_count"] += 1
            if fig.get("employees") is not None:
                ys["employees_count"] += 1

    # Top 100 corporate employers by hiring/contract activity with year-by-year presence (2023..2026)
    matrix_rows = db.execute("""
        select d.organisation_number, d.name, d.sector,
               coalesce(m.open_ad_count, 0)::int as open_ads,
               coalesce(m.ad_count, 0)::int as historical_ads
        from gold.dim_organisation as d
        join gold.mart_organisation_current as m using (organisation_sk)
        where d.organisation_number is not null and d.name is not null
          and d.sector in ('company', 'public')
        order by (d.sector = 'company') desc, coalesce(m.open_ad_count, 0) desc, coalesce(m.ad_count, 0) desc, d.name asc
        limit 100
    """).fetchall()
    employer_matrix = []
    for r in matrix_rows:
        num = str(r[0])
        if not SAFE_ORG.match(num):
            continue
        eligible = r[2] == "company"
        yrs = org_years.get(num, set())
        employer_matrix.append({
            "org_number": num,
            "name": _safe_str(r[1], 90),
            "sector": str(r[2]),
            "eligible": eligible,
            "open_ads": int(r[3]),
            "years": {str(y): (y in yrs if eligible else None) for y in (2023, 2024, 2025, 2026)},
        })

    processed = len(read_map)
    remaining = ar_status.get("files_remaining") if isinstance(ar_status.get("files_remaining"), int) else None
    return {
        "progress": {
            "processed_archives": processed,
            "remaining_archives": remaining,
            "total_archives": (processed + remaining) if remaining is not None else None,
            "latest_available": _safe_str(ar_status.get("latest_available_file"), 80),
            "latest_committed": _safe_str(ar_status.get("latest_committed_file"), 80),
            "files_read_last_run": ar_status.get("files_read") if isinstance(ar_status.get("files_read"), int) else None,
            "bytes_received_last_run": ar_status.get("bytes_received") if isinstance(ar_status.get("bytes_received"), int) else None,
            "duration_seconds": ar_status.get("duration_seconds") if isinstance(ar_status.get("duration_seconds"), (int, float)) else None,
            "estimated_runs_remaining": ar_status.get("estimated_runs_remaining") if isinstance(ar_status.get("estimated_runs_remaining"), int) else None,
            "newly_followed_unscanned": ar_status.get("newly_followed_unscanned") if isinstance(ar_status.get("newly_followed_unscanned"), int) else None,
            "matched_organisations": len(org_years),
            "status": _safe_str(ar_status.get("status"), 32),
            "source_updated_at": _safe_str(ar_status.get("source_updated_at"), 32),
            "last_checked_at": _safe_str(ar_status.get("last_checked_at"), 32),
            "last_success_at": _safe_str(ar_status.get("last_success_at"), 32),
        },
        "years": sorted(year_stats.values(), key=lambda x: x["year"]),
        "employer_matrix": employer_matrix,
    }


def _safe_ids(rows) -> list[str]:
    out = []
    for (val,) in rows:
        s = str(val or "")
        if re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", s):
            out.append(s)
    return out


def _quality_diagnostics(db) -> list[dict]:
    """Explicit, non-composite data quality indicators with direct SQL evidence and sample IDs."""
    row = db.execute("""
        select
            (select count(*) from gold.dim_job where current_status = 'open' and is_data_it and (municipality is null or trim(municipality) = ''))::bigint,
            (select count(*) from gold.dim_job where current_status = 'open' and is_data_it and organisation_number is null)::bigint,
            (select count(*) from gold.fact_job_ad where source = 'platsbanken' and source_origin = 'store' and is_open and is_expired and not is_duplicate)::bigint,
            (select count(*) from gold.fact_job_ad f left join gold.dim_job d on d.canonical_job_id = f.canonical_job_id where f.canonical_job_id is not null and d.canonical_job_id is null)::bigint,
            (select count(*) from (
                select organisation_number, lower(trim(title)) as t, count(*) as n
                from gold.dim_job
                where current_status = 'open' and is_data_it and organisation_number is not null and title is not null
                group by 1, 2 having count(*) > 1
            ))::bigint,
            (select count(*) from (
                select canonical_job_id
                from gold.fact_job_ad
                where canonical_job_id is not null and is_open and not is_duplicate
                group by 1 having count(distinct lower(trim(title))) >= 3
            ))::bigint
    """).fetchone()
    s_muni = _safe_ids(db.execute(
        "select canonical_job_id from gold.dim_job where current_status = 'open' and is_data_it and (municipality is null or trim(municipality) = '') order by canonical_job_id limit 10"
    ).fetchall())
    s_org = _safe_ids(db.execute(
        "select canonical_job_id from gold.dim_job where current_status = 'open' and is_data_it and organisation_number is null order by canonical_job_id limit 10"
    ).fetchall())
    s_fn = _safe_ids(db.execute("""
        select min(canonical_job_id) from gold.dim_job
        where current_status = 'open' and is_data_it and organisation_number is not null and title is not null
        group by organisation_number, lower(trim(title)) having count(*) > 1
        order by 1 limit 10
    """).fetchall())
    s_fp = _safe_ids(db.execute("""
        select canonical_job_id from gold.fact_job_ad
        where canonical_job_id is not null and is_open and not is_duplicate
        group by 1 having count(distinct lower(trim(title))) >= 3
        order by 1 limit 10
    """).fetchall())
    return [
        {"id": "missing_municipality_open", "label": "Open Data/IT jobs missing municipality", "count": int(row[0] or 0), "kind": "completeness", "samples": s_muni},
        {"id": "unresolved_employer_open", "label": "Open Data/IT jobs without verified org number", "count": int(row[1] or 0), "kind": "completeness", "samples": s_org},
        {"id": "expired_still_open", "label": "Platsbanken ads marked open past deadline", "count": int(row[2] or 0), "kind": "consistency", "samples": []},
        {"id": "orphaned_canonical_refs", "label": "Fact ad references pointing to missing dim_job", "count": int(row[3] or 0), "kind": "integrity", "samples": []},
        {"id": "suspected_fn_dedup", "label": "Suspected false-negative dedup (same org + identical title)", "count": int(row[4] or 0), "kind": "suspected_dedup", "samples": s_fn},
        {"id": "suspected_fp_dedup", "label": "Suspected false-positive dedup (>=3 distinct titles in one canonical job)", "count": int(row[5] or 0), "kind": "suspected_dedup", "samples": s_fp},
    ]


def _safe_token(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    return s if SAFE_TOKEN.match(s) else None


def _safe_domain(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip().lower()
    if "://" in s or "/" in s or " " in s:
        return None
    return s if SAFE_DOMAIN.match(s) else None


def _safe_board(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    s = value.strip()
    if not s or "://" in s or s.lower().startswith(("http", "ftp")):
        return None
    return _sanitize_board_id(s)


def _discovery_intelligence(raw_root: Path, db=None) -> dict:
    """Allowlisted, URL-free employer discovery inventory summary, queue, funnel, method comparison, and top 200 queue."""
    inv_path = raw_root / "_state" / "employer_discovery.json"
    if not inv_path.exists():
        return {
            "availability": "artifact_missing",
            "day": None,
            "overview": None,
            "queue": None,
            "unsupported_patterns": {},
            "funnel": [],
            "methods": [],
            "employers": [],
        }
    inv = _read_json(inv_path)
    disc_status = _read_json(raw_root / "job_ats" / "discovery_status.json")
    web_status = _read_json(raw_root / "web_discovery" / "status.json")
    board_state = _read_json(raw_root / "_state" / "board_state.json") or _read_json(raw_root / "job_ats" / "board_state.json")
    summary = inv.get("summary") if isinstance(inv.get("summary"), dict) else {}
    total = int(summary.get("total_employers") or 0)
    with_dom = int(summary.get("with_domain") or 0)
    with_hc_dom = int(summary.get("with_high_confidence_domain") or 0)
    with_ats_det = int(summary.get("with_ats_detected") or 0)
    with_ats_ver = int(summary.get("with_ats_verified") or 0)
    with_ats_act = int(summary.get("with_ats_active") or 0)
    ready_probe = int(summary.get("ready_for_career_probe") or 0)
    eligible_now = int(summary.get("eligible_for_career_probe_now") if summary.get("eligible_for_career_probe_now") is not None else ready_probe)
    in_cooldown = int(summary.get("in_cooldown") or 0)
    processed_today = int(summary.get("processed_today") or 0)
    probed_today_total = int(summary.get("probed_today_total") or 0)

    def _pct(n: int) -> float | None:
        return round(100.0 * n / total, 1) if total > 0 else None

    overview = {
        "total_employers": total,
        "intermediaries": int(summary.get("intermediaries") or 0),
        "with_domain": with_dom,
        "with_high_confidence_domain": with_hc_dom,
        "with_ats_detected": with_ats_det,
        "with_ats_verified": with_ats_ver,
        "with_ats_active": with_ats_act,
        "ready_for_career_probe": ready_probe,
        "eligible_for_career_probe_now": eligible_now,
        "needs_web_discovery": int(summary.get("needs_web_discovery") or 0),
        "shared_portals_rejected": len(inv.get("shared_portals_rejected") or []),
    }

    orgs_probed_last = disc_status.get("orgs_probed") if isinstance(disc_status.get("orgs_probed"), int) else None
    boards_found_last = disc_status.get("boards_found_this_run") if isinstance(disc_status.get("boards_found_this_run"), int) else None
    est_runs = (
        max(1, (eligible_now + orgs_probed_last - 1) // orgs_probed_last)
        if (orgs_probed_last and orgs_probed_last > 0 and eligible_now > 0)
        else None
    )
    queue_summary = {
        "total_ready": ready_probe,
        "eligible_now": eligible_now,
        "in_cooldown": in_cooldown,
        "processed_today": processed_today,
        "probed_today_total": probed_today_total,
        "orgs_probed_last_run": orgs_probed_last,
        "boards_found_last_run": boards_found_last,
        "last_run_at": _safe_str(disc_status.get("last_ok"), 32),
        "estimated_runs_remaining": est_runs,
    }

    raw_patterns = inv.get("unsupported_patterns") if isinstance(inv.get("unsupported_patterns"), dict) else {}
    unsupported_patterns = {
        tok: int(cnt or 0)
        for k, cnt in sorted(raw_patterns.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0])))
        if (tok := _safe_token(k)) is not None and int(cnt or 0) > 0
    }

    funnel = [
        {"stage": "registered_legal_employers", "label": "Registered legal employers", "count": total, "pct": 100.0 if total else None},
        {"stage": "official_domain", "label": "Official company domain", "count": with_dom, "pct": _pct(with_dom)},
        {"stage": "high_confidence_domain", "label": "High-confidence / verified domain", "count": with_hc_dom, "pct": _pct(with_hc_dom)},
        {"stage": "ats_detected", "label": "ATS board detected", "count": with_ats_det, "pct": _pct(with_ats_det)},
        {"stage": "ats_verified", "label": "ATS board verified", "count": with_ats_ver, "pct": _pct(with_ats_ver)},
        {"stage": "ats_active", "label": "ATS board active (>0 jobs)", "count": with_ats_act, "pct": _pct(with_ats_act)},
    ]

    # Immutable first-touch Discovery Method Comparison (zero double-counting across runs)
    def _norm_method(raw_m: str | None, sources: list[str] | None = None) -> str:
        m = (raw_m or "").strip().lower()
        if m in ("homepage_html", "homepage_link", "career_path_fallback", "sitemap", "jsonld_career_page", "employer_website_career_probe", "deterministic_probe"):
            return "employer_website_career_probe"
        if m in ("slug_probe", "slug_probe_fallback"):
            return "slug_probe_fallback"
        if m in ("web_discovery", "tavily_web_discovery"):
            return "tavily_web_discovery"
        if m in ("offline_ad_url", "existing_ad_evidence", "job_links_url", "job_links_employer_url", "jsearch_link", "ads_application_url", "platsbanken_application_url"):
            return "existing_ad_evidence"
        srcs = set(sources or ())
        if srcs & {"hand", "store", "job_links", "jsearch", "job_links_all"}:
            return "existing_ad_evidence"
        if "discovered" in srcs or "employer_discovery" in srcs:
            return "employer_website_career_probe"
        if "web_discovery" in srcs:
            return "tavily_web_discovery"
        return "legacy_pre_ledger"

    method_counts = inv.get("method_counts") if isinstance(inv.get("method_counts"), dict) else {}
    method_buckets: dict[str, dict] = {}

    def _ensure_bucket(tok: str) -> dict:
        return method_buckets.setdefault(tok, {
            "method": tok,
            "count": 0,
            "employers_attributed": 0,
            "monitored_boards": 0,
            "boards_with_org_number": 0,
            "boards_without_org_number": 0,
            "verified_boards": 0,
            "active_boards": 0,
            "live_positions": 0,
            "carried_forward_positions": 0,
            "raw_positions": 0,
            "open_it_jobs": 0,
            "exclusive_open_it_jobs": 0,
            "credits_used": int(web_status.get("used_month") or 0) if tok == "tavily_web_discovery" else 0,
        })

    for k, cnt in method_counts.items():
        tok = _norm_method(str(k))
        b = _ensure_bucket(tok)
        b["count"] += int(cnt or 0)
        b["employers_attributed"] += int(cnt or 0)

    custom_patterns: dict[str, dict] = {}
    latest_board_day: str | None = None
    if db is not None:
        carried_by_board: dict[str, int] = {}
        try:
            for b_id, cf_cnt in db.execute("""
                with latest as (select max(date_day) as d from gold.fact_career_board_daily)
                select p.board, count(*)::bigint
                from bronze.stg_ats_positions as p, latest
                where p.day = latest.d and coalesce(p.carried_forward, false) and p.board is not null
                group by 1
            """).fetchall():
                carried_by_board[str(b_id)] = int(cf_cnt or 0)
        except duckdb.Error:
            carried_by_board = {}
        try:
            board_rows = db.execute("""
                with latest as (select max(date_day) as d from gold.fact_career_board_daily),
                bj as (
                    select
                        r.board,
                        count(distinct r.canonical_job_id) filter (where r.is_open and not r.is_duplicate and j.current_status = 'open' and j.is_data_it)::bigint as open_it,
                        count(distinct r.canonical_job_id) filter (where r.is_open and not r.is_duplicate and j.current_status = 'open' and j.is_data_it and j.source_count = 1)::bigint as excl_it
                    from gold.fact_job_ad as r
                    left join gold.dim_job as j using (canonical_job_id)
                    where r.source = 'ats' and r.board is not null
                    group by 1
                )
                select cast(latest.d as varchar), b.board, b.system, b.organisation_number, b.sources, b.status,
                       coalesce(b.position_count, 0)::bigint,
                       coalesce(bj.open_it, 0)::bigint, coalesce(bj.excl_it, 0)::bigint
                from gold.fact_career_board_daily as b, latest
                left join bj on bj.board = b.board
                where b.date_day = latest.d and b.board is not null
            """).fetchall()
            for l_day, b_id, b_sys, b_org, b_srcs, b_status, b_pos, open_it, excl_it in board_rows:
                latest_board_day = l_day or latest_board_day
                st = board_state.get(str(b_id)) if isinstance(board_state, dict) else None
                raw_m = st.get("first_discovery_method") if isinstance(st, dict) else None
                tok = _norm_method(raw_m, list(b_srcs) if isinstance(b_srcs, (list, tuple)) else [])
                bucket = _ensure_bucket(tok)
                bucket["monitored_boards"] += 1
                if b_org and SAFE_ORG.match(str(b_org)):
                    bucket["boards_with_org_number"] += 1
                else:
                    bucket["boards_without_org_number"] += 1
                if b_status == "ok":
                    bucket["verified_boards"] += 1
                    if int(b_pos or 0) > 0:
                        bucket["active_boards"] += 1
                cf_pos = carried_by_board.get(str(b_id), 0)
                bucket["live_positions"] += int(b_pos or 0)
                bucket["carried_forward_positions"] += cf_pos
                bucket["raw_positions"] += int(b_pos or 0) + cf_pos
                bucket["open_it_jobs"] += int(open_it or 0)
                bucket["exclusive_open_it_jobs"] += int(excl_it or 0)
                if str(b_sys or "") in ("jsonld_career_page", "rss_career_feed", "sitemap_job_list"):
                    cp = custom_patterns.setdefault(str(b_sys), {
                        "pattern": str(b_sys),
                        "pages": 0,
                        "active_pages": 0,
                        "positions": 0,
                        "open_it_jobs": 0,
                        "exclusive_open_it_jobs": 0,
                    })
                    cp["pages"] += 1
                    if b_status == "ok" and int(b_pos or 0) > 0:
                        cp["active_pages"] += 1
                    cp["positions"] += int(b_pos or 0)
                    cp["open_it_jobs"] += int(open_it or 0)
                    cp["exclusive_open_it_jobs"] += int(excl_it or 0)
        except duckdb.Error:
            pass

    methods = sorted(
        method_buckets.values(),
        key=lambda x: (-x["exclusive_open_it_jobs"], -x["verified_boards"], -x["count"], x["method"]),
    )
    ats_status = _read_json(raw_root / "job_ats" / "status.json")
    live_pos_tot = sum(m["live_positions"] for m in methods)
    cf_pos_tot = sum(m["carried_forward_positions"] for m in methods)
    if cf_pos_tot == 0 and ats_status.get("day") == latest_board_day and isinstance(ats_status.get("carried_forward"), int):
        cf_pos_tot = int(ats_status["carried_forward"])
    reported_raw_tot = (
        int(ats_status["positions"])
        if (ats_status.get("day") == latest_board_day and isinstance(ats_status.get("positions"), int))
        else (live_pos_tot + cf_pos_tot)
    )
    attribution_reconciliation = {
        "monitored_boards_total": sum(m["monitored_boards"] for m in methods),
        "employers_attributed_total": sum(m["employers_attributed"] for m in methods),
        "boards_without_org_number_total": sum(m["boards_without_org_number"] for m in methods),
        "live_positions_total": live_pos_tot,
        "carried_forward_positions_total": cf_pos_tot,
        "reported_raw_positions_total": reported_raw_tot,
        "unexplained_position_delta": reported_raw_tot - (live_pos_tot + cf_pos_tot),
    }
    custom_career_pages = {
        "supported_pages_total": sum(c["pages"] for c in custom_patterns.values()),
        "supported_active_pages": sum(c["active_pages"] for c in custom_patterns.values()),
        "unsupported_employers_total": sum(unsupported_patterns.values()),
        "supported_patterns": sorted(custom_patterns.values(), key=lambda x: (-x["exclusive_open_it_jobs"], -x["pages"])),
    }

    raw_emps = inv.get("employers") if isinstance(inv.get("employers"), dict) else {}
    ranked = sorted(
        (r for r in raw_emps.values() if isinstance(r, dict) and SAFE_ORG.match(str(r.get("org_number") or ""))),
        key=lambda r: (
            -float(r.get("priority_score") or 0.0),
            -int(r.get("open_ads") or 0),
            str(r.get("org_number") or ""),
        ),
    )[:200]
    employers = []
    for r in ranked:
        reasons = [tok for x in (r.get("priority_reasons") or [])[:6] if (tok := _safe_token(x))]
        employers.append({
            "org_number": str(r["org_number"]),
            "name": _safe_str(r.get("name"), 80),
            "hq_city": _safe_str(r.get("hq_city"), 48),
            "domain": _safe_domain(r.get("domain")),
            "domain_confidence": _safe_token(r.get("domain_confidence")),
            "domain_source": _safe_token(r.get("domain_source")),
            "ats_board": _safe_board(r.get("ats_board")),
            "ats_system": _safe_token(r.get("ats_system")),
            "discovery_method": _safe_token(r.get("discovery_method")),
            "lifecycle_state": _safe_token(r.get("lifecycle_state")) or "unprobed",
            "health_state": _safe_token(r.get("health_state")) or "none",
            "failure_category": _safe_token(r.get("failure_category")),
            "career_page_pattern": _safe_token(r.get("career_page_pattern")),
            "queue_status": _safe_token(r.get("queue_status")),
            "next_eligible_at": _safe_str(r.get("next_eligible_at"), 16),
            "attempt_count": int(r.get("attempt_count") or 0),
            "is_intermediary": bool(r.get("is_intermediary")),
            "is_public_sector": bool(r.get("is_public_sector")),
            "open_ads": int(r.get("open_ads") or 0),
            "historical_ads": int(r.get("historical_ads") or 0),
            "ted_awards": int(r.get("ted_awards") or 0),
            "priority_score": round(float(r.get("priority_score") or 0.0), 1),
            "priority_tier": _safe_token(r.get("priority_tier")) or "low",
            "priority_reasons": reasons,
            "next_step": _safe_token(r.get("next_step")) or "unscheduled",
            "last_checked_at": _safe_str(r.get("last_checked_at"), 16),
        })

    return {
        "availability": "available",
        "day": _safe_str(inv.get("day"), 16),
        "overview": overview,
        "queue": queue_summary,
        "unsupported_patterns": unsupported_patterns,
        "custom_career_pages": custom_career_pages,
        "attribution_reconciliation": attribution_reconciliation,
        "funnel": funnel,
        "methods": methods,
        "employers": employers,
    }


def _reconcile_job_growth_pair(db, s0: dict, s1: dict) -> dict:
    """Exact set-partition reconciliation between opening snapshot s0 and closing snapshot s1."""
    open0 = s0.get("active_jobs") or {}
    open1 = s1.get("active_jobs") or {}
    ids0 = set(open0.keys())
    ids1 = set(open1.keys())
    added = ids1 - ids0
    removed = ids0 - ids1
    known_boards0 = set(s0.get("known_boards") or [])
    failed_boards1 = set(s1.get("failed_boards") or [])
    s0_day = str(s0.get("day") or "")[:10]
    s1_day = str(s1.get("day") or "")[:10]

    # Look up current dim_job metadata & reopened events for added/removed IDs
    dim_meta: dict[str, tuple[str | None, bool, str | None, str | None]] = {}
    reopened_ids: set[str] = set()
    merged_away_ids: set[str] = set()
    if added or removed:
        try:
            for cid, st, is_it, first_d, dl_d in db.execute(
                "select canonical_job_id, current_status, is_data_it, cast(first_seen_date as varchar), cast(application_deadline_date as varchar) from gold.dim_job"
            ).fetchall():
                c_str = str(cid)
                if c_str in added or c_str in removed:
                    dim_meta[c_str] = (str(st) if st else None, bool(is_it), str(first_d)[:10] if first_d else None, str(dl_d)[:10] if dl_d else None)
            if added and s0_day:
                for (cid,) in db.execute(
                    "select distinct canonical_job_id from gold.fact_job_lifecycle_event where event_type = 'reopened' and cast(event_date as varchar) > ? and cast(event_date as varchar) <= ?",
                    [s0_day, s1_day or "9999-12-31"],
                ).fetchall():
                    if str(cid) in added:
                        reopened_ids.add(str(cid))
            if removed:
                for (m_json,) in db.execute(
                    "select merged_ids_json from gold.dim_job where current_status = 'open' and is_data_it and merged_ids_json is not null"
                ).fetchall():
                    try:
                        m_list = json.loads(m_json) if isinstance(m_json, str) else []
                        for mid in m_list or ():
                            if str(mid) in removed:
                                merged_away_ids.add(str(mid))
                    except ValueError:
                        continue
        except duckdb.Error:
            pass

    reopened = 0
    added_new_sources = 0
    added_existing = 0
    for cid in added:
        meta = dim_meta.get(cid)
        first_d = meta[2] if meta else None
        src, board = open1[cid][0], open1[cid][1]
        if cid in reopened_ids or (first_d and s0_day and first_d < s0_day):
            reopened += 1
        elif src == "ats" and board and board not in known_boards0:
            added_new_sources += 1
        else:
            added_existing += 1

    rem_merge = 0
    rem_unavail = 0
    rem_expired = 0
    rem_closed = 0
    rem_other = 0
    for cid in removed:
        meta = dim_meta.get(cid)
        cur_st = meta[0] if meta else None
        is_it = meta[1] if meta else False
        dl_d = meta[3] if meta else None
        src, board = open0[cid][0], open0[cid][1]
        if cid in merged_away_ids:
            rem_merge += 1
        elif cur_st == "open" and not is_it:
            rem_other += 1
        elif src == "ats" and board and board in failed_boards1:
            rem_unavail += 1
        elif cur_st == "expired" or (dl_d and s1_day and dl_d < s1_day):
            rem_expired += 1
        elif cur_st in ("closed", "removed"):
            rem_closed += 1
        else:
            rem_other += 1

    opening_cnt = len(ids0)
    closing_cnt = len(ids1)
    total_add = added_existing + added_new_sources + reopened
    total_rem = rem_closed + rem_expired + rem_merge + rem_unavail + rem_other
    unexplained = closing_cnt - (opening_cnt + total_add - total_rem)
    return {
        "availability": "available",
        "opening_ts": _safe_str(s0.get("ts"), 32),
        "closing_ts": _safe_str(s1.get("ts"), 32),
        "opening_dataset": _safe_str(s0.get("dataset"), 64),
        "closing_dataset": _safe_str(s1.get("dataset"), 64),
        "opening_active": opening_cnt,
        "added_existing_sources": added_existing,
        "added_newly_discovered_sources": added_new_sources,
        "reopened": reopened,
        "removed_confirmed_closed": rem_closed,
        "removed_expired": rem_expired,
        "removed_dedup_merge": rem_merge,
        "removed_source_unavailable": rem_unavail,
        "removed_reclassified_or_other": rem_other,
        "closing_active": closing_cnt,
        "net_change": closing_cnt - opening_cnt,
        "unexplained_diff": unexplained,
    }


def _parse_iso(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _job_growth(db, dataset: str, raw_root: Path) -> dict:
    """Prospective snapshot-based Job Growth Accounting (never fabricates missing history)."""
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat(timespec="seconds")
    today_str = now.date().isoformat()
    snap_path = raw_root / "_state" / "job_growth_snapshots.jsonl"

    # Build current snapshot from gold.dim_job + fact_career_board_daily (URL-free, PII-free)
    active_jobs: dict[str, list[str | None]] = {}
    by_source: Counter[str] = Counter()
    known_boards: list[str] = []
    failed_boards: list[str] = []
    try:
        for cid, csrc, board in db.execute("""
            with ats_board as (
                select canonical_job_id, min(board) as board
                from gold.fact_job_ad
                where source = 'ats' and is_open and not is_duplicate and board is not null
                group by 1
            )
            select j.canonical_job_id, j.canonical_source, ab.board
            from gold.dim_job as j
            left join ats_board as ab using (canonical_job_id)
            where j.current_status = 'open' and j.is_data_it
        """).fetchall():
            cid_s = str(cid)
            src_s = str(csrc or "unknown")
            safe_b = _sanitize_board_id(str(board)) if board else None
            active_jobs[cid_s] = [src_s, safe_b]
            by_source[src_s] += 1
        for board, st in db.execute("""
            with latest as (select max(date_day) as d from gold.fact_career_board_daily)
            select b.board, b.status
            from gold.fact_career_board_daily as b, latest
            where b.date_day = latest.d and b.board is not null
        """).fetchall():
            b_s = _sanitize_board_id(str(board))
            known_boards.append(b_s)
            if st != "ok":
                failed_boards.append(b_s)
    except duckdb.Error:
        return {"availability": "unavailable", "snapshots_recorded": 0, "windows": {}}

    curr_snap = {
        "ts": now_iso,
        "day": today_str,
        "dataset": dataset,
        "open_it_count": len(active_jobs),
        "by_source": dict(by_source),
        "active_jobs": active_jobs,
        "known_boards": sorted(set(known_boards)),
        "failed_boards": sorted(set(failed_boards)),
    }

    # Load prior snapshots (if any), upsert current dataset, prune full ID sets older than 35d
    history: list[dict] = []
    if snap_path.is_file():
        try:
            for line in snap_path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if isinstance(rec, dict) and rec.get("dataset") != dataset:
                    history.append(rec)
        except (OSError, ValueError):
            history = []

    cutoff_35d = (now.date() - timedelta(days=35)).isoformat()
    pruned: list[dict] = []
    for rec in history:
        if str(rec.get("day") or "")[:10] < cutoff_35d:
            rec = {k: v for k, v in rec.items() if k not in ("active_jobs", "known_boards", "failed_boards")}
        pruned.append(rec)
    pruned.append(curr_snap)
    # Keep at most 180 snapshots bounded
    pruned = pruned[-180:]
    try:
        snap_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = snap_path.with_suffix(".jsonl.tmp")
        tmp.write_text("\n".join(json.dumps(r, separators=(",", ":")) for r in pruned) + "\n", encoding="utf-8")
        tmp.replace(snap_path)
    except OSError:
        pass

    comparable = [r for r in pruned[:-1] if isinstance(r.get("active_jobs"), dict)]

    def _pick_window(hours: float | None) -> dict:
        if not comparable:
            return {"availability": "insufficient_history", "reason": "prospective_snapshots_started_today"}
        if hours is None:
            return _reconcile_job_growth_pair(db, comparable[-1], curr_snap)
        target = now - timedelta(hours=hours)
        best = None
        best_dist = None
        min_age = hours * 0.5
        max_age = hours * 1.75
        for cand in comparable:
            ts = _parse_iso(cand.get("ts"))
            if ts is None:
                continue
            age_h = (now - ts).total_seconds() / 3600.0
            if min_age <= age_h <= max_age:
                dist = abs((ts - target).total_seconds())
                if best_dist is None or dist < best_dist:
                    best = cand
                    best_dist = dist
        if best is None:
            return {"availability": "insufficient_history", "reason": "window_not_yet_spanned"}
        return _reconcile_job_growth_pair(db, best, curr_snap)

    windows = {
        "latest_comparable": _pick_window(None),
        "24h": _pick_window(24.0),
        "7d": _pick_window(168.0),
        "30d": _pick_window(720.0),
    }
    return {
        "availability": "available" if comparable else "collecting_baseline",
        "snapshots_recorded": len(pruned),
        "current_open_it": len(active_jobs),
        "windows": windows,
    }


SOURCE_META = {
    "job_assistant": ("ad_source", 4, "jobtech_jobstream"),
    "job_search": ("reconciliation", 24, "jobtech_jobsearch"),
    "job_ats": ("ad_source", 24, "ats_boards"),
    "job_links": ("ad_source", 24, "jobtech_links"),
    "job_jsearch": ("ad_source", 24, "jsearch"),
    "web_discovery": ("discovery", 24, "web_discovery"),
    "ats_discovery": ("discovery", 24, "ats_discovery"),
    "annual_reports": ("enrichment", 6, "bolagsverket_annual_reports"),
    "companies": ("enrichment", 24, "bolagsverket_companies"),
    "register": ("enrichment", 168, "scb_register"),
    "ted": ("enrichment", 24, None),
    "ted_results": ("enrichment", 24, None),
    "varsel": ("enrichment", 168, None),
    "history": ("enrichment", 168, None),
    "industry": ("classification", 24, None),
    "seniority": ("classification", 24, None),
    "ted_nlp": ("classification", 24, None),
}


def _iso_age_hours(ts: str | None, now: datetime) -> float | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (now - dt).total_seconds() / 3600.0)
    except ValueError:
        return None


def _freshness_state(ts: str | None, cadence_hours: int, now: datetime) -> str:
    age = _iso_age_hours(ts, now)
    if age is None:
        return "unknown"
    if age <= cadence_hours * 1.25:
        return "fresh"
    if age <= cadence_hours * 2.5:
        return "delayed"
    return "stale"


def _tail_source_runs(raw_root: Path) -> dict[str, dict]:
    """Read latest run metadata + cache_reason per source_id from raw/_state/source_runs.jsonl."""
    path = raw_root / "_state" / "source_runs.jsonl"
    if not path.exists():
        return {}
    latest: dict[str, dict] = {}
    last_ok: dict[str, str] = {}
    last_col: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()[-500:]
    except OSError:
        return {}
    for line in lines:
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        sid = row.get("source_id")
        if not isinstance(sid, str):
            continue
        fin = row.get("finished_at")
        out = row.get("outcome")
        if isinstance(fin, str):
            if out == "succeeded":
                last_ok[sid] = fin
            if out in ("succeeded", "partial_success"):
                last_col[sid] = fin
        latest[sid] = row
    for sid, row in latest.items():
        row["_last_ok"] = last_ok.get(sid)
        row["_last_col"] = last_col.get(sid)
    return latest


def _source_health(
    db,
    raw_root: Path,
    *,
    source_intel: dict,
    ats_health: dict,
    annual_reports: dict,
) -> dict[str, dict]:
    """Separate execution outcome, data freshness, and operational health per source with allowlisted reasons."""
    now = datetime.now(timezone.utc)
    run_rows = _tail_source_runs(raw_root)

    # Also consult gold.fact_source_run if available (authoritative in warehouse)
    wh_runs: dict[str, dict] = {}
    try:
        rows = db.execute("""
            select source, outcome, finished_at,
                   max(finished_at) filter (where outcome = 'succeeded') over (partition by source),
                   max(finished_at) filter (where outcome in ('succeeded', 'partial_success')) over (partition by source)
            from gold.fact_source_run where finished_at is not null
            qualify row_number() over (partition by source order by finished_at desc, run_id desc) = 1
        """).fetchall()
        for src, out, fin, last_ok, last_col in rows:
            wh_runs[str(src)] = {
                "outcome": str(out or "unknown"),
                "finished_at": fin.isoformat() if hasattr(fin, "isoformat") else str(fin),
                "last_ok": last_ok.isoformat() if hasattr(last_ok, "isoformat") else (str(last_ok) if last_ok else None),
                "last_col": last_col.isoformat() if hasattr(last_col, "isoformat") else (str(last_col) if last_col else None),
            }
    except duckdb.Error:
        pass

    result: dict[str, dict] = {}
    outcome_map = {
        "succeeded": "success",
        "partial_success": "partial_success",
        "skipped_cached": "cached",
        "skipped_disabled": "skipped_disabled",
        "degraded": "degraded",
        "failed": "failed",
    }

    for stream_id, (role, cadence, log_id) in SOURCE_META.items():
        lr = run_rows.get(log_id) if log_id else None
        wr = wh_runs.get(log_id) if log_id else None
        raw_out = (lr.get("outcome") if lr else None) or (wr.get("outcome") if wr else None)
        exec_outcome = outcome_map.get(str(raw_out or ""), "unknown")
        last_full = (lr.get("_last_ok") if lr else None) or (wr.get("last_ok") if wr else None)
        last_col = (lr.get("_last_col") if lr else None) or (wr.get("last_col") if wr else None) or last_full
        reason = _safe_token(lr.get("cache_reason")) if lr else None
        completeness: dict | None = None

        if stream_id == "job_search" and exec_outcome == "cached" and not reason:
            reason = "already_reconciled_today"
        elif stream_id == "job_jsearch" and exec_outcome == "cached" and not reason:
            reason = "already_fetched_today"
        elif stream_id == "companies":
            exec_outcome = "skipped_disabled"
            reason = "intentionally_disabled"
        elif stream_id == "job_ats":
            cats = ats_health.get("categories") or {}
            monitored = sum(int(v or 0) for v in cats.values())
            active = int(cats.get("active") or 0)
            empty = int(cats.get("empty") or 0)
            verified = active + empty
            failed = max(0, monitored - verified)
            comp_map = ats_health.get("completeness") or {}
            likely_trunc = (
                int(comp_map.get("likely_truncated") or 0)
                + int(comp_map.get("likely_truncated_100") or 0)
                + int(comp_map.get("partial") or 0)
                + int(comp_map.get("truncated") or 0)
            )
            if monitored > 0:
                completeness = {
                    "current": verified,
                    "total": monitored,
                    "unit": "boards",
                    "pct": round(100.0 * verified / monitored, 1),
                    "status": "partial" if (failed > 0 or likely_trunc > 0) else "complete",
                    "truncated_boards": likely_trunc,
                }
            if failed > 0 and verified > 0:
                reason = "partial_board_failures"
        elif stream_id == "web_discovery":
            wd = source_intel.get("discovery_funnel") or {}
            avail = wd.get("availability")
            used_m = wd.get("used_month")
            cap_m = wd.get("monthly_cap") or 400
            if isinstance(used_m, int):
                completeness = {
                    "current": used_m,
                    "total": int(cap_m),
                    "unit": "monthly_queries",
                    "pct": round(100.0 * used_m / cap_m, 1) if cap_m else None,
                    "status": "complete" if used_m >= cap_m else "partial",
                }
            if not reason:
                if avail == "artifact_missing":
                    reason = "artifact_missing"
                elif avail == "budget_exhausted":
                    reason = "monthly_budget_exhausted"
                elif avail == "not_run":
                    reason = "disabled_or_missing_key"
                elif exec_outcome == "cached":
                    reason = "daily_pacing_or_cooldown"
        elif stream_id == "register":
            fetched = _read_json(raw_root / "job_assistant" / "register.json").get("fetched_at")
            last_col = max(filter(None, (last_col, fetched)), default=None)
            last_full = max(filter(None, (last_full, fetched)), default=None)
        elif stream_id == "annual_reports":
            prog = annual_reports.get("progress") or {}
            proc = int(prog.get("processed_archives") or 0)
            rem = int(prog.get("remaining_archives") or 0)
            tot = proc + rem
            ar_status = prog.get("status")
            files_read_last = int(prog.get("files_read_last_run") or 0)
            ar_col = prog.get("source_updated_at") or (prog.get("last_checked_at") if files_read_last > 0 else None)
            if ar_col:
                last_col = ar_col
            if prog.get("last_success_at"):
                last_full = prog.get("last_success_at")
            if tot > 0:
                completeness = {
                    "current": proc,
                    "total": tot,
                    "unit": "archives",
                    "pct": round(100.0 * proc / tot, 1),
                    "status": "complete" if rem == 0 else "partial",
                }
            if exec_outcome == "skipped_disabled":
                pass  # Paused: the stored status describes the last attempt, not this one.
            elif ar_status == "partial_success":
                exec_outcome = "partial_success"
                reason = "backlog_in_progress"
            elif ar_status == "succeeded":
                exec_outcome = "success"
            elif ar_status == "degraded":
                exec_outcome = "degraded"
                reason = "archive_transfer_error"

        # Derive freshness & operational health independently from execution outcome
        if exec_outcome == "skipped_disabled":
            # A paused source still serves its stored data, so its age stays visible.
            freshness = _freshness_state(last_col, cadence, now) if reason == "upstream_incident" else "not_applicable"
            health = "disabled"
        else:
            freshness = _freshness_state(last_col, cadence, now)
            if exec_outcome == "failed":
                health = "failed"
            elif exec_outcome == "degraded":
                health = "degraded"
            elif exec_outcome == "partial_success":
                health = "healthy" if (reason == "backlog_in_progress" and freshness != "stale") else "attention_required"
            elif exec_outcome == "cached":
                health = "healthy" if freshness in ("fresh", "unknown") else "attention_required"
            elif exec_outcome == "success":
                health = "healthy" if freshness != "stale" else "attention_required"
            else:
                health = "unknown"

        result[stream_id] = {
            "role": role,
            "execution_outcome": exec_outcome,
            "health": health,
            "freshness": freshness,
            "cadence_hours": cadence,
            "last_collection_at": _safe_str(last_col, 32),
            "last_full_success_at": _safe_str(last_full, 32),
            "reason_code": reason,
            "completeness": completeness,
        }
    return result


def _historical_coverage(db) -> dict:
    """Sprint 3.6: Per-source observation windows, point-in-time semantics, and ML-readiness notes."""
    sources_out: list[dict] = []
    source_meta = {
        "platsbanken": ("jobs", "4h stream + archive", "published_at & first_seen_at", "Point-in-time safe via JobStream; archive covers historical baseline."),
        "job_links": ("jobs", "Daily snapshot", "published_date & first_seen_date", "Covers external Swedish boards; overlaps with Platsbanken filtered via is_on_platsbanken."),
        "ats": ("jobs", "Daily board poll", "first_seen_date (published_date optional)", "New boards onboarded progressively; avoid attributing source onboarding as organic growth."),
        "jsearch": ("jobs", "Daily (200/mo cap)", "posted & first_seen_at", "Supplementary discovery feed; bounded monthly budget."),
    }
    try:
        rows = db.execute("""
            select
                source,
                min(coalesce(published_date, first_seen_date))::varchar as min_pub,
                max(coalesce(published_date, first_seen_date))::varchar as max_pub,
                count(*)::bigint as rows_cnt
            from gold.fact_job_ad
            where not is_duplicate and is_data_it
              and coalesce(published_date, first_seen_date) is not null
              and coalesce(published_date, first_seen_date) <= current_date + interval 1 day
            group by 1
            order by 4 desc
        """).fetchall()
        for src, min_d, max_d, cnt in rows:
            dom, cad, pit, note = source_meta.get(str(src), ("jobs", "Scheduled", "published_date", "Observed job ads."))
            sources_out.append({
                "source": str(src),
                "domain": dom,
                "start_date": _safe_str(min_d, 16),
                "end_date": _safe_str(max_d, 16),
                "cadence": cad,
                "point_in_time": pit,
                "ml_readiness_note": f"{int(cnt):,} non-dup IT ads. {note}",
            })
    except duckdb.Error:
        pass
    try:
        ar = db.execute("select min(year_end)::varchar, max(year_end)::varchar, count(*)::bigint from gold.mart_employer_financial_yearly").fetchone()
        if ar and ar[2]:
            sources_out.append({
                "source": "bolagsverket_annual_reports",
                "domain": "financials",
                "start_date": _safe_str(ar[0], 16),
                "end_date": _safe_str(ar[1], 16),
                "cadence": "Incremental bulk ZIP backfill",
                "point_in_time": "year_end (filing lag 3-7 months; never join to earlier ads without lag)",
                "ml_readiness_note": f"{int(ar[2]):,} company-year filings. Use year_end + filing lag for point-in-time ML features.",
            })
    except duckdb.Error:
        pass
    try:
        ted = db.execute("select min(published_date)::varchar, max(published_date)::varchar, count(*)::bigint from gold.fact_ted_award").fetchone()
        if ted and ted[2]:
            sources_out.append({
                "source": "ted_eforms_awards",
                "domain": "contracts",
                "start_date": _safe_str(ted[0], 16),
                "end_date": _safe_str(ted[1], 16),
                "cadence": "Daily eForms sync",
                "point_in_time": "published_date (public knowledge date; contract_signed_date may precede publication)",
                "ml_readiness_note": f"{int(ted[2]):,} supplier-award rows. Point-in-time safe using published_date.",
            })
    except duckdb.Error:
        pass
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "notes": [
            "Prospective job_growth and statistical quality snapshots accumulate across releases under raw/_state/.",
            "Financial statements carry a natural 3-7 month statutory filing lag after fiscal year_end.",
            "Employer ATS onboarding expands observed coverage over time; distinguish source onboarding from organic hiring growth.",
        ],
        "sources": sources_out,
    }


def _classification_quality(db) -> dict:
    """Sprint 3.7: Aggregate NLP classification coverage by source, work mode breakdown, and employer-disjoint benchmark."""
    from helpers.job_content import SKILLS
    from helpers.job_roles import CLASSIFIER_VERSION
    from helpers.role_ml import OCCUPATION_PROXY_MAP, evaluate_employer_disjoint

    overview = {
        "role_classified_pct": 0.0,
        "role_rule_pct": 0.0,
        "role_ml_fallback_pct": 0.0,
        "seniority_classified_pct": 0.0,
        "work_mode_classified_pct": 0.0,
        "junior_eligible_pct": 0.0,
    }
    by_source: list[dict] = []
    work_mode_breakdown: dict[str, int] = {}
    active_ads = 0
    classifier_version = CLASSIFIER_VERSION

    try:
        rows = db.execute("""
            select
                c.source,
                count(*)::bigint as n,
                count(*) filter (where length(coalesce(a.description, '')) >= 120)::bigint as full_text_n,
                count(*) filter (where c.role_family is not null)::bigint as role_n,
                count(*) filter (where c.role_source = 'rule')::bigint as role_rule_n,
                count(*) filter (where c.role_source = 'ml_fallback')::bigint as role_ml_n,
                count(*) filter (where c.experience_level is not null)::bigint as sen_n,
                count(*) filter (where c.work_mode is not null and c.work_mode <> 'unknown')::bigint as wm_n,
                count(*) filter (where c.is_junior_role)::bigint as jun_n,
                max(c.classifier_version)::varchar as ver
            from silver.int_job_ad_classifications as c
            left join silver.int_job_ad as a using (job_ad_sk)
            where c.is_open
            group by 1
            order by 2 desc, 1 asc
        """).fetchall()
        tot_n = tot_role = tot_rule = tot_ml = tot_sen = tot_wm = tot_jun = 0
        for src, n, ft_n, r_n, rr_n, rm_n, s_n, wm_n, j_n, ver in rows:
            n_i = int(n or 0)
            if not n_i:
                continue
            if ver:
                classifier_version = str(ver)
            tot_n += n_i
            tot_role += int(r_n or 0)
            tot_rule += int(rr_n or 0)
            tot_ml += int(rm_n or 0)
            tot_sen += int(s_n or 0)
            tot_wm += int(wm_n or 0)
            tot_jun += int(j_n or 0)
            by_source.append({
                "source": str(src),
                "active_ads": n_i,
                "full_text_pct": round(100.0 * int(ft_n or 0) / n_i, 1),
                "role_pct": round(100.0 * int(r_n or 0) / n_i, 1),
                "ml_fallback_pct": round(100.0 * int(rm_n or 0) / n_i, 1),
                "seniority_pct": round(100.0 * int(s_n or 0) / n_i, 1),
                "work_mode_pct": round(100.0 * int(wm_n or 0) / n_i, 1),
                "junior_pct": round(100.0 * int(j_n or 0) / n_i, 1),
            })
        active_ads = tot_n
        if tot_n > 0:
            overview = {
                "role_classified_pct": round(100.0 * tot_role / tot_n, 1),
                "role_rule_pct": round(100.0 * tot_rule / tot_n, 1),
                "role_ml_fallback_pct": round(100.0 * tot_ml / tot_n, 1),
                "seniority_classified_pct": round(100.0 * tot_sen / tot_n, 1),
                "work_mode_classified_pct": round(100.0 * tot_wm / tot_n, 1),
                "junior_eligible_pct": round(100.0 * tot_jun / tot_n, 1),
            }
        wm_rows = db.execute("""
            select coalesce(work_mode, 'unknown')::varchar, count(*)::bigint
            from silver.int_job_ad_classifications
            where is_open
            group by 1
        """).fetchall()
        work_mode_breakdown = {str(k): int(v) for k, v in wm_rows}
    except duckdb.Error:
        pass

    benchmark: dict | None = None
    try:
        occ_placeholders = ", ".join(["?"] * len(OCCUPATION_PROXY_MAP))
        proxy_rows = db.execute(
            f"""
            select title, coalesce(description, brief, '') as body, organisation_number, occupation
            from silver.int_job_ad
            where source = 'platsbanken'
              and is_data_it
              and not is_duplicate
              and organisation_number is not null
              and occupation in ({occ_placeholders})
            order by job_ad_sk
            limit 8000
            """,
            list(OCCUPATION_PROXY_MAP.keys()),
        ).fetchall()
        eval_input = [
            {
                "title": str(t or ""),
                "body": str(b or ""),
                "organisation_number": str(org),
                "proxy_label": OCCUPATION_PROXY_MAP[str(occ)],
            }
            for t, b, org, occ in proxy_rows
        ]
        if len(eval_input) >= 100:
            res = evaluate_employer_disjoint(eval_input)
            if res.get("status") == "ok":
                benchmark = res
    except Exception:
        benchmark = None

    # Sprint 3.14.1: Operational distribution monitoring for early-career discovery (strictly separated from accuracy)
    early_career_ops: dict | None = None
    try:
        import time as _time
        from helpers import early_career

        _t0 = _time.perf_counter()
        ec_rows = db.execute("""
            select j.title, f.description, c.experience_level
            from gold.dim_job as j
            join gold.fact_job_ad as f using (canonical_job_id)
            left join silver.int_job_ad_classifications as c using (job_ad_sk)
            where j.current_status = 'open' and j.is_data_it and f.source = j.canonical_source
            order by j.canonical_job_id
            limit 400
        """).fetchall()
        ec_eval = len(ec_rows)
        ec_rec = 0
        ec_contra = 0
        ec_hb = 0
        ec_abs = 0
        ec_missing = 0
        ec_bp = 0
        for t, d, exp_l in ec_rows:
            d_s = str(d or "")
            if len(d_s.strip()) < early_career.MIN_TEXT_CHARS:
                ec_missing += 1
            res = early_career.assess_rule_baseline(str(t or ""), d_s, profile="B")
            if res["contradictions"]:
                ec_contra += 1
            if res["hard_barriers"]:
                ec_hb += 1
            if res["assessment"] == "insufficient_evidence":
                ec_abs += 1
            ec_bp += int(res.get("boilerplate_suppressed") or 0)
            if exp_l != "junior" and early_career.compact_public_summary(str(t or ""), d_s) is not None:
                ec_rec += 1
        early_career_ops = {
            "model_version": early_career.MODEL_VERSION,
            "extraction_version": early_career.EXTRACTION_VERSION,
            "note": "operational_distribution_not_accuracy",
            "sampled_open_it": ec_eval,
            "missing_descriptions": ec_missing,
            "recommended_additional": ec_rec,
            "contradictions_detected": ec_contra,
            "hard_barriers_blocked": ec_hb,
            "boilerplate_suppressed": ec_bp,
            "abstentions": ec_abs,
            "runtime_ms": round((_time.perf_counter() - _t0) * 1000.0, 1),
        }
    except Exception:
        early_career_ops = None

    # Sprint 3.14.2: Occupational classification health & IT-support leakage monitoring (aggregates only)
    occupational_health: dict | None = None
    try:
        occ_row = db.execute("""
            select
                count(*)::bigint as n_open,
                count(*) filter (where c.role_family is null)::bigint as n_unknown,
                count(*) filter (where c.role_family = 'it_support')::bigint as n_it_support
            from silver.int_job_ad as a
            left join silver.int_job_ad_classifications as c using (job_ad_sk)
            where a.is_open and a.is_data_it and not a.is_duplicate
        """).fetchone()
        cs_row = db.execute("""
            with grp as (
                select a.canonical_job_id, count(distinct coalesce(c.role_family, 'NONE')) as n_roles
                from silver.int_job_ad as a
                left join silver.int_job_ad_classifications as c using (job_ad_sk)
                where a.canonical_job_id is not null and a.is_open and a.is_data_it
                group by 1
                having count(distinct a.source) > 1
            )
            select count(*)::bigint, count(*) filter (where n_roles > 1)::bigint from grp
        """).fetchone()
        n_open_it = int(occ_row[0] or 0) if occ_row else 0
        n_unk = int(occ_row[1] or 0) if occ_row else 0
        n_sup = int(occ_row[2] or 0) if occ_row else 0
        n_ms = int(cs_row[0] or 0) if cs_row else 0
        n_conf = int(cs_row[1] or 0) if cs_row else 0
        occupational_health = {
            "open_data_it_ads": n_open_it,
            "unknown_occupation_count": n_unk,
            "unknown_occupation_pct": round(100.0 * n_unk / n_open_it, 1) if n_open_it else 0.0,
            "it_support_count": n_sup,
            "it_support_share_pct": round(100.0 * n_sup / n_open_it, 1) if n_open_it else 0.0,
            "multi_source_canonical_jobs": n_ms,
            "cross_source_role_conflicts": n_conf,
            "cross_source_conflict_pct": round(100.0 * n_conf / n_ms, 1) if n_ms else 0.0,
        }
    except Exception:
        occupational_health = None

    # Sprint 3.14.6.1: Operational ML observability (strictly distinguishes configured vs executed/cached/failed)
    ml_registry_summary: dict | None = None
    try:
        from helpers.ml_cache import load_run_telemetry
        from helpers.model_registry import MODEL_REGISTRY, REGISTRY_VERSION
        from helpers.search_artifact import validate_search_artifact

        telemetry_roots = [Path("frontend/public/data/job-assistant")]
        env_tel_dir = os.environ.get("JOBBRICKS_ML_TELEMETRY_DIR", "").strip()
        if env_tel_dir:
            telemetry_roots.append(Path(env_tel_dir))
        executed_runs: dict[str, dict] = {}
        artifact_status: dict | None = None
        for root in telemetry_roots:
            if not root.is_dir():
                continue
            for task_key, fname in (
                ("e5_small_doc_embedding", "ml-telemetry-e5-small.json"),
                ("bge_m3_occupation_shadow", "ml-telemetry-bge-m3.json"),
                ("jobbert_profile_shadow", "ml-telemetry-jobbert.json"),
            ):
                if task_key not in executed_runs:
                    t_data = load_run_telemetry(root / fname)
                    if t_data is not None:
                        executed_runs[task_key] = {
                            "status": t_data.get("status", "unknown"),
                            "model_id": t_data.get("model_id"),
                            "model_revision": t_data.get("model_revision"),
                            "executed_at": t_data.get("executed_at"),
                            "mode": t_data.get("mode"),
                            "records_considered": t_data.get("records_considered", 0),
                            "cache_hits": t_data.get("cache_hits", 0),
                            "cache_misses": t_data.get("cache_misses", 0),
                            "hit_rate": t_data.get("hit_rate", 0.0),
                            "records_recomputed": t_data.get("records_recomputed", 0),
                            "records_failed": t_data.get("records_failed", 0),
                            "runtime_ms": t_data.get("runtime_ms", 0.0),
                            "fallback_active": bool(t_data.get("fallback_active", False)),
                        }
            if artifact_status is None and (root / "search-index-manifest.json").is_file():
                rep = validate_search_artifact(root)
                artifact_status = {
                    "compatible": rep.compatible,
                    "document_count": rep.document_count,
                    "errors": rep.errors,
                    "model_id": (rep.manifest or {}).get("model_id"),
                    "model_revision": (rep.manifest or {}).get("model_revision"),
                    "generated_at": (rep.manifest or {}).get("generated_at"),
                    "fallback_active": not rep.compatible,
                }

        platsbanken_open = 0
        lexical_only_open = 0
        try:
            cov_row = db.execute("""
                SELECT
                    COUNT(*) FILTER (WHERE canonical_source = 'platsbanken')::BIGINT,
                    COUNT(*) FILTER (WHERE canonical_source <> 'platsbanken')::BIGINT
                FROM gold.dim_job
                WHERE is_data_it = TRUE AND current_status = 'open'
            """).fetchone()
            if cov_row:
                platsbanken_open = int(cov_row[0] or 0)
                lexical_only_open = int(cov_row[1] or 0)
        except Exception:
            pass

        embedded_docs = int((artifact_status or {}).get("document_count") or 0)
        ml_registry_summary = {
            "registry_version": REGISTRY_VERSION,
            "configured_models": {
                "production": [m.model_id for m in MODEL_REGISTRY if m.status == "PRODUCTION"],
                "offline_optional": [m.model_id for m in MODEL_REGISTRY if m.status == "OFFLINE_OPTIONAL"],
                "shadow_count": sum(1 for m in MODEL_REGISTRY if m.status == "SHADOW"),
                "licence_rejected_count": sum(1 for m in MODEL_REGISTRY if m.status == "LICENCE_REJECTED"),
            },
            # Legacy flat keys preserved for backward compatibility
            "production_models": [m.model_id for m in MODEL_REGISTRY if m.status == "PRODUCTION"],
            "offline_optional_models": [m.model_id for m in MODEL_REGISTRY if m.status == "OFFLINE_OPTIONAL"],
            "shadow_models_count": sum(1 for m in MODEL_REGISTRY if m.status == "SHADOW"),
            "licence_rejected_count": sum(1 for m in MODEL_REGISTRY if m.status == "LICENCE_REJECTED"),
            # Actual execution observability (never conflated with static registry metadata)
            "executed_runs": executed_runs,
            "search_artifact": artifact_status or {"compatible": False, "document_count": 0, "fallback_active": True, "errors": ["not_generated"]},
            "coverage": {
                "eligible_platsbanken_ads": platsbanken_open,
                "lexical_only_ads": lexical_only_open,
                "embedded_ads": embedded_docs,
                "embedding_coverage_pct": round(100.0 * embedded_docs / platsbanken_open, 1) if platsbanken_open else 0.0,
            },
        }
    except Exception:
        ml_registry_summary = None

    return {
        "classifier_version": classifier_version,
        "taxonomy_skill_count": len(SKILLS),
        "active_ads": active_ads,
        "overview": overview,
        "work_mode_breakdown": work_mode_breakdown,
        "by_source": by_source,
        "benchmark": benchmark,
        "early_career_discovery": early_career_ops,
        "occupational_health": occupational_health,
        "ml_registry": ml_registry_summary,
    }


def _contract_coverage(
    db,
    manifest: dict | None,
    run_results: dict | None,
) -> dict:
    """Sprint 3.9.2: Allowlisted Medallion contract & test execution inventory (never conflates skipped/unexecuted with pass)."""
    from helpers.core.config import ROOT
    from helpers.validation import raw_contract

    raw_list = raw_contract.contracts()
    raw_fixed = sum(1 for c in raw_list if c.fixed)
    delivery_spec = _read_json(ROOT / "platform" / "configs" / "delivery" / "job-assistant.json")
    boundaries = {
        "raw_contracts_total": len(raw_list),
        "raw_contracts_fixed": raw_fixed,
        "raw_contracts_inferred": len(raw_list) - raw_fixed,
        "raw_structural_contracts": len(raw_contract.STRUCTURAL_CONTRACTS),
        "delivery_files_total": len(delivery_spec.get("files") or []) + len(delivery_spec.get("optional_files") or []),
        "delivery_schemas_total": len(delivery_spec.get("schemas") or {}),
        "delivery_checks_total": len(delivery_spec.get("checks") or []),
    }
    if not isinstance(manifest, dict) or not isinstance(manifest.get("nodes"), dict):
        return {"availability": "artifact_missing", "by_layer": [], "tests": None, "boundaries": boundaries}

    nodes = manifest.get("nodes") or {}
    phys_cols: dict[tuple[str, str], int] = {}
    try:
        for sch, tbl, cnt in db.execute("""
            select table_schema, table_name, count(*)::bigint
            from information_schema.columns
            where table_schema in ('bronze', 'silver', 'gold')
            group by 1, 2
        """).fetchall():
            phys_cols[(str(sch), str(tbl))] = int(cnt or 0)
    except duckdb.Error:
        pass

    ja_models: dict[str, dict] = {}
    for uid, node in nodes.items():
        if not isinstance(node, dict) or node.get("resource_type") != "model":
            continue
        sch = str(node.get("schema") or "")
        tags = set(node.get("tags") or [])
        if sch in ("bronze", "silver", "gold") and "job_assistant" in tags:
            ja_models[uid] = node

    # Map tests attached to or depending on job_assistant models
    results_map: dict[str, str] = {}
    m_inv = (manifest.get("metadata") or {}).get("invocation_id")
    r_inv = (run_results.get("metadata") or {}).get("invocation_id") if isinstance(run_results, dict) else None
    same_inv = bool(m_inv and r_inv and m_inv == r_inv)
    if isinstance(run_results, dict) and (same_inv or not m_inv):
        for res in run_results.get("results") or []:
            if isinstance(res, dict) and res.get("unique_id"):
                results_map[str(res["unique_id"])] = str(res.get("status") or "unknown").lower()

    model_key_tests: set[str] = set()
    model_rel_tests: set[str] = set()
    model_rec_tests: set[str] = set()
    test_counts = Counter()
    by_kind: dict[str, Counter] = {
        "key_and_null": Counter(),
        "relationship": Counter(),
        "domain_constraint": Counter(),
        "singular_reconciliation": Counter(),
        "other": Counter(),
    }

    for uid, node in nodes.items():
        if not isinstance(node, dict) or node.get("resource_type") != "test":
            continue
        attached = node.get("attached_node")
        deps = set((node.get("depends_on") or {}).get("nodes") or [])
        relevant = (attached in ja_models) or bool(deps & set(ja_models))
        if not relevant:
            continue
        meta_name = str((node.get("test_metadata") or {}).get("name") or "")
        if not meta_name:
            kind = "singular_reconciliation"
            for dep in deps & set(ja_models):
                model_rec_tests.add(dep)
        elif meta_name in ("unique", "not_null", "unique_combination"):
            kind = "key_and_null"
            if attached in ja_models:
                model_key_tests.add(attached)
        elif meta_name == "relationships":
            kind = "relationship"
            if attached in ja_models:
                model_rel_tests.add(attached)
        elif meta_name in ("accepted_values", "between", "not_in_future"):
            kind = "domain_constraint"
        else:
            kind = "other"

        raw_st = results_map.get(uid)
        if raw_st in ("pass", "success"):
            st = "pass"
        elif raw_st == "warn":
            st = "warn"
        elif raw_st == "fail":
            st = "fail"
        elif raw_st == "error":
            st = "error"
        elif raw_st == "skipped":
            st = "skipped"
        else:
            st = "not_evaluated"

        test_counts["defined_total"] += 1
        test_counts[st] += 1
        if st not in ("not_evaluated", "skipped"):
            test_counts["executed"] += 1
        by_kind[kind]["defined"] += 1
        by_kind[kind][st] += 1

    by_layer = []
    for layer in ("bronze", "silver", "gold"):
        l_nodes = {uid: n for uid, n in ja_models.items() if n.get("schema") == layer}
        enforced = 0
        typed_complete = 0
        cols_phys = 0
        cols_typed = 0
        for uid, n in l_nodes.items():
            cfg = n.get("config") or {}
            contract = cfg.get("contract") or {}
            if contract.get("enforced") is True:
                enforced += 1
            tname = str(n.get("alias") or n.get("name") or "")
            p_cnt = phys_cols.get((layer, tname), 0)
            cols_phys += p_cnt
            c_dict = n.get("columns") or {}
            t_cnt = sum(1 for c in c_dict.values() if isinstance(c, dict) and c.get("data_type"))
            cols_typed += t_cnt
            if p_cnt > 0 and t_cnt >= p_cnt:
                typed_complete += 1
        by_layer.append({
            "layer": layer,
            "models": len(l_nodes),
            "enforced_contracts": enforced,
            "explicit_types_complete": typed_complete,
            "columns_physical": cols_phys,
            "columns_typed": cols_typed,
            "models_with_key_tests": len(model_key_tests & set(l_nodes)),
            "models_with_relationship_tests": len(model_rel_tests & set(l_nodes)),
            "models_with_reconciliation_tests": len(model_rec_tests & set(l_nodes)),
        })

    return {
        "availability": "available",
        "invocation_id": _safe_str(m_inv, 64),
        "by_layer": by_layer,
        "tests": {
            "defined_total": int(test_counts["defined_total"]),
            "executed": int(test_counts["executed"]),
            "pass": int(test_counts["pass"]),
            "warn": int(test_counts["warn"]),
            "fail": int(test_counts["fail"]),
            "error": int(test_counts["error"]),
            "skipped": int(test_counts["skipped"]),
            "not_evaluated": int(test_counts["not_evaluated"]),
            "by_kind": {k: dict(v) for k, v in by_kind.items()},
        },
        "boundaries": boundaries,
    }


def _schema_drift(db, dataset: str, raw_root: Path, *, persist: bool = True) -> dict:
    """Sprint 3.9.2: Compare current DuckDB bronze/silver/gold schemas against persisted `_state/schema_baseline.json`.

    Never auto-advances the baseline when breaking changes (removed models/columns or type changes) are detected.
    """
    current_models: dict[str, dict] = {}
    try:
        rows = db.execute("""
            select table_schema, table_name, column_name, data_type, is_nullable
            from information_schema.columns
            where table_schema in ('bronze', 'silver', 'gold')
            order by table_schema, table_name, ordinal_position
        """).fetchall()
        for sch, tbl, col, dtype, is_null in rows:
            mkey = f"{sch}.{tbl}"
            current_models.setdefault(mkey, {"layer": str(sch), "columns": []})["columns"].append({
                "name": str(col),
                "type": str(dtype),
                "nullable": str(is_null).upper() == "YES",
            })
    except duckdb.Error:
        return {"status": "unavailable", "models_compared": 0, "breaking_count": 0, "additive_count": 0, "changes": []}

    baseline_path = raw_root / "_state" / "schema_baseline.json"
    baseline = _read_json(baseline_path)
    now_iso = datetime.now(timezone.utc).isoformat(timespec="seconds")

    if not baseline or not isinstance(baseline.get("models"), dict):
        if persist and current_models:
            try:
                from helpers.core.io import write_json

                write_json(
                    baseline_path,
                    {"version": 1, "dataset": dataset, "updated_at": now_iso, "models": current_models},
                    atomic=True,
                )
            except OSError:
                pass
        return {
            "status": "baseline_initialized",
            "baseline_dataset": dataset,
            "baseline_updated_at": now_iso,
            "models_compared": len(current_models),
            "breaking_count": 0,
            "additive_count": 0,
            "changes": [],
        }

    prev_models: dict[str, dict] = baseline.get("models") or {}
    changes: list[dict] = []
    for mkey in sorted(set(prev_models) - set(current_models)):
        changes.append({"model": mkey, "column": None, "change": "model_removed", "severity": "breaking", "before": mkey, "after": None})
    for mkey in sorted(set(current_models) - set(prev_models)):
        changes.append({"model": mkey, "column": None, "change": "model_added", "severity": "additive", "before": None, "after": mkey})
    for mkey in sorted(set(prev_models) & set(current_models)):
        p_cols = {c["name"]: c for c in (prev_models[mkey].get("columns") or []) if isinstance(c, dict) and c.get("name")}
        c_cols = {c["name"]: c for c in (current_models[mkey].get("columns") or []) if isinstance(c, dict) and c.get("name")}
        for col in sorted(set(p_cols) - set(c_cols)):
            changes.append({"model": mkey, "column": col, "change": "column_removed", "severity": "breaking", "before": p_cols[col].get("type"), "after": None})
        for col in sorted(set(c_cols) - set(p_cols)):
            changes.append({"model": mkey, "column": col, "change": "column_added", "severity": "additive", "before": None, "after": c_cols[col].get("type")})
        for col in sorted(set(p_cols) & set(c_cols)):
            pt, ct = p_cols[col].get("type"), c_cols[col].get("type")
            if pt != ct:
                changes.append({"model": mkey, "column": col, "change": "type_changed", "severity": "breaking", "before": pt, "after": ct})

    breaking = sum(1 for c in changes if c["severity"] == "breaking")
    additive = sum(1 for c in changes if c["severity"] == "additive")
    status = "breaking_drift" if breaking > 0 else ("additive_drift" if additive > 0 else "clean")

    # Auto-advance baseline ONLY on clean/additive changes; never overwrite baseline on breaking drift.
    if persist and breaking == 0 and additive > 0 and current_models:
        try:
            from helpers.core.io import write_json

            write_json(
                baseline_path,
                {"version": 1, "dataset": dataset, "updated_at": now_iso, "models": current_models},
                atomic=True,
            )
        except OSError:
            pass

    return {
        "status": status,
        "baseline_dataset": _safe_str(baseline.get("dataset"), 64),
        "baseline_updated_at": _safe_str(baseline.get("updated_at"), 40),
        "models_compared": len(current_models),
        "breaking_count": breaking,
        "additive_count": additive,
        "changes": changes[:100],
    }


def _layer_reconciliation(db, reconciliation: dict) -> dict:
    """Sprint 3.9.2: Cross-layer row reconciliation from Raw -> Bronze -> Silver -> Gold -> Published with explicit grains."""
    def _cnt(sql: str) -> int | None:
        try:
            r = db.execute(sql).fetchone()
            return int(r[0]) if r and r[0] is not None else None
        except duckdb.Error:
            return None

    rec_sum = reconciliation.get("summary") or {}
    stages = [
        {"layer": "raw", "relation": "bronze.stg_raw_file", "grain": "raw_artifact_file", "rows": _cnt("select count(*) from bronze.stg_raw_file")},
        {"layer": "silver", "relation": "silver.int_job_ad", "grain": "source_scoped_ad", "rows": _cnt("select count(*) from silver.int_job_ad")},
        {"layer": "silver", "relation": "silver.int_canonical_jobs", "grain": "canonical_job_entity", "rows": _cnt("select count(*) from silver.int_canonical_jobs")},
        {"layer": "gold", "relation": "gold.fact_job_ad", "grain": "source_scoped_ad_fact", "rows": _cnt("select count(*) from gold.fact_job_ad")},
        {"layer": "gold", "relation": "gold.dim_job (open Data/IT)", "grain": "canonical_open_it_job", "rows": rec_sum.get("dim_job_open_it")},
        {
            "layer": "published",
            "relation": "ads.json + links.json (expected)",
            "grain": "published_feed_item",
            "rows": rec_sum.get("expected_published_total"),
            "delta_vs_gold_open_it": rec_sum.get("platsbanken_same_source_canonical_merges"),
            "delta_reason": "platsbanken_same_source_canonical_merges",
        },
    ]
    return {"stages": stages}


def build(
    db,
    dataset: str,
    *,
    raw_root: Path = RAW,
    manifest: dict | None = None,
    run_results: dict | None = None,
) -> dict:
    """Build the complete public intelligence payload for one dbt invocation."""
    from helpers.observability import quality_monitor
    from helpers.validation import quarantine

    reconciliation = _reconciliation(db)
    source_intel = _source_intelligence(db, raw_root)
    employer_cov = _employer_coverage(db)
    ats_health_doc = _ats_health(db, raw_root)
    ar_doc = _annual_reports(db, raw_root)
    qual_diag = _quality_diagnostics(db)
    geo_qual = _geographic_quality(db)
    cls_qual = _classification_quality(db)
    contract_cov = _contract_coverage(db, manifest, run_results)
    schema_drift = _schema_drift(db, dataset, raw_root, persist=True)
    quarantine_sum = quarantine.summarize(raw_root)
    layer_rec = _layer_reconciliation(db, reconciliation)
    current_metrics = quality_monitor.extract_current_metrics(
        reconciliation=reconciliation,
        employer_coverage=employer_cov,
        ats_health=ats_health_doc,
        geographic_quality=geo_qual,
        quality_diagnostics=qual_diag,
        classification_quality=cls_qual,
        schema_drift=schema_drift,
        quarantine_summary=quarantine_sum,
    )
    stat_monitors = quality_monitor.evaluate_and_record(
        raw_root,
        dataset=dataset,
        current_metrics=current_metrics,
        persist=True,
    )
    return {
        "schema": 1,
        "dataset": dataset,
        "reconciliation": reconciliation,
        "layer_reconciliation": layer_rec,
        "contract_coverage": contract_cov,
        "schema_drift": schema_drift,
        "quarantine_summary": quarantine_sum,
        "job_growth": _job_growth(db, dataset, raw_root),
        "source_intelligence": source_intel,
        "employer_coverage": employer_cov,
        "ats_health": ats_health_doc,
        "annual_reports": ar_doc,
        "quality_diagnostics": qual_diag,
        "geographic_quality": geo_qual,
        "classification_quality": cls_qual,
        "contract_intelligence": _contract_intelligence(db),
        "statistical_monitors": stat_monitors,
        "historical_coverage": _historical_coverage(db),
        "discovery": _discovery_intelligence(raw_root, db=db),
        "source_health": _source_health(
            db,
            raw_root,
            source_intel=source_intel,
            ats_health=ats_health_doc,
            annual_reports=ar_doc,
        ),
    }


def generate(
    db,
    out: Path,
    dataset: str,
    *,
    raw_root: Path = RAW,
    manifest: dict | None = None,
    run_results: dict | None = None,
) -> dict:
    payload = build(db, dataset, raw_root=raw_root, manifest=manifest, run_results=run_results)
    (out / "intelligence.json").write_text(
        json.dumps(payload, allow_nan=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return payload
