"""Sprint 3.2 regression tests: rotating discovery queue, adaptive cooldowns, Teamtailor RSS
pagination, partial-drop closure guard, immutable first-touch attribution, Job Growth reconciliation,
SAFE_ID board completeness fix, annual_reports last_collection_at propagation, and Tavily efficiency.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb

from bronze.job_assistant import ats, ats_discover, employer_discovery, web_discovery
from helpers.observability import intelligence


def test_rotating_queue_prioritizes_domain_ready_and_is_starvation_free():
    today = date(2026, 12, 20)
    candidates = [
        {"organisation_number": "5560000001", "name": "Agency AB", "domain": "agency.se", "is_intermediary": True, "priority": 1, "priority_score": 90.0},
        {"organisation_number": "5560000002", "name": "NoDomain AB", "domain": None, "is_intermediary": False, "priority": 1, "priority_score": 80.0, "ad_urls": ["https://platsbanken.se/1"]},
        {"organisation_number": "5560000003", "name": "FreshDomain AB", "domain": "fresh.se", "is_intermediary": False, "priority": 3, "priority_score": 40.0},
        {"organisation_number": "5560000004", "name": "OlderRetry AB", "domain": "older.se", "is_intermediary": False, "priority": 1, "priority_score": 95.0},
        {"organisation_number": "5560000005", "name": "Cooldown AB", "domain": "cool.se", "is_intermediary": False, "priority": 1, "priority_score": 99.0},
    ]
    state = {
        "5560000004": {"last_probed_at": "2026-11-01", "next_eligible_at": "2026-12-01", "attempt_count": 1, "probe_status": "no_board"},
        "5560000005": {"last_probed_at": "2026-12-19", "next_eligible_at": "2027-01-18", "attempt_count": 1, "probe_status": "no_board"},
    }
    queue = ats_discover.build_org_queue(candidates, set(), state, today)
    ids = [c["organisation_number"] for c in queue]
    # Cooldown org excluded; fresh domain-ready non-intermediary comes first, then due retry, then domain-less, then agency
    assert "5560000005" not in ids
    assert ids == ["5560000003", "5560000004", "5560000002", "5560000001"]


def test_adaptive_cooldown_and_domain_change_invalidation():
    today = date(2026, 12, 20)
    assert ats_discover.compute_next_eligible_at(today, "found") == "2027-03-20"
    assert ats_discover.compute_next_eligible_at(today, "no_board", failure_category="rate_limited", attempt_count=1) == "2026-12-22"
    assert ats_discover.compute_next_eligible_at(today, "no_board", failure_category="rate_limited", attempt_count=2) == "2026-12-24"
    assert ats_discover.compute_next_eligible_at(today, "no_board", failure_category="access_restricted", attempt_count=1) == "2027-01-10"
    assert ats_discover.compute_next_eligible_at(today, "no_board", career_page_pattern="custom_html_no_ats", attempt_count=1) == "2027-01-19"

    # Domain change invalidates cooldown for unresolved employer
    entry = {
        "last_probed_at": "2026-12-19",
        "next_eligible_at": "2027-01-18",
        "last_probed_domain": "old-domain.se",
        "probe_status": "no_board",
        "board": None,
    }
    assert not ats_discover.is_due_for_probe(entry, today, current_domain="old-domain.se")
    assert ats_discover.is_due_for_probe(entry, today, current_domain="new-domain.se")


def test_slug_probe_throttle_does_not_abort_domain_probing(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("helpers.storage.rawstore.RAW", tmp_path)
    today = date(2026, 12, 20)
    calls: list[tuple[str, bool]] = []

    def fake_detect(cand, http, *, allow_slug_probe=True, **kwargs):
        calls.append((cand["organisation_number"], allow_slug_probe))
        if cand["organisation_number"] == "5560000010" and allow_slug_probe:
            raise ats_discover.Throttled("teamtailor")
        return {
            "board": "teamtailor/second" if cand["organisation_number"] == "5560000011" else None,
            "detected_url": "https://second.teamtailor.com/jobs.rss" if cand["organisation_number"] == "5560000011" else None,
            "probe_status": "found" if cand["organisation_number"] == "5560000011" else "no_board",
            "discovery_method": "homepage_link" if cand["organisation_number"] == "5560000011" else None,
            "career_page_found": cand["organisation_number"] == "5560000011",
            "failure_category": None,
            "career_page_pattern": "ats_feed" if cand["organisation_number"] == "5560000011" else "none",
        }

    monkeypatch.setattr(ats_discover, "detect_org_board_detailed", fake_detect)
    cands = [
        {"organisation_number": "5560000010", "name": "First AB", "domain": "first.se", "priority_score": 80.0},
        {"organisation_number": "5560000011", "name": "Second AB", "domain": "second.se", "priority_score": 70.0},
    ]
    state, stats = ats_discover.sweep_organisations_with_stats(cands, set(), today, max_orgs=10, http=object())
    assert stats["slug_probe_throttled"] is True
    assert stats["orgs_probed"] == 2
    assert stats["boards_found_this_run"] == 1
    assert state["5560000011"]["board"] == "teamtailor/second"
    assert calls == [("5560000010", True), ("5560000010", False), ("5560000011", False)]


def _make_teamtailor_rss(start: int, count: int) -> bytes:
    items = []
    for i in range(start, start + count):
        items.append(
            f"<item><title>Data Engineer {i}</title>"
            f"<link>https://acme.teamtailor.com/jobs/{i}-data-engineer</link>"
            f"<guid>job-{i}</guid><pubDate>Mon, 15 Dec 2026 09:00:00 +0000</pubDate></item>"
        )
    return f'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>{"".join(items)}</channel></rss>'.encode("utf-8")


class _FakeResp:
    def __init__(self, content: bytes, status_code: int = 200, headers: dict | None = None):
        self.content = content
        self.status_code = status_code
        self.headers = headers or {}


def test_teamtailor_rss_pagination_recovers_beyond_100(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("helpers.storage.rawstore.RAW", tmp_path)
    monkeypatch.setattr(ats.time, "sleep", lambda _s: None)
    requested: list[str] = []

    def fake_get(http, url: str, *, etag=None, last_modified=None):
        requested.append(url)
        if "offset=100" in url:
            return _FakeResp(_make_teamtailor_rss(100, 35))
        return _FakeResp(_make_teamtailor_rss(0, 100), headers={"ETag": '"v1"'})

    monkeypatch.setattr(ats, "_get_with_retry", fake_get)
    rows, truncated, not_mod, _etag, _lm = ats.read_board_conditional(object(), "teamtailor", "acme")
    assert len(rows) == 135
    assert truncated is False
    assert not_mod is False
    assert len(requested) == 2 and "offset=100" in requested[1]
    assert ats._board_completeness("teamtailor", len(rows), truncated) == "complete"


def test_teamtailor_rss_host_ignoring_offset_marked_likely_truncated(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("helpers.storage.rawstore.RAW", tmp_path)
    monkeypatch.setattr(ats.time, "sleep", lambda _s: None)

    def fake_get(http, url: str, *, etag=None, last_modified=None):
        # Returns identical first 100 items even when offset=100 is requested
        return _FakeResp(_make_teamtailor_rss(0, 100))

    monkeypatch.setattr(ats, "_get_with_retry", fake_get)
    rows, truncated, _nm, _etag, _lm = ats.read_board_conditional(object(), "teamtailor_custom", "jobs.acme.se")
    assert len(rows) == 100
    assert truncated is True
    assert ats._board_completeness("teamtailor_custom", len(rows), truncated) == "likely_truncated"


def test_ats_health_counts_workday_and_jsonld_without_safe_id_drop_and_sanitizes_urls(tmp_path: Path):
    con = duckdb.connect(":memory:")
    con.execute("create schema gold")
    con.execute("""
        create table gold.fact_career_board_daily (
            date_day date, board varchar, system varchar, employer_as_written varchar,
            organisation_number varchar, sources varchar[], status varchar,
            position_count integer, is_truncated boolean
        )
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
        ('2026-12-20', 'teamtailor/acme', 'teamtailor', 'Acme AB', '5561234567', ['store'], 'ok', 12, false),
        ('2026-12-20', 'workday/wd103|us|tobii_dynavox', 'workday', 'Tobii AB', '5566139654', ['discovered'], 'ok', 5, false),
        ('2026-12-20', 'jsonld_career_page/https%3A%2F%2Fkarriar.exempel.se%2Flediga-jobb', 'jsonld_career_page', 'Exempel AB', '5569876543', ['discovered'], 'ok', 4, false)
    """)

    res = intelligence._ats_health(con, tmp_path)
    assert res["grain_summary"]["polled_boards"] == 3
    assert res["grain_summary"]["active_boards"] == 3
    assert res["grain_summary"]["employers_with_current_ats_board"] == 3
    assert sum(res["categories"].values()) == 3
    raw_json = json.dumps(res)
    assert "https://" not in raw_json and "https%3A" not in raw_json
    board_ids = {b["board"] for b in res["boards"]}
    assert "teamtailor/acme" in board_ids
    assert any(b.startswith("workday/") and "|" not in b for b in board_ids)
    assert any(b.startswith("jsonld_career_page/karriar.exempel.se#") for b in board_ids)


def test_annual_reports_last_collection_at_propagated_to_source_health(tmp_path: Path):
    from datetime import datetime, timedelta, timezone

    recent_ts = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="seconds")
    con = duckdb.connect(":memory:")
    ar_doc = {
        "progress": {
            "processed_archives": 734,
            "remaining_archives": 376,
            "files_read_last_run": 12,
            "status": "partial_success",
            "source_updated_at": recent_ts,
            "last_checked_at": recent_ts,
            "last_success_at": recent_ts,
        }
    }
    sh = intelligence._source_health(
        con,
        tmp_path,
        source_intel={"discovery_funnel": {}},
        ats_health={"categories": {}, "completeness": {}},
        annual_reports=ar_doc,
    )
    assert sh["annual_reports"]["last_collection_at"] == recent_ts
    assert sh["annual_reports"]["last_full_success_at"] == recent_ts
    assert sh["annual_reports"]["reason_code"] == "backlog_in_progress"
    assert sh["annual_reports"]["health"] == "healthy"


def test_job_growth_exact_set_reconciliation_zero_unexplained(tmp_path: Path):
    con = duckdb.connect(":memory:")
    con.execute("create schema gold")
    con.execute("""
        create table gold.dim_job (
            canonical_job_id varchar, canonical_source varchar, current_status varchar,
            is_data_it boolean, first_seen_date date, application_deadline_date date,
            merged_ids_json varchar
        )
    """)
    con.execute("""
        create table gold.fact_job_ad (
            canonical_job_id varchar, source varchar, board varchar,
            is_open boolean, is_data_it boolean, is_duplicate boolean
        )
    """)
    con.execute("""
        create table gold.fact_career_board_daily (date_day date, board varchar, status varchar)
    """)
    con.execute("""
        create table gold.fact_job_lifecycle_event (canonical_job_id varchar, event_type varchar, event_date date)
    """)

    from datetime import datetime, timedelta, timezone

    today = datetime.now(timezone.utc).date()
    yesterday_s = (today - timedelta(days=1)).isoformat()
    today_s = today.isoformat()
    future_s = (today + timedelta(days=20)).isoformat()
    earlier_s = (today - timedelta(days=10)).isoformat()

    # Snapshot 1 (opening: 4 open jobs: j1 stays, j2 closes, j3 merges into j1, j4 board fails)
    con.execute(f"""
        insert into gold.dim_job values
        ('j1', 'platsbanken', 'open', true, '{earlier_s}', '{future_s}', null),
        ('j2', 'platsbanken', 'open', true, '{earlier_s}', '{future_s}', null),
        ('j3', 'ats', 'open', true, '{earlier_s}', '{future_s}', null),
        ('j4', 'ats', 'open', true, '{earlier_s}', '{future_s}', null)
    """)
    con.execute("""
        insert into gold.fact_job_ad values
        ('j3', 'ats', 'teamtailor/old', true, true, false),
        ('j4', 'ats', 'teamtailor/flaky', true, true, false)
    """)
    con.execute(f"""
        insert into gold.fact_career_board_daily values
        ('{yesterday_s}', 'teamtailor/old', 'ok'),
        ('{yesterday_s}', 'teamtailor/flaky', 'ok')
    """)

    g1 = intelligence._job_growth(con, "ds-1", tmp_path)
    assert g1["availability"] == "collecting_baseline"
    assert g1["windows"]["latest_comparable"]["availability"] == "insufficient_history"

    # Snapshot 2 (closing: j1 stays + absorbs j3, j2 closed, j4 board failed, j5 added existing, j6 added new board, j7 reopened)
    con.execute("delete from gold.dim_job")
    con.execute(f"""
        insert into gold.dim_job values
        ('j1', 'platsbanken', 'open', true, '{earlier_s}', '{future_s}', '["j3"]'),
        ('j2', 'platsbanken', 'closed', true, '{earlier_s}', '{future_s}', null),
        ('j4', 'ats', 'closed', true, '{earlier_s}', '{future_s}', null),
        ('j5', 'platsbanken', 'open', true, '{today_s}', '{future_s}', null),
        ('j6', 'ats', 'open', true, '{today_s}', '{future_s}', null),
        ('j7', 'platsbanken', 'open', true, '{earlier_s}', '{future_s}', null)
    """)
    con.execute("delete from gold.fact_job_ad")
    con.execute("insert into gold.fact_job_ad values ('j6', 'ats', 'teamtailor/brandnew', true, true, false)")
    con.execute("delete from gold.fact_career_board_daily")
    con.execute(f"""
        insert into gold.fact_career_board_daily values
        ('{today_s}', 'teamtailor/old', 'ok'),
        ('{today_s}', 'teamtailor/flaky', 'failed'),
        ('{today_s}', 'teamtailor/brandnew', 'ok')
    """)
    con.execute(f"insert into gold.fact_job_lifecycle_event values ('j7', 'reopened', '{today_s}')")

    g2 = intelligence._job_growth(con, "ds-2", tmp_path)
    assert g2["availability"] == "available"
    w = g2["windows"]["latest_comparable"]
    assert w["availability"] == "available"
    assert w["opening_active"] == 4
    assert w["closing_active"] == 4
    assert w["added_existing_sources"] == 1
    assert w["added_newly_discovered_sources"] == 1
    assert w["reopened"] == 1
    assert w["removed_confirmed_closed"] == 1
    assert w["removed_dedup_merge"] == 1
    assert w["removed_source_unavailable"] == 1
    assert w["unexplained_diff"] == 0


def test_web_discovery_excludes_reachmee_and_keeps_400_cap():
    assert web_discovery.DEFAULT_MONTHLY_CAP == 400
    assert all("reachmee" not in p for p in web_discovery.ATS_PATTERNS)
    pool = web_discovery.build_query_pool(gap_regions=["Stockholm"])
    assert all("reachmee" not in item["query"] for item in pool)
