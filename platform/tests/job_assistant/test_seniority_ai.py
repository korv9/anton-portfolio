"""Unit tests for Workers AI seniority & missing role classification (silver/job_assistant/seniority.py)."""
from __future__ import annotations

import json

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


def test_missing_asks_only_for_what_the_rules_leave_open():
    ad = {"id": "1", "headline": "Data Engineer", "description": "Vi bygger dataplattform i molnet."}
    assert seniority.missing(ad) == "level"
    assert seniority.missing({**ad, "headline": "Senior Data Engineer"}) is None
    assert seniority.missing({**ad, "headline": "Examensarbete Data Engineer"}) is None
    assert seniority.missing({**ad, "description": ""}) is None
    assert seniority.missing({**ad, "removed_at": "2026-12-01T00:00:00Z"}) is None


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
    # Unspecified ad gets the AI role. The answer "graduate" is neither a level nor evidence.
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
    assert "experience_level" not in got
    assert "graduate" not in got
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


def test_asking_stops_in_time_to_save_the_answers(monkeypatch):
    """A step that the pipeline kills keeps nothing, as in run 51453189900."""
    store = {i: {"id": i, "headline": "Utvecklare", "description": f"Du trivs i ett team och får en mentor, nummer {i}."} for i in ("a", "b")}
    monkeypatch.setenv("PORTFOLIO_STEP_TIMEOUT_SECONDS", "210")
    monkeypatch.setattr(seniority, "spent", lambda agent=None: 0.0)
    monkeypatch.setattr(seniority.workers_ai, "append_ledger", lambda *a, **k: None)
    monkeypatch.setattr(seniority.workers_ai, "run_url", lambda model: "https://ai.test")
    now = [0.0]
    monkeypatch.setattr(seniority, "STARTED", 0.0)
    monkeypatch.setattr(seniority.time, "monotonic", lambda: now[0])

    class Slow(_FakeHttp):
        def post(self, *args, **kwargs):
            now[0] += 150
            return super().post(*args, **kwargs)

    http = Slow([{"response": json.dumps({"level": "junior", "role": None, "quote": "får en mentor"})}] * 2)
    found, asked = seniority.run(store, {}, http, limit=60)
    assert (asked, http.calls, len(found)) == (1, 1, 1)
