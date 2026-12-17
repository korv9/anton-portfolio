"""Public record references and the separate private projection have different boundaries."""
import json

import duckdb
import pytest

from helpers.observability import evidence, owner


def test_trace_projects_only_published_ids_and_dates(tmp_path):
    with duckdb.connect() as db:
        db.execute("""
            create schema gold;
            create table gold.dim_job as
              select '42' canonical_job_id, true is_data_it, 'open' current_status, now() first_seen_at;
            create table gold.fact_job_ad as
              select '42' canonical_job_id, 'ats' as source, origin source_origin,
                     id external_job_id, rule match_rule, false is_duplicate,
                     date '2026-01-01' first_seen_date, date '2026-01-02' last_seen_date,
                     null::timestamp removed_at, 'private' description
              from (values ('ats-1', 'store', 'application_url'),
                           ('ats-2', 'archive', 'canonical'),
                           ('ats-3', 'store', 'private'),
                           ('https://private', 'store', 'canonical')) t(id, origin, rule)
        """)
        evidence.generate(db, tmp_path, "release")
    assert json.loads((tmp_path / "evidence.json").read_text()) == {
        "schema": 1, "dataset": "release", "truncated": False,
        "rows": [["42", "ats", "ats-1", "application_url", "2026-01-01", "2026-01-02"]],
    }


def test_private_output_is_opt_in_and_refuses_public_storage(monkeypatch):
    monkeypatch.setattr(owner, "client", lambda: pytest.fail("No network access expected"))
    monkeypatch.delenv("PLATFORM_OWNER_DIAGNOSTICS", raising=False)
    owner.main()
    monkeypatch.setenv("PLATFORM_OWNER_DIAGNOSTICS", "true")
    monkeypatch.setenv("SUBJECTS", "job_assistant")
    monkeypatch.setenv("R2_BUCKET", "public")
    with pytest.raises(ValueError, match="private warehouse"):
        owner.main()


def test_private_record_omits_raw_text_and_limits_history(tmp_path):
    folder = tmp_path / "job_assistant"
    folder.mkdir()
    (folder / "seniority.json").write_text(json.dumps({
        "ads": {"42": {"level": "mid", "quote": "private", "model": "https://private"}}
    }))
    with duckdb.connect() as db:
        db.execute("""
            create schema gold;
            create schema silver;
            create table gold.fact_job_ad as
              select '42' external_job_id, 'platsbanken' as source, 'store' source_origin,
                     null::timestamp removed_at;
            create table silver.int_job_assistant_ads as
              select '42' ad_id, 1 contact_redactions, ['private'] must_have,
                     [] nice_to_have, now() first_seen;
            create table gold.fact_job_lifecycle_event as
              select '42' external_job_id, 'platsbanken' as source,
                     'updated' event_type, now() - i * interval 1 day event_at
              from range(7) t(i);
        """)
        result = owner.records(db, tmp_path)
    assert "private" not in json.dumps(result)
    assert len(result["42"].pop("events")) == 5
    assert result == {"42": {"level": "mid", "contacts_removed": 1, "required": 1, "preferred": 0}}
