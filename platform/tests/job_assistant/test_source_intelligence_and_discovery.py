"""Tests for Steg 4: mart_source_performance SQL metrics, budget-gated web_discovery.py
(query rotation, caps, SSRF filtering, safe no-op), and adaptive ATS polling."""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import duckdb

from bronze.job_assistant import ats, web_discovery
from helpers.storage import checkpoints, rawstore

ROOT = Path(__file__).resolve().parents[3]


def test_mart_source_performance_metrics_on_synthetic_dataset():
    sql_path = ROOT / "platform/gold/job_assistant/mart_source_performance.sql"
    raw_sql = sql_path.read_text(encoding="utf-8")
    sql = re.sub(r"\{\{\s*config\([^)]*\)\s*\}\}", "", raw_sql)
    sql = re.sub(r"\{\{\s*ref\(\s*'([^']+)'\s*\)\s*\}\}", r"\1", sql)

    con = duckdb.connect(":memory:")
    # Job 1: Platsbanken (first, latency 2h) + ATS (second, latency 6h) -> shared
    # Job 2: Platsbanken only (exclusive, latency 4h)
    # Job 3: JSearch only (exclusive, latency 10h)
    # Job 4: Non-IT ATS listing (data_it = false) -> must be excluded from Data/IT metrics
    con.execute("""
        create table int_canonical_jobs (
            canonical_job_id varchar, published_at varchar, first_seen_at varchar,
            source_count bigint, data_quality_score double, data_it boolean
        );
        insert into int_canonical_jobs values
            ('j1', '2026-12-06T08:00:00', '2026-12-06T10:00:00', 2, 1.0, true),
            ('j2', '2026-12-06T08:00:00', '2026-12-06T12:00:00', 1, 0.8, true),
            ('j3', '2026-12-06T08:00:00', '2026-12-06T18:00:00', 1, 0.6, true),
            ('j4', '2026-12-06T08:00:00', '2026-12-06T14:00:00', 1, 0.7, false);

        create table fact_job_ad (
            canonical_job_id varchar, source varchar, external_job_id varchar,
            first_seen_at timestamp, first_seen_date date
        );
        insert into fact_job_ad values
            ('j1', 'platsbanken', 'pb-1', '2026-12-06T10:00:00', '2026-12-06'),
            ('j1', 'ats', 'ats-1', '2026-12-06T14:00:00', '2026-12-06'),
            ('j2', 'platsbanken', 'pb-2', '2026-12-06T12:00:00', '2026-12-06'),
            ('j3', 'jsearch', 'js-3', '2026-12-06T18:00:00', '2026-12-06'),
            ('j4', 'ats', 'ats-non-it', '2026-12-06T14:00:00', '2026-12-06');

        create table int_source_runs (source_id varchar, run_day date, outcome varchar);
        insert into int_source_runs values
            ('jobtech_jobstream', current_date, 'succeeded'),
            ('jobtech_jobstream', current_date, 'failed'),
            ('jsearch', current_date, 'succeeded');
    """)

    rows = {
        (r[0], r[1]): r
        for r in con.execute(f"""
            select window_label, source, total_listings, unique_canonical_jobs, exclusive_jobs,
                   first_finder_count, first_finder_share, median_discovery_latency_hours,
                   overlap_matrix_json, data_quality_avg, run_success_rate, error_rate
            from ({sql})
        """).fetchall()
    }
    pb = rows[("all", "platsbanken")]
    assert pb[2] == 2  # total_listings
    assert pb[3] == 2  # unique_canonical_jobs
    assert pb[4] == 1  # exclusive_jobs (j2 only)
    assert pb[5] == 2  # first_finder_count (j1 + j2)
    assert pb[6] == 1.0  # first_finder_share
    assert pb[7] == 3.0  # median(2h, 4h)
    assert json.loads(pb[8]) == {"ats": 0.5}
    assert pb[10] == 0.5  # 1 succeeded / 2 runs
    assert pb[11] == 0.5  # 1 failed / 2 runs

    ats_row = rows[("all", "ats")]
    assert ats_row[4] == 0  # exclusive_jobs = 0 (j1 shared with Platsbanken)
    assert ats_row[5] == 0  # first_finder_count = 0
    assert json.loads(ats_row[8]) == {"platsbanken": 1.0}

    js = rows[("all", "jsearch")]
    assert js[4] == 1  # exclusive_jobs = 1 (j3)
    assert js[7] == 10.0  # latency 10h
    assert json.loads(js[8]) == {}


def test_web_discovery_disabled_by_default_and_enforces_caps_rotation_and_ssrf(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.delenv("WEB_DISCOVERY_PROVIDER", raising=False)
    monkeypatch.delenv("WEB_DISCOVERY_API_KEY", raising=False)

    # Disabled by default: zero HTTP calls
    class _NeverHttp:
        def get(self, *a, **k):
            raise AssertionError("HTTP must not be called when disabled")

    assert web_discovery.run(http=_NeverHttp()) is None

    # Broad query pool spans multiple sectors & unresolved employers
    pool = web_discovery.build_query_pool(
        gap_regions=["Västerbottens län", "Norrbottens län"],
        unresolved_employers=[("5560360793", "Nordic Logistics AB")],
    )
    joined = "\n".join(q["query"] for q in pool)
    assert "sjuksköterska" in joined
    assert "Nordic Logistics AB" in joined

    # Mock Brave responses with a mix of valid ATS URLs and SSRF-blocked URLs
    called_queries: list[str] = []

    class _MockBraveHttp:
        def get(self, url, params=None, headers=None, timeout=30):
            called_queries.append(params["q"])
            body = {
                "web": {
                    "results": [
                        {"url": "https://nordiclogistics.teamtailor.com/jobs/123"},
                        {"url": "https://volvogroup.wd3.myworkdayjobs.com/en-US/External/job/1"},
                        {"url": "http://169.254.169.254/latest/meta-data/"},
                        {"url": "http://127.0.0.1/admin"},
                    ]
                }
            }
            return type("R", (), {
                "content": json.dumps(body).encode(),
                "raise_for_status": lambda self: None,
                "json": lambda self: body,
            })()

    res1 = web_discovery.run(
        http=_MockBraveHttp(), provider="brave", api_key="test-key",
        max_queries=2, monthly_cap=3, today="2026-12-07", pool=pool,
    )
    assert res1["queries"] == 2
    assert res1["new_boards"] == 2
    cands = json.loads((tmp_path / "job_ats" / "web_candidates.json").read_text(encoding="utf-8"))["candidates"]
    urls = [c["url"] for c in cands]
    assert not any("169.254.169.254" in u or "127.0.0.1" in u for u in urls)
    assert any(c["board"] == "teamtailor/nordiclogistics" for c in cands)
    assert any(c["board"] == "workday/wd3|volvogroup|External" for c in cands)

    # Run 2 rotates to next queries and stops at monthly cap (only 1 remaining of 3)
    res2 = web_discovery.run(
        http=_MockBraveHttp(), provider="brave", api_key="test-key",
        max_queries=2, monthly_cap=3, today="2026-12-07", pool=pool,
    )
    assert res2["queries"] == 1
    assert len(set(called_queries)) == 3  # rotated without repeating

    # Run 3 hits monthly cap -> returns None with zero extra calls
    assert web_discovery.run(
        http=_NeverHttp(), provider="brave", api_key="test-key",
        max_queries=2, monthly_cap=3, today="2026-12-07", pool=pool,
    ) is None
    assert checkpoints.get_checkpoint("web_discovery", "monthly_budget:2026-12")["checkpoint_value"] == "3"


def test_adaptive_rank_prioritizes_hot_boards_and_throttles_long_inactive():
    today = date(2026, 12, 7)
    found = {
        ("teamtailor", "stale"): {"organisation_number": "5560000001", "sources": ["store"]},
        ("teamtailor", "normal"): {"organisation_number": "5560000002", "sources": ["store"]},
        ("teamtailor", "hot_ted"): {"organisation_number": "5560000003", "sources": ["store"]},
        ("teamtailor", "active_recent"): {"organisation_number": "5560000004", "sources": ["store"]},
    }
    board_state = {
        "teamtailor/stale": {"last_complete_at": "2026-12-06", "inactive_since": "2026-09-01"},
        "teamtailor/normal": {"last_complete_at": "2026-12-06", "last_active_at": "2026-11-01"},
        "teamtailor/hot_ted": {"last_complete_at": "2026-12-06", "inactive_since": "2026-09-01"},
        "teamtailor/active_recent": {"last_complete_at": "2026-12-06", "last_active_at": "2026-12-05"},
    }
    to_poll, throttled = ats.adaptive_rank(
        found, board_state, today, ted_orgs={"5560000003"},
    )
    assert throttled == [("teamtailor", "stale")]
    # Hot TED award & recently active boards come before normal board
    assert to_poll.index(("teamtailor", "hot_ted")) < to_poll.index(("teamtailor", "normal"))
    assert to_poll.index(("teamtailor", "active_recent")) < to_poll.index(("teamtailor", "normal"))
