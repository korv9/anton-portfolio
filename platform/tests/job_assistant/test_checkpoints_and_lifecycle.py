"""Tests for unified checkpoints, append-only source_runs, lifecycle transitions, and R2 sync safety."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import duckdb
import pytest

from bronze.job_assistant import ads as store
from helpers.storage import checkpoints, rawstore, warehouse_store

ROOT = Path(__file__).resolve().parents[3]


def test_checkpoint_commit_and_failure_preserves_cursor(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    assert checkpoints.get_checkpoint("jsearch") is None

    # Legacy fallback without overwriting disk
    migrated = checkpoints.get_checkpoint("jobtech_jobstream", legacy_value="2026-12-01T10:00:00", checkpoint_type="stream_date")
    assert migrated is not None
    assert migrated["checkpoint_value"] == "2026-12-01T10:00:00"
    assert migrated["migrated_from_legacy"] is True

    # Commit advances cursor atomically
    run1 = checkpoints.new_run_id()
    committed = checkpoints.commit_checkpoint(
        "jobtech_jobstream", checkpoint_type="stream_date",
        checkpoint_value="2026-12-01T16:00:00", last_run_id=run1, status="ok",
    )
    assert committed["checkpoint_value"] == "2026-12-01T16:00:00"
    assert committed["status"] == "ok"

    # Failure preserves previous cursor value
    run2 = checkpoints.new_run_id()
    failed = checkpoints.record_checkpoint_failure(
        "jobtech_jobstream", checkpoint_type="stream_date", last_run_id=run2, status="failed",
    )
    assert failed["checkpoint_value"] == "2026-12-01T16:00:00"
    assert failed["status"] == "failed"
    assert failed["last_run_id"] == run2


def test_ads_run_migrates_legacy_state_and_does_not_advance_cursor_on_error(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(store, "pause", lambda _s: None)
    ja = tmp_path / "job_assistant"
    ja.mkdir(parents=True)
    # Seed legacy state.json so bootstrap is NOT triggered
    (ja / "state.json").write_text(json.dumps({"fetched_until": "2026-12-06T10:00:00", "reconciled_on": "2026-12-06"}))
    rows = {}
    store.apply(rows, [{"id": "1", "headline": "Developer", "publication_date": "2026-11-01",
                        "timestamp": 1793500000000}], "2026-12-01T10:00:00Z")
    store.save_ads(ja / "ads.json", rows)

    class _FailingHttp:
        def get(self, url, timeout=900, params=None):
            raise RuntimeError("JobStream 503 outage")

    with pytest.raises(RuntimeError, match="JobStream 503"):
        store.run(datetime(2026, 12, 6, 12, 0, 0), http=_FailingHttp())

    # Cursor must remain at legacy value and never advance on failure
    cp = checkpoints.get_checkpoint("jobtech_jobstream")
    assert cp is not None
    assert cp["status"] == "failed"
    assert cp["checkpoint_value"] == "2026-12-06T10:00:00"

    # source_runs.jsonl recorded the failed run
    runs_file = tmp_path / "_state" / "source_runs.jsonl"
    assert runs_file.is_file()
    entries = [json.loads(line) for line in runs_file.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(entries) == 1
    assert entries[0]["source_id"] == "jobtech_jobstream"
    assert entries[0]["outcome"] == "failed"
    assert entries[0]["cursor_before"] == "2026-12-06T10:00:00"
    assert entries[0]["cursor_after"] == "2026-12-06T10:00:00"
    assert entries[0]["error_code"] == "RuntimeError"

    # Now succeed: legacy cursor is respected and committed to _state/checkpoints.json
    class _OkHttp:
        def get(self, url, timeout=900, params=None):
            return type("R", (), {"content": b"[]", "raise_for_status": lambda self: None})()

    rec = store.run(datetime(2026, 12, 6, 12, 0, 0), http=_OkHttp())
    assert rec["outcome"] == "ok"
    cp_ok = checkpoints.get_checkpoint("jobtech_jobstream")
    assert cp_ok["checkpoint_value"] == "2026-12-06T12:00:00"
    assert cp_ok["status"] == "ok"


def test_lifecycle_events_sql_transitions_across_sources():
    """Verify discovered -> updated -> missing_in_feed -> closed -> reopened -> merged in DuckDB."""
    sql_path = ROOT / "platform/gold/job_assistant/fact_job_lifecycle_event.sql"
    raw_sql = sql_path.read_text(encoding="utf-8")
    # Strip Jinja config and replace {{ ref('name') }} and macros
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
        r"\{\{\s*safe_external_id\(\s*\"'([^']+)'\"\s*,\s*'([^']+)'\s*\)\s*\}\}",
        lambda m: (
            f"case when regexp_full_match('{m.group(1)}' || cast({m.group(2)} as varchar), '^[0-9A-Za-z_-]{{1,80}}$') "
            f"then '{m.group(1)}' || cast({m.group(2)} as varchar) "
            f"else '{m.group(1)}' || left(sha256(cast({m.group(2)} as varchar)), 16) end"
        ),
        sql,
    )

    con = duckdb.connect(":memory:")
    # 1. Platsbanken: new -> changed (updated) -> removed (closed) -> changed (reopened)
    con.execute("""
        create table int_job_assistant_ads (ad_id varchar, duplicate_of varchar, published timestamp, history varchar);
        insert into int_job_assistant_ads values (
            'pb1', null, '2026-12-01 08:00:00',
            '[{"at":"2026-12-01T08:00:00Z","event":"new","hash":"h1"},'
            '{"at":"2026-12-02T08:00:00Z","event":"changed","hash":"h2"},'
            '{"at":"2026-12-03T08:00:00Z","event":"removed","hash":null},'
            '{"at":"2026-12-04T08:00:00Z","event":"changed","hash":"h3"}]'
        );
    """)

    # 2. ATS: ok on day 1 (present), failed on day 2 (ignored!), ok day 3 (absent -> missing_in_feed),
    #         ok day 4 (absent -> closed), ok day 5 (present -> reopened)
    con.execute("""
        create table int_org_career_board_days (day date, board varchar, status varchar, truncated boolean);
        insert into int_org_career_board_days values
            ('2026-12-01', 'teamtailor/acme', 'ok', false),
            ('2026-12-02', 'teamtailor/acme', 'failed', false),
            ('2026-12-03', 'teamtailor/acme', 'ok', false),
            ('2026-12-04', 'teamtailor/acme', 'ok', false),
            ('2026-12-05', 'teamtailor/acme', 'ok', false),
            ('2026-12-06', 'teamtailor/acme', 'ok', true),
            ('2026-12-07', 'teamtailor/acme', 'ok', true),
            ('2026-12-08', 'teamtailor/acme', 'ok', false);
        create table int_org_career_positions (day date, board varchar, url varchar, published date, counts boolean);
        insert into int_org_career_positions values
            ('2026-12-01', 'teamtailor/acme', 'https://acme.teamtailor.com/jobs/42', '2026-12-01', true),
            ('2026-12-05', 'teamtailor/acme', 'https://acme.teamtailor.com/jobs/42', '2026-12-01', true),
            ('2026-12-08', 'teamtailor/acme', 'https://acme.teamtailor.com/jobs/42', '2026-12-01', false);
    """)

    # 3. JobAd Links (empty) + JSearch (open, not in today's top-10 -> must NOT emit closed!)
    con.execute("""
        create table int_job_links_ads (
            link_id varchar, first_snapshot date, last_snapshot date, content_versions int,
            removed_on date, published date, content_hash varchar, ingested_at timestamptz
        );
        create table int_jsearch_ads (jsearch_id varchar, first_seen_at date, posted date, ingested_at timestamptz);
        insert into int_jsearch_ads values ('js1', '2026-12-01', '2026-12-01', null);
        create table int_canonical_jobs (canonical_job_id varchar, current_status varchar, closed_at varchar);
        insert into int_canonical_jobs values ('jsearch-js1', 'open', null);
        create table int_job_ad (
            canonical_job_id varchar, source varchar, external_job_id varchar,
            match_rule varchar, match_confidence double, first_seen_at timestamptz,
            first_seen_date date, last_seen_date date, published_date date, ingested_at timestamptz
        );
        insert into int_job_ad values
            ('pb1', 'jsearch', 'jsearch-js2', 'application_url', 0.95, null, '2026-12-02', '2026-12-02', '2026-12-02', null);
        create table int_source_runs (
            run_id varchar, source_id varchar, run_day date, started_at timestamptz, finished_at timestamptz
        );
        insert into int_source_runs values
            ('run-pb-1', 'jobtech_jobstream', '2026-12-01', '2026-12-01T07:59:00Z', '2026-12-01T08:05:00Z'),
            ('run-ats-1', 'ats_boards', '2026-12-01', '2026-12-01T06:00:00Z', '2026-12-01T06:15:00Z');
    """)

    rows = con.execute(f"select source, event_type, cast(event_date as varchar), run_id from ({sql}) order by source, event_date, event_type").fetchall()
    pb_types = [t for s, t, _, _ in rows if s == "platsbanken"]
    assert pb_types == ["discovered", "updated", "closed", "reopened"]
    assert [r for s, t, _, r in rows if s == "platsbanken" and t == "discovered"] == ["run-pb-1"]

    ats_seq = [(t, d) for s, t, d, _ in rows if s == "ats"]
    assert ats_seq == [
        ("discovered", "2026-12-01"),
        ("missing_in_feed", "2026-12-03"),
        ("closed", "2026-12-04"),
        ("reopened", "2026-12-05"),
    ]
    assert [r for s, t, _, r in rows if s == "ats" and t == "discovered"] == ["run-ats-1"]

    js_types = [t for s, t, _, _ in rows if s == "jsearch"]
    assert "discovered" in js_types
    assert "merged" in js_types
    assert "closed" not in js_types  # top-10 absence never closes JSearch


def test_record_source_run_persists_github_run_id(tmp_path, monkeypatch):
    monkeypatch.setattr(checkpoints.rawstore, "RAW", tmp_path)
    monkeypatch.setenv("GITHUB_RUN_ID", "99887766")
    row = checkpoints.record_source_run(
        source_id="jobtech_jobstream",
        outcome="succeeded",
        started_at="2026-12-16T10:00:00+00:00",
    )
    assert row["github_run_id"] == "99887766"
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    row_local = checkpoints.record_source_run(
        source_id="jobtech_jobstream",
        outcome="succeeded",
        started_at="2026-12-16T11:00:00+00:00",
    )
    assert row_local["github_run_id"] is None


def test_warehouse_store_syncs_state_and_blocks_local_only_pii(tmp_path, monkeypatch):
    monkeypatch.setattr(warehouse_store, "RAW", tmp_path)
    (tmp_path / "_state").mkdir(parents=True)
    (tmp_path / "_state" / "checkpoints.json").write_text("{}")
    (tmp_path / "_state" / "source_runs.jsonl").write_text("{}\n")
    (tmp_path / "job_assistant" / "raw").mkdir(parents=True)
    (tmp_path / "job_assistant" / "raw" / "stream-secret.json.gz").write_bytes(b"pii")
    (tmp_path / "jobtech" / "stream" / "raw").mkdir(parents=True)
    (tmp_path / "jobtech" / "stream" / "raw" / "stream-secret.json.gz").write_bytes(b"pii")

    uploaded: list[str] = []

    class _FakeS3:
        class exceptions:
            class ClientError(Exception):
                def __init__(self):
                    self.response = {"Error": {"Code": "404"}}

        def head_object(self, Bucket, Key):
            raise self.exceptions.ClientError()

        def put_object(self, *, Bucket, Key, Body, Metadata, IfNoneMatch):
            assert IfNoneMatch == "*"
            uploaded.append(Key)

    warehouse_store.push_tree(_FakeS3(), "bucket", "raw")
    assert "warehouse/raw/_state/checkpoints.json" in uploaded
    assert "warehouse/raw/_state/source_runs.jsonl" in uploaded
    assert not any("job_assistant/raw/" in k for k in uploaded)
    assert not any("jobtech/stream/raw/" in k for k in uploaded)
