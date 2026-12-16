"""Unit tests for full-organisation ATS discovery sweep, 3-step detection, JSON-LD career pages,
HTTP 304 conditional polling, and tightened Tier 0 thresholds."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from urllib.parse import quote

import pytest

from bronze.job_assistant import ats, ats_adapters, ats_discover
from helpers.storage import rawstore


def test_build_org_queue_priority_and_revisit_windows():
    today = date(2026, 12, 9)
    candidates = [
        {"organisation_number": "5560000001", "name": "Small Tail AB", "priority": 3, "employees": 10, "revenue": 1_000_000, "ad_urls": []},
        {"organisation_number": "5560000002", "name": "Big Tail AB", "priority": 3, "employees": 500, "revenue": 900_000_000, "ad_urls": []},
        {"organisation_number": "5560000003", "name": "TED Winner AB", "priority": 2, "employees": 50, "revenue": 20_000_000, "ad_urls": []},
        {"organisation_number": "5560000004", "name": "Ad No URL AB", "priority": 1, "employees": 20, "revenue": 5_000_000, "ad_urls": []},
        {"organisation_number": "5560000005", "name": "Ad With URL AB", "priority": 1, "employees": 15, "revenue": 4_000_000, "ad_urls": ["https://careers.example.se/jobs"]},
        {"organisation_number": "5560000006", "name": "Recently Probed AB", "priority": 1, "employees": 100, "revenue": 50_000_000, "ad_urls": []},
        {"organisation_number": "5560000007", "name": "Found Recently AB", "priority": 1, "employees": 200, "revenue": 80_000_000, "ad_urls": []},
        {"organisation_number": "5560000008", "name": "Gone Board AB", "priority": 1, "employees": 80, "revenue": 40_000_000, "ad_urls": []},
    ]
    state = {
        "5560000006": {"last_probed_at": "2026-12-01", "probe_status": "no_board", "board": None},
        "5560000007": {"last_probed_at": "2026-11-15", "probe_status": "found", "board": "teamtailor/found"},
        "5560000008": {"last_probed_at": "2026-12-05", "probe_status": "found", "board": "teamtailor/gone"},
    }
    queue = ats_discover.build_org_queue(
        candidates,
        known_orgs={"5560000007", "5560000008"},
        state=state,
        today=today,
        failed_orgs={"5560000008"},
    )
    nums = [c["organisation_number"] for c in queue]
    # Priority 1 with ad_urls first, then Priority 1 without URLs (5560000008 forced re-probe + 5560000004),
    # then Priority 2 TED, then Priority 3 sorted by employees desc.
    # 5560000006 (probed 8d ago < 30d) and 5560000007 (found 24d ago < 90d) must be skipped.
    assert "5560000006" not in nums
    assert "5560000007" not in nums
    assert nums == ["5560000005", "5560000008", "5560000004", "5560000003", "5560000002", "5560000001"]


def test_detect_org_board_step1_ad_url_and_step2_jsonld_with_ssrf():
    # Step 1: Workday URL in ad_urls detected immediately with zero HTTP calls
    class NeverHttp:
        def get(self, *args, **kwargs):
            raise AssertionError("Step 1 should not issue HTTP calls")

    board, det_url, status = ats_discover.detect_org_board(
        {
            "organisation_number": "5566080668",
            "name": "Accenture AB",
            "ad_urls": ["https://accenture.wd3.myworkdayjobs.com/en-US/AccentureCareers/job/Stockholm/Data-Engineer"],
        },
        NeverHttp(),
        allow_slug_probe=False,
    )
    assert status == "found"
    assert board == "workday/wd3|accenture|AccentureCareers"
    assert det_url.startswith("https://accenture.wd3.myworkdayjobs.com/")

    # Step 2: Homepage -> /karriar -> JSON-LD JobPosting detected
    jsonld_html = """
    <html><head>
      <script type="application/ld+json">
        {"@context": "https://schema.org", "@type": "JobPosting",
         "title": "Data Engineer",
         "datePosted": "2026-12-05",
         "description": "<p>Build pipelines. Kontakta rekryterare@folksam.se</p>",
         "jobLocation": {"@type": "Place", "address": {"addressLocality": "Stockholm", "addressCountry": "SE"}}}
      </script>
    </head><body>Careers</body></html>
    """

    class FakeHttp:
        def get(self, url, **kwargs):
            if url.endswith("/robots.txt"):
                return SimpleNamespace(status_code=404, text="", headers={})
            if url == "https://folksam.se/":
                return SimpleNamespace(status_code=200, text='<a href="/karriar">Jobba hos oss</a>', headers={})
            if url == "https://folksam.se/karriar":
                return SimpleNamespace(status_code=200, text=jsonld_html, content=jsonld_html.encode(), headers={})
            return SimpleNamespace(status_code=404, text="", headers={})

    board2, det_url2, status2 = ats_discover.detect_org_board(
        {"organisation_number": "5020061619", "name": "Folksam", "domain": "folksam.se", "ad_urls": []},
        FakeHttp(),
        resolve_dns=False,
        allow_slug_probe=False,
    )
    assert status2 == "found"
    assert board2 == f"jsonld_career_page/{quote('https://folksam.se/karriar', safe='')}"
    assert det_url2 == "https://folksam.se/karriar"

    # JSON-LD adapter parses posting & redacts email PII
    parsed = ats_adapters.parse_jsonld_career_page(jsonld_html.encode(), ats.posting, page_url="https://folksam.se/karriar")
    assert len(parsed) == 1
    assert parsed[0]["title"] == "Data Engineer"
    assert parsed[0]["location"] == "Stockholm"
    assert parsed[0]["data_it"] is True
    assert "rekryterare@folksam.se" not in (parsed[0].get("description") or "")

    # SSRF guard blocks metadata IP & localhost
    with pytest.raises(ats_discover.UnsafeUrlError):
        ats_discover.validate_public_url("http://169.254.169.254/latest/meta-data/", resolve_dns=False)
    with pytest.raises(ats_discover.UnsafeUrlError):
        ats_discover.validate_public_url("http://localhost:8080/careers", resolve_dns=False)


def test_conditional_304_not_modified_and_tightened_tier0(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    seen_headers: list[dict] = []
    cached_pos = [{"title": "Data Engineer", "location": "Stockholm", "country": "SE", "remote": None,
                   "published": "2026-12-01", "url": "https://acme.example/1", "sweden": True, "data_it": True}]

    class ConditionalHttp:
        def get(self, url, **kwargs):
            seen_headers.append(dict(kwargs.get("headers") or {}))
            return SimpleNamespace(
                status_code=304,
                content=b"",
                headers={"ETag": '"v1"', "Last-Modified": "Mon, 08 Dec 2026 10:00:00 GMT"},
                raise_for_status=lambda: None,
            )

    prev = {"verified": True, "last_complete_at": "2026-12-08",
            "etag": '"v1"', "last_modified": "Mon, 08 Dec 2026 10:00:00 GMT", "positions": cached_pos}
    positions, truncated, not_mod, etag, lm = ats.read_board_conditional(
        ConditionalHttp(), "greenhouse", "acme", prev_state=prev,
    )
    assert not_mod is True
    assert truncated is False
    assert positions == cached_pos
    assert etag == '"v1"'
    assert lm == "Mon, 08 Dec 2026 10:00:00 GMT"
    assert seen_headers[0]["If-None-Match"] == '"v1"'
    assert seen_headers[0]["If-Modified-Since"] == "Mon, 08 Dec 2026 10:00:00 GMT"

    # Tightened Tier 0 threshold: percent=55 (no short spike) must NOT enter Tier 0; percent=72 or 7d=48 MUST.
    pub_dir = tmp_path / "public"
    (pub_dir / "job-assistant").mkdir(parents=True)
    (pub_dir / "job-assistant" / "signals.json").write_text(json.dumps({
        "employers": {
            "5560000010": {"percent": 55, "horizons": {"7d": 20, "14d": 30, "30d": 45}},
            "5560000011": {"percent": 72, "horizons": {"7d": 15, "14d": 25, "30d": 50}},
            "5560000012": {"percent": 40, "horizons": {"7d": 48, "14d": 52, "30d": 55}},
            "5560000013": {"percent": 45, "horizons": {"7d": 30, "14d": 58, "30d": 60}},
        }
    }), encoding="utf-8")
    from helpers.core import config as cfg
    monkeypatch.setattr(cfg, "PUBLIC", pub_dir)
    monkeypatch.setattr(cfg, "DATABASE", tmp_path / "missing.duckdb")
    sig_orgs, _ = ats._priority_orgs(date(2026, 12, 9))
    assert "5560000010" not in sig_orgs
    assert {"5560000011", "5560000012", "5560000013"} <= sig_orgs


def test_priority_orgs_reads_ted_organisations_keyed_by_ref(tmp_path, monkeypatch):
    # ted_results.py keeps organisations as {ref: {...}}; a recent award puts its company in Tier 0.
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    from helpers.core import config as cfg
    monkeypatch.setattr(cfg, "PUBLIC", tmp_path / "public")
    monkeypatch.setattr(cfg, "DATABASE", tmp_path / "missing.duckdb")
    results = tmp_path / "ted" / "results"
    results.mkdir(parents=True)
    (results / "100-2026.json").write_text(json.dumps({
        "published_date": "2026-12-01",
        "organisations": {"ORG-0001": {"company_id": "556012-5790", "name": "Vinnare AB"}},
    }), encoding="utf-8")
    _, ted_orgs = ats._priority_orgs(date(2026, 12, 9))
    assert ted_orgs == {"5560125790"}


def test_sweep_runs_after_boards_were_read_today(tmp_path, monkeypatch):
    # The boards are read once a day; a later run with a budget still sweeps organisations.
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    (tmp_path / ats.SOURCE / "positions").mkdir(parents=True)
    (tmp_path / ats.SOURCE / "boards").mkdir()
    for kind in ("boards", "positions"):
        (tmp_path / ats.SOURCE / kind / "2026-12-10.jsonl.gz").write_bytes(b"")
    for name, value in {"load_ads": {}, "latest_links": [], "searched": [], "hand_list": {},
                        "web_candidates": [], "found_boards": {}, "collect_org_candidates": []}.items():
        monkeypatch.setattr(ats, name, lambda *a, value=value, **k: value)
    swept = []
    monkeypatch.setattr(ats, "sweep_organisations",
                        lambda *a, **k: swept.append(k["max_orgs"]) or {"5560125790": {"board": "teamtailor/x"}})
    monkeypatch.setattr(ats, "read_board_conditional", lambda *a, **k: pytest.fail("boards read twice"))
    assert ats.run(http=object(), day="2026-12-10")["skipped"] == "already read today"
    assert swept == []
    result = ats.run(http=object(), day="2026-12-10", max_orgs=50)
    assert swept == [50]
    assert result["skipped"] == "already read today" and result["boards_discovered"] == 1
