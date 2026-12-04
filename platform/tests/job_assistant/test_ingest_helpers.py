"""Unit tests for shared Bronze ingestion helpers and atomic write guarantees."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from bronze.job_assistant.ads import write_atomic
from helpers.core.io import write_jsonl_gz
from helpers.storage import ingest_run


def test_write_jsonl_gz_deterministic_and_atomic(tmp_path: Path) -> None:
    target = tmp_path / "positions.jsonl.gz"
    rows = [{"b": 2, "a": 1}, {"b": 4, "a": 3}]
    write_jsonl_gz(target, rows)
    first_bytes = target.read_bytes()

    # Deterministic mtime=0 gzip output across identical writes.
    write_jsonl_gz(target, rows)
    assert target.read_bytes() == first_bytes

    decoded = [json.loads(line) for line in gzip.decompress(first_bytes).decode("utf-8").splitlines()]
    assert decoded == rows

    # Invalid NaN payload must raise and leave the existing good archive untouched.
    with pytest.raises(ValueError):
        write_jsonl_gz(target, [{"bad": float("nan")}])
    assert target.read_bytes() == first_bytes


def test_write_atomic_rejects_nan_and_preserves_existing_file(tmp_path: Path) -> None:
    target = tmp_path / "state.json"
    write_atomic(target, {"ok": True})
    before = target.read_text(encoding="utf-8")

    with pytest.raises(ValueError):
        write_atomic(target, {"bad": float("inf")})
    assert target.read_text(encoding="utf-8") == before


def test_ingest_run_status_and_daily_gate(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = tmp_path / "status.json"
    assert ingest_run.read_status(status) == {}

    # Corrupted status file does not crash recovery runs.
    status.write_text("{truncated", encoding="utf-8")
    assert ingest_run.read_status(status) == {}

    ingest_run.record_ok(status, {"jobs": 12, "day": "2026-12-04"}, stamp="2026-12-04T10:00:00+00:00")
    assert ingest_run.already_ran_today(status, today="2026-12-04") is True
    assert ingest_run.already_ran_today(status, today="2026-12-05") is False

    # PORTFOLIO_FULL_REFRESH bypasses the daily skip gate.
    monkeypatch.setenv("PORTFOLIO_FULL_REFRESH", "1")
    assert ingest_run.already_ran_today(status, today="2026-12-04") is False
    monkeypatch.delenv("PORTFOLIO_FULL_REFRESH")

    # Recording an error preserves previous last_ok metadata.
    ingest_run.record_error(status, RuntimeError("rate limited"), stamp="2026-12-04T12:00:00+00:00")
    saved = ingest_run.read_status(status)
    assert saved["last_ok"] == "2026-12-04T10:00:00+00:00"
    assert saved["last_error"] == "2026-12-04T12:00:00+00:00"
    assert "RuntimeError: rate limited" in saved["error"]


def test_silver_employers_deadline_and_empty_guards() -> None:
    from datetime import datetime, timezone
    from silver.job_assistant import employers

    # Exact Stockholm timestamp comparison matches int_job_assistant_ads.sql.
    ad_same_day = {"application_deadline": "2026-12-04T10:00:00"}
    assert employers.passed(ad_same_day, datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)) is False  # 09:00 CET
    assert employers.passed(ad_same_day, datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)) is True  # 11:00 CET

    # Empty ads list and missing employer names never crash aggregation.
    empty = employers.build_employers([], {}, {}, datetime(2026, 12, 4, tzinfo=timezone.utc), "2026-12-04T00:00:00+00:00", set(), {})
    assert empty["employers"] == {}
    assert len(empty["months"]) >= 1


def test_bolagsverket_parse_organisation_verified_schema() -> None:
    from bronze.job_assistant.companies import parse_organisation

    sample = {
        "avregistreradOrganisation": None,
        "avregistreringsorsak": None,
        "pagaendeAvvecklingsEllerOmstruktureringsforfarande": None,
        "organisationsdatum": {"registreringsdatum": "1897-02-08"},
        "organisationsform": {"kod": "AB", "klartext": "Aktiebolag"},
        "naringsgrenOrganisation": {"sni": [{"kod": "62010", "klartext": "Dataprogrammering"}]},
        "verksamOrganisation": {"kod": "JA"},
        "verksamhetsbeskrivning": {"beskrivning": "  Software   engineering. "},
        "postadressOrganisation": {"postadress": {"postort": "STOCKHOLM"}},
        "organisationsnamn": {
            "organisationsnamnLista": [
                {"namn": "Example AB", "organisationsnamntyp": {"kod": "FORETAGSNAMN"}},
                {"namn": "Example Brand", "organisationsnamntyp": {"kod": "SARS_FORNAMN"}},
            ]
        },
    }
    parsed = parse_organisation(sample, "https://gw.api.bolagsverket.se/vardefulla-datamangder/v1/organisationer")
    assert parsed["legal_name"] == "Example AB"
    assert parsed["trade_names"] == ["Example Brand"]
    assert parsed["registered_date"] == "1897-02-08"
    assert parsed["form"] == "Aktiebolag"
    assert parsed["form_code"] == "AB"
    assert parsed["active"] is True
    assert parsed["insolvency_warning"] is False
    assert parsed["business_description"] == "Software engineering."
    assert parsed["hq_city"] == "STOCKHOLM"
    assert parsed["sni"] == [{"code": "62010", "text": "Dataprogrammering"}]


