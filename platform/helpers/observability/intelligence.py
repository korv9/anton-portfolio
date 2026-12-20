"""Public Data Platform intelligence projection: reconciliation, source overlap, Tavily funnel,
employer coverage, ATS board health, annual-report multi-year matrix, and data quality indicators.

Strictly allowlisted aggregates and safe identifiers only. Never copy free text, URLs, raw
error messages, credentials, or personal contact information.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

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
    return {
        "catalog": list(SOURCE_CATALOG),
        "overlap_matrix": overlap_matrix,
        "windows": windows,
        "discovery_funnel": discovery_funnel,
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
    return {"summary": summary, "by_sector": by_sector, "opportunities": opportunities}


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


def _ats_health(db, raw_root: Path) -> dict:
    """Per-provider summary, failure root-cause buckets, and bounded per-board health inventory."""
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
    boards = []
    for r in rows:
        board_id = str(r[0] or "")
        if not SAFE_ID.match(board_id):
            continue
        sys_name = str(r[1] or "unknown")[:40]
        st = board_state.get(board_id) or {}
        cat = _classify_board(str(r[5] or "failed"), r[6], r[7], st)
        categories[cat] += 1
        if r[5] != "ok":
            comp = "failed"
        elif st.get("completeness") in ("complete", "likely_truncated_100", "truncated", "unknown"):
            comp = str(st["completeness"])
        elif sys_name in ("teamtailor", "teamtailor_custom") and int(r[6] or 0) >= 100:
            comp = "likely_truncated_100"
        elif r[7]:
            comp = "truncated"
        elif sys_name in ("varbi", "jsonld_career_page"):
            comp = "unknown"
        else:
            comp = "complete"
        completeness_counts[comp] += 1
        p = providers.setdefault(sys_name, {
            "system": sys_name, "monitored": 0, "verified": 0, "active": 0, "empty": 0,
            "failed": 0, "positions": 0, "relevant_positions": 0, "exclusive_jobs": 0,
        })
        p["monitored"] += 1
        if r[5] == "ok":
            p["verified"] += 1
            if (r[6] or 0) > 0:
                p["active"] += 1
            else:
                p["empty"] += 1
        else:
            p["failed"] += 1
        p["positions"] += int(r[6] or 0)
        p["relevant_positions"] += int(r[8] or 0)
        p["exclusive_jobs"] += int(r[9] or 0)
        raw_sources = r[4] if isinstance(r[4], (list, tuple)) else []
        safe_sources = [s for s in raw_sources if isinstance(s, str) and re.fullmatch(r"[a-z0-9_]{1,32}", s)]
        boards.append({
            "board": board_id,
            "system": sys_name,
            "employer": _safe_str(r[2], 90),
            "org_number": str(r[3]) if r[3] and SAFE_ORG.match(str(r[3])) else None,
            "sources": safe_sources,
            "status": "ok" if r[5] == "ok" else "failed",
            "category": cat,
            "completeness": comp,
            "positions": int(r[6]) if r[6] is not None else None,
            "relevant_positions": int(r[8] or 0),
            "exclusive_jobs": int(r[9] or 0),
            "consecutive_failures": int(st.get("consecutive_failures") or 0),
            "last_error_status": st.get("last_error_status") if isinstance(st.get("last_error_status"), int) else None,
            "last_complete_at": _safe_str(st.get("last_complete_at"), 16),
            "last_checked_at": _safe_str(st.get("last_checked_at"), 16),
        })
    return {
        "categories": dict(categories),
        "completeness": dict(completeness_counts),
        "providers": sorted(providers.values(), key=lambda x: (-x["exclusive_jobs"], -x["monitored"])),
        "boards": boards[:1000],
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
    if "http" in s.lower() or "://" in s or not SAFE_ID.match(s):
        return None
    return s


def _discovery_intelligence(raw_root: Path) -> dict:
    """Allowlisted, URL-free employer discovery inventory summary, funnel, method breakdown, and top 200 queue."""
    inv_path = raw_root / "_state" / "employer_discovery.json"
    if not inv_path.exists():
        return {
            "availability": "artifact_missing",
            "day": None,
            "overview": None,
            "funnel": [],
            "methods": [],
            "employers": [],
        }
    inv = _read_json(inv_path)
    summary = inv.get("summary") if isinstance(inv.get("summary"), dict) else {}
    total = int(summary.get("total_employers") or 0)
    with_dom = int(summary.get("with_domain") or 0)
    with_hc_dom = int(summary.get("with_high_confidence_domain") or 0)
    with_ats_det = int(summary.get("with_ats_detected") or 0)
    with_ats_ver = int(summary.get("with_ats_verified") or 0)
    with_ats_act = int(summary.get("with_ats_active") or 0)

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
        "ready_for_career_probe": int(summary.get("ready_for_career_probe") or 0),
        "needs_web_discovery": int(summary.get("needs_web_discovery") or 0),
        "shared_portals_rejected": len(inv.get("shared_portals_rejected") or []),
    }
    funnel = [
        {"stage": "registered_legal_employers", "label": "Registered legal employers", "count": total, "pct": 100.0 if total else None},
        {"stage": "official_domain", "label": "Official company domain", "count": with_dom, "pct": _pct(with_dom)},
        {"stage": "high_confidence_domain", "label": "High-confidence / verified domain", "count": with_hc_dom, "pct": _pct(with_hc_dom)},
        {"stage": "ats_detected", "label": "ATS board detected", "count": with_ats_det, "pct": _pct(with_ats_det)},
        {"stage": "ats_verified", "label": "ATS board verified", "count": with_ats_ver, "pct": _pct(with_ats_ver)},
        {"stage": "ats_active", "label": "ATS board active (>0 jobs)", "count": with_ats_act, "pct": _pct(with_ats_act)},
    ]

    method_counts = inv.get("method_counts") if isinstance(inv.get("method_counts"), dict) else {}
    methods = [
        {"method": tok, "count": int(cnt or 0)}
        for k, cnt in sorted(method_counts.items(), key=lambda kv: (-int(kv[1] or 0), str(kv[0])))
        if (tok := _safe_token(k)) is not None
    ]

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
        "funnel": funnel,
        "methods": methods,
        "employers": employers,
    }


SOURCE_META = {
    "job_assistant": ("ad_source", 4, "jobtech_jobstream"),
    "job_search": ("reconciliation", 24, "jobtech_jobsearch"),
    "job_ats": ("ad_source", 24, "ats_boards"),
    "job_links": ("ad_source", 24, "jobtech_links"),
    "job_jsearch": ("ad_source", 24, "jsearch"),
    "web_discovery": ("discovery", 24, "web_discovery"),
    "ats_discovery": ("discovery", 24, "ats_discovery"),
    "annual_reports": ("enrichment", 6, None),
    "companies": ("enrichment", 24, "bolagsverket_companies"),
    "register": ("enrichment", 168, None),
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
            likely_trunc = int(comp_map.get("likely_truncated_100") or 0) + int(comp_map.get("truncated") or 0)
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
        elif stream_id == "annual_reports":
            prog = annual_reports.get("progress") or {}
            proc = int(prog.get("processed_archives") or 0)
            rem = int(prog.get("remaining_archives") or 0)
            tot = proc + rem
            ar_status = prog.get("status")
            if tot > 0:
                completeness = {
                    "current": proc,
                    "total": tot,
                    "unit": "archives",
                    "pct": round(100.0 * proc / tot, 1),
                    "status": "complete" if rem == 0 else "partial",
                }
            if ar_status == "partial_success":
                exec_outcome = "partial_success"
                reason = "backlog_in_progress"
            elif ar_status == "succeeded":
                exec_outcome = "success"
            elif ar_status == "degraded":
                exec_outcome = "degraded"
                reason = "archive_transfer_error"

        # Derive freshness & operational health independently from execution outcome
        if exec_outcome == "skipped_disabled":
            freshness = "not_applicable"
            health = "disabled"
        else:
            freshness = _freshness_state(last_col, cadence, now)
            if exec_outcome == "failed":
                health = "failed"
            elif exec_outcome == "degraded":
                health = "degraded"
            elif exec_outcome == "partial_success":
                health = "attention_required"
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


def build(db, dataset: str, *, raw_root: Path = RAW) -> dict:
    """Build the complete public intelligence payload for one dbt invocation."""
    source_intel = _source_intelligence(db, raw_root)
    ats_health_doc = _ats_health(db, raw_root)
    ar_doc = _annual_reports(db, raw_root)
    return {
        "schema": 1,
        "dataset": dataset,
        "reconciliation": _reconciliation(db),
        "source_intelligence": source_intel,
        "employer_coverage": _employer_coverage(db),
        "ats_health": ats_health_doc,
        "annual_reports": ar_doc,
        "quality_diagnostics": _quality_diagnostics(db),
        "discovery": _discovery_intelligence(raw_root),
        "source_health": _source_health(
            db,
            raw_root,
            source_intel=source_intel,
            ats_health=ats_health_doc,
            annual_reports=ar_doc,
        ),
    }


def generate(db, out: Path, dataset: str, *, raw_root: Path = RAW) -> dict:
    payload = build(db, dataset, raw_root=raw_root)
    (out / "intelligence.json").write_text(
        json.dumps(payload, allow_nan=False, separators=(",", ":")),
        encoding="utf-8",
    )
    return payload
