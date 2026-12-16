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
        bridge = Path(int_canonical_jobs.__file__).with_name("int_job_source_references.sql")
        sql = bridge.read_text(encoding="utf-8").replace("{{ config(materialized='table') }}", "")
        sql = sql.replace("{{ ref('int_canonical_jobs') }}", "int_canonical_jobs")
        db.execute("create schema gold")
        db.execute(f"create table gold.bridge_job_source_references as {sql}")
        assert db.execute("""
            select canonical_job_id, external_job_id, match_rule
            from gold.bridge_job_source_references
            where source = 'job_links' and is_active order by external_job_id
        """).fetchall() == [
            ("links-a", "links-a", "canonical"),
            ("pb1", "links-b", "platsbanken_id"),
            ("links-a", "links-z", "application_url"),
        ]

        # links.json keeps the original unprefixed link_id used by saved jobs in the client.
        db.execute("""
            create view gold.mart_canonical_jobs as select * from int_canonical_jobs;
            create view gold.fct_org_job_ads as select * from int_job_assistant_ads;
            create view gold.mart_job_links_only as
            select link_id, links, first_snapshot as published, 'Data Engineer' as headline
            from int_job_links_ads where link_id in ('a', 'z');
        """)
        delivered, = export.links_only(db, datetime(2026, 1, 4, tzinfo=timezone.utc))["ads"]
        assert delivered["link_id"] == "a"
        assert delivered["links"] == [{"site": "jobs", "url": "https://example.org/posts/456"}]
        assert delivered["merged_ids"] == ["links-a", "links-z", "jsearch-js1"]
        primary = {"id": "pb1"}
        db.execute("""
            insert into gold.bridge_job_source_references (canonical_job_id, source, external_job_id, match_rule)
            values ('pb1', 'ats', 'ats-fuzzy', 'employer_title_location'),
                   ('pb1', 'ats', 'ats-known', 'ats_requisition_id'),
                   ('pb1', 'ats', 'ats-ambiguous', 'application_url'),
                   ('links-a', 'ats', 'ats-ambiguous', 'application_url')
        """)
        export.attach_review_aliases(db, [primary], [delivered])
        assert primary["review_aliases"] == ["links-ats-known", "links-b"]
        assert delivered["review_aliases"] == ["links-jsearch-js1", "links-z"]
