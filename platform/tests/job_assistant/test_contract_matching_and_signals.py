"""Tests for Steg 5: explainable contract-to-job matching (sub-scores & evidence_tier),
strictly causal multi-horizon signals (zero future leakage), and gate fallback."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import duckdb
import jsonschema
import numpy as np

from gold.job_assistant import signals, signals_eval

ROOT = Path(__file__).resolve().parents[3]


def test_contract_job_matches_subscores_and_evidence_tiers():
    sql_path = ROOT / "platform/gold/job_assistant/fact_contract_job_match.sql"
    raw_sql = sql_path.read_text(encoding="utf-8")
    sql = re.sub(r"\{\{\s*config\([^)]*\)\s*\}\}", "", raw_sql)
    sql = re.sub(r"\{\{\s*ref\(\s*'([^']+)'\s*\)\s*\}\}", r"\1", sql)
    sql = sql.replace("{{ run_started_at }}", "2026-12-16T12:00:00+00:00")
    sql = re.sub(
        r"\{\{\s*surrogate_key\(\[([^\]]+)\]\)\s*\}\}",
        lambda m: "md5(" + " || '|' || ".join(
            f"coalesce(nullif(trim(cast({c.strip().strip(chr(39))} as varchar)), ''), '__missing__')"
            for c in m.group(1).split(",")
        ) + ")",
        sql,
    )
    sql = re.sub(
        r"\{\{\s*organisation_sk\(.*?\)\s*\}\}",
        "md5('org:' || coalesce(organisation_number, 'unknown'))",
        sql,
    )

    con = duckdb.connect(":memory:")
    con.execute("""
        create table int_org_ted_awards (
            publication_number varchar, organisation_number varchar,
            published_date date, winner_decision_date date, contract_signed_date date,
            is_framework_agreement boolean, winners_on_notice integer,
            awarded_value double, awarded_value_currency varchar,
            cpv_codes varchar[], places struct(nuts varchar, anywhere varchar, city varchar)[]
        );
        insert into int_org_ted_awards values
            ('834667-2026', '5560360793', '2026-11-01', '2026-10-25', '2026-11-01', false, 1, 5000000, 'SEK',
             ['72310000'], [{'nuts': 'SE110', 'anywhere': null, 'city': 'Stockholm'}]);

        create table int_ted_notice_skills (publication_number varchar, skill varchar);
        insert into int_ted_notice_skills values ('834667-2026', 'Python'), ('834667-2026', 'Snowflake');

        create table technology_patterns (skill varchar, pattern varchar);
        insert into technology_patterns values ('Python', '\\bpython\\b'), ('Snowflake', '\\bsnowflake\\b');

        create table int_job_ad (
            source varchar, canonical_job_id varchar, external_job_id varchar, is_duplicate boolean,
            title varchar, description varchar, brief varchar, competencies varchar[],
            ingested_at timestamptz
        );
        insert into int_job_ad values
            ('platsbanken', 'job-verified', 'job-verified', false, 'Data Engineer', 'Work on our new public sector delivery under TED 834667-2026.', null, null, null),
            ('platsbanken', 'job-strong', 'job-strong', false, 'Senior Data Engineer', 'Build Python and Snowflake pipelines in Stockholm.', null, null, null),
            ('platsbanken', 'job-weak', 'job-weak', false, 'HR Specialist', 'Support HR operations in Malmö.', null, null, null),
            ('platsbanken', 'job-pre', 'job-pre', false, 'Senior Data Engineer', 'Build Python and Snowflake pipelines in Stockholm.', null, null, null);

        create table int_canonical_jobs (
            canonical_job_id varchar, organisation_number varchar, headline varchar,
            normalized_title varchar, region varchar, municipality varchar,
            published_at varchar, data_it boolean
        );
        insert into int_canonical_jobs values
            ('job-verified', '5560360793', 'Data Engineer', 'data engineer', 'Stockholms län', 'Stockholm', '2026-11-10', true),
            ('job-strong', '5560360793', 'Senior Data Engineer', 'senior data engineer', 'Stockholms län', 'Stockholm', '2026-11-15', true),
            ('job-weak', '5560360793', 'HR Specialist', 'hr specialist', 'Skåne län', 'Malmö', '2027-01-15', false),
            ('job-pre', '5560360793', 'Senior Data Engineer', 'senior data engineer', 'Stockholms län', 'Stockholm', '2026-10-20', true),
            ('job-too-late', '5560360793', 'Data Engineer', 'data engineer', 'Stockholms län', 'Stockholm', '2027-03-15', true),
            ('job-other-org', '5560000001', 'Data Engineer', 'data engineer', 'Stockholms län', 'Stockholm', '2026-11-15', true);
    """)

    rows = {
        r[0]: r
        for r in con.execute(f"""
            select canonical_job_id, match_score, evidence_tier, temporal_proximity_score,
                   skill_overlap_score, role_cpv_alignment_score, geography_match_score, explanation
            from ({sql})
        """).fetchall()
    }
    assert set(rows) == {"job-verified", "job-strong", "job-weak", "job-pre"}  # too-late & other-org excluded
    assert rows["job-pre"][2] == "pre_award"

    ver = rows["job-verified"]
    assert ver[1] == 1.0
    assert ver[2] == "verified_reference"

    strong = rows["job-strong"]
    assert strong[2] == "strong_inferred"
    assert strong[1] == 1.0  # time=1.0, skills=1.0, role=1.0, geo=1.0
    assert "not proven causality" in strong[7]

    weak = rows["job-weak"]
    assert weak[2] == "weak_inferred"
    assert weak[1] < 0.60
    assert "not proven causality" in weak[7]


def test_signals_describe_has_zero_future_data_leakage():
    origin = date(2026, 6, 1)
    base_star = {
        "start": "2025-12-01",
        "days": {"5560360793": ["2026-05-15"]},
        "years": {"5560360793": {"2025": 4}},
        "ted": {"5560360793": ["2026-04-01"]},
        "ted_meta": {"5560360793": [("2026-04-01", 2_000_000.0, False)]},
        "links": {"5560360793": ["2026-05-20"]},
        "elsewhere": {"5560360793": []},
        "skill_dates": {"5560360793": [("2026-05-15", "Python")]},
        "boards": {},
        "names": {"5560360793": "Acme AB"},
        "gap": None,
        "ats_day": None,
    }
    future_star = {
        **base_star,
        "days": {"5560360793": ["2026-05-15", "2026-06-02", "2026-06-10"]},
        "ted": {"5560360793": ["2026-04-01", "2026-06-03"]},
        "ted_meta": {"5560360793": [("2026-04-01", 2_000_000.0, False), ("2026-06-03", 99_000_000.0, True)]},
        "links": {"5560360793": ["2026-05-20", "2026-06-05"]},
        "elsewhere": {"5560360793": ["2026-06-04"]},
        "skill_dates": {"5560360793": [("2026-05-15", "Python"), ("2026-06-02", "Snowflake"), ("2026-06-03", "Rust")]},
    }
    vec_base = signals.describe("5560360793", origin, base_star)
    vec_future = signals.describe("5560360793", origin, future_star)
    assert vec_base == vec_future


def test_signals_gate_falls_back_to_rule_baseline_when_sparse_and_validates_schema():
    # Sparse dataset: too few origins for temporal test split -> must fall back cleanly
    os_sparse = [date(2026, 10, 1), date(2026, 10, 15)]
    X = np.zeros((2, len(signals.FEATURES)))
    y = np.array([0, 1])
    at = np.array(os_sparse)
    g, model_name = signals_eval.evaluate_horizon(X, y, at, os_sparse, signals.FEATURES, horizon=60)
    assert g["passed"] is False
    assert g["fallback"] == "rule_baseline"
    assert model_name == "rule_baseline"

    # Full build on sparse star produces schema-valid signals.json with all 4 horizons in horizons_meta
    sparse_star = {
        "start": "2026-09-01",
        "days": {"5560360793": ["2026-10-01"]},
        "years": {},
        "ted": {},
        "ted_meta": {},
        "links": {},
        "elsewhere": {},
        "skill_dates": {},
        "boards": {},
        "names": {"5560360793": "Acme AB"},
        "gap": None,
        "ats_day": None,
    }
    payload = signals.build(date(2026, 12, 7), {"5560360793": {"name": "Acme AB", "open": 1}}, sparse_star)
    assert payload["gate"]["passed"] is False
    assert payload["gate"]["fallback"] == "rule_baseline"
    assert set(payload["horizons_meta"]) == {"7d", "14d", "30d", "60d"}
    assert payload["employers"] == {}

    schema = json.loads((ROOT / "platform/schemas/delivery/job-assistant-signals.json").read_text(encoding="utf-8"))
    jsonschema.validate(payload, schema)
