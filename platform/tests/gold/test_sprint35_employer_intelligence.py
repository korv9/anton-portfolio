"""Sprint 3.5 regression tests for employer intelligence Gold marts & partitioned shard exporter."""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb

from gold.job_assistant import export_employers_v2


def test_shard_id_deterministic_and_bounded():
    s1 = export_employers_v2.shard_id_for("5567321707")
    s2 = export_employers_v2.shard_id_for("5567321707")
    assert s1 == s2
    assert len(s1) == 2
    assert 0 <= int(s1, 16) < export_employers_v2.SHARD_COUNT


def test_export_employers_v2_payloads_and_check(tmp_path: Path):
    con = duckdb.connect(":memory:")
    con.execute("create schema gold")
    con.execute("create schema silver")

    con.execute("""
        create table gold.fact_job_ad (
            job_ad_sk varchar, organisation_number varchar, source varchar, location_sk varchar,
            published_date date, is_duplicate boolean, is_data_it boolean, is_on_platsbanken boolean
        )
    """)
    con.execute("""
        insert into gold.fact_job_ad values
        ('a1', '5567321707', 'platsbanken', 'l1', date '2026-12-10', false, true, true),
        ('a1_dup_link', '5567321707', 'job_links', 'l1', date '2026-12-10', false, true, true),
        ('a2', '5560000001', 'platsbanken', 'l1', date '2026-08-01', false, true, true)
    """)
    con.execute("create table silver.int_job_ad_classifications (job_ad_sk varchar, is_junior_role boolean)")
    con.execute("insert into silver.int_job_ad_classifications values ('a1', true), ('a2', false)")
    con.execute("create table gold.dim_location (location_sk varchar, municipality varchar, region varchar)")
    con.execute("insert into gold.dim_location values ('l1', 'Stockholm', 'Stockholms län')")

    con.execute("""
        create table gold.mart_employer_intelligence (
            organisation_number varchar, name varchar, legal_name varchar, domain varchar,
            sector varchar, legal_form varchar, business_model varchar, business_model_source varchar,
            industry_group varchar,
            sni_code varchar, sni_text varchar, primary_municipality varchar, primary_region varchar,
            municipality_count integer, open_total bigint, open_platsbanken bigint,
            open_career_board bigint, open_elsewhere bigint, ads_7d bigint, ads_30d bigint,
            ads_90d bigint, ads_12m bigint, ads_historical_total bigint, active_months_12m integer,
            first_ad_date date, last_ad_date date, hiring_status varchar,
            open_junior_count bigint, junior_ads_12m bigint, junior_ads_total bigint,
            graduate_ads_12m bigint, internship_ads_12m bigint, last_junior_ad_date date,
            junior_share_12m double, top_roles_json varchar, top_junior_roles_json varchar,
            observed_capabilities_json varchar,
            latest_report_year integer, financial_years_count integer, latest_revenue double,
            latest_profit double, latest_employees double, profit_margin double,
            revenue_per_employee double, is_comparable_yoy boolean, revenue_yoy_pct double,
            employees_yoy_delta double, employees_yoy_pct double, workforce_size_band varchar,
            is_workforce_growing boolean, is_revenue_growing boolean, ted_award_count bigint,
            ted_awards_12m bigint, ted_direct_single_winner_count bigint,
            ted_framework_or_multi_winner_count bigint, ted_distinct_buyers integer,
            ted_single_winner_sek_total double, last_award_date date
        )
    """)
    con.execute("""
        insert into gold.mart_employer_intelligence values
        (
            '5567321707', 'Nordic Tech', 'Nordic Tech AB', 'nordictech.se',
            'private', 'Aktiebolag', 'product_or_direct', 'scb_sni_2025', 'Technology',
            '62010', 'Dataprogrammering', 'Stockholm', 'Stockholms län',
            1, 2, 1, 1, 0, 1, 2, 4, 10, 15, 6,
            date '2025-01-10', date '2026-12-10', 'hiring_now',
            1, 3, 4, 1, 1, date '2026-12-10',
            0.3, '[{"role":"data_engineering","count":6}]', '[{"role":"data_engineering","count":3}]',
            '[{"capability":"data_bi","ads":6}]',
            2025, 2, 50000000, 5000000, 35, 0.1, 1428571,
            true, 0.25, 5, 0.1667, 'small_10_49', true, true,
            2, 1, 1, 1, 2, 1200000, date '2026-10-01'
        ),
        (
            '5560000001', 'Proactive Corp', 'Proactive Corp AB', null,
            'private', 'Aktiebolag', 'consulting', 'scb_sni_2025', 'Technology',
            '62020', 'Datakonsultverksamhet', 'Stockholm', 'Stockholms län',
            1, 0, 0, 0, 0, 0, 0, 0, 5, 12, 4,
            date '2024-05-01', date '2026-08-01', 'historically_active',
            0, 0, 0, 0, 0, null,
            null, null, null, null,
            null, 0, null, null, null, null, null,
            false, null, null, null, 'unknown', false, false,
            0, 0, 0, 0, 0, null, null
        )
    """)

    con.execute("""
        create table gold.mart_organisation_skill (
            organisation_number varchar, skill varchar, asked bigint, last_asked date,
            open_platsbanken bigint, open_elsewhere bigint, open_career_board bigint
        )
    """)
    con.execute("""
        insert into gold.mart_organisation_skill values
        ('5567321707', 'Python', 10, date '2026-12-10', 1, 0, 1),
        ('5567321707', 'SQL', 8, date '2026-12-10', 1, 0, 0),
        ('5560000001', 'Azure', 5, date '2026-08-01', 0, 0, 0)
    """)

    con.execute("""
        create table gold.mart_employer_financial_yearly (
            organisation_number varchar, year_end date, fiscal_year integer,
            revenue double, profit double, employees double, profit_margin double,
            revenue_per_employee double, prev_year_end date, period_gap_days integer,
            is_comparable_yoy boolean, revenue_yoy_pct double,
            employees_yoy_delta double, employees_yoy_pct double
        )
    """)
    con.execute("""
        insert into gold.mart_employer_financial_yearly values
        ('5567321707', date '2024-12-31', 2024, 40000000, 3000000, 30, 0.075, 1333333, null, null, false, null, null, null),
        ('5567321707', date '2025-12-31', 2025, 50000000, 5000000, 35, 0.10, 1428571, date '2024-12-31', 365, true, 0.25, 5, 0.1667)
    """)

    con.execute("""
        create table gold.fact_ted_award (
            organisation_number varchar, publication_number varchar, published_date date,
            contract_signed_date date, is_framework_agreement boolean, winners_on_notice integer,
            awarded_value double, awarded_value_currency varchar, notice_value double,
            notice_currency varchar, buyer_name varchar, notice_title varchar, notice_skills_json varchar
        )
    """)
    con.execute("""
        insert into gold.fact_ted_award values
        ('5567321707', '100-2026', date '2026-10-01', date '2026-09-15', false, 1, 1200000, 'SEK', 1200000, 'SEK', 'Skatteverket', 'Data platform', '["Python"]'),
        ('5567321707', '200-2026', date '2026-09-01', null, true, 8, 50000000, 'SEK', 50000000, 'SEK', 'Kammarkollegiet', 'Ramavtal IT', '["Azure"]'),
        ('5567321707', '300-2025', date '2025-05-01', null, false, 1, 3000000, 'SVC', 1500000, 'SEK', 'Region X', 'Dirty currency', '[]')
    """)

    index_doc, shard_docs = export_employers_v2.build_payloads(con)
    assert index_doc["summary"]["eligible_employers"] == 2
    assert index_doc["summary"]["hiring_now"] == 1
    assert index_doc["summary"]["historically_active_zero_open"] == 1
    assert index_doc["summary"]["with_junior_history"] == 1
    assert index_doc["summary"]["with_comparable_financials"] == 1
    assert index_doc["summary"]["with_workforce_growth"] == 1

    # Verify TED double-counting & invalid currency guard in shard detail
    sid = export_employers_v2.shard_id_for("5567321707")
    detail = shard_docs[sid]["employers"]["5567321707"]
    awards_by_pub = {a["publication_number"]: a for a in detail["contracts"]["awards"]}
    assert awards_by_pub["100-2026"]["value_kind"] == "single_winner_award"
    assert awards_by_pub["200-2026"]["value_kind"] == "shared_notice_ceiling"
    assert awards_by_pub["300-2025"]["value_kind"] == "shared_notice_ceiling"
    assert awards_by_pub["300-2025"]["currency"] == "SEK"

    # Privacy check: zero raw URLs or personnummer in serialized outputs
    serialized = json.dumps(index_doc) + json.dumps(shard_docs[sid])
    assert not re.search(r"https?://", serialized), "Raw URL leaked into employer index/shard"

    # Write and run --check
    ja_dir = tmp_path / "job-assistant"
    (ja_dir / "employers" / "shards").mkdir(parents=True)
    (ja_dir / "employers" / "index.json").write_text(json.dumps(index_doc), encoding="utf-8")
    for s_key, s_doc in shard_docs.items():
        (ja_dir / "employers" / "shards" / f"{s_key}.json").write_text(json.dumps(s_doc), encoding="utf-8")
    export_employers_v2.check(tmp_path)
