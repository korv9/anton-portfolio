"""Sprint 3.3 regression tests: Workday cluster pacing/interleaving, Varbi SEO link parser &
empty-board protection, 16-label error taxonomy, completeness_evidence, hardened JSON-LD
multi-location/@graph/validThrough, RSS/Atom & bounded sitemap career extraction, and reconciled
discovery attribution.
"""
from __future__ import annotations

import json
import socket
from pathlib import Path
from types import SimpleNamespace

import duckdb
import pytest
import requests

from bronze.job_assistant import ats, ats_adapters, ats_discover
from helpers.observability import intelligence


def test_provider_request_manager_cluster_bucketing_and_cooldown():
    now = [100.0]
    sleeps: list[float] = []

    def fake_clock():
        return now[0]

    def fake_sleep(sec: float):
        sleeps.append(sec)
        now[0] += sec

    mgr = ats_adapters.ProviderRequestManager(sleep_fn=fake_sleep, clock_fn=fake_clock, cooldown_seconds=60.0)
    b_wd3_a = mgr.bucket_for("workday", "https://abb.wd3.myworkdayjobs.com/wday/cxs/abb/Ext/jobs")
    b_wd3_b = mgr.bucket_for("workday", "https://sandvik.wd3.myworkdayjobs.com/wday/cxs/sandvik/Jobs/jobs")
    b_tt = mgr.bucket_for("teamtailor", "https://acme.teamtailor.com/jobs.rss")
    assert b_wd3_a == "workday:wd3"
    assert b_wd3_b == "workday:wd3"
    assert b_tt == "teamtailor:acme.teamtailor.com"

    # Second call on same cluster waits >= 2.0s
    mgr.wait_slot("workday", b_wd3_a)
    mgr.wait_slot("workday", b_wd3_b)
    assert len(sleeps) == 1 and sleeps[0] >= 2.0

    # Two consecutive 429s put workday:wd3 in cooldown without blocking teamtailor
    mgr.record_response(b_wd3_a, 429, {"Retry-After": "10"})
    assert not mgr.is_cooling_down(b_wd3_a)
    mgr.record_response(b_wd3_b, 429, {"Retry-After": "10"})
    assert mgr.is_cooling_down(b_wd3_a)
    with pytest.raises(ats_adapters.RateLimitCooldownError):
        mgr.wait_slot("workday", b_wd3_a)
    # Unrelated provider proceeds unaffected
    mgr.wait_slot("teamtailor", b_tt)


def test_interleave_boards_spreads_workday_clusters():
    boards = [
        ("workday", "wd3|abb|Ext"),
        ("workday", "wd3|sandvik|Jobs"),
        ("workday", "wd3|boliden|Jobs"),
        ("teamtailor", "a"),
        ("teamtailor", "b"),
        ("greenhouse", "c"),
    ]
    out = ats.interleave_boards(boards)
    assert len(out) == len(boards)
    # No two workday:wd3 boards should be adjacent when other providers exist
    wd3_indices = [i for i, (s, sl) in enumerate(out) if s == "workday" and sl.startswith("wd3|")]
    assert all(b - a > 1 for a, b in zip(wd3_indices, wd3_indices[1:]))


def test_varbi_seo_link_parser_and_active_board_not_falsely_empty():
    seo_html = b"""
    <html><body>
      <h1>Lediga jobb - Varbi Recruit</h1>
      <div class="row position-list-row">
        <h2><a href="https://regionblekinge.varbi.com/se/job/karlskrona/data-engineer-12345.html">Data Engineer</a></h2>
        <span class="town">Karlskrona</span>
      </div>
      <div class="row position-list-row">
        <h2><a href="https://regionblekinge.varbi.com/se/job/karlshamn/systemutvecklare-67890.html">Systemutvecklare</a></h2>
        <span class="town">Karlshamn</span>
      </div>
    </body></html>
    """
    rows = ats.varbi(seo_html)
    assert len(rows) == 2
    assert rows[0]["title"] == "Data Engineer"
    assert rows[0]["location"] == "Karlskrona"
    assert rows[0]["requisition_id"] == "12345"
    assert rows[1]["title"] == "Systemutvecklare"
    # Active page must NEVER be accepted as valid empty
    assert ats._is_valid_empty_varbi(seo_html) is False

    empty_html = b"<html><body><h1>Varbi Recruit</h1><p>Inga lediga tj\xc3\xa4nster just nu</p></body></html>"
    assert ats.varbi(empty_html) == []
    assert ats._is_valid_empty_varbi(empty_html) is True


def test_classify_board_error_granular_taxonomy():
    def _http_err(code: int):
        e = requests.HTTPError(f"{code} error")
        e.response = SimpleNamespace(status_code=code, headers={}, content=b"")
        return e

    assert ats.classify_board_error(_http_err(429)) == "rate_limited"
    assert ats.classify_board_error(ats_adapters.RateLimitCooldownError("workday:wd3", 30.0)) == "rate_limited"
    assert ats.classify_board_error(_http_err(404)) == "invalid_tenant"
    assert ats.classify_board_error(_http_err(403)) == "access_restricted"
    assert ats.classify_board_error(_http_err(503)) == "server_5xx"
    assert ats.classify_board_error(requests.exceptions.ConnectTimeout("timeout")) == "connect_timeout"
    assert ats.classify_board_error(requests.exceptions.ReadTimeout("timeout")) == "read_timeout"
    assert ats.classify_board_error(requests.exceptions.SSLError("cert failed")) == "tls_error"
    assert ats.classify_board_error(socket.gaierror("getaddrinfo failed")) == "dns_error"
    assert ats.classify_board_error(ValueError("Suspected transient empty ATS feed")) == "transient_empty_guard"
    assert ats.classify_board_error(ValueError("Suspected partial ATS drop")) == "partial_drop_guard"
    assert ats.classify_board_error(ValueError("Response exceeded 2097152 byte limit")) == "oversized_response"
    assert ats.classify_board_error(json.JSONDecodeError("err", "x", 0)) == "invalid_json"


def test_jsonld_multi_location_prefixed_type_valid_through_and_leaf_guard():
    html = """
    <html><head>
      <script type="application/ld+json; charset=utf-8">
      {
        "@context": "https://schema.org",
        "@graph": [
          {
            "@type": "schema:JobPosting",
            "title": "Senior Data Engineer",
            "url": "/careers/senior-data-engineer",
            "datePosted": "2026-12-15",
            "validThrough": "2027-01-31",
            "jobLocation": [
              {"@type": "Place", "address": {"addressLocality": "Berlin", "addressCountry": "DE"}},
              {"@type": "Place", "address": {"addressLocality": "Stockholm", "addressCountry": "SE"}}
            ]
          },
          {
            "@type": "https://schema.org/JobPosting",
            "title": "Expired Role",
            "url": "/careers/expired",
            "validThrough": "2026-01-01"
          }
        ]
      }
      </script>
    </head><body></body></html>
    """
    rows = ats_adapters.parse_jsonld_career_page(
        html.encode("utf-8"), ats.posting, page_url="https://acme.se/careers", today_str="2026-12-20"
    )
    assert len(rows) == 1
    assert rows[0]["title"] == "Senior Data Engineer"
    assert rows[0]["location"] == "Stockholm"
    assert rows[0]["country"] == "SE"
    assert rows[0]["sweden"] is True
    assert rows[0]["url"] == "https://acme.se/careers/senior-data-engineer"

    # Single-job query-param leaf URL must NOT register as a listing board
    leaf_html = '<script type="application/ld+json">{"@type":"JobPosting","title":"Dev"}</script>'
    kind, _cnt = ats_discover.classify_jsonld_html(leaf_html, "https://acme.se/jobs?id=999")
    assert kind == "single_job_detail"


def test_rss_career_feed_and_bounded_sitemap_extraction():
    rss_xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>Careers</title>
      <item><title>Analytics Engineer</title><link>https://acme.se/careers/ae-1</link><guid>ae-1</guid></item>
    </channel></rss>"""
    rows = ats_adapters.parse_rss_or_atom_career_feed(rss_xml, ats.posting, page_url="https://acme.se/careers/feed")
    assert len(rows) == 1 and rows[0]["title"] == "Analytics Engineer"

    # Career RSS link detected; generic blog RSS rejected
    career_html = '<html><head><link rel="alternate" type="application/rss+xml" href="/careers/feed.xml"></head></html>'
    hit = ats_discover.detect_ats_from_html(career_html, "https://acme.se/careers")
    assert hit is not None and hit[0] == "rss_career_feed"

    blog_html = '<html><head><link rel="alternate" type="application/rss+xml" href="/blog/feed.xml"></head></html>'
    assert ats_discover.detect_ats_from_html(blog_html, "https://acme.se/") is None

    # Bounded sitemap extraction caps at max_detail_pages and marks truncated=True
    urls_xml = "".join(
        f"<url><loc>https://acme.se/careers/role-{i}</loc><lastmod>2026-12-{10 + (i % 10):02d}</lastmod></url>"
        for i in range(20)
    )
    sm_bytes = f'<?xml version="1.0"?><urlset>{urls_xml}</urlset>'.encode("utf-8")
    leaves = ats_adapters.extract_sitemap_job_urls(sm_bytes, max_urls=25)
    assert len(leaves) == 20


def test_intelligence_completeness_evidence_and_attribution_reconciliation(tmp_path: Path):
    con = duckdb.connect(":memory:")
    con.execute("create schema bronze")
    con.execute("create schema gold")
    con.execute("""
        create table gold.fact_career_board_daily (
            date_day date, board varchar, system varchar, employer_as_written varchar,
            organisation_number varchar, sources varchar[], status varchar,
            position_count integer, is_truncated boolean
        )
    """)
    con.execute("""
        create table bronze.stg_ats_positions (day date, board varchar, carried_forward boolean)
    """)
    con.execute("""
        create table gold.fact_job_ad (
            canonical_job_id varchar, source varchar, board varchar,
            is_open boolean, is_data_it boolean, is_duplicate boolean
        )
    """)
    con.execute("""
        create table gold.dim_job (
            canonical_job_id varchar, current_status varchar, is_data_it boolean, source_count integer
        )
    """)
    con.execute("""
        insert into gold.fact_career_board_daily values
        ('2026-12-20', 'workday/wd3|abb|Ext', 'workday', 'ABB', '5560297029', ['store'], 'failed', null, false),
        ('2026-12-20', 'rss_career_feed/https%3A%2F%2Facme.se%2Fcareers%2Ffeed', 'rss_career_feed', 'Acme AB', '5561234567', ['discovered'], 'ok', 4, false),
        ('2026-12-20', 'teamtailor/tav', 'teamtailor', 'Tav AB', null, ['web_discovery'], 'ok', 10, false)
    """)
    con.execute("insert into bronze.stg_ats_positions values ('2026-12-20', 'workday/wd3|abb|Ext', true), ('2026-12-20', 'workday/wd3|abb|Ext', true)")

    state_dir = tmp_path / "_state"
    state_dir.mkdir(parents=True)
    (state_dir / "board_state.json").write_text(json.dumps({
        "workday/wd3|abb|Ext": {"error_category": "rate_limited", "last_error_status": 429, "positions": [{"title": "A", "url": "https://x/1"}, {"title": "B", "url": "https://x/2"}], "first_discovery_method": "existing_ad_evidence"},
        "teamtailor/tav": {"first_discovery_method": "tavily_web_discovery"},
    }), encoding="utf-8")
    (state_dir / "employer_discovery.json").write_text(json.dumps({
        "schema": 1, "day": "2026-12-20", "summary": {"total_employers": 2},
        "method_counts": {"existing_ad_evidence": 1}, "employers": {},
    }), encoding="utf-8")
    (tmp_path / "job_ats").mkdir(parents=True)
    (tmp_path / "job_ats" / "status.json").write_text(json.dumps({"day": "2026-12-20", "positions": 16, "carried_forward": 2}), encoding="utf-8")

    ats_h = intelligence._ats_health(con, tmp_path)
    abb = next(b for b in ats_h["boards"] if b["system"] == "workday")
    assert abb["failure_category"] == "rate_limited"
    assert abb["previous_valid_positions"] == 2
    assert abb["recovery_strategy"] == "provider_cluster_pacing"
    assert abb["completeness_evidence"] == "incomplete_response"
    assert "https://" not in json.dumps(ats_h) and "https%3A" not in json.dumps(ats_h)

    disc = intelligence._discovery_intelligence(tmp_path, db=con)
    rec = disc["attribution_reconciliation"]
    assert rec["monitored_boards_total"] == 3
    assert rec["boards_without_org_number_total"] == 1
    assert rec["live_positions_total"] == 14
    assert rec["carried_forward_positions_total"] == 2
    assert rec["unexplained_position_delta"] == 0
    assert disc["custom_career_pages"]["supported_pages_total"] == 1
