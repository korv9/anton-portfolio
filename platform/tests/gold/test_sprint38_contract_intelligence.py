"""Sprint 3.8 regression tests for point-in-time contract-to-job intelligence,
event study baseline methodology, Employer Brick availability, and allowlisted exports.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path

import duckdb

from gold.job_assistant.organisations import build_contract_matches
from helpers.contract_event_study import CORE_START, compute_employer_award_baselines, run_event_study
from helpers.observability.intelligence import _contract_intelligence, _employer_brick_availability


def _make_synthetic_db() -> duckdb.DuckDBPyConnection:
    db = duckdb.connect(":memory:")
    db.execute("create schema gold")
    db.execute("create schema silver")
    db.execute("""
        create table gold.fact_job_ad (
            job_ad_sk varchar,
            source varchar,
            is_data_it boolean,
            is_duplicate boolean,
            organisation_number varchar,
            published_date date,
            experience_level varchar
        )
    """)
    db.execute("""
        create table silver.int_job_ad_classifications (
            job_ad_sk varchar,
            is_junior_role boolean
        )
    """)
    db.execute("""
        create table gold.fact_ted_award (
            publication_number varchar,
            organisation_number varchar,
            published_date date,
            winner_decision_date date,
            contract_signed_date date,
            result_source varchar,
            awarded_value double,
            is_framework_agreement boolean,
            winners_on_notice integer,
            notice_title varchar,
            buyer_name varchar
        )
    """)
    db.execute("""
        create table gold.dim_job (
            canonical_job_id varchar,
            organisation_number varchar,
            title varchar,
            municipality varchar,
            current_status varchar,
            canonical_source varchar,
            merged_ids_json varchar,
            is_data_it boolean
        )
    """)
    db.execute("""
        create table gold.mart_employer_intelligence (
            organisation_number varchar
        )
    """)
    db.execute("""
        create table gold.dim_organisation (
            organisation_sk varchar,
            organisation_number varchar,
            name varchar,
            report_year_end date
        )
    """)
    db.execute("""
        create table gold.mart_organisation_current (
            organisation_sk varchar,
            ted_award_count bigint,
            open_ad_count bigint,
            ad_count bigint
        )
    """)
    db.execute("""
        create table gold.fact_contract_job_match (
            publication_number varchar,
            canonical_job_id varchar,
            organisation_number varchar,
            award_ref_date date,
            job_published_date date,
            days_after_award integer,
            is_pre_award boolean,
            is_framework_agreement boolean,
            winners_on_notice integer,
            competing_contracts_count integer,
            match_score double,
            skill_overlap_score double,
            evidence_tier varchar,
            matched_skills_json varchar
        )
    """)

    # Populate 6 employers across a 220-day window starting CORE_START (2025-12-03)
    for i in range(6):
        org = f"556000000{i}"
        sk = f"sk-{i}"
        db.execute(
            "insert into gold.dim_organisation values (?, ?, ?, ?)",
            [sk, org, f"Supplier {i} AB", date(2025, 12, 31) if i % 2 == 0 else None],
        )
        db.execute(
            "insert into gold.mart_organisation_current values (?, ?, ?, ?)",
            [sk, 2, 1, 5],
        )
        db.execute("insert into gold.mart_employer_intelligence values (?)", [org])

        # Award published at day +90 (clean pre-window [0..89], clean post-window [91..150])
        aw_day = CORE_START + timedelta(days=90)
        db.execute(
            "insert into gold.fact_ted_award values (?, ?, ?, ?, ?, 'eforms', 1000000.0, ?, ?, ?, ?)",
            [
                f"10000{i}-2026",
                org,
                aw_day,
                aw_day - timedelta(days=45),
                aw_day - timedelta(days=15),
                i % 2 == 0,
                1 if i % 2 == 1 else 3,
                f"IT Platform Services {i}",
                "Trafikverket",
            ],
        )
        # Core platsbanken ads: one at +10d after award, one at +200d (sets max_day)
        db.execute(
            "insert into gold.fact_job_ad values (?, 'platsbanken', true, false, ?, ?, ?)",
            [f"ad-{i}-1", org, aw_day + timedelta(days=10), "junior" if i == 0 else "mid"],
        )
        db.execute(
            "insert into silver.int_job_ad_classifications values (?, ?)",
            [f"ad-{i}-1", i == 0],
        )
        db.execute(
            "insert into gold.fact_job_ad values (?, 'platsbanken', true, false, ?, ?, 'senior')",
            [f"ad-{i}-2", org, CORE_START + timedelta(days=210)],
        )
        # Survivor-biased ATS ad at +2d MUST be excluded from event study
        db.execute(
            "insert into gold.fact_job_ad values (?, 'ats', true, false, ?, ?, 'mid')",
            [f"ad-{i}-ats", org, aw_day + timedelta(days=2)],
        )

    # Open canonical jobs for Brick availability & contract-matches export
    db.execute("""
        insert into gold.dim_job values
            ('job-1', '5560000001', 'Data Engineer', 'Stockholm', 'open', 'platsbanken', '["31000001"]', true),
            ('job-2', '5560000001', 'Cloud Architect', 'Stockholm', 'open', 'ats', '["ats-1"]', true),
            ('job-3', null, 'Frontend Dev', 'Uppsala', 'open', 'job_links', '["jl-1"]', true),
            ('job-4', '5560000001', 'Closed Role', 'Stockholm', 'closed', 'platsbanken', '["31000004"]', true)
    """)
    db.execute("""
        insert into gold.fact_contract_job_match values
            ('100001-2026', 'job-1', '5560000001', '2026-03-03', '2026-03-13', 10, false, false, 1, 1, 0.85, 0.5, 'strong_inferred', '["Python","SQL"]'),
            ('100001-2026', 'job-2', '5560000001', '2026-03-03', '2026-02-20', -11, true, false, 1, 1, 0.30, 0.0, 'pre_award', '[]'),
            ('100001-2026', 'job-4', '5560000001', '2026-03-03', '2026-03-15', 12, false, false, 1, 1, 0.80, 0.5, 'strong_inferred', '["Python"]')
    """)
    return db


def test_event_study_is_pit_safe_and_honest() -> None:
    db = _make_synthetic_db()
    res = run_event_study(db, bootstrap_iters=100, seed=7)
    assert res["status"] == "ok"
    assert res["anchor_date"] == "published_date"
    assert res["sources_used"] == ["platsbanken", "job_links"]
    assert res["post_award_rates"]["eligible_60d"] == 6
    assert res["post_award_rates"]["rate_60d_pct"] == 100.0
    assert res["ml_readiness"]["verdict"] == "insufficient_history_and_no_lift"

    baselines = compute_employer_award_baselines(db)
    assert "5560000001" in baselines
    assert baselines["5560000001"]["eligible_awards"] == 1
    assert baselines["5560000001"]["post_60d_pct"] == 100.0


def test_contract_matches_export_separates_pre_award_and_filters_by_job() -> None:
    db = _make_synthetic_db()
    now = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
    payload = build_contract_matches(db, now)

    assert payload["schema_version"] == 1
    c_entry = payload["by_contract"]["100001-2026::5560000001"]
    # Pre-award row counted separately, never mixed into prospective matches
    assert c_entry["pre_award_count"] == 1
    assert len(c_entry["matches"]) == 2
    assert c_entry["matches"][0]["canonical_job_id"] == "job-1"
    assert c_entry["matches"][0]["ad_id"] == "31000001"
    assert c_entry["matches"][0]["days_after_award"] == 10

    # by_job only includes open strong_inferred / verified_reference jobs (job-4 is closed, job-2 is pre_award)
    assert set(payload["by_job"].keys()) == {"job-1"}
    assert len(payload["by_job"]["job-1"]) == 1
    assert payload["by_job"]["job-1"][0]["publication_number"] == "100001-2026"

    # Privacy check: no raw external URLs or ad descriptions leaked
    serialized = json.dumps(payload)
    assert "http://" not in serialized and "https://" not in serialized


def test_intelligence_contract_and_brick_availability() -> None:
    db = _make_synthetic_db()
    ba = _employer_brick_availability(db)
    assert ba["open_jobs"] == 3
    assert ba["with_org_number"] == 2
    assert ba["with_employer_brick"] == 2
    assert ba["coverage_pct"] == 66.7
    by_src = {s["source"]: s for s in ba["by_source"]}
    assert by_src["platsbanken"]["coverage_pct"] == 100.0
    assert by_src["job_links"]["coverage_pct"] == 0.0

    ci = _contract_intelligence(db)
    assert ci["inventory"]["resolved_awards"] == 6
    assert ci["inventory"]["with_decision_date_pct"] == 100.0
    assert ci["inventory"]["single_winner_direct_count"] == 3
    assert ci["match_distribution"]["tiers"]["strong_inferred"] == 2
    assert ci["match_distribution"]["tiers"]["pre_award"] == 1
    assert ci["match_distribution"]["strong_with_skills_pct"] == 100.0
    assert len(ci["top_suppliers"]) == 6

    # Ensure delivery JSON schema exists and matches required top-level keys
    schema_path = Path("platform/schemas/delivery/job-assistant-contract-matches.json")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    assert set(schema["required"]) == {
        "schema_version", "generated_at", "method", "baselines", "by_contract", "by_job"
    }
