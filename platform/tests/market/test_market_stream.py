"""JobStream windows are incremental. A malformed response must leave the cursor alone."""
import json
import os
import sys
from unittest.mock import Mock

import pyarrow.parquet as pq
import pytest
import requests

from bronze.jobtech import ingest_stream as stream


@pytest.fixture
def window(tmp_path, monkeypatch):
    source = tmp_path / "jobtech"
    monkeypatch.setattr(stream.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(stream, "STREAM", source / "stream")
    monkeypatch.setattr(stream, "MARKET", source / "market")
    monkeypatch.setattr(stream, "STATE", stream.STREAM / "state.json")
    stream.MARKET.mkdir(parents=True)
    (stream.MARKET / "manifest_2025.json").write_text("{}")
    stream.write_json(stream.STATE, {"complete_from": "2026-01-01", "fetched_until": "2026-01-01T22:00:00"})
    monkeypatch.setattr(sys, "argv", ["ingest_stream.py", "--until", "2026-01-02T00:00"])
    monkeypatch.setattr(stream.time, "sleep", lambda _: None)
    http = Mock()
    monkeypatch.setattr(stream.rawstore, "session", lambda **kwargs: http)
    return http


def response(payload, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
    return result


@pytest.mark.parametrize("body,status", [
    ({}, 200), ([], 206), ([{"id": 1, "removed": "false"}], 200),
    ([{"id": 1}], 200), (b'[{"id":', 200),
])
def test_invalid_window_cannot_advance_state(window, body, status):
    before = stream.STATE.read_bytes()
    window.get.return_value = response(body, status)
    with pytest.raises(ValueError):
        stream.main()
    assert stream.STATE.read_bytes() == before
    assert not (stream.STREAM / "raw").exists()
    assert window.get.call_count == (stream.ATTEMPTS if isinstance(body, bytes) else 1)


def test_replay_after_failed_checkpoint_preserves_first_sighting_and_national_count(window, monkeypatch):
    before = stream.STATE.read_bytes()
    item = {"id": 123, "publication_date": "2026-01-01T22:15:00", "number_of_vacancies": "2"}
    window.get.return_value = response([item, item | {"id": "123"}, {"id": 777, "removed": True}])
    replace = os.replace

    def interrupt(source, destination):
        if destination == stream.STATE:
            raise OSError("checkpoint interrupted")
        replace(source, destination)

    with monkeypatch.context() as paused:
        paused.setattr(os, "replace", interrupt)
        with pytest.raises(OSError, match="checkpoint interrupted"):
            stream.main()
    assert stream.STATE.read_bytes() == before
    path, = (stream.STREAM / "ads").glob("*.parquet")
    first = pq.read_table(path).to_pylist()
    assert len(first) == 1
    stream.main()
    assert pq.read_table(path).to_pylist() == first
    assert json.loads(stream.STATE.read_text())["fetched_until"] == "2026-01-02T00:00:00"
    assert pq.read_table(stream.MARKET / "daily_stream.parquet").to_pylist() == [
        {"publication_date": "2026-01-01", "field_id": "all", "ads": 1, "vacancies": 2}
    ]
    assert pq.read_table(stream.MARKET / "ads_stream.parquet")["field_id"].to_pylist() == [None]
    stream.main()
    assert window.get.call_count == 2  # A fully committed window isn't requested again.
