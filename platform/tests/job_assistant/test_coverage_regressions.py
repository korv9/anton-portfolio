"""Regression tests for real-world ATS coverage gaps identified in the 2026-12-25 audit.

Covers:
1. Lever EU URL parsing (`jobs.eu.lever.co/seb/...` -> `lever_eu/seb`) + `api.eu.lever.co` feed + US 404->EU fallback.
2. Teamtailor 0-item RSS ghost-board guard (`nordea.teamtailor.com/jobs.rss` must not lock as `found`).
3. Curated seed boards (`ats_boards.csv`) for Swish (`teamtailor/getswish`), Svedea (`teamtailor_custom/jobb.svedea.se`), and SEB (`lever_eu/seb`).
4. Workday Sweden-facet auto-filtering when global total > 500 + `is_sweden("2 Locations", None) is None`.
5. Non-collision between Nordea requisitions 6226 (AI Scientist) and 6227 (AI Engineer) in deduplication.
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from bronze.job_assistant import ats, ats_adapters, ats_discover
from helpers.vacancy_dedup import deduplicate_listings


def test_lever_eu_url_detection_and_feed_endpoint() -> None:
    seb_url = "https://jobs.eu.lever.co/seb/99dc8ec0-0b41-487d-8f3a-c4e3fd25ce8a"
    us_url = "https://jobs.lever.co/spotify/11111111-2222-3333-4444-555555555555"

    assert ats.boards_in(seb_url) == ("lever_eu", "seb")
    assert ats_discover.detect_board_from_url(seb_url) == ("lever_eu", "seb")
    assert ats.boards_in(us_url) == ("lever", "spotify")
    assert ats_discover.detect_board_from_url(us_url) == ("lever", "spotify")

    assert "lever_eu" in ats.FEEDS
    assert ats.FEEDS["lever_eu"][0] == "https://api.eu.lever.co/v0/postings/{slug}?mode=json"


def test_legacy_lever_404_falls_back_to_lever_eu(monkeypatch: pytest.MonkeyPatch) -> None:
    """Boards stored as lever/seb before the EU split should automatically retry api.eu.lever.co on 404."""
    calls: list[str] = []

    class _Fake404Error(Exception):
        def __init__(self) -> None:
            self.response = SimpleNamespace(status_code=404)

    class _FakeResp:
        def __init__(self, status_code: int, content: bytes = b"") -> None:
            self.status_code = status_code
            self.content = content
            self.headers: dict[str, str] = {}

        def raise_for_status(self) -> None:
            if self.status_code >= 400:
                raise _Fake404Error()

    payload = json.dumps([
        {
            "id": "99dc8ec0-0b41-487d-8f3a-c4e3fd25ce8a",
            "text": "SEB Tech Trainee Programme 2027-28: Junior Engineer – AI, Innovation & Cross-Team Delivery",
            "categories": {"location": "Stockholm", "team": "Group Technology"},
            "hostedUrl": "https://jobs.eu.lever.co/seb/99dc8ec0-0b41-487d-8f3a-c4e3fd25ce8a",
            "descriptionPlain": "Join SEB AI team in Stockholm.",
            "createdAt": 1793865914793,
        }
    ]).encode("utf-8")

    class _FakeHttp:
        def get(self, url: str, **kwargs):
            calls.append(url)
            if "api.lever.co/" in url:
                return _FakeResp(404)
            if "api.eu.lever.co/" in url:
                return _FakeResp(200, payload)
            raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(ats.rawstore, "store", lambda *a, **k: None)
    monkeypatch.setattr(ats.rawstore, "record_error", lambda *a, **k: None)

    found, truncated, not_modified, _, _ = ats.read_board_conditional(
        _FakeHttp(), "lever", "seb", resolve_dns=False
    )
    assert len(calls) == 2
    assert "api.lever.co/v0/postings/seb" in calls[0]
    assert "api.eu.lever.co/v0/postings/seb" in calls[1]
    assert not truncated and not not_modified
    assert len(found) == 1
    assert "99dc8ec0" in found[0]["url"]
    assert found[0]["sweden"] is True
    assert found[0]["data_it"] is True


def test_teamtailor_empty_rss_slug_probe_rejected() -> None:
    """A 200 OK Teamtailor RSS feed with 0 <item> entries (like nordea.teamtailor.com) must return None."""
    empty_rss = b'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>Nordea</title></channel></rss>'
    active_rss = (
        b'<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel>'
        b"<title>Swish</title><item><title>Data Engineer</title></item></channel></rss>"
    )
    assert ats_discover.board_name("teamtailor", empty_rss) is None
    assert ats_discover.board_name("teamtailor", active_rss) == "Swish"


def test_curated_ats_boards_include_swish_svedea_seb() -> None:
    boards_csv = Path(ats.HAND)
    with boards_csv.open(encoding="utf-8", newline="") as f:
        rows = {(r["system"], r["slug"]): r for r in csv.DictReader(f)}

    assert ("lever_eu", "seb") in rows
    assert ("teamtailor", "getswish") in rows
    assert ("teamtailor_custom", "jobb.svedea.se") in rows


def test_is_sweden_handles_workday_multi_location_placeholders() -> None:
    assert ats.is_sweden("2 Locations", None) is None
    assert ats.is_sweden("3 Locations", None) is None
    assert ats.is_sweden("1 Location", None) is None
    assert ats.is_sweden("Stockholm", None) is True
    assert ats.is_sweden("London, UK", None) is False
    assert ats.is_sweden("2 Locations", "FI") is False


def test_workday_auto_applies_sweden_facet_when_global_total_exceeds_cap() -> None:
    """Large global Workday boards (>500 jobs) should switch to Sweden-filtered pagination."""
    posted_facets: list[dict] = []

    class _FakeResp:
        def __init__(self, data: dict) -> None:
            self.status_code = 200
            self.content = json.dumps(data).encode("utf-8")
            self.headers: dict[str, str] = {}

        def raise_for_status(self) -> None:
            pass

    global_page = {
        "total": 4200,
        "facets": [
            {
                "facetParameter": "locationCountry",
                "values": [
                    {"descriptor": "United States", "id": "us-id"},
                    {"descriptor": "Sweden", "id": "se-id"},
                ],
            }
        ],
        "jobPostings": [
            {
                "title": "Global Role",
                "externalPath": "/job/US/Global-Role_R1",
                "locationsText": "New York",
                "bulletFields": ["R1"],
            }
        ],
    }
    sweden_page = {
        "total": 1,
        "facets": [],
        "jobPostings": [
            {
                "title": "Graduate & Junior AI & Data Professionals",
                "externalPath": "/job/Stockholm/Graduate-AI_R00358899",
                "locationsText": "Stockholm",
                "bulletFields": ["R00358899"],
            }
        ],
    }

    class _FakeHttp:
        def post(self, url: str, json: dict, **kwargs):
            posted_facets.append(json["appliedFacets"])
            if not json["appliedFacets"]:
                return _FakeResp(global_page)
            assert json["appliedFacets"] == {"locationCountry": ["se-id"]}
            return _FakeResp(sweden_page)

    rows, truncated, _ = ats_adapters.fetch_workday(
        _FakeHttp(),
        "wd103|accenture|AccentureCareers",
        ats.posting,
        max_pages=25,
    )
    assert posted_facets == [{}, {"locationCountry": ["se-id"]}]
    assert truncated is False
    assert len(rows) == 1
    assert rows[0]["title"] == "Graduate & Junior AI & Data Professionals"
    assert rows[0]["sweden"] is True
    assert rows[0]["data_it"] is True


def test_nordea_6226_and_6227_do_not_collide_in_dedup() -> None:
    listings = [
        {
            "id": "31552681",
            "source": "platsbanken",
            "headline": "Associate Forward Deployed AI Scientist",
            "employer": "Nordea Bank Abp, filial i Sverige",
            "organisation_number": "5164111683",
            "municipality": "Stockholm",
            "region": "Stockholms län",
            "published": "2026-10-05",
            "first_seen": "2026-10-05",
            "last_seen": "2026-12-25",
            "url": "https://careers.nordea.com/job-invite/6226/",
            "application_url": "https://careers.nordea.com/job-invite/6226/",
            "requisition_id": "6226",
            "status": "open",
            "is_active": True,
            "data_it": True,
        },
        {
            "id": "ats-nordea-6227",
            "source": "ats",
            "headline": "Associate Forward Deployed AI Engineer",
            "employer": "Nordea Bank Abp, filial i Sverige",
            "organisation_number": "5164111683",
            "municipality": "Stockholm",
            "region": "Stockholms län",
            "published": "2026-12-01",
            "first_seen": "2026-12-25",
            "last_seen": "2026-12-25",
            "url": "https://careers.nordea.com/job/Stockholm-Associate-Forward-Deployed-AI-Engineer-111-46/1444244733/",
            "application_url": "https://careers.nordea.com/job/Stockholm-Associate-Forward-Deployed-AI-Engineer-111-46/1444244733/",
            "requisition_id": "6227",
            "status": "open",
            "is_active": True,
            "data_it": True,
        },
    ]
    canonical = deduplicate_listings(listings, max_days_apart=45)
    assert len(canonical) == 2
