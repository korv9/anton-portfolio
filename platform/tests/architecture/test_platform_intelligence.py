"""Deterministic regression tests for Sprint 2.9 Source Intelligence, Reconciliation,
Employer Coverage, ATS Health, Annual Reports Matrix, Record Lineage, and Privacy Boundaries."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import duckdb
import pytest

from helpers.observability import evidence, intelligence, publish_catalog


def _seed_warehouse(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("create schema gold")
    con.execute("""
        create table gold.dim_job (
            canonical_job_id varchar,
            canonical_source varchar,
            current_status varchar,
            is_data_it boolean,
            source_count integer,
            municipality varchar,
            organisation_number varchar,
            title varchar,
            first_seen_at timestamptz
        )
    """)
    con.execute("""
        create table gold.fact_job_ad (
            canonical_job_id varchar,
            source varchar,
            source_origin varchar,
            external_job_id varchar,
            match_rule varchar,
            board varchar,
            is_open boolean,
            is_expired boolean,
            is_duplicate boolean,
            is_data_it boolean,
            is_in_sweden_active boolean,
            title varchar,
            first_seen_date date,
            last_seen_date date,
            removed_at timestamptz
        )
    """)
    con.execute("""
        create table gold.fact_job_lifecycle_event (
            canonical_job_id varchar,
            event_type varchar,
            event_date date,
            source varchar
        )
    """)
    con.execute("""
        create table gold.dim_organisation (
            organisation_sk varchar,
            organisation_number varchar,
            name varchar,
            legal_name varchar,
            sector varchar,
            sni_code varchar,
            sni_text varchar,
            hq_city varchar,
            domain varchar,
            report_year_end date,
            is_unknown boolean
        )
    """)
    con.execute("""
        create table gold.mart_organisation_current (
            organisation_sk varchar,
            ad_count integer,
            open_ad_count integer,
            link_ad_count integer,
            open_elsewhere_count integer,
            career_board_count integer,
            career_board_open_count integer,
            ted_award_count integer
        )
    """)
    con.execute("""
        create table gold.fact_career_board_daily (
            date_day date,
            board varchar,
            system varchar,
            employer_as_written varchar,
            organisation_number varchar,
            sources varchar[],
            status varchar,
            position_count integer,
            is_truncated boolean
        )
    """)
    con.execute("""
        create table gold.mart_source_performance (
            window_label varchar,
            source varchar,
            total_listings bigint,
            unique_canonical_jobs bigint,
            exclusive_jobs bigint,
            first_finder_count bigint,
            first_finder_share double,
            median_discovery_latency_hours double,
            data_quality_avg double,
            run_success_rate double,
            error_rate double
        )
    """)

    now = datetime(2026, 12, 18, 8, 0, tzinfo=timezone.utc)
    # 3 open canonical Data/IT jobs:
    # - job-1: Platsbanken + ATS overlap (canonical_source='platsbanken', source_count=2)
    # - job-2: ATS exclusive from Tavily-discovered board (canonical_source='ats', source_count=1)
    # - job-3: Platsbanken exclusive (canonical_source='platsbanken', source_count=1)
    con.executemany("insert into gold.dim_job values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("job-1", "platsbanken", "open", True, 2, "Stockholm", "5560360793", "Data Engineer", now),
        ("job-2", "ats", "open", True, 1, None, None, "Analytics Engineer", now),
        ("job-3", "platsbanken", "open", True, 1, "Göteborg", "2120000142", "BI Developer", now),
    ])
    con.executemany("insert into gold.fact_job_ad values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("job-1", "platsbanken", "store", "job-1", "canonical", None, True, False, False, True, True, "Data Engineer", "2026-12-10", "2026-12-18", None),
        # Same-source Platsbanken canonical merge (not exact duplicate_of)
        ("job-1", "platsbanken", "store", "job-1b", "ats_requisition_id", None, True, False, False, True, True, "Data Engineer", "2026-12-11", "2026-12-18", None),
        # Exact Platsbanken duplicate
        ("job-1", "platsbanken", "store", "job-1-dup", "canonical", None, True, False, True, True, True, "Data Engineer", "2026-12-11", "2026-12-18", None),
        # ATS overlap on job-1
        ("job-1", "ats", "store", "ats-1", "ats_requisition_id", "teamtailor/acme", True, False, False, True, True, "Data Engineer", "2026-12-09", "2026-12-18", None),
        # ATS exclusive on job-2 (from Tavily board)
        ("job-2", "ats", "store", "ats-2", "canonical", "teamtailor/tavilyco", True, False, False, True, True, "Analytics Engineer", "2026-12-12", "2026-12-18", None),
        # ATS non-IT excluded occupation & non-Sweden unsupported location
        (None, "ats", "store", "ats-nonit", "canonical", "teamtailor/acme", True, False, False, False, True, "Accountant", "2026-12-12", "2026-12-18", None),
        (None, "ats", "store", "ats-nonse", "canonical", "teamtailor/acme", True, False, False, True, False, "Data Engineer Berlin", "2026-12-12", "2026-12-18", None),
        # Platsbanken exclusive job-3
        ("job-3", "platsbanken", "store", "job-3", "canonical", None, True, False, False, True, True, "BI Developer", "2026-12-15", "2026-12-18", None),
    ])
    con.executemany("insert into gold.fact_job_lifecycle_event values (?, ?, ?, ?)", [
        ("job-1", "discovered", "2026-12-09", "ats"),
        ("job-1", "merged", "2026-12-10", "platsbanken"),
        ("job-2", "discovered", "2026-12-12", "ats"),
    ])
    # Employers: 2 corporate ABs (1 with AR, 1 missing domain/ATS/AR), 1 public municipality (exempt from AR), 1 name-only
    con.executemany("insert into gold.dim_organisation values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("sk1", "5560360793", "Acme AB", "Acme Aktiebolag", "company", "62010", "Computer programming", "Stockholm", "acme.se", "2025-12-31", False),
        ("sk2", "5560000001", "Target Tech AB", "Target Tech AB", "company", "62020", "IT consultancy", "Malmö", None, None, False),
        ("sk3", "2120000142", "Stockholms stad", "Stockholms stad", "public", "84110", "Public admin", "Stockholm", "stockholm.se", None, False),
        ("sk4", None, "Unnamed Startup", None, "unknown", None, None, None, None, None, False),
    ])
    con.executemany("insert into gold.mart_organisation_current values (?, ?, ?, ?, ?, ?, ?, ?)", [
        ("sk1", 10, 2, 0, 0, 1, 2, 1),
        ("sk2", 25, 4, 0, 0, 0, 0, 3),
        ("sk3", 5, 1, 0, 0, 0, 0, 0),
        ("sk4", 1, 0, 0, 0, 0, 0, 0),
    ])
    con.executemany("insert into gold.fact_career_board_daily values (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("2026-12-18", "teamtailor/acme", "teamtailor", "Acme AB", "5560360793", ["store"], "ok", 10, False),
        ("2026-12-18", "teamtailor/tavilyco", "teamtailor", "TavilyCo", None, ["web_discovery"], "ok", 3, False),
        ("2026-12-18", "lever/emptyco", "lever", "EmptyCo", None, ["discovered"], "ok", 0, False),
        ("2026-12-18", "greenhouse/goneco", "greenhouse", "GoneCo", None, ["discovered"], "failed", None, False),
        ("2026-12-18", "workday/rlco", "workday", "RateLimitedCo", None, ["discovered"], "failed", None, False),
    ])
    con.executemany("insert into gold.mart_source_performance values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
        ("30d", "platsbanken", 3, 2, 1, 1, 0.5, 1.2, 0.9, 1.0, 0.0),
        ("30d", "ats", 2, 2, 1, 2, 0.67, None, 0.85, 0.95, 0.05),
    ])


def test_sprint29_intelligence_reconciliation_employers_ats_annual_reports_and_privacy(tmp_path):
    con = duckdb.connect(":memory:")
    _seed_warehouse(con)

    # Seed raw status & candidate files (including canary "private_secret" values that must NOT leak!)
    (tmp_path / "web_discovery").mkdir()
    (tmp_path / "web_discovery/status.json").write_text(json.dumps({
        "day": "2026-12-18", "provider": "tavily", "queries": 12, "used_month": 54,
        "monthly_cap": 400, "remaining_budget": 346, "api_key": "private_secret_key",
    }), encoding="utf-8")
    (tmp_path / "job_ats").mkdir()
    (tmp_path / "job_ats/web_candidates.json").write_text(json.dumps({
        "day": "2026-12-18",
        "candidates": [
            {"board": "teamtailor/tavilyco", "system": "teamtailor", "slug": "tavilyco", "url": "https://private.example/secret"},
            {"board": None, "domain": "example.se", "url": "https://example.se/careers"},
        ],
    }), encoding="utf-8")
    (tmp_path / "_state").mkdir()
    (tmp_path / "_state/board_state.json").write_text(json.dumps({
        "greenhouse/goneco": {"gone": True, "last_error_status": 404, "consecutive_failures": 5, "last_checked_at": "2026-12-18"},
        "workday/rlco": {"gone": False, "last_error_status": 429, "consecutive_failures": 2, "last_checked_at": "2026-12-18"},
    }), encoding="utf-8")
    (tmp_path / "job_assistant").mkdir()
    (tmp_path / "job_assistant/annual_reports_status.json").write_text(json.dumps({
        "status": "partial_success", "files_read": 12, "files_remaining": 433, "bytes_received": 1_100_000_000,
        "duration_seconds": 890.0, "estimated_runs_remaining": 37, "newly_followed_unscanned": 4,
        "latest_available_file": "arsredovisningar/2026/50_4.zip",
        "latest_committed_file": "arsredovisningar/2026/50_4.zip",
        "failed_files": {"private_secret_zip": {"category": "timeout"}},
    }), encoding="utf-8")
    (tmp_path / "job_assistant/annual_reports.json").write_text(json.dumps({
        "read": {"arsredovisningar/2025/01_1.zip": "e1", "arsredovisningar/2026/50_4.zip": "e2"},
        "companies": {
            "5560360793": {
                "2024-12-31": {"revenue": 1000, "profit": 100, "employees": 10},
                "2025-12-31": {"revenue": 1200, "profit": 150, "employees": 12},
            }
        },
    }), encoding="utf-8")

    out = tmp_path / "out"
    out.mkdir()
    intel = intelligence.generate(con, out, "ds-29", raw_root=tmp_path)
    evidence.generate(con, out, "ds-29")

    # 1. Reconciliation arithmetic matches independent known fixture counts
    rec = intel["reconciliation"]
    assert rec["summary"]["dim_job_open_it"] == 3
    assert rec["summary"]["dim_platsbanken_open_it"] == 2
    assert rec["summary"]["dim_external_only_open_it"] == 1
    assert rec["summary"]["platsbanken_store_open_non_dup"] == 3
    assert rec["summary"]["platsbanken_same_source_canonical_merges"] == 1
    assert rec["summary"]["platsbanken_open_exact_duplicates"] == 1
    ats_rec = next(s for s in rec["sources"] if s["source"] == "ats")
    assert ats_rec["reasons"]["excluded_occupation"] == 1
    assert ats_rec["reasons"]["unsupported_location"] == 1

    # 2. Pairwise overlap & Tavily funnel attribution (net-new boards only)
    pairs = {(p["source_a"], p["source_b"]): p["shared_jobs"] for p in intel["source_intelligence"]["overlap_matrix"]}
    assert pairs[("platsbanken", "ats")] == 1 and pairs[("ats", "platsbanken")] == 1
    funnel = intel["source_intelligence"]["discovery_funnel"]
    assert funnel["total_candidates"] == 2 and funnel["detected_boards"] == 1
    assert funnel["net_new_boards"] == 1
    assert funnel["verified_boards"] == 1 and funnel["active_boards"] == 1
    assert funnel["canonical_open_it_jobs"] == 1 and funnel["exclusive_open_it_jobs"] == 1
    assert funnel["remaining_budget"] == 346

    # Quality diagnostics expose safe inspectable sample canonical IDs
    q_by_id = {q["id"]: q for q in intel["quality_diagnostics"]}
    assert q_by_id["missing_municipality_open"]["samples"] == ["job-2"]
    assert q_by_id["unresolved_employer_open"]["samples"] == ["job-2"]

    # 3. Eligibility-aware employer coverage (public municipality excluded from corporate AR denominator!)
    emp = intel["employer_coverage"]["summary"]
    assert emp["total_registered"] == 4 and emp["verified_org_number"] == 3 and emp["unresolved_name_only"] == 1
    assert emp["corporate_eligible"] == 2 and emp["public_sector"] == 1
    assert emp["corporate_annual_report_pct"] == 50.0  # 1 of 2 ABs, NOT 1 of 4!
    assert intel["employer_coverage"]["opportunities"][0]["org_number"] == "5560000001"
    assert set(intel["employer_coverage"]["opportunities"][0]["missing"]) == {"domain", "ats", "annual_report"}

    # 4. ATS health root-cause buckets
    cats = intel["ats_health"]["categories"]
    assert cats == {"active": 2, "empty": 1, "invalid_tenant_404_410": 1, "rate_limited_429": 1}

    # 5. Annual reports multi-year coverage matrix (public org gets None -> N/A)
    ar = intel["annual_reports"]
    assert ar["progress"]["processed_archives"] == 2 and ar["progress"]["remaining_archives"] == 433
    assert ar["progress"]["newly_followed_unscanned"] == 4
    assert [y["year"] for y in ar["years"]] == [2024, 2025]
    by_org = {r["org_number"]: r for r in ar["employer_matrix"]}
    assert by_org["5560360793"]["years"]["2024"] is True and by_org["5560360793"]["years"]["2025"] is True
    assert by_org["2120000142"]["eligible"] is False and by_org["2120000142"]["years"]["2024"] is None

    # 6. Extended evidence.json includes allowlisted meta + lifecycle events
    ev = json.loads((out / "evidence.json").read_text(encoding="utf-8"))
    assert ev["meta"]["job-1"] == ["platsbanken", "open", True, 2]
    assert ev["events"]["job-1"] == [["discovered", "2026-12-09", "ats"], ["merged", "2026-12-10", "platsbanken"]]

    # 7. Privacy boundary: zero canary secret/URL leakage in either public artifact
    raw_intel = (out / "intelligence.json").read_text(encoding="utf-8")
    raw_ev = (out / "evidence.json").read_text(encoding="utf-8")
    assert "private_secret" not in raw_intel and "https://" not in raw_intel
    assert "private_secret" not in raw_ev and "https://" not in raw_ev

    # 8. publish_catalog rejects mismatched intelligence.json dataset
    (out / "catalog.json").write_text(json.dumps({
        "version": 1, "dataset": "ds-29", "release": "a" * 64, "generated_at": "2026-12-18T08:00:00Z",
        "tables": [], "tests": [], "coverage": None,
    }), encoding="utf-8")
    (out / "intelligence.json").write_text(json.dumps({"schema": 1, "dataset": "wrong-ds"}), encoding="utf-8")
    with pytest.raises(ValueError, match="Mismatched intelligence.json"):
        publish_catalog.publish(None, "b", out, {"release": "a" * 64}, None, None, "ds-29")


def test_same_source_application_url_never_collapses_distinct_titles():
    """Regression (Sprint 2.9.1): two Platsbanken ads with different titles sharing a copy-pasted
    application URL must stay distinct canonical jobs, while cross-source matches still merge."""
    from helpers.vacancy_dedup import deduplicate_listings

    shared_url = "https://majority.com/en/company/career/position/8923781002-senior-backend-developer"
    listings = [
        {"id": "31665486", "source": "platsbanken", "headline": "Senior Backend Developer", "employer": "Majority", "organisation_number": "5592756711", "application_url": shared_url},
        {"id": "31851153", "source": "platsbanken", "headline": "Senior iOS Developer", "employer": "Majority", "organisation_number": "5592756711", "application_url": shared_url},
        {"id": "ats-99", "source": "ats", "headline": "Backend Developer (Senior)", "employer": "Majority", "organisation_number": "5592756711", "application_url": shared_url},
    ]
    out = deduplicate_listings(listings)
    assert len(out) == 2
    by_id = {c["id"]: c for c in out}
    assert "31665486" in by_id and "31851153" in by_id
    # Cross-source ATS listing still merged into 31665486 via application_url
    assert any(s["source"] == "ats" for s in by_id["31665486"]["sources"])

