"""Offline failures must leave the previous optional snapshots readable."""
import io
import json
import zipfile
from types import SimpleNamespace

import openpyxl
import pytest
from bronze.job_assistant import companies, history, register, ted_results, varsel
from helpers.storage import ingest_run, rawstore

NUMBER = "5560360793"


def zipped(name, content):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(name, content)
    return buffer.getvalue()


def test_report_member_limits_and_crc(monkeypatch):
    archive = zipped("report.xhtml", "<html/>")
    with pytest.raises(ValueError, match="contexts"):
        companies.archive_figures(archive)
    with pytest.raises(zipfile.BadZipFile):
        companies.archive_figures(archive.replace(b"html/", b"body/"))
    with pytest.raises(ValueError, match="missing"):
        companies.archive_figures(zipped("notes.txt", "no report"))
    monkeypatch.setattr(companies, "MAX_REPORT_BYTES", 6)
    with pytest.raises(ValueError, match="oversized"):
        companies.archive_figures(archive)


def test_report_context_with_auditor_attachment_and_no_tracked_figures():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("audit.html", "<html/>")
        archive.writestr("report.xhtml", '<html xmlns:x="urn:xbrl"><x:context id="p"/></html>')
    assert companies.archive_figures(buffer.getvalue()) == {}


@pytest.mark.parametrize("answer", [None, [], [{}], [{"unknown": "changed schema"}]])
def test_company_failure_preserves_snapshot(tmp_path, monkeypatch, answer):
    monkeypatch.setattr(companies, "load_env", lambda: None)
    monkeypatch.setattr(companies, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(history, "employers", lambda start: {NUMBER: []})
    monkeypatch.setattr("sys.argv", ["companies.py"])
    for key in ("ID", "SECRET"):
        monkeypatch.setenv("BOLAGSVERKET_CLIENT_" + key, "fixture")
    token = SimpleNamespace(raise_for_status=lambda: None, json=lambda: {"access_token": "fixture" if answer is not None else ""})
    result = SimpleNamespace(status_code=200, raise_for_status=lambda: None, json=lambda: {"organisationer": answer})
    monkeypatch.setattr(rawstore, "session", lambda: SimpleNamespace(
        post=lambda *args, **kwargs: token, request=lambda *args, **kwargs: result))
    path = tmp_path / "companies.json"
    previous = json.dumps({"companies": {NUMBER: {"legal_name": "A", "reports": {"old": {}}}}})
    path.write_text(previous)
    with pytest.raises(SystemExit) as stopped:
        companies.main()
    assert stopped.value.code == ingest_run.DEGRADED
    assert path.read_text() == previous


def test_shorter_document_listing_keeps_prior_years():
    known = {"old": {"figures": {"2023-12-31": {"employees": 1}}},
             "recent": {"figures": {"2024-12-31": {"employees": 2}}}}
    client = SimpleNamespace(call=lambda *args: SimpleNamespace(json=lambda: {"dokument": [{"dokumentId": "recent"}]}))
    assert companies.reports(client, NUMBER, known) == known


@pytest.mark.parametrize("data", ["Other\n165560360793", "PeOrgNr\n165560360794"])
def test_register_rejects_missing_column_or_no_matches(data):
    with pytest.raises(ValueError, match="SCB register"):
        register.rows(zipped("data.txt", data), {NUMBER})


def test_varsel_empty_sheet_rejected_and_zero_preserved():
    book = openpyxl.Workbook()
    book.active.title = varsel.SHEET
    book.active.append(["SNI2025_AVD", None, "202512"])
    book.active.append(["A - Industry", 9, None])
    data = io.BytesIO()
    book.save(data)
    with pytest.raises(ValueError, match="no monthly"):
        varsel.sections(data.getvalue())
    book.active["C2"] = 0
    data = io.BytesIO()
    book.save(data)
    assert varsel.sections(data.getvalue())[1]["A"]["months"] == {"202512": 0}


def test_history_interrupt_resume_and_corrupt_archive_retry(tmp_path, monkeypatch):
    monkeypatch.setattr(history, "ARCHIVES", tmp_path)
    monkeypatch.setattr(history, "remote_stamp", lambda name: {"last_modified": "v1"})
    monkeypatch.setattr(rawstore, "verified_record", lambda *args: None)
    monkeypatch.setattr(rawstore, "store", lambda *args, **kwargs: pytest.fail("invalid archive stored"))
    attempts = []

    def download(name, directory):
        directory.mkdir(parents=True, exist_ok=True)
        partial = directory / "2024.jsonl.zip.part"
        target = directory / "2024.jsonl.zip"
        if not attempts:
            attempts.append(target)
            partial.write_bytes(b"partial")
            raise TimeoutError
        assert partial.read_bytes() == b"partial"
        partial.unlink()
        target.write_bytes(zipped("2024.jsonl", "{}").replace(b"{}", b"[]"))
        return target, "fixture"

    monkeypatch.setattr(history, "download", download)
    with pytest.raises(TimeoutError):
        history.ingest_counts("2024")
    with pytest.raises(zipfile.BadZipFile):
        history.ingest_counts("2024")
    assert not attempts[0].exists()


def test_ted_html_is_retried_without_replacing_prior_projection(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results, "wanted", lambda: {"1-2026": None})
    monkeypatch.setattr(ted_results, "issues", lambda *args: {})
    monkeypatch.setattr(ted_results.time, "sleep", lambda seconds: None)
    path = tmp_path / "ted/results/1-2026.json"
    path.parent.mkdir(parents=True)
    path.write_text('{"schema_version": 1}')
    response = SimpleNamespace(content=b"<html><body>Unavailable</body></html>", headers={}, status_code=200)
    result = ted_results.run(1, SimpleNamespace(get=lambda *args, **kwargs: response))
    assert result["failed_count"] == result["older_projection_left"] == 1
    assert result["failed"][0]["root"] == "html"
    assert path.read_text() == '{"schema_version": 1}'
