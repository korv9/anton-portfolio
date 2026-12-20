"""Deterministic Bolagsverket listing, transport, archive and recovery tests."""
import io
import json
import zipfile
from types import SimpleNamespace

import pytest
import requests
from bronze.job_assistant import annual_reports as reports
from urllib3 import HTTPResponse

NUMBER = "5560360793"
OLD = "arsredovisningar/2025/26_2.zip"
NEW = "arsredovisningar/2025/26_19.zip"


def zipped(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for key, value in entries.items():
            archive.writestr(key, value)
    return buffer.getvalue()


def filing(value, extra=""):
    document = f"""<html xmlns:x="urn:xbrl">
      <x:context id="p"><x:startDate>2024-01-01</x:startDate><x:endDate>2024-12-31</x:endDate></x:context>
      <x:nonFraction name="Nettoomsattning" contextRef="p">{value}</x:nonFraction>
      {extra}
    </html>"""
    return zipped({f"{NUMBER}_2024-12-31.zip": zipped({"report.xhtml": document})})


def page(*entries, more=False):
    items = "".join(f"<Contents><Key>{k}</Key><ETag>&#34;{tag}&#34;</ETag><Size>{len(data)}</Size></Contents>"
                    for k, tag, data in entries)
    return (f'<ListBucketResult xmlns="urn:s3"><IsTruncated>{str(more).lower()}</IsTruncated>'
            f'{items}</ListBucketResult>').encode()


def response(data=b"", *, tag="v1", status=200, expected=None, **headers):
    result = requests.Response()
    result.status_code = status
    result.headers.update({"ETag": f'"{tag}"', "Content-Length": str(expected or len(data)), **headers})
    result.raw = HTTPResponse(body=io.BytesIO(data), headers=result.headers, preload_content=False)
    return result


@pytest.fixture
def batch(tmp_path, monkeypatch):
    monkeypatch.setattr(reports, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(reports, "followed", lambda: {NUMBER})
    clock = SimpleNamespace(seconds=0, waits=[])
    monkeypatch.setattr(reports, "time", SimpleNamespace(monotonic=lambda: clock.seconds, sleep=clock.waits.append))
    data = tmp_path / "annual_reports.json"
    status = tmp_path / "annual_reports_status.json"

    def run(*responses, args=(), code=0):
        queued = list(responses)
        calls = []

        def get(url, **kwargs):
            assert kwargs["stream"] and not kwargs["allow_redirects"]
            assert kwargs["timeout"][0] <= 5 and kwargs["timeout"][1] <= 15
            calls.append((url.removeprefix(reports.BASE), kwargs))
            return queued.pop(0)

        def session(*, retries):
            assert retries == 0
            return SimpleNamespace(get=get, close=lambda: None)

        monkeypatch.setattr(reports.rawstore, "session", session)
        monkeypatch.setattr("sys.argv", ["annual_reports.py", *args])
        assert reports.main() == code
        assert not queued
        return json.loads(status.read_text()), calls

    return run, data, clock


def test_numeric_filing_order_pagination_replay_and_fair_backfill(batch):
    run, data, _ = batch
    recent, older = filing(200), filing(100)
    first = page((NEW, "v1", recent), more=True)
    last = page((OLD, "v1", older))
    status, calls = run(response(first), response(last), response(recent), args=("--max-files", "1"))
    assert calls[1][1]["params"]["marker"] == NEW
    assert calls[2][0] == "/" + NEW and calls[2][1]["headers"]["If-Match"] == '"v1"'
    assert status["status"] == "partial_success" and status["files_remaining"] == 1
    assert status["bytes_received"] == len(first + last + recent)

    # This week's next filing must not starve older files in a one-file batch.
    next_key = "arsredovisningar/2025/27_1.zip"
    listing = page((NEW, "v1", recent), (OLD, "v1", older), (next_key, "v1", recent))
    progress, calls = run(response(listing), response(older), args=("--max-files", "1"))
    assert calls[1][0] == "/" + OLD
    assert progress["latest_available_file"] == next_key and progress["latest_committed_file"] == NEW
    assert json.loads(data.read_text())["companies"][NUMBER]["2024-12-31"] == {"revenue": 200, "start_date": "2024-01-01", "file": NEW}
    complete, _ = run(response(listing), response(recent))
    before = data.stat().st_mtime_ns
    cached, calls = run(response(listing))
    assert len(calls) == 1 and complete["status"] == cached["status"] == "succeeded"
    assert cached["source_updated_at"] == complete["source_updated_at"]
    assert data.stat().st_mtime_ns == before


def test_incomplete_read_charges_partial_bytes_and_rewinds_temporary_file(batch):
    run, data, clock = batch
    archive = filing(300)
    listing = page((NEW, "v1", archive))
    partial = archive[:71]
    status, _ = run(response(listing), response(partial, expected=len(archive)), response(archive))
    assert len(clock.waits) == status["retry_count"] == 1
    assert status["bytes_received"] == len(listing + partial + archive)
    assert json.loads(data.read_text())["read"] == {NEW: "v1"}


def test_unreturned_partial_bytes_also_count_on_a_broken_connection(batch, monkeypatch):
    run, data, _ = batch
    archive = filing(300)
    listing = page((NEW, "v1", archive))
    interrupted = response(archive)

    def broken(size):
        raise reports.IncompleteRead(archive[:25])

    monkeypatch.setattr(interrupted.raw, "read1", broken)
    status, _ = run(response(listing), interrupted, response(status=502), code=3)
    assert status["bytes_received"] == len(listing) + 25 and status["retry_count"] == 1
    assert not data.exists()


def test_byte_budget_prevents_first_oversized_file_and_unaffordable_retry(batch):
    run, data, _ = batch
    archive = filing(300)
    listing = page((NEW, "v1", archive))
    limit = len(listing + archive)
    status, _ = run(response(listing), args=("--gigabytes", str((limit - 1) / 1e9)), code=3)
    assert status["files_attempted"] == 0 and status["error_category"] == "byte_budget_exceeded"
    status, _ = run(response(listing), response(archive[:99], expected=len(archive)),
                    args=("--gigabytes", str(limit / 1e9)), code=3)
    assert status["bytes_received"] == len(listing) + 99
    assert not status["retry_count"] and not data.exists()


@pytest.mark.parametrize("broken", [b"corrupt ZIP", zipped({}), filing("NaN"),
                                    zipped({f"{NUMBER}_2024-12-31.zip": zipped({"report.xhtml": "<invalid"})})])
def test_invalid_archive_preserves_last_good_file_then_recovers_on_changed_etag(batch, broken):
    run, data, _ = batch
    valid = filing(300)
    listing = page((OLD, "v1", broken), (NEW, "v1", valid))
    status, _ = run(response(listing), response(valid), response(broken), code=3)
    assert status["status"] == "partial_success" and status["error_category"] == "schema_error"
    assert status["bytes_received"] == len(listing + valid + broken)
    assert status["retry_count"] == 0 and json.loads(data.read_text())["read"] == {NEW: "v1"}
    before = data.read_bytes()
    skipped, calls = run(response(listing), code=3)
    assert len(calls) == 1 and skipped["source_updated_at"] == status["source_updated_at"]
    assert data.read_bytes() == before and not skipped["last_success_at"]
    fixed = page((OLD, "v2", valid), (NEW, "v1", valid))
    recovered, _ = run(response(fixed), response(valid, tag="v2"))
    assert not recovered["failed_files"] and recovered["last_success_at"]
    assert json.loads(data.read_text())["read"] == {OLD: "v2", NEW: "v1"}


@pytest.mark.parametrize("bad", [b"", b"<html>not an S3 listing</html>", page(), b"<invalid"])
def test_broken_listing_never_claims_a_successful_check(batch, bad):
    run, data, _ = batch
    status, _ = run(response(bad), code=3)
    assert status["error_category"] == "schema_error" and not status["last_success_at"]
    assert not data.exists()


def test_incomplete_restatement_and_stale_listing_preserve_existing_figures(batch):
    run, data, _ = batch
    original = filing(100, '<x:nonFraction name="AretsResultat" contextRef="p">99</x:nonFraction>')
    incomplete = filing(200)
    initial, _ = run(response(page((OLD, "v1", original))), response(original))
    before = data.read_bytes()
    failed, _ = run(response(page((NEW, "v2", incomplete))), response(incomplete, tag="v2"), code=3)
    assert failed["last_success_at"] == initial["last_success_at"] and data.read_bytes() == before
    stale, _ = run(response(page((NEW, "v3", original))), response(original, tag="v4"), code=3)
    assert not stale["files_read"] and data.read_bytes() == before


def test_http_retries_obey_retry_after_and_never_log_bodies(batch, capsys):
    run, data, clock = batch
    listing = page((NEW, "v1", filing(100)))
    status, _ = run(response(listing), response(status=503, **{"Retry-After": "9"}),
                    response(b"private payload", status=429), code=3)
    assert status["retry_count"] == 1 and clock.waits == [9]
    assert status["error_category"] == "rate_limited" and not data.exists()
    assert "private payload" not in capsys.readouterr().out + json.dumps(status)
    status, _ = run(response(status=404), code=3)
    assert status["retry_count"] == 0


def test_expired_deadline_still_counts_last_received_chunk(batch, monkeypatch):
    run, data, clock = batch
    archive = filing(300)
    listing = page((NEW, "v1", archive))
    download = response(archive)
    read = download.raw.read1

    def late(size):
        clock.seconds += 301
        return read(size)

    monkeypatch.setattr(download.raw, "read1", late)
    status, _ = run(response(listing), download, args=("--seconds", "300", "--transfer-seconds", "150"), code=3)
    assert status["error_category"] == "time_budget_exceeded" and not data.exists()
    assert status["bytes_received"] == len(listing + archive)


def test_dont_start_another_transfer_without_room_for_it(batch, monkeypatch):
    run, _, clock = batch
    archive = filing(300)
    listing = page((NEW, "v1", archive), (OLD, "v1", archive))
    download = response(archive)
    read = download.raw.read1

    def slow(size):
        clock.seconds = 160
        return read(size)

    monkeypatch.setattr(download.raw, "read1", slow)
    status, _ = run(response(listing), download, args=("--seconds", "200"))
    assert status["files_remaining"] == status["files_read"] == 1
    assert not status["error_category"] and not status["failed_files"]


def test_failed_persistence_never_marks_a_new_etag_as_read(batch, monkeypatch):
    run, data, _ = batch
    old, new = filing(100), filing(200)
    run(response(page((NEW, "v1", old))), response(old))
    before = data.read_bytes()
    listing = page((NEW, "v2", new))
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("disk full")

        patch.setattr(reports, "write_atomic", fail)
        with pytest.raises(OSError, match="disk full"):
            run(response(listing), response(new, tag="v2"))
    assert data.read_bytes() == before
    run(response(listing), response(new, tag="v2"))
    assert json.loads(data.read_text())["read"] == {NEW: "v2"}


def test_large_transfer_and_long_batch_exceeding_legacy_150s_and_300s_limits(batch, monkeypatch):
    """Regression: legitimate large archive transfers (>150s) and multi-file batches (>300s) succeed
    under adaptive budgets while socket inactivity timeouts stay <=15s and interrupted batches preserve progress."""
    run, data, clock = batch
    a1, a2, a3 = filing(100), filing(200), filing(300)
    k3 = "arsredovisningar/2025/27_1.zip"
    listing = page((OLD, "v1", a1), (NEW, "v1", a2), (k3, "v1", a3))

    def slow_response(payload, seconds_elapsed):
        resp = response(payload)
        raw_read1 = resp.raw.read1
        advanced = False

        def _read(size):
            nonlocal advanced
            chunk = raw_read1(size)
            if not advanced:
                clock.seconds += seconds_elapsed
                advanced = True
            return chunk

        monkeypatch.setattr(resp.raw, "read1", _read)
        return resp

    # 1. Two files taking 220s each (440s total > legacy 150s transfer & 300s batch limits) both commit cleanly!
    #    Socket connect/read timeouts are asserted <=5s / <=15s inside the `batch` fixture.
    status, _ = run(
        response(listing),
        slow_response(a3, 220),
        slow_response(a1, 220),
        args=("--seconds", "2400", "--transfer-seconds", "900", "--max-files", "2"),
    )
    assert status["files_read"] == 2 and status["files_remaining"] == 1
    assert status["status"] == "partial_success" and not status["error_category"]
    assert status["estimated_runs_remaining"] == 1
    assert status["configured_seconds"] == 2400 and status["configured_transfer_seconds"] == 900
    assert set(json.loads(data.read_text())["read"]) == {k3, OLD}

    # 2. Parent step timeout propagation: PORTFOLIO_STEP_TIMEOUT_SECONDS caps effective_seconds with a 30s flush margin
    monkeypatch.setenv("PORTFOLIO_STEP_TIMEOUT_SECONDS", "500")
    done, _ = run(response(listing), response(a2), args=("--seconds", "2400", "--transfer-seconds", "900"))
    assert done["configured_seconds"] == 470 and done["status"] == "succeeded" and done["files_remaining"] == 0
