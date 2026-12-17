"""Failure and replay at the boundaries between upstream HTTP, snapshots and checkpoints."""
import json
from datetime import datetime
from unittest.mock import Mock

import pytest
import requests

from bronze.job_assistant import ads, jsearch, links
from helpers.storage import checkpoints, rawstore


def ad(key="42", **changes):
    return {"id": key, "headline": "Developer", "publication_date": "2026-10-01",
            "timestamp": "1792500000000", **changes}


@pytest.fixture
def store(monkeypatch, tmp_path):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ads, "pause", Mock())
    root = tmp_path / "job_assistant"
    rows = {}
    ads.apply(rows, [ad()], "2026-10-20T08:00:00Z")
    ads.save_ads(root / "ads.json", rows)
    ads.write_atomic(root / "state.json", {"fetched_until": "2026-10-20T10:00:00"})
    return root


def response(payload, status=200, retry=None):
    value = requests.Response()
    value._content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    value.status_code = status
    value.url = "https://example.org/search"
    if retry:
        value.headers["Retry-After"] = str(retry)
    return value


def test_isolated_stream_and_reconciliation_replay(store, monkeypatch):
    http = Mock()
    http.get.return_value = response([ad(43, occupation_field=[{"concept_id": ads.IT_FIELD}],
                                         workplace_address=[{"region": "Vastra"}], employer=None)])
    sweep = Mock(side_effect=[TimeoutError(), [ad("42", headline="Older"), ad("44")]])
    monkeypatch.setattr(ads, "bootstrap", sweep)
    until = datetime(2026, 10, 20, 11)
    ads.run(until, http=http, mode="stream")
    sweep.assert_not_called()
    cursor = checkpoints.get_checkpoint("jobtech_jobstream")
    with pytest.raises(TimeoutError):
        ads.run(until, http=http, mode="reconcile")
    assert checkpoints.get_checkpoint("jobtech_jobstream") == cursor
    assert checkpoints.get_checkpoint("jobtech_jobstream", "reconcile")["status"] == "failed"
    ads.run(until, http=http, mode="reconcile")
    assert ads.run(until, http=http, mode="reconcile")["outcome"] == "skipped_cached"
    last = json.loads((store.parent / "_state/source_runs.jsonl").read_text().splitlines()[-1])
    assert (last["source_id"], last["outcome"]) == ("jobtech_jobsearch", "skipped_cached")
    assert sweep.call_count == 2 and http.get.call_count == 1
    rows = ads.load_ads(store / "ads.json")
    assert rows["42"]["headline"] == "Developer" and rows["43"]["region"] == "Vastra"
    assert rows["44"]["duplicate_of"] == "42"
    assert len((store / "runs.jsonl").read_text().splitlines()) == 1


@pytest.mark.parametrize("body", [b"{", b"\xff", {"error": 503}, [None], [ad(None)],
                                  [ad(removed="false")], [ad(publication_date="wrong")],
                                  [ad(application_deadline={})], [ad(occupation_field=12)],
                                  [ad(removed=True, removed_date=None)]])
def test_bad_stream_window_does_not_replace_data_or_cursor(store, body):
    http = Mock()
    http.get.return_value = response(body)
    files = [store / name for name in ("ads.json", "state.json")]
    before = [p.read_bytes() for p in files]
    with pytest.raises(ValueError):
        ads.run(datetime(2026, 10, 20, 11), http=http, mode="stream")
    assert [p.read_bytes() for p in files] == before
    assert http.get.call_count == 1


def test_stream_retry_after_and_remaining_attempts(store):
    http = Mock()
    http.get.side_effect = [response({}, 429, 72), response({}, 503), response([], 206)]
    with pytest.raises(ValueError, match="complete response"):
        ads.fetch(http, "stream", {}, "test")
    assert [args[0][0] for args in ads.pause.call_args_list] == [72, ads.SPACING]
    http.get.side_effect = [response({}, 429, 300)]
    with pytest.raises(requests.HTTPError):
        ads.fetch(http, "stream", {}, "test")
    assert http.get.call_count == 4


def test_initial_empty_search_or_missing_store_blocks_publication(store, monkeypatch):
    (store / "ads.json").unlink()
    with pytest.raises(ValueError, match="no ad store"):
        ads.run(datetime(2026, 10, 20, 11), mode="stream")
    (store / "state.json").unlink()
    checkpoints.checkpoints_path().unlink()
    monkeypatch.setattr(ads, "bootstrap", lambda *_: [])
    with pytest.raises(ValueError, match="no current ads"):
        ads.run(datetime(2026, 10, 20, 11), mode="stream")
    assert not (store / "state.json").exists()


def test_interrupted_state_write_replays_without_duplicate_history(store, monkeypatch):
    http = Mock()
    http.get.return_value = response([ad(43)])
    until = datetime(2026, 10, 20, 11)
    with monkeypatch.context() as patch:
        patch.setattr(ads, "write_atomic", Mock(side_effect=OSError()))
        with pytest.raises(OSError):
            ads.run(until, http=http, mode="stream")
    first = ads.load_ads(store / "ads.json")["43"]
    assert checkpoints.get_checkpoint("jobtech_jobstream")["checkpoint_value"] == "2026-10-20T10:00:00"
    ads.run(until, http=http, mode="stream")
    assert ads.load_ads(store / "ads.json")["43"] == first
    assert http.get.call_count == 2


def test_jsearch_preserves_last_file_and_resumes_queries_after_interruption(store, monkeypatch):
    monkeypatch.setattr(jsearch, "QUERIES", ["one", "two"])
    monkeypatch.delenv("PORTFOLIO_FULL_REFRESH", raising=False)
    http = Mock()
    done = rawstore.RAW / jsearch.SOURCE / "jobs.json"
    ads.write_atomic(done, {"day": "2026-01-01", "jobs": [{"id": "previous"}]})
    answer = response({"status": "OK", "data": {"jobs": [{"job_id": "j1", "job_title": "Developer"}]}})
    http.get.side_effect = [answer, response({"status": "OK", "data": {"jobs": [{}]}}), answer]
    with pytest.raises(ValueError, match="job_id"):
        jsearch.run(http, key="fixture")
    assert json.loads(done.read_bytes())["jobs"] == [{"id": "previous"}]
    assert not checkpoints.get_checkpoint("jsearch")
    assert len(jsearch.run(http, key="fixture")) == 1
    done.unlink()
    assert jsearch.run(http, key="fixture") is None
    assert json.loads(done.read_bytes())["jobs"][0]["id"] == "j1"
    assert http.get.call_count == 3


def test_empty_jsearch_or_links_index_is_not_a_complete_day(store, monkeypatch):
    http = Mock()
    http.get.return_value = response({"status": "OK", "data": {"jobs": []}})
    with pytest.raises(ValueError, match="no jobs"):
        jsearch.run(http, key="fixture")
    assert not (rawstore.RAW / jsearch.SOURCE / "jobs.json").exists()
    monkeypatch.setattr(rawstore, "session", lambda: http)
    monkeypatch.setattr("sys.argv", ["links.py"])
    with pytest.raises(ValueError, match="no snapshot dates"):
        links.main()
    assert links.project({"id": 9, "ssyk_lvl4": 2512})["link_id"] == "9"
    with pytest.raises(ValueError, match="invalid id"):
        links.project({"id": {}, "ssyk_lvl4": 2512})


def test_interrupted_redaction_resumes_after_completed_batch(store, monkeypatch):
    from silver.job_assistant import names

    rows = {}
    ads.apply(rows, [ad(str(i)) for i in range(101)], "2026-10-20T08:00:00Z")
    path = store / "ads.json"
    ads.save_ads(path, rows)
    monkeypatch.setattr(names, "store_dir", lambda: store)
    monkeypatch.setattr(names, "model", lambda: None)
    monkeypatch.setattr("sys.argv", ["names.py"])
    spans = Mock(side_effect=[[] for _ in range(100)] + [TimeoutError(), []])
    monkeypatch.setattr(names, "spans", spans)
    with pytest.raises(TimeoutError):
        names.main()
    assert sum("names_checked" in row and bool(row["names_checked"]) for row in ads.load_ads(path).values()) == 100
    names.main()
    assert spans.call_count == 102
