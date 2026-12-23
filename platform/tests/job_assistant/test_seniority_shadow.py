from __future__ import annotations

import json
from types import SimpleNamespace

from helpers.seniority_evidence import CLASSES, judge, vector, weights
from silver.job_assistant import seniority, seniority_shadow

ANSWER = {"level": "senior", "access": "extensive", "years": 5, "autonomy": 3, "guided": False, "mentors": True, "conflict": False,
          "evidence": [{"signal": "experience", "strength": "required", "quote": "minst fem års erfarenhet"}]}


def test_the_stored_weights_fit_the_inputs():
    m, names = weights(), set(vector(None, None, None, None))
    assert len(m["weights"]) == len(m["intercepts"]) == len(CLASSES)
    assert all(set(w) <= names for w in m["weights"])
    assert set(m["thresholds"]) == set(CLASSES[:3])


def test_agreeing_evidence_gives_a_level_and_silence_gives_none():
    assert judge(vector("senior", "years", "senior", ANSWER))["level"] == "senior"
    assert judge(vector(None, None, None, None))["level"] is None
    assert judge(vector(None, None, "junior", ANSWER))["level"] != "junior"


class Http:
    def __init__(self):
        self.calls = []

    def post(self, url, json=None, **_):
        self.calls.append(json)
        text = _dump(ANSWER) if "response_format" in json else _dump({"level": "senior", "role": None, "quote": "minst fem års erfarenhet"})
        return SimpleNamespace(ok=True, status_code=200, headers={"content-type": "application/json"},
                               json=lambda: {"success": True, "result": {"response": text, "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}})


def _dump(x):
    return json.dumps(x, ensure_ascii=False)


def test_shadow_asks_once_keeps_no_text_and_stops_at_its_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(seniority, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "test")
    ad = {"id": "1", "headline": "Utvecklare", "description": "Krav: minst fem års erfarenhet av Java.", "published": "2026-12-01"}
    store = {"1": ad, "2": {**ad, "id": "2", "headline": "Examensarbete inom Java"}, "3": {**ad, "id": "3", "removed_at": "2026-12-02"}}
    http = Http()
    found, asked = seniority_shadow.run(store, {}, {}, http, limit=5)
    assert (set(found), asked, len(http.calls)) == ({"1"}, 1, 2)
    assert found["1"]["level"] == "senior" and found["1"]["published"] == "senior"
    assert "erfarenhet" not in _dump(found)
    assert seniority_shadow.run(store, found, {}, http, limit=5) == (found, 0)
    assert seniority_shadow.run(store, found, {}, None, limit=0)[0] == found  # judged again without asking
    # Its spend has its own cap and leaves the published steps' budget alone.
    assert seniority.spent() == 0 < seniority.spent(seniority_shadow.AGENT)
    assert seniority_shadow.run(store, {}, {}, http, limit=5, cap=1)[1] == 0
    assert seniority_shadow.run(store, {}, {}, None, limit=5)[1] == 0
