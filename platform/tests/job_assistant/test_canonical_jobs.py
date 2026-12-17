"""Use DuckDB's real pandas conversion and the reference bridge, including nested links."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import duckdb

from gold.job_assistant import export
from silver.job_assistant import int_canonical_jobs


def test_current_job_links_survive_typed_lists_and_keep_stable_source_references(tmp_path, monkeypatch):
    monkeypatch.setattr(export.rawstore, "RAW", tmp_path)
    with duckdb.connect() as db:
        db.execute("""
            create table int_job_assistant_ads as
            select ad_id, true as is_open, 'Stockholm' as municipality, 'Stockholm' as region,
                   'https://example.org/posts/123' as application_url
            from (values ('pb2'), ('pb1')) t(ad_id);
            create table int_job_links_ads as
            select link_id, is_current, first_snapshot, null::timestamp as application_deadline,
                   date '2026-02-01' as valid_through,
                   [{'site': 'unused', 'url': null}, {'site': 'bad', 'url': 'https://['},
                    {'site': 'jobs', 'url': url}] as links
            from (values
                ('z', true, date '2026-01-01', 'https://example.org/posts/456?utm_source=other'),
                ('a', true, date '2026-01-02', 'https://example.org/posts/456'),
                ('b', true, date '2026-01-03', 'https://example.org/posts/789'),
                ('old', false, date '2025-01-01', 'https://example.org/posts/old')
            ) t(link_id, is_current, first_snapshot, url);
            create table int_job_links_dedup as
            select 'b' as link_id, 'pb2' as jobstream_ad_id, 'platsbanken' as match;
            create table int_org_career_positions as select 1 where false;
            create table int_org_companies as select 1 where false;
            create table int_jsearch_ads as
            select 'js1' as jsearch_id, true as is_current, '["https://example.org/posts/456"]'::json as links;
        """)
        dbt = Mock()
        dbt.ref.side_effect = db.table
        with patch.object(sys, "path", sys.path.copy()):
            jobs = int_canonical_jobs.model(dbt, db)
            for table, key in (("int_job_links_ads", "link_id"), ("int_job_assistant_ads", "ad_id")):
                db.execute(f"create or replace table {table} as select * from {table} order by {key}")
            rerun = int_canonical_jobs.model(dbt, db)

        assert jobs.equals(rerun)
        assert jobs["canonical_job_id"].tolist() == ["pb1", "links-a"]
        external = jobs.iloc[1]
        assert external["first_seen_at"] == "2026-01-01"
        assert external["application_deadline"] == "2026-02-01"
        assert json.loads(external["merged_ids_json"]) == ["links-a", "links-z", "jsearch-js1"]
        assert jobs["source_count"].tolist() == [3, 3]

        db.register("int_canonical_jobs", jobs)
        db.execute("create schema gold")
        db.execute("""
            create table gold.fact_job_ad as
            with refs as (
                select
                    c.canonical_job_id,
                    json_extract_string(s.item, '$.source') as source,
                    json_extract_string(s.item, '$.source_id') as external_job_id,
                    coalesce(json_extract_string(s.item, '$.match_evidence'), 'canonical') as match_rule,
                    try_cast(json_extract(s.item, '$.is_active') as boolean) as is_open,
                    json_extract_string(s.item, '$.url') as source_url,
                    json_extract_string(s.item, '$.application_url') as application_url
                from int_canonical_jobs as c,
                     unnest(from_json(c.sources_json, '["JSON"]')) as s(item)
            )
            select
                r.canonical_job_id,
                r.source,
                r.external_job_id,
                case when r.source = 'job_links' then replace(r.external_job_id, 'links-', '') else r.external_job_id end as raw_external_id,
                r.match_rule,
                r.is_open,
                false as is_duplicate,
                true as is_data_it,
                (r.source = 'job_links' and replace(r.external_job_id, 'links-', '') in ('a', 'z')) as is_links_only,
                r.source_url,
                r.application_url,
                'Data Engineer' as title,
                cast(null as varchar) as employer_as_written,
                cast(null as varchar) as organisation_number,
                'Stockholm' as municipality,
                'Stockholm' as region,
                cast(null as varchar) as employment_type,
                date '2026-01-01' as published_date,
                date '2026-01-01' as first_seen_date,
                cast(null as date) as application_deadline_date,
                cast(null as varchar) as brief,
                cast(null as varchar[]) as competencies,
                cast(null as varchar) as experience,
                case when r.source = 'job_links' then cast(to_json(l.links) as varchar) end as links_json,
                cast(null as varchar) as board,
                cast(null as varchar) as location_raw,
                cast(null as varchar) as description
            from refs as r
            left join int_job_links_ads as l
              on r.source = 'job_links' and l.link_id = replace(r.external_job_id, 'links-', '')
        """)
        assert db.execute("""
            select canonical_job_id, external_job_id, match_rule
            from gold.fact_job_ad
            where source = 'job_links' and is_open order by external_job_id
        """).fetchall() == [
            ("links-a", "links-a", "canonical"),
            ("pb1", "links-b", "platsbanken_id"),
            ("links-a", "links-z", "application_url"),
        ]

        # links.json keeps the original unprefixed link_id used by saved jobs in the client.
        db.execute("""
            create view gold.dim_location as
            select distinct municipality, region from int_job_assistant_ads;
            create view gold.dim_job as
            select
                canonical_job_id,
                canonical_source,
                organisation_number,
                employer as employer_name,
                headline as title,
                municipality,
                region,
                try_cast(left(published_at, 10) as date) as published_date,
                try_cast(left(first_seen_at, 10) as date) as first_seen_date,
                try_cast(left(application_deadline, 10) as date) as application_deadline_date,
                source_url,
                application_url,
                merged_ids_json,
                current_status,
                data_it as is_data_it
            from int_canonical_jobs;
        """)
        delivered, = export.links_only(db, datetime(2026, 1, 4, tzinfo=timezone.utc))["ads"]
        assert delivered["link_id"] == "a"
        assert delivered["links"] == [{"site": "jobs", "url": "https://example.org/posts/456"}]
        assert delivered["merged_ids"] == ["links-a", "links-z", "jsearch-js1"]
        primary = {"id": "pb1"}
        db.execute("""
            insert into gold.fact_job_ad (canonical_job_id, source, external_job_id, raw_external_id, match_rule, is_open, is_duplicate, is_data_it, is_links_only)
            values ('pb1', 'ats', 'ats-fuzzy', 'ats-fuzzy', 'employer_title_location', true, false, true, false),
                   ('pb1', 'ats', 'ats-known', 'ats-known', 'ats_requisition_id', true, false, true, false),
                   ('pb1', 'ats', 'ats-ambiguous', 'ats-ambiguous', 'application_url', true, false, true, false),
                   ('links-a', 'ats', 'ats-ambiguous', 'ats-ambiguous', 'application_url', true, false, true, false)
        """)
        export.attach_review_aliases(db, [primary], [delivered])
        assert primary["review_aliases"] == ["links-ats-known", "links-b"]
        assert delivered["review_aliases"] == ["links-jsearch-js1", "links-z"]


def test_export_texts_withholds_unchecked_ads_for_pii_guard():
    """Verify export_texts.build reads gold.fact_job_ad and withholds unchecked ads."""
    from gold.job_assistant import export_texts

    with duckdb.connect() as db:
        db.execute("create schema gold")
        db.execute("""
            create table gold.fact_job_ad as
            select * from (values
                ('platsbanken', 'store', 'ad-checked', 'Clean description', 'description.text', 1, 'hash1', true, false),
                ('platsbanken', 'store', 'ad-phone', 'Call +44 7700 900123', 'description.text', 0, 'hash6', true, false),
                ('platsbanken', 'store', 'ad-unchecked', 'Unchecked with Anna Svensson', 'description.text', 0, 'hash2', true, false),
                ('platsbanken', 'store', 'ad-dup', 'Duplicate text', 'description.text', 0, 'hash3', true, true),
                ('platsbanken', 'store', 'ad-closed', 'Closed text', 'description.text', 0, 'hash4', false, false),
                ('ats', 'store', 'ats-1', 'ATS text', 'ats', 0, 'hash5', true, false)
            ) t(source, source_origin, external_job_id, description, text_origin, contact_redactions, content_hash, is_open, is_duplicate)
        """)
        out = export_texts.build(db, "2026-12-16T12:00:00+00:00", unchecked={"ad-unchecked"})
        assert set(out["texts"]) == {"ad-checked"}
        assert out["withheld"] == ["ad-phone", "ad-unchecked"]
        assert export_texts.contacts({"ad-phone": {"description": "Call +44 7700 900123"}})
        assert "ad-unchecked" not in out["texts"]
        assert "ad-dup" not in out["texts"]
        assert "ad-closed" not in out["texts"]
        assert "ats-1" not in out["texts"]


def test_vacancy_dedup_preserves_gh_jid_zerolime_uuid_and_generic_landing_pages():
    """Regression: gh_jid, valueless UUID query params (Zerolime), and generic landing pages must not over-merge."""
    from helpers.vacancy_dedup import canonical_job_url, deduplicate_listings

    # 1. Greenhouse gh_jid must be preserved
    u1 = canonical_job_url("https://databricks.com/company/careers/open-positions/job?gh_jid=8860663002&utm_source=x")
    u2 = canonical_job_url("https://databricks.com/company/careers/open-positions/job?gh_jid=8855879002")
    assert u1 != u2
    assert "gh_jid=8860663002" in (u1 or "")

    # 2. Valueless UUID query params (Zerolime) must be preserved
    z1 = canonical_job_url("https://tng.zerolime.se/ams/?3b1de740-a4e4-44cd-973a-5725704f9806&utm_source=AMS")
    z2 = canonical_job_url("https://tng.zerolime.se/ams/?d8c9a7dc-67f8-4a6f-9cc6-a2f434fd42a8")
    assert z1 != z2
    assert "3b1de740-a4e4-44cd-973a-5725704f9806" in (z1 or "")

    # 3. Distinct jobs sharing a generic landing page without job ID must not merge across different titles
    merged = deduplicate_listings([
        {
            "id": "pb1", "source": "platsbanken", "headline": "Graduate GPU Verification Engineer",
            "employer": "ARM Sweden AB", "organisation_number": "5560000001",
            "municipality": "Lund", "published": "2026-12-01",
            "url": "https://arbetsformedlingen.se/platsbanken/annonser/1",
            "application_url": "https://careers.arm.com/emerging-talent",
        },
        {
            "id": "pb2", "source": "platsbanken", "headline": "Graduate ML Software Engineer",
            "employer": "ARM Sweden AB", "organisation_number": "5560000001",
            "municipality": "Lund", "published": "2026-12-02",
            "url": "https://arbetsformedlingen.se/platsbanken/annonser/2",
            "application_url": "https://careers.arm.com/emerging-talent",
        },
    ])
    assert len(merged) == 2


def test_pii_guards_toctou_features_and_international_phone():
    """Regression: TOCTOU checked_hashes in export_texts, unchecked team_signal in features, and intl/8-digit PHONE."""
    from gold.job_assistant import export_texts
    from helpers.job_content import redact
    from silver.job_assistant import features

    # 1. TOCTOU: DuckDB has stale content_hash != checked_hashes -> must be withheld
    with duckdb.connect() as db:
        db.execute("create schema gold")
        db.execute("""
            create table gold.fact_job_ad as
            select 'platsbanken' as source, 'store' as source_origin, 'ad-stale' as external_job_id,
                   'Unredacted stale text' as description, 'description.text' as text_origin,
                   0 as contact_redactions, 'old-hash' as content_hash, true as is_open, false as is_duplicate
        """)
        out = export_texts.build(
            db, "2026-12-16T12:00:00+00:00", unchecked=set(), checked_hashes={"ad-stale": "new-hash"}
        )
        assert "ad-stale" not in out["texts"]
        assert "ad-stale" in out["withheld"]

    # 2. features.ad_facts must not emit verbatim team_signal for unchecked ads
    row = {
        "id": "ad-1",
        "headline": "Data Engineer",
        "description": "Vi bygger ett helt nytt datateam från grunden i Stockholm, kontakta Anna Svensson.",
        "content_hash": "h1",
        "names_checked": None,
    }
    f_unchecked = features.ad_facts(row, set())
    assert "team_signal" not in f_unchecked
    signal = {"team_signal": "Vi bygger ett nytt team"}
    payload = {"facts": {"ad-1": signal}}
    assert features._fact_problems(payload) == []
    signal["team_signal"] += " +44 7700 900123"
    assert features._fact_problems(payload) == ["features.json: PII leaked in team_signal for ad-1"]

    # 3. International phone numbers and 8-digit Swedish landlines must be redacted, while times stay intact
    cleaned, count = redact("Call +45 12 34 56 78, +47 912 34 567, or 08-123 456 between 08.00-17.00.")
    assert count == 3
    assert "+45" not in cleaned and "+47" not in cleaned and "08-123 456" not in cleaned
    assert "08.00-17.00" in cleaned
