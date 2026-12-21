"""Regression tests for Sprint 3.0 autonomous employer discovery, resolution, SSRF safety, and observability."""
from __future__ import annotations

from datetime import date
import json
from pathlib import Path
from types import SimpleNamespace
import yaml

import pytest

from bronze.job_assistant import ats_adapters, ats_discover, employer_discovery, web_discovery
from helpers import employer_resolution
from helpers.observability import intelligence


class _Resp:
    def __init__(self, status_code: int = 200, text: str = "", headers: dict | None = None):
        self.status_code = status_code
        self.text = text
        self.content = text.encode("utf-8")
        self.headers = headers or {}
        self.final_url = None

    def close(self):
        pass


class _MockHttp:
    def __init__(self, routes: dict[str, _Resp]):
        self.routes = routes
        self.calls: list[str] = []

    def get(self, url: str, **kwargs):
        self.calls.append(url)
        return self.routes.get(url, _Resp(404, ""))


def test_org_number_and_swedish_name_normalization():
    # Valid Swedish corporate org.nr in all common formats
    assert employer_resolution.normalize_org_number("556036-0793") == "5560360793"
    assert employer_resolution.normalize_org_number("165560360793") == "5560360793"
    assert employer_resolution.normalize_org_number("SE556036079301") == "5560360793"
    # Invalid Luhn or natural-person birthdates rejected
    assert employer_resolution.normalize_org_number("5560360794") is None
    assert employer_resolution.normalize_org_number("199001011234") is None
    assert employer_resolution.normalize_org_number("not-a-number") is None

    # Swedish legal suffix stripping (preserving å/ä/ö so Håbo != Habo)
    assert employer_resolution.normalize_company_name("Försäkringskassan AB (publ)") == "försäkringskassan"
    assert employer_resolution.normalize_company_name("Acme Sverige Holding Aktiebolag") == "acme"
    assert employer_resolution.normalize_company_name("Nordic Tech Group Nordic AB") == "tech"


def test_non_company_hosts_and_agency_priority_dampening():
    # Shared ATS, job boards, social, shorteners, and agency portals rejected
    for bad in (
        "https://acme.teamtailor.com/jobs",
        "https://recruit.visma.com/job/123",
        "https://easyapply.jobs/abc",
        "https://arbetsformedlingen.se/platsbanken/annonser/1",
        "https://se.linkedin.com/company/acme",
        "https://bit.ly/3xyz",
        "https://www.academicwork.se/jobb",
    ):
        assert employer_resolution.normalize_company_domain(bad) is None

    assert employer_resolution.normalize_company_domain("www.ericsson.com/en/careers") == "ericsson.com"
    assert employer_resolution.domain_matches_company_name("ericsson.com", "Ericsson AB")

    # SNI 78xxx flagged as intermediary even when industry classifier missed it
    is_ag, reason = employer_resolution.classify_intermediary(sni_code="78200", name="Some Bolag AB")
    assert is_ag is True and reason == "sni_78_staffing"

    # Priority dampening prevents staffing agencies with 150 ads from outranking direct employers
    direct = employer_resolution.score_employer_priority(open_ads=15, historical_ads=60, has_domain=True, has_ats=False)
    agency = employer_resolution.score_employer_priority(
        open_ads=150, historical_ads=500, has_domain=True, has_ats=False, is_intermediary=True
    )
    assert direct["score"] > agency["score"]
    assert "agency_dampened" in agency["reasons"]


def test_safe_get_blocks_ssrf_redirects_and_oversized_responses():
    # Redirect to private IP must raise UnsafeUrlError
    http_ssrf = _MockHttp({
        "https://example.se/": _Resp(302, "", headers={"Location": "http://169.254.169.254/latest/meta-data/"}),
    })
    with pytest.raises(ats_discover.UnsafeUrlError):
        ats_discover.safe_get(http_ssrf, "https://example.se/", resolve_dns=False)

    # Oversized Content-Length must raise UnsafeUrlError
    http_big = _MockHttp({
        "https://example.se/": _Resp(200, "x", headers={"Content-Length": str(5_000_000)}),
    })
    with pytest.raises(ats_discover.UnsafeUrlError):
        ats_discover.safe_get(http_big, "https://example.se/", resolve_dns=False, max_bytes=100_000)


def test_deterministic_career_discovery_subdomain_fallback_and_sitemap():
    # 1. Subdomain career link (careers.acme.se) -> Teamtailor detection
    http_sub = _MockHttp({
        "https://acme.se/robots.txt": _Resp(404, ""),
        "https://acme.se/": _Resp(200, '<a href="https://careers.acme.se/jobs">Careers</a>'),
        "https://careers.acme.se/robots.txt": _Resp(404, ""),
        "https://careers.acme.se/jobs": _Resp(200, '<link rel="alternate" type="application/rss+xml" href="/jobs.rss">'),
    })
    res1 = ats_discover.detect_org_board_detailed(
        {"name": "Acme AB", "domain": "acme.se"}, http_sub, resolve_dns=False, allow_slug_probe=False
    )
    assert res1["board"] == "teamtailor_custom/careers.acme.se"
    assert res1["discovery_method"] == "homepage_link"

    # 2. Fallback career path (/karriar) when homepage has no career links
    http_fb = _MockHttp({
        "https://beta.se/robots.txt": _Resp(404, ""),
        "https://beta.se/": _Resp(200, "<html><body>Welcome to Beta</body></html>"),
        "https://beta.se/careers": _Resp(404, ""),
        "https://beta.se/karriar": _Resp(200, '<a href="https://boards.greenhouse.io/betase">Apply</a>'),
    })
    res2 = ats_discover.detect_org_board_detailed(
        {"name": "Beta AB", "domain": "beta.se"}, http_fb, resolve_dns=False, allow_slug_probe=False
    )
    assert res2["board"] == "greenhouse/betase"
    assert res2["discovery_method"] == "career_path_fallback"

    # 3. XML sitemap discovery via robots.txt Sitemap directive
    http_sm = _MockHttp({
        "https://gamma.se/robots.txt": _Resp(200, "User-agent: *\nAllow: /\nSitemap: https://gamma.se/sitemap.xml\n"),
        "https://gamma.se/": _Resp(200, "<html><body>Gamma</body></html>"),
        "https://gamma.se/sitemap.xml": _Resp(
            200,
            "<urlset><url><loc>https://gamma.se/about</loc></url>"
            "<url><loc>https://gamma.se/lediga-jobb</loc></url></urlset>",
        ),
        "https://gamma.se/lediga-jobb": _Resp(200, '<a href="https://jobs.ashbyhq.com/gammase">Open roles</a>'),
    })
    res3 = ats_discover.detect_org_board_detailed(
        {"name": "Gamma AB", "domain": "gamma.se"},
        http_sm,
        resolve_dns=False,
        allow_slug_probe=False,
        allow_fallback_paths=False,
    )
    assert res3["board"] == "ashby/gammase"
    assert res3["discovery_method"] == "sitemap"


def test_jsonld_graph_relative_url_and_dedup():
    html = """
    <html><head>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@graph": [
        {
          "@type": "https://schema.org/JobPosting",
          "title": "Data Engineer",
          "url": "/jobs/data-engineer",
          "datePosted": "2026-12-10",
          "jobLocation": {"@type": "Place", "address": {"addressLocality": "Stockholm", "addressCountry": "SE"}}
        },
        {
          "@type": "JobPosting",
          "title": "Data Engineer",
          "url": "/jobs/data-engineer",
          "datePosted": "2026-12-10"
        }
      ]
    }
    </script>
    </head></html>
    """
    hit = ats_discover.detect_ats_from_html(html, "https://delta.se/careers")
    assert hit is not None and hit[0] == "jsonld_career_page"

    def _mk(title, city, country, remote, published, url, req_id, **kw):
        return {"title": title, "city": city, "country": country, "url": url}

    rows = ats_adapters.parse_jsonld_career_page(html.encode("utf-8"), _mk, page_url="https://delta.se/careers")
    assert len(rows) == 1
    assert rows[0]["url"] == "https://delta.se/jobs/data-engineer"


def test_gone_board_cooldown_and_tavily_negative_cache():
    today = date(2026, 12, 18)
    # Previously probed as no_board 2 days ago: even with force_reprobe=True (gone board), must wait RETRY_FAILED days!
    assert not ats_discover.is_due_for_probe(
        {"last_probed_at": "2026-12-16", "probe_status": "no_board"}, today, force_reprobe=True
    )
    assert ats_discover.is_due_for_probe(
        {"last_probed_at": "2026-12-01", "probe_status": "no_board"}, today, force_reprobe=True
    )

    # Tavily negative-result caching skips zero-hit queries for 30 days
    pool = [{"query": "q_zero", "kind": "employer"}, {"query": "q_fresh", "kind": "employer"}]
    batch, _ = web_discovery.select_batch(
        pool,
        cursor=0,
        max_queries=5,
        zero_hit_queries={"q_zero": "2026-12-10"},
        today="2026-12-18",
    )
    assert [b["query"] for b in batch] == ["q_fresh"]


def test_pipeline_read_raw_and_discovery_privacy_boundary(tmp_path: Path):
    # Verify job_assistant.read_raw restores discovery artifacts
    cfg = yaml.safe_load((Path(__file__).resolve().parents[2] / "orchestration" / "pipeline.yml").read_text("utf-8"))
    read_raw = cfg["subjects"]["job_assistant"]["read_raw"]
    assert "web_discovery/status.json" in read_raw
    assert "job_ats/web_candidates.json" in read_raw

    # Missing artifact reports explicit artifact_missing instead of silent 0
    missing_disc = intelligence._discovery_intelligence(tmp_path)
    assert missing_disc["availability"] == "artifact_missing"

    # Populated inventory strips any accidental URLs/secrets
    state_dir = tmp_path / "_state"
    state_dir.mkdir(parents=True)
    (state_dir / "employer_discovery.json").write_text(
        json.dumps({
            "schema": 1,
            "day": "2026-12-18",
            "summary": {"total_employers": 1, "with_domain": 1, "with_high_confidence_domain": 1},
            "shared_portals_rejected": ["recruit.visma.com"],
            "method_counts": {"homepage_link": 1, "https://bad.url": 2},
            "employers": {
                "5560360793": {
                    "org_number": "5560360793",
                    "name": "Acme AB",
                    "domain": "acme.se",
                    "domain_confidence": "verified",
                    "domain_source": "job_links_employer_url",
                    "ats_board": "https://evil.example/leak",
                    "lifecycle_state": "active",
                    "health_state": "active",
                    "priority_score": 78.5,
                    "priority_tier": "high",
                    "priority_reasons": ["active_hiring:5_open_ads", "https://bad.reason"],
                    "next_step": "monitor_active_board",
                }
            },
        }),
        encoding="utf-8",
    )
    out = intelligence._discovery_intelligence(tmp_path)
    raw = json.dumps(out)
    assert "https://" not in raw and "http://" not in raw
    assert out["availability"] == "available"
    assert out["employers"][0]["domain"] == "acme.se"
    assert out["employers"][0]["ats_board"] is None
    assert out["employers"][0]["priority_reasons"] == ["active_hiring:5_open_ads"]


def test_teamtailor_widget_corroboration_and_not_a_slug():
    # 1. Corporate homepage embeds cdn.teamtailor.com widget, homepage /jobs.rss is 404,
    #    actual Teamtailor custom board lives on careers.acme.se/jobs.rss (with reversed link attr order).
    http = _MockHttp({
        "https://acme.se/robots.txt": _Resp(404, ""),
        "https://acme.se/": _Resp(
            200,
            '<html><script src="https://cdn.teamtailor.com/widget.js"></script>'
            '<a href="https://careers.acme.se/jobs">Jobs</a></html>',
        ),
        "https://acme.se/jobs.rss": _Resp(404, "Not found"),
        "https://careers.acme.se/robots.txt": _Resp(404, ""),
        "https://careers.acme.se/jobs": _Resp(
            200,
            '<html><link href="/jobs.rss" type="application/rss+xml" rel="alternate"></html>',
        ),
    })
    res = ats_discover.detect_org_board_detailed(
        {"name": "Acme AB", "domain": "acme.se"}, http, resolve_dns=False, allow_slug_probe=False
    )
    assert res["board"] == "teamtailor_custom/careers.acme.se"
    assert res["discovery_method"] == "homepage_link"

    # 2. Placeholder slug "tt" is rejected so custom host RSS is used instead
    html = '<a href="https://tt.teamtailor.com/x">x</a><link rel="alternate" type="application/rss+xml" href="/jobs.rss">'
    hit = ats_discover.detect_ats_from_html(html, "https://careers.bearingpoint-sweden.com/")
    assert hit == ("teamtailor_custom", "careers.bearingpoint-sweden.com")


def test_jsonld_single_job_detail_excluded_while_multi_job_listing_accepted():
    single_html = """
    <html><script type="application/ld+json">
    {"@context":"https://schema.org","@type":"JobPosting","title":"AI Developer","url":"https://ecomero.se/karriar/ai-utvecklare"}
    </script></html>
    """
    http_single = _MockHttp({
        "https://ecomero.se/robots.txt": _Resp(404, ""),
        "https://ecomero.se/": _Resp(200, '<a href="/karriar/ai-utvecklare">AI Dev</a>'),
        "https://ecomero.se/karriar/ai-utvecklare": _Resp(200, single_html),
    })
    res = ats_discover.detect_org_board_detailed(
        {"name": "eComero AB", "domain": "ecomero.se"},
        http_single,
        resolve_dns=False,
        allow_slug_probe=False,
        allow_fallback_paths=False,
        allow_sitemap=False,
    )
    assert res["board"] is None
    assert res["page_classification"] == "single_job_detail_page"

    multi_html = """
    <html><script type="application/ld+json">
    {"@context":"https://schema.org","@graph":[
      {"@type":"JobPosting","title":"Data Engineer","url":"/jobs/1"},
      {"@type":"JobPosting","title":"Backend Engineer","url":"/jobs/2"}
    ]}
    </script></html>
    """
    kind, cnt = ats_discover.classify_jsonld_html(multi_html, "https://delta.se/careers")
    assert kind == "listing" and cnt == 2


def test_varbi_valid_empty_and_ats_completeness_and_source_health(tmp_path: Path):
    from bronze.job_assistant import ats
    from helpers.observability import runs

    # Varbi valid-empty HTML vs generic non-Varbi 200 error page
    assert ats._is_valid_empty_varbi(b"<html><body>Varbi Recruit - Inga lediga tj\xc3\xa4nster just nu</body></html>")
    assert not ats._is_valid_empty_varbi(b"<html><body>Page not found</body></html>")

    # Teamtailor RSS pagination completeness & Workday pagination cap
    assert ats._board_completeness("teamtailor", 100, True) == "likely_truncated"
    assert ats._board_completeness("teamtailor", 250, True) == "partial"
    assert ats._board_completeness("teamtailor", 100, False) == "complete"
    assert ats._board_completeness("teamtailor", 42, False) == "complete"
    assert ats_adapters.WORKDAY_MAX_PAGES == 25

    # runs.source_metrics propagates last_collection_at on partial_success and cache_reason on skipped_cached
    history = [
        {
            "source_id": "ats_boards",
            "outcome": "partial_success",
            "finished_at": "2026-12-19T05:54:00+00:00",
            "records_fetched": 29000,
        },
        {
            "source_id": "jobtech_jobsearch",
            "outcome": "skipped_cached",
            "finished_at": "2026-12-19T14:04:00+00:00",
            "cache_reason": "already_reconciled_today",
        },
    ]
    ats_stage = {"source": "job_ats", "status": "success", "started_at": "2026-12-19T05:45:00+00:00", "completed_at": "2026-12-19T05:55:00+00:00"}
    runs.source_metrics({}, ats_stage, history)
    assert ats_stage["last_collection_at"] == "2026-12-19T05:54:00+00:00"
    assert "last_success_at" not in ats_stage

    js_stage = {"source": "job_search", "status": "success", "started_at": "2026-12-19T14:03:00+00:00", "completed_at": "2026-12-19T14:05:00+00:00"}
    runs.source_metrics({}, js_stage, history)
    assert js_stage["status"] == "cached"
    assert js_stage["cache_reason"] == "already_reconciled_today"

    # intelligence._source_health separates health, freshness, and execution outcome with zero URLs
    state_dir = tmp_path / "_state"
    state_dir.mkdir(parents=True)
    (state_dir / "source_runs.jsonl").write_text(
        "\n".join(json.dumps(h) for h in history) + "\n", encoding="utf-8"
    )
    import duckdb
    con = duckdb.connect(":memory:")
    sh = intelligence._source_health(
        con,
        tmp_path,
        source_intel={"discovery_funnel": {"availability": "available", "used_month": 54, "monthly_cap": 400}},
        ats_health={"categories": {"active": 800, "empty": 50, "network_or_parse_error": 15}, "completeness": {"likely_truncated_100": 16}},
        annual_reports={"progress": {"processed_archives": 706, "remaining_archives": 404, "status": "partial_success"}},
    )
    raw = json.dumps(sh)
    assert "https://" not in raw and "http://" not in raw
    assert sh["job_search"]["reason_code"] == "already_reconciled_today"
    assert sh["job_search"]["execution_outcome"] == "cached"
    assert sh["job_ats"]["health"] == "attention_required"
    assert sh["job_ats"]["last_collection_at"] == "2026-12-19T05:54:00+00:00"
    assert sh["job_ats"]["completeness"]["truncated_boards"] == 16
    assert sh["annual_reports"]["reason_code"] == "backlog_in_progress"
    assert sh["companies"]["health"] == "disabled"
    assert sh["companies"]["reason_code"] == "intentionally_disabled"


def test_raw_only_ci_runner_preserves_existing_inventory_and_clears_recovered_failure(tmp_path: Path):
    """Simulate a fresh raw-only job_enrichment CI runner (no DuckDB): prior warehouse employers & metrics survive."""
    state_dir = tmp_path / "_state"
    state_dir.mkdir(parents=True)
    prior_inv = {
        "schema": 1,
        "day": "2026-12-19",
        "employers": {
            "5560360793": {
                "org_number": "5560360793",
                "name": "Nordic Cloud AB",
                "hq_city": "Stockholm",
                "sni_code": "62010",
                "is_intermediary": False,
                "is_public_sector": False,
                "open_ads": 8,
                "historical_ads": 45,
                "ted_awards": 3,
                "domain": "nordiccloud.se",
                "domain_source": "verified_website",
                "domain_confidence": "verified",
                "ats_board": None,
                "lifecycle_state": "probe_failed",
                "failure_category": "network_error",
                "last_checked_at": "2026-12-18",
            },
        },
    }
    inv_path = state_dir / "employer_discovery.json"
    inv_path.write_text(json.dumps(prior_inv), encoding="utf-8")
    # Newer ats_discover_state.json probe succeeded cleanly on 2026-12-20
    (state_dir / "ats_discover_state.json").write_text(
        json.dumps({
            "5560360793": {
                "last_probed_at": "2026-12-20",
                "probe_status": "found",
                "board": "teamtailor_custom/careers.nordiccloud.se",
                "discovery_method": "homepage_link",
                "failure_category": None,
            }
        }),
        encoding="utf-8",
    )

    # Run raw-only extraction with a nonexistent DuckDB path
    out = employer_discovery.run_offline_extraction(
        raw_root=tmp_path,
        warehouse_path=tmp_path / "missing.duckdb",
        inventory_path=inv_path,
    )
    emp = out["employers"]["5560360793"]
    assert emp["hq_city"] == "Stockholm"
    assert emp["historical_ads"] == 45
    assert emp["ted_awards"] == 3
    assert emp["domain_confidence"] == "verified"
    assert emp["ats_board"] == "teamtailor_custom/careers.nordiccloud.se"
    assert emp["failure_category"] is None
    assert emp["last_checked_at"] == "2026-12-20"


