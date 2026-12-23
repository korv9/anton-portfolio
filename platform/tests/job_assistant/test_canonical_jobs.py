"""Use DuckDB's real pandas conversion and the reference bridge, including nested links."""
import json
import sys
from datetime import date, datetime, timezone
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


def test_a_jsearch_ad_keeps_the_day_it_was_first_seen(monkeypatch):
    """The snapshot's day moves with every fetch; the feed of new jobs needs the first one."""
    from gold.job_assistant import export

    canonical = {"canonical_job_id": "jsearch-1", "canonical_source": "jsearch",
                 "organisation_number": None, "first_seen_at": date(2026, 1, 2), "merged_ids_json": None}
    monkeypatch.setattr(export, "matcher", lambda regions: None)
    monkeypatch.setattr(export, "rows", lambda db, sql: [canonical] if "from gold.dim_job" in sql else [])
    monkeypatch.setattr(export, "_ats_listings", lambda db, where: [])
    monkeypatch.setattr(export, "_jsearch_listings", lambda where: [
        {"link_id": "jsearch-1", "source_kind": "jsearch", "first_seen": "2026-01-09", "published": None,
         "links": [{"site": "jobs", "url": "https://example.org/1"}]}])
    with duckdb.connect() as db:
        db.execute("create schema gold")
        db.execute("create table gold.dim_location (municipality text, region text)")
        delivered, = export.links_only(db, datetime(2026, 1, 9, tzinfo=timezone.utc))["ads"]
    assert delivered["first_seen"] == "2026-01-02"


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

    # 3. International phone numbers and 8-digit Swedish landlines must be redacted, while times and DD-MM-YYYY dates stay intact
    cleaned, count = redact("Call +45 12 34 56 78, +47 912 34 567, 08-123 456, or 031-123 456 between 08.00-17.00.")
    assert count == 4
    assert "+45" not in cleaned and "+47" not in cleaned and "08-123 456" not in cleaned and "031-123 456" not in cleaned
    assert "08.00-17.00" in cleaned
    date_text = "Startdatum: 01-02-2027 Slutdatum: 08-12-2027, med Option på förlängning."
    date_cleaned, date_count = redact(date_text)
    assert date_count == 0 and date_cleaned == date_text


def test_high_bug_regressions_duplicates_currency_and_ixbrl():
    """Regression: removed ads keep duplicate_of, signals._to_sek converts currencies & rejects NaN/Inf,
    and iXBRL number() handles zerodash, unicode minus, and Swedish comma decimals."""
    from bronze.job_assistant import ads as ads_mod
    from bronze.job_assistant import companies
    from gold.job_assistant import signals

    # 1. Removed duplicate keeps its duplicate_of pointer (#3)
    store = {
        "100": {"duplicate_key": "k1", "removed_at": None, "duplicate_of": None},
        "101": {"duplicate_key": "k1", "removed_at": "2026-12-10T10:00:00", "duplicate_of": "100"},
    }
    ads_mod.duplicates(store)
    assert store["101"]["duplicate_of"] == "100"

    # 2. signals._to_sek converts EUR to SEK, ignores unknown currency, and guards NaN/Inf (#5)
    assert signals._to_sek(1_000_000, "EUR") > signals._to_sek(1_000_000, "SEK")
    assert signals._to_sek(3_000_000, "SVC") == 0.0
    assert signals._to_sek(float("nan"), "SEK") == 0.0
    assert signals._to_sek(float("inf"), "SEK") == 0.0

    # 3. iXBRL number() handles zerodash, unicode minus, and Swedish comma decimal without format (#8)
    assert companies.number("-", "ixt:zerodash", None, None) == 0.0
    assert companies.number("\u2013", "", None, None) == 0.0
    assert companies.number("\u2212125", "", "3", None) == -125_000.0
    assert companies.number("12,5", "", None, None) == 12.5


def test_medium_bug_regressions_timezone_and_tier3_dedup():
    """Regression: ads._to_local_stamp normalizes UTC to Stockholm (#10), and Tier 3 dedup blocks
    intermediary merges even with org.nr, blocks same-source merges, and falls back to first_seen (#12)."""
    from bronze.job_assistant import ads as ads_mod
    from helpers.vacancy_dedup import deduplicate_listings

    # 1. UTC -> Europe/Stockholm conversion (#10)
    assert ads_mod._to_local_stamp("2026-10-23T08:00:00+00:00") == "2026-10-23T10:00:00"
    assert ads_mod._to_local_stamp("2026-12-17T08:00:00Z") == "2026-12-17T09:00:00"

    # 2. Intermediary listings with organisation_number must not merge via Tier 3 (#12)
    intermediary_res = deduplicate_listings([
        {
            "id": "pb-1", "source": "platsbanken", "headline": "Data Engineer",
            "employer": "Academic Work", "organisation_number": "5565599288",
            "municipality": "Stockholm", "published": "2026-12-01", "intermediary": True,
        },
        {
            "id": "ats-1", "source": "ats", "headline": "Data Engineer",
            "employer": "Academic Work", "organisation_number": "5565599288",
            "municipality": "Stockholm", "published": "2026-12-02", "intermediary": True,
        },
    ])
    assert len(intermediary_res) == 2

    # 3. Same-source listings must not merge via Tier 3 (#12)
    same_src = deduplicate_listings([
        {
            "id": "pb-10", "source": "platsbanken", "headline": "Backend Developer",
            "employer": "Acme AB", "organisation_number": "5560000001",
            "municipality": "Stockholm", "published": "2026-12-01",
        },
        {
            "id": "pb-11", "source": "platsbanken", "headline": "Backend Developer",
            "employer": "Acme AB", "organisation_number": "5560000001",
            "municipality": "Stockholm", "published": "2026-12-02",
        },
    ])
    assert len(same_src) == 2

    # 4. Missing published falls back to first_seen for the 45-day window (#12)
    far_apart = deduplicate_listings([
        {
            "id": "pb-20", "source": "platsbanken", "headline": "Data Analyst",
            "employer": "Beta AB", "organisation_number": "5560000002",
            "municipality": "Lund", "published": None, "first_seen": "2026-01-01",
        },
        {
            "id": "ats-20", "source": "ats", "headline": "Data Analyst",
            "employer": "Beta AB", "organisation_number": "5560000002",
            "municipality": "Lund", "published": None, "first_seen": "2026-06-01",
        },
    ])
    assert len(far_apart) == 2


def test_sprint16_ats_cooldown_and_retry_after():
    """Incident C regression: adaptive_rank skips unsupported reachmee, cools down gone/failing boards, and parses Retry-After."""
    from datetime import date
    from bronze.job_assistant import ats, ats_adapters

    today = date(2026, 12, 17)
    found = {
        ("reachmee", "acme"): {"organisation_number": "5560000001", "sources": ["x"]},
        ("lever", "dead-co"): {"organisation_number": "5560000002", "sources": ["x"]},
        ("teamtailor_custom", "broken.se"): {"organisation_number": "5560000003", "sources": ["x"]},
        ("greenhouse", "healthy-co"): {"organisation_number": "5560000004", "sources": ["x"]},
    }
    board_state = {
        "lever/dead-co": {"gone": True, "last_complete_at": None, "last_checked_at": "2026-12-16", "consecutive_failures": 3},
        "teamtailor_custom/broken.se": {"gone": False, "last_checked_at": "2026-12-16", "consecutive_failures": 4},
        "greenhouse/healthy-co": {"gone": False, "last_complete_at": "2026-12-16", "last_active_at": "2026-12-16", "consecutive_failures": 0},
    }
    order, throttled = ats.adaptive_rank(found, board_state, today)
    assert ("greenhouse", "healthy-co") in order
    assert ("reachmee", "acme") in throttled
    assert ("lever", "dead-co") in throttled
    assert ("teamtailor_custom", "broken.se") in throttled
    assert ats_adapters._retry_after_seconds({"Retry-After": "4"}, cap=15.0) == 4.0
    assert ats_adapters._retry_after_seconds({"Retry-After": "999"}, cap=15.0) == 15.0


def test_sprint25_geography_discovery_adapters_and_silent_loss_guard():
    """Sprint 2.5 regression: Swedish municipalities, all-occupation Links discovery, domain-only web candidates,
    Pinpoint/BambooHR adapters, resilient JSON-LD ItemList parsing, and export._ats_listings silent-loss guard."""
    import json
    import duckdb
    import pytest
    from bronze.job_assistant import ats, ats_adapters, links, web_discovery
    from gold.job_assistant import export

    # 1. Swedish geography covers Swedish municipalities & respects explicit non-SE country
    for city in ("Solna", "Sundbyberg", "Kista", "Nacka", "Täby", "Mölndal", "Borås", "Gävle", "Skellefteå", "Växjö"):
        assert ats.is_sweden(city, None) is True
    assert ats.is_sweden("Stockholm", "United States") is False
    assert ats.is_sweden("London, United Kingdom", None) is False
    assert ats.is_sweden(None, None) is None

    # 2. All-occupation Links discovery extracts ATS boards & company domains before SSYK filter
    disc = {"boards": {}, "domains": {}}
    links._accumulate_discovery({
        "ssyk_lvl4": "2411",  # Accountant (non-Data/IT)
        "originalJobPosting": {"hiringOrganization": {"name": "Nordic Bank AB", "url": "https://nordicbank.se/karriar"}},
        "sourceLinks": [{"link": "https://nordicbank.pinpointhq.com/postings/123"}],
    }, disc)
    assert "pinpoint/nordicbank" in disc["boards"]
    assert "nordicbank.se" in disc["domains"]

    # 3. web_discovery.extract_candidates skips aggregators & prefers career-path URL for domain-only candidates
    cands = web_discovery.extract_candidates(
        ["https://linkedin.com/jobs/1", "https://acme.se/", "https://acme.se/karriar"],
        org_num="5560000001",
        employer="Acme AB",
    )
    assert len(cands) == 1
    assert cands[0]["domain"] == "acme.se"
    assert cands[0]["url"] == "https://acme.se/karriar"

    # 4. Pinpoint & BambooHR detection + parsing
    assert ats_adapters.detect_extended_board("https://acme.pinpointhq.com/postings/1") == ("pinpoint", "acme")
    assert ats_adapters.detect_extended_board("https://acme.bamboohr.com/careers/42") == ("bamboohr", "acme")
    pp_raw = json.dumps({"data": [{
        "id": "p1", "title": "Data Engineer", "url": "https://acme.pinpointhq.com/postings/p1",
        "location": {"city": "Solna", "country": "Sweden"}, "workplace_type": "hybrid",
    }]}).encode()
    pp_rows = ats_adapters.parse_pinpoint(pp_raw, ats.posting)
    assert len(pp_rows) == 1 and pp_rows[0]["sweden"] is True and pp_rows[0]["workplace_model"] == "hybrid"

    bh_raw = json.dumps({"result": [{
        "id": "42", "jobOpeningName": "Analytics Engineer",
        "location": {"city": "Stockholm", "country": "Sweden"}, "isRemote": False,
    }]}).encode()
    bh_rows = ats_adapters.parse_bamboohr(bh_raw, "acme", ats.posting)
    assert len(bh_rows) == 1 and bh_rows[0]["url"] == "https://acme.bamboohr.com/careers/42"

    # 5. JSON-LD ItemList -> ListItem -> item -> JobPosting + malformed block resilience
    html = (
        b'<script type="application/ld+json">{broken json</script>'
        b'<script type="application/ld+json">'
        b'{"@type":"ItemList","itemListElement":[{"@type":"ListItem","item":{"@type":"JobPosting",'
        b'"title":"ML Engineer","url":"https://acme.se/jobs/ml","jobLocation":{"address":{"addressLocality":"Kista"}}}}]}'
        b'</script>'
    )
    jld_rows = ats_adapters.parse_jsonld_career_page(html, ats.posting, page_url="https://acme.se/karriar")
    assert len(jld_rows) == 1 and jld_rows[0]["title"] == "ML Engineer" and jld_rows[0]["sweden"] is True

    # 6. export._ats_listings fails loudly on schema mismatch (BinderException) instead of silently returning []
    con = duckdb.connect()
    con.execute("create schema gold; create table gold.fact_job_ad (wrong_col varchar); create table gold.dim_organisation (organisation_number varchar, name varchar);")
    with pytest.raises(duckdb.BinderException):
        export._ats_listings(con, lambda loc: (None, None))
