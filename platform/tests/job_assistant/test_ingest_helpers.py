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


def test_stg_company_api_duckdb_precedence() -> None:
    import duckdb

    with duckdb.connect(":memory:") as db:
        rows = db.execute("""
            with file as (
                select cast('{"companies": {"5567037485": {"legal_name": "Example AB", "registered_date": "2010-01-01"}}}' as json) -> 'companies' as companies
            ),
            entries as (
                select e.key as number, e.value as company
                from (
                    select unnest(map_entries(cast(companies as map(varchar, json)))) as e
                    from file
                    where companies is not null
                )
            )
            select number, company ->> 'legal_name', try_cast(company ->> 'registered_date' as date)
            from entries
        """).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "5567037485"
    assert rows[0][1] == "Example AB"


def test_team_building_signal_and_cpv_contract_roles() -> None:
    from helpers.job_content import team_building_signal
    from helpers.job_roles import contract_roles

    # Real team-building / expansion signals are captured with exact quote.
    assert team_building_signal("Du kommer att bygga upp ett nytt datateam i Stockholm under våren.") is not None
    assert team_building_signal("You will build out a team of data engineers and scale our data platform.") is not None
    # Generic career-growth boilerplate is rejected.
    assert team_building_signal("Hos oss får du växa tillsammans med ett fantastiskt team.") is None
    assert team_building_signal("We help you grow with a team of friendly colleagues.") is None

    # CPV sub-codes supplement vague procurement titles.
    roles = contract_roles("Ramavtal IT-tjänster 2026", cpv_codes=["72310000", "72212482"])
    names = [r[0] for r in roles]
    assert "data_engineer" in names
    assert "bi_developer" in names


def test_signals_explain_and_press_feed_parsing() -> None:
    from datetime import date
    from bronze.job_assistant import press
    from gold.job_assistant import signals

    s = {
        "days": {"5560360793": ["2026-11-25"]},
        "ted": {"5560360793": ["2026-11-20"]},
        "boards": {"5560360793": 2},
        "elsewhere": {"5560360793": ["2026-11-18"]},
    }
    reasons, fresh = signals.explain("5560360793", date(2026, 12, 5), s)
    assert fresh is True
    assert any("TED IT award" in r for r in reasons)
    assert any("career board" in r for r in reasons)

    rss = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>Knowit har tecknat avtal om ny dataplattform med nordisk bank</title>
        <description>Knowit har valts som leverantor for att bygga en ny dataplattform i Azure och Databricks med Power BI.</description>
        <link>https://news.cision.com/se/knowit/r/example</link>
        <pubDate>Thu, 04 Dec 2026 08:00:00 GMT</pubDate>
      </item>
      <item>
        <title>Inbjudan till Q3 presentation</title>
        <description>Vali presenterar kvartalsrapport.</description>
        <link>https://news.cision.com/se/knowit/r/q3</link>
        <pubDate>Wed, 03 Dec 2026 08:00:00 GMT</pubDate>
      </item>
    </channel></rss>"""
    events = press.parse_feed(rss, "5563910354", "Knowit AB", "https://news.cision.com/se/knowit/rss")
    assert len(events) == 1
    assert events[0]["kind"] == "new_deal"
    assert events[0]["published"] == "2026-12-04"
    assert "Databricks" in events[0]["skills"]
    assert any(r[0] == "data_engineer" for r in events[0]["roles"])

    # Deduplication merges sources when the same press release appears in a second feed.
    dup = [{**events[0], "sources": ["https://mirror.example/rss"]}]
    merged = press.merge_events(events, dup)
    assert len(merged) == 1
    assert len(merged[0]["sources"]) == 2




