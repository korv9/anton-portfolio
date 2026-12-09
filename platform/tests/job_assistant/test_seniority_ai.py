"""Unit tests for Workers AI seniority & missing role classification (silver/job_assistant/seniority.py)."""
from __future__ import annotations

import json
from types import SimpleNamespace

from silver.job_assistant import features, seniority


class _FakeResp:
    def __init__(self, payload: dict, status_code: int = 200):
        self._payload = payload
        self.status_code = status_code
        self.ok = 200 <= status_code < 300
        self.headers = {"content-type": "application/json"}

    def json(self) -> dict:
        return self._payload


class _FakeHttp:
    def __init__(self, answers: list[dict]):
        self.answers = list(answers)
        self.calls = 0

    def post(self, url, timeout=120, json=None):
        self.calls += 1
        item = self.answers.pop(0)
        return _FakeResp({
            "success": True,
            "result": {
                "response": item["response"],
                "usage": {"prompt_tokens": 300, "completion_tokens": 40},
            },
        })


def test_needs_classification_targets_unspecified_open_ads_only():
    assert seniority.needs_classification({
        "id": "1",
        "headline": "Data Engineer",
        "description": "Vi bygger dataplattform i molnet.",
    }) is True
    assert seniority.needs_classification({
        "id": "2",
        "headline": "Senior Data Engineer",
        "description": "Minst 5 års erfarenhet.",
    }) is False
    assert seniority.needs_classification({
        "id": "3",
        "headline": "Data Engineer",
        "description": "Ingen erfarenhet nämnd.",
        "removed_at": "2026-12-01T00:00:00Z",
    }) is False


def test_ask_verifies_verbatim_quote_and_rejects_hallucination(tmp_path, monkeypatch):
    monkeypatch.setattr(seniority, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-test")
    text = "Title: Utvecklare\nDu får en mentor och ett strukturerat introduktionsprogram."
    http = _FakeHttp([
        {"response": json.dumps({"level": "graduate", "role": "software", "quote": "mentor och ett strukturerat introduktionsprogram"})},
        {"response": json.dumps({"level": "senior", "role": "data_engineering", "quote": "10 års erfarenhet av arkitektur"})},
    ])

    good = seniority.ask(text, http)
    assert good == {
        "level": "graduate",
        "role": "software",
        "quote": "mentor och ett strukturerat introduktionsprogram",
    }
    hallucinated = seniority.ask(text, http)
    assert hallucinated == {"level": "unclear", "role": None, "quote": None}


def test_run_caches_by_text_hash_and_respects_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(seniority, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acc-test")
    store = {
        "ad-1": {
            "id": "ad-1",
            "headline": "Systemutvecklare",
            "description": "Du driver arkitekturbeslut och leder teknisk riktning.",
            "published": "2026-12-09T10:00:00Z",
        },
        "ad-2": {
            "id": "ad-2",
            "headline": "Data Engineer",
            "description": "Du är ny i rollen och växer tillsammans med teamet.",
            "published": "2026-12-08T10:00:00Z",
        },
    }
    http = _FakeHttp([
        {"response": json.dumps({"level": "senior", "role": None, "quote": "driver arkitekturbeslut"})},
    ])
    first, asked_1 = seniority.run(store, {}, http, limit=1)
    assert asked_1 == 1
    assert first["ad-1"]["level"] == "senior"
    assert "ad-2" not in first

    # Re-running with the same cache must NOT re-ask ad-1; only ad-2 is asked.
    http2 = _FakeHttp([
        {"response": json.dumps({"level": "junior", "role": None, "quote": "ny i rollen och växer"})},
    ])
    second, asked_2 = seniority.run(store, first, http2, limit=5)
    assert asked_2 == 1
    assert second["ad-1"]["level"] == "senior"
    assert second["ad-2"]["level"] == "junior"


def test_ad_facts_applies_ai_fallback_without_overriding_rules():
    # Unspecified ad gets AI graduate + role fallback.
    unspecified_row = {
        "id": "ad-1",
        "headline": "Konsult till modernt teknikbolag",
        "description": "Du får en egen mentor och introduktion.",
    }
    got = features.ad_facts(
        unspecified_row,
        set(),
        ai_entry={"level": "graduate", "role": "data_engineering", "quote": "egen mentor"},
    )
    assert got["experience_level"] == "junior"
    assert got["graduate"] is True
    assert got["role"] == "data_engineering"

    # Rule-classified senior ad is NEVER overridden by AI.
    senior_row = {
        "id": "ad-2",
        "headline": "Senior Data Engineer",
        "description": "Minst 6 års erfarenhet.",
    }
    got_senior = features.ad_facts(
        senior_row,
        set(),
        ai_entry={"level": "graduate", "role": "frontend", "quote": "test"},
    )
    assert got_senior["experience_level"] == "senior"
    assert got_senior.get("graduate") is None
    assert got_senior["role"] == "data_engineering"
