"""Verify provenance, recoverable checkpoints and public error records without network I/O."""
import json
from types import SimpleNamespace

import pytest
from helpers.core import io
from helpers.storage import checkpoints, rawstore


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    return tmp_path


@pytest.mark.parametrize("tail", [b"", b"\n", b'\n{"torn":"\xc3'])
def test_jsonl_append_repairs_only_torn_tail(raw, tail):
    log = raw / "runs.jsonl"
    log.write_bytes(b'{"id":1}' + tail)
    rawstore.append_jsonl(log, {"id": 2})
    assert [json.loads(line) for line in log.read_bytes().splitlines()] == [{"id": 1}, {"id": 2}]


def test_failed_fetch_preserves_provenance_and_actual_freshness(raw, monkeypatch):
    monkeypatch.setenv("GITHUB_RUN_ID", "301")
    monkeypatch.setenv("PORTFOLIO_SUBJECT", "job_enrichment")
    path = raw / "example" / "a.json"
    path.parent.mkdir()
    path.write_bytes(b"{}")
    stamp = "2024-01-01T00:00:00+00:00"
    previous = {"path": "a.json", "sha256": rawstore.sha256(b"{}"), "fetched_at": stamp,
                "changed": True, "bytes": 2}
    rawstore.append_manifest("example", previous)
    assert rawstore.verified_record("example", "a.json") == previous
    error = RuntimeError("private-response")
    error.response = SimpleNamespace(status_code=503)
    rawstore.record_error("example", "a.json", "https://example.invalid/?key=private-token", error)
    assert rawstore.verified_record("example", "a.json") == previous
    summary = rawstore.fetch_summary("example", since="2024-01-02")
    assert summary["last_attempt_at"] > summary["fetched_at"] == stamp
    assert (summary["errors"], summary["fetched"], summary["bytes"]) == (1, 0, 2)
    manifest = path.parent / "_manifest.jsonl"
    line = manifest.read_text(encoding="utf-8").splitlines()[-1]
    assert "private" not in line
    assert json.loads(line)["http_status"] == 503
    assert json.loads(line)["subject"] == "job_enrichment"
    # A restore outside this process must invalidate its cached manifest index.
    manifest.write_text(json.dumps(previous | {"sha256": "bad"}) + "\n")
    assert rawstore.verified_record("example", "a.json") is None


def test_checkpoint_write_failure_keeps_previous_cursor(raw, monkeypatch):
    checkpoints.commit_checkpoint("jobstream", checkpoint_type="cursor", checkpoint_value="before")

    def fail(*_):
        raise PermissionError

    monkeypatch.setattr(io.os, "replace", fail)
    monkeypatch.setattr(io.time, "sleep", lambda _: None)
    with pytest.raises(PermissionError):
        checkpoints.commit_checkpoint("jobstream", checkpoint_type="cursor", checkpoint_value="after")
    assert checkpoints.get_checkpoint("jobstream")["checkpoint_value"] == "before"
    assert not list(checkpoints.state_dir().glob("*.tmp"))


@pytest.mark.parametrize("bad", ['{"torn":', "[]", '{"other":"wrong"}'])
def test_corrupt_registry_cannot_silently_drop_other_sources(raw, bad):
    checkpoints.state_dir().mkdir()
    path = checkpoints.checkpoints_path()
    path.write_text(bad)
    with pytest.raises(ValueError):
        checkpoints.commit_checkpoint("jobstream", checkpoint_type="cursor", checkpoint_value="after")
    assert path.read_text() == bad


def test_public_source_run_has_error_category_without_exception_details(raw):
    checkpoints.record_source_run(source_id="jobstream", outcome="failed", started_at="2026-01-01",
                                  error_code="TimeoutError", error_message="private", http_status=503)
    line = checkpoints.source_runs_path().read_text()
    assert "private" not in line
    assert json.loads(line)["error_code"] == "TimeoutError"
    assert json.loads(line)["http_status"] == 503


def test_304_requires_matching_verified_payload(raw, monkeypatch):
    monkeypatch.delenv("PORTFOLIO_FULL_REFRESH", raising=False)
    url = "https://example.invalid/a"
    path = rawstore.store("example", "a.json", b"[]", url=url, served={"ETag": '"abc"'})
    requests = []

    def get(url, headers, timeout):
        requests.append(headers)
        return SimpleNamespace(status_code=304, headers={})

    http = SimpleNamespace(get=get)
    assert rawstore.fetch(http, "example", "a.json", url) == path
    assert requests == [{"If-None-Match": '"abc"'}]
    with pytest.raises(ValueError, match="304 without"):
        rawstore.fetch(http, "example", "a.json", url, headers={"Accept": "text/plain"})
    assert requests[-1] == {"Accept": "text/plain"}
    path.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="304 without"):
        rawstore.fetch(http, "example", "a.json", url)
    assert requests[-1] is None


@pytest.mark.parametrize(("status", "data"), [(206, b"[]"), (200, b""), (200, b'{"private"')])
def test_partial_or_invalid_response_keeps_stored_data_without_logging_payload(raw, status, data):
    url = "https://example.invalid/a?token=private"
    path = rawstore.store("example", "a.json", b"[1]", url="https://example.invalid/a")
    response = SimpleNamespace(status_code=status, content=data, raise_for_status=lambda: None)
    with pytest.raises(ValueError) as error:
        rawstore.fetch(SimpleNamespace(get=lambda *_, **kw: response), "example", "a.json", url)
    assert "private" not in str(error.value)
    assert path.read_bytes() == b"[1]"
