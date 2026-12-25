"""Tests for job_content requirement extraction, features.py enrichment, and tightened export checks."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import jsonschema

from bronze.job_assistant import ads as store
from gold.job_assistant import export
from helpers.job_content import required_languages, requirements, requires_clearance, work_mode
from silver.job_assistant import features

ROOT = Path(__file__).resolve().parents[3]


def _store_ad(
    ad_id: str,
    description: str,
    *,
    headline: str = "Data Engineer",
    workplace_model: str | None = None,
    must_have: list[str] | None = None,
    nice_to_have: list[str] | None = None,
    number: str = "5560360793",
) -> dict:
    raw = {
        "id": ad_id,
        "headline": headline,
        "employer": {"name": "Exempel AB", "organization_number": number},
        "workplace_address": {"municipality": "Stockholm"},
        "description": {"text": description},
        "occupation_field": {"concept_id": store.IT_FIELD},
        "publication_date": "2026-10-20T08:00:00",
        "timestamp": 1792500000000,
        "webpage_url": f"https://arbetsformedlingen.se/platsbanken/annonser/{ad_id}",
    }
    if workplace_model:
        raw["workplace_model"] = {"label": workplace_model}
    row = store.project(raw, "2026-10-23T10:00:00+00:00")
    if must_have is not None:
        row["must_have"] = must_have
    if nice_to_have is not None:
        row["nice_to_have"] = nice_to_have
    return {**row, "removed_at": None, "history": []}


def _export_ad(ad_id: str, *, removed_at: str | None = None, expired: bool = False, with_model: bool = True) -> dict:
    row = {
        "id": ad_id,
        "headline": f"Data Engineer {ad_id}",
        "employer": "Exempel AB",
        "organisation_number": "5560360793",
        "municipality": "Stockholm",
        "region": "Stockholms län",
        "occupation": "Mjukvaru- och systemutvecklare m.fl.",
        "employment_type": "Vanlig anställning",
        "working_hours": "Heltid",
        "published": "2026-10-20T08:00:00",
        "changed": None,
        "first_seen": "2026-10-20T08:05:00+00:00",
        "application_deadline": "2026-11-30T23:59:59",
        "removed_at": removed_at,
        "duplicate_of": None,
        "source_url": f"https://arbetsformedlingen.se/platsbanken/annonser/{ad_id}",
        "application_url": None,
        "expired": expired,
    }
    if with_model:
        row["workplace_model"] = "Hybridarbete"
    return row


def test_clearance_and_language_detection():
    assert requires_clearance("Tjänsten kräver att du genomgår säkerhetsprövning enligt lag.") is True
    assert requires_clearance("Befattningen är placerad i säkerhetsklass och kräver svenskt medborgarskap.") is True
    assert requires_clearance("This role requires an active security clearance.") is True
    assert requires_clearance("Swedish citizenship is required for this position.") is True
    assert requires_clearance("Ingen säkerhetsprövning krävs för denna roll.") is False
    assert requires_clearance("Security clearance is not required.") is False
    assert requires_clearance("Vi välkomnar sökande oavsett medborgarskap.") is False
    assert requires_clearance("Meriterande med erfarenhet från säkerhetsklassade verksamheter.") is False

    assert required_languages("Du har mycket goda kunskaper i svenska och engelska i tal och skrift.") == ["sv", "en"]
    assert required_languages("Flytande svenska krävs för tjänsten.") == ["sv"]
    assert required_languages("Fluent in English, written and spoken.") == ["en"]
    assert required_languages("Svenska är meriterande men inget krav.") == []
    assert required_languages("Kommunicerar obehindrat på svenska eller engelska.") == []
    assert required_languages("Swedish or EU Driver's License is required.") == []


def test_work_mode_detection():
    assert work_mode("Arbete på kontoret", "Distansarbete") == "remote"
    assert work_mode("Arbete på kontoret", "Hybridarbete") == "hybrid"
    assert work_mode("Distansarbete", "Arbete på plats") == "onsite"

    assert work_mode("Hybridarbete med två dagar i veckan på kontoret.") == "hybrid"
    assert work_mode("Vi erbjuder hybrid work och flexibla tider.") == "hybrid"
    assert work_mode("Omfattning: 50-100 % Distansarbete: 20 %.") == "hybrid"
    assert work_mode("Arbetet sker helt på distans inom Sverige.") == "remote"
    assert work_mode("This is a fully remote position.") == "remote"
    assert work_mode("Arbetet utförs huvudsakligen på plats hos kund.") == "onsite"
    assert work_mode("100% on-site; remote work is not available.") == "onsite"
    assert work_mode("Vi bygger hybrida molnmiljöer och hybrid IT-miljö.") is None


def test_requirements_handles_store_lists_and_api_dicts():
    text = (
        "Krav:\n"
        "Du har erfarenhet av Python och SQL.\n\n"
        "Meriterande:\n"
        "Det är en fördel om du kan Kubernetes."
    )
    store_ad = {"must_have": ["Docker, container-plattform", "Mjukvaruutveckling"], "nice_to_have": ["Terraform"]}
    api_ad = {"must_have": {"skills": [{"label": "Docker, container-plattform"}]}, "nice_to_have": {"skills": [{"label": "Terraform"}]}}
    for payload in (store_ad, api_ad):
        got = {r["label"]: r["strength"] for r in requirements(text, payload)["requirements"]}
        assert got["Python"] == "required"
        assert got["SQL"] == "required"
        assert got["Docker"] == "required"
        assert got["Kubernetes"] == "preferred"
        assert got["Terraform"] == "preferred"


def test_features_build_and_check_emit_structured_fields(tmp_path):
    now = datetime(2026, 10, 24, tzinfo=timezone.utc)
    ad1 = _store_ad(
        "1",
        "Krav:\nErfarenhet av Python och SQL.\nMeriterande med Docker.\n"
        "Flytande svenska och engelska i tal och skrift.\n"
        "Tjänsten kräver säkerhetsprövning.\n",
        workplace_model="Hybridarbete",
        must_have=["SQL, frågespråk"],
        nice_to_have=["Kubernetes"],
    )
    ad2 = _store_ad(
        "2",
        "Vi arbetar med Python och Databricks helt på distans.",
    )
    ads_store = {"1": ad1, "2": ad2}
    board = {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "ads": [_export_ad("1"), _export_ad("2", with_model=False)],
    }
    feat, emp = features.build(ads_store, {"1", "2"}, now)
    f1 = feat["facts"]["1"]
    assert f1["required"] == ["Python", "SQL"]
    assert f1["preferred"] == ["Docker"]
    assert f1["languages"] == ["sv", "en"]
    assert f1["clearance"] is True
    assert f1["work_mode"] == "hybrid"
    assert "remote" not in f1
    assert set(f1["required"]).isdisjoint(set(f1["preferred"]))

    f2 = feat["facts"]["2"]
    assert f2["work_mode"] == "remote"
    assert f2["remote"] is True
    assert "clearance" not in f2
    assert "languages" not in f2
    assert "required" not in f2

    assert features.problems(feat, emp, board) == []

    # Tightened check: 0 employers when ads exist fails loudly.
    assert any("no employers" in p for p in features.problems(feat, {"employers": {}}, board))

    # Validation catches invalid optional fields and non-ad required skills while accepting legacy facts.
    bad_mode = {**feat, "facts": {"1": {**f1, "work_mode": "telepathic"}}}
    assert any("work_mode" in p for p in features.problems(bad_mode, emp, board))
    bad_req = {**feat, "facts": {"1": {**f1, "required": ["Rust"]}}}
    assert any("not in ad skills" in p for p in features.problems(bad_req, emp, board))
    legacy = {**feat, "facts": {"1": {"role": "data_engineering", "remote": True}}}
    assert features.problems(legacy, emp, board) == []

    # CLI --check passes on written bundle.
    root = tmp_path / "job-assistant"
    root.mkdir()
    (root / "ads.json").write_text(json.dumps(board), encoding="utf-8")
    (root / "features.json").write_text(json.dumps(feat), encoding="utf-8")
    (root / "employers.json").write_text(json.dumps(emp), encoding="utf-8")
    res = subprocess.run(
        [sys.executable, str(ROOT / "platform/silver/job_assistant/features.py"), "--check", str(tmp_path)],
        capture_output=True, text=True, check=False,
    )
    assert res.returncode == 0, res.stdout + res.stderr


def test_export_problems_blocks_empty_or_near_empty_exports():
    now = datetime(2026, 10, 24, 12, 0, tzinfo=timezone.utc)
    stamp = (now - timedelta(minutes=5)).isoformat(timespec="seconds")

    empty = {"schema_version": 1, "generated_at": stamp, "ads": []}
    assert any("no ads" in p for p in export.problems(empty, now))

    tiny = {"schema_version": 1, "generated_at": stamp, "ads": [_export_ad(str(i)) for i in range(5)]}
    assert any("too few ads" in p for p in export.problems(tiny, now))
    assert export.problems(tiny, now, min_ads=1) == []

    all_removed = {"schema_version": 1, "generated_at": stamp, "ads": [_export_ad(str(i), removed_at="2026-10-20T10:00:00") for i in range(100)]}
    assert any("no current open ads" in p for p in export.problems(all_removed, now))

    valid = {"schema_version": 1, "generated_at": stamp, "ads": [_export_ad(str(i), with_model=(i % 2 == 0)) for i in range(100)]}
    assert export.problems(valid, now) == []


def test_preview_holds_only_the_newest_open_ads_and_matches_its_schema():
    ads = [_export_ad(str(n)) for n in range(200)]
    ads[0]["removed_at"] = "2026-10-21"
    ads[1]["expired"] = True
    ads[2]["duplicate_of"] = "3"
    data = {"schema_version": 1, "generated_at": "2026-10-23T10:00:00+00:00", "ads": ads}
    shown = export.preview(data)
    assert [a["id"] for a in shown["ads"]] == [str(n) for n in range(3, 153)]
    assert "source_url" not in shown["ads"][0]
    schema = json.loads((ROOT / "platform/schemas/delivery/job-assistant-preview.json").read_text(encoding="utf-8"))
    jsonschema.validate(shown, schema)
    assert export.preview_problems(shown, data) == []
    ads[5]["expired"] = True
    assert "e.g. 5" in export.preview_problems(shown, data)[0]


def test_safe_brief_prevents_truncation_phone_false_positive_and_preserves_pii_gate():
    # A 16-digit reference ID crossing the 280-char boundary must not be sliced into a 10-digit phone-like tail.
    prefix = "Vi söker en Data Engineer till vårt plattformsteam i Stockholm. " * 4 + "Annonsnummer: "
    assert 265 <= len(prefix) <= 275
    text = prefix + "0701234567890123 och mer text efteråt."
    brief = export._safe_brief(text, 280)
    assert brief is not None
    assert export.links_problems({
        "ads": [{"link_id": "ats-1", "source_kind": "ats", "brief": brief, "links": [{"site": "ATS", "url": "https://example.com/j/1"}]}],
    }) == []

    # Real phone numbers are still redacted.
    redacted = export._safe_brief("Ring rekryterare på 070-123 45 67 för frågor.", 280)
    assert redacted is not None and "070" not in redacted and "[kontaktuppgift utelämnad]" in redacted

    # Unredacted phone numbers in links.json are still strictly rejected with source_kind diagnostics (no PII).
    errs = export.links_problems({
        "ads": [{"link_id": "ats-2", "source_kind": "ats", "brief": "Ring 070-123 45 67", "links": [{"site": "ATS", "url": "https://example.com/j/2"}]}],
    })
    assert len(errs) == 1 and "a phone number in a summary" in errs[0] and "ats" in errs[0] and "070" not in errs[0]
