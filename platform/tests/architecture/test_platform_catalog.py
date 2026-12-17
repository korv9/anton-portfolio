import json

import duckdb
import pytest

from helpers.observability import catalog, publish_catalog


def test_coverage_counts_unique_active_sources_and_latest_boards():
    with duckdb.connect() as db:
        db.execute("""
            create schema gold;
            create table gold.dim_job as select * from (values
                (1, 'a', 'open', true), (2, 'a', 'open', true),
                (3, 'b', 'closed', true), (4, 'c', 'open', false)
            ) j(canonical_job_id, organisation_number, current_status, is_data_it);
            create table gold.fact_job_ad as select *, 'store' as source_origin from (values
                (1, 'ats', true, false), (1, 'ats', true, false), (1, 'job_links', true, false),
                (2, 'ats', false, false), (2, 'job_links', true, false), (2, 'jsearch', true, true),
                (3, 'ats', true, false), (4, 'ats', true, false)
            ) a(canonical_job_id, source, is_open, is_duplicate);
            create table gold.fact_career_board_daily as select * from (values
                (1, 'a', 'ok', 3), (2, 'a', 'failed', null), (2, 'b', 'ok', 0)
            ) b(date_day, board, status, position_count);
        """)
        result = catalog.coverage(db)
    assert (result["open_jobs"], result["employers"]) == (2, 1)
    assert result["sources"] == [
        dict(name="ats", jobs=1, exclusive=0, overlap=1, employers=1),
        dict(name="job_links", jobs=2, exclusive=1, overlap=1, employers=1),
    ]
    assert result["ats"] == dict(monitored=2, verified=1, failed=1, empty=1, active=0)


def test_profile_omits_free_text_and_unrecognized_values():
    with duckdb.connect() as db:
        db.execute("""
            create table fact_job_ad as select * from (values
                ('ats', 'private description'), ('private source', 'private description')
            ) a(source, description)
        """)
        table = dict(name="fact_job_ad", schema="main", layer="gold", materialization="table",
                     columns=[dict(name=n, type="VARCHAR") for n in ("source", "description")])
        detail = catalog.profile(db, table, "build")
    assert detail["sample"] == [{"source": "ats"}]
    assert "private" not in json.dumps(detail)


@pytest.mark.parametrize("invocation, error", [("other", "identity"), ("build", "evidence")])
def test_mixed_invocations_block_upload(tmp_path, invocation, error):
    catalog.save(tmp_path / "catalog.json", dict(version=1, release="r", dataset="build", tables=[]))
    catalog.save(tmp_path / "evidence.json", dict(dataset="old"))
    with pytest.raises(ValueError, match=error):
        publish_catalog.publish(None, "bucket", tmp_path, {"release": "r"}, None, None, invocation)


def test_constant_null_is_only_attributed_to_explicit_sql():
    assert catalog.null_projections(
        """select
    cast(null as varchar) as source_file,
    x as field
"""
    ) == {"source_file": 2}


def test_cache_hit_preserves_the_prior_source_success():
    with duckdb.connect() as db:
        db.execute("""
            create schema gold;
            create table gold.fact_source_run as select *, finished_at as started_at,
                1 as records_fetched, 0 as records_new, 0 as records_updated, 0 as records_closed
            from (values
                (1, 'jobtech_jobstream', 'succeeded', timestamptz '2026-02-01 03:00:00+00'),
                (2, 'jobtech_jobstream', 'skipped_cached', timestamptz '2026-02-02 03:00:00+00'),
                (3, 'unapproved', 'succeeded', timestamptz '2026-02-02 04:00:00+00')
            ) t(run_id, source, outcome, finished_at)
        """)
        sources = catalog.source_log(db)
    assert list(sources) == ["job_assistant"]
    row = sources["job_assistant"]
    assert row["last_success_at"] == "2026-02-01T03:00:00+00:00"
    assert row["status"] == "cached" and not row["metrics"]


def test_catalog_is_activated_after_details_and_only_for_the_same_release(tmp_path, monkeypatch):
    pointer = {"release": "r"}
    model = {"name": "jobs", "columns": [{"name": "id", "type": "BIGINT"}], "rows": 1}
    doc = dict(version=1, release="r", dataset="build", tables=[model], generated_at="2026-02-02", coverage=None)
    catalog.save(tmp_path / "catalog.json", doc)
    (tmp_path / "details").mkdir()
    catalog.save(tmp_path / "details/jobs.json", {"dataset": "build"})
    model["columns"][0]["type"] = "VARCHAR"
    doc["tests"] = [
        {"table": "jobs", "status": "pass"},
        {"table": "jobs", "status": "warn"},
        {"table": "jobs", "status": "pass"},
        {"table": None, "status": "fail"},
    ]
    previous = json.dumps({**doc, "dataset": "old", "generated_at": "2026-02-01", "history": []})
    uploaded = []

    class Bucket:
        def put_object(self, **args):
            assert uploaded == ["status/platform/build/details/jobs.json"]
            assert args["IfMatch"] == "prior"
            prior = json.loads(args["Body"])["history"][0]
            assert prior["test_counts"] == {"jobs": {"pass": 2, "warn": 1}}
            assert prior["changes"] == [["jobs", "id", "VARCHAR", "BIGINT"]]
            uploaded.append(args["Key"])

    active = {"job-assistant": pointer}
    monkeypatch.setattr(publish_catalog.release, "read", lambda *args: (json.dumps({"groups": active}), "etag"))
    monkeypatch.setattr(publish_catalog.release, "immutable", lambda *args: uploaded.append(args[2]))
    publish_catalog.publish(Bucket(), "bucket", tmp_path, pointer, previous, "prior", "build")
    assert uploaded[-1] == publish_catalog.INDEX
    active["job-assistant"] = {"release": "different"}
    with pytest.raises(ValueError, match="changed"):
        publish_catalog.publish(Bucket(), "bucket", tmp_path, pointer, previous, "prior", "build")


def test_catalog_retains_ten_previous_versions_and_rejects_rewinds(tmp_path, monkeypatch):
    pointer = {"release": "r"}
    monkeypatch.setattr(publish_catalog.release, "read", lambda *args: (
        json.dumps({"groups": {"job-assistant": pointer}}), "etag"))

    class Bucket:
        body = None
        writes = 0

        def put_object(self, **args):
            if self.body is None:
                assert args["IfNoneMatch"] == "*"
            else:
                assert args["IfMatch"] == "prior"
            self.body = args["Body"]
            self.writes += 1

    bucket = Bucket()

    def push(day):
        doc = dict(version=1, release="r", dataset=str(day), generated_at=f"2026-01-{day:02d}",
                   tables=[], coverage=None, tests=[{"table": "jobs", "status": "pass"}])
        catalog.save(tmp_path / "catalog.json", doc)
        publish_catalog.publish(bucket, "bucket", tmp_path, pointer, bucket.body, "prior" if bucket.body else None, str(day))

    for day in range(1, 13):
        push(day)
    push(12)
    with pytest.raises(ValueError, match="older"):
        push(1)
    assert bucket.writes == 12
    history = json.loads(bucket.body)["history"]
    assert [int(h["dataset"]) for h in history] == list(range(11, 1, -1))
    assert all(h["test_counts"] == {"jobs": {"pass": 1}} for h in history)
