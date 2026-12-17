"""Unit tests for Workers AI TED contract notice classifier (platform/silver/job_assistant/ted_nlp.py)."""
from __future__ import annotations

import json

from silver.job_assistant import ted_nlp


class FakeResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._payload


class FakeHttp:
    def __init__(self, answers: list[dict]):
        self.answers = list(answers)
        self.calls = 0

    def post(self, url: str, json: dict, timeout: int = 60):
        self.calls += 1
        ans = self.answers[min(self.calls - 1, len(self.answers) - 1)]
        return FakeResponse({
            "result": {
                "response": ans,
                "usage": {"prompt_tokens": 120, "completion_tokens": 40},
            }
        })


def test_extract_notice_snippet_prefers_swedish_and_english():
    notice = {
        "publication-number": "12345-2026",
        "title-proc": {"swe": "Ramavtal för datalager och BI", "eng": "Data warehouse framework"},
        "description-proc": {"swe": "Upphandling av konsulter inom dataplattform och analys."},
        "title-lot": [{"swe": "Delområde 1: Data Engineering"}],
        "classification-cpv": ["72200000"],
    }
    snippet = ted_nlp.extract_notice_snippet(notice)
    assert "Ramavtal för datalager och BI" in snippet
    assert "dataplattform och analys" in snippet
    assert "Delområde 1: Data Engineering" in snippet
    assert "72200000" in snippet


def test_ask_accepts_verified_verbatim_quote_and_filters_roles(tmp_path, monkeypatch):
    monkeypatch.setattr(ted_nlp, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-test")
    http = FakeHttp([{
        "category": "data_bi",
        "delivery_model": "consultancy",
        "roles": ["data_engineering", "devops_cloud", "invented_role"],
        "quote": "konsulter inom dataplattform och analys",
    }])
    text = "Title: Ramavtal för datalager\nDescription: Upphandling av konsulter inom dataplattform och analys."
    ans = ted_nlp.ask(text, http, cap=4500)
    assert ans is not None
    assert ans["category"] == "data_bi"
    assert ans["delivery_model"] == "consultancy"
    assert ans["roles"] == ["data_engineering", "devops_cloud"]


def test_ask_rejects_hallucinated_quote(tmp_path, monkeypatch):
    monkeypatch.setattr(ted_nlp, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-test")
    http = FakeHttp([{
        "category": "ai_ml",
        "delivery_model": "consultancy",
        "roles": ["applied_ai"],
        "quote": "this phrase does not exist in the notice",
    }])
    ans = ted_nlp.ask("Title: Licenser för kontorsprogram och e-post", http, cap=4500)
    assert ans is None


def test_run_caches_by_text_hash_and_skips_second_call(tmp_path, monkeypatch):
    monkeypatch.setattr(ted_nlp, "store_dir", lambda: tmp_path)
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "acct-test")
    awards_dir = tmp_path / "awards"
    awards_dir.mkdir()
    (awards_dir / "2026-12.json").write_text(
        json.dumps([{
            "publication-number": "99999-2026",
            "title-proc": {"swe": "Molnbaserad drift och säkerhet"},
            "description-proc": {"swe": "Leverans av molninfrastruktur och SOC-övervakning."},
        }]),
        encoding="utf-8",
    )
    http = FakeHttp([{
        "category": "cloud_infra",
        "delivery_model": "managed_service",
        "roles": ["devops_cloud", "security"],
        "quote": "molninfrastruktur och SOC-övervakning",
    }])
    first = ted_nlp.run(limit=10, cap=4500, http=http, awards_dir=awards_dir)
    assert first["classified"] == 1
    assert http.calls == 1

    # Second run with identical notice text must reuse cache without calling API.
    second = ted_nlp.run(limit=10, cap=4500, http=http, awards_dir=awards_dir)
    assert second["asked"] == 0
    assert second["cached"] == 1
    assert http.calls == 1
    stored = ted_nlp.load_ted_nlp()
    assert stored["99999-2026"]["category"] == "cloud_infra"


def test_main_entrypoint_and_failure_preserves_cache(tmp_path, monkeypatch):
    """Incident B regression: ted_nlp.main() must not raise TypeError/AttributeError and must keep valid cache on error."""
    monkeypatch.setattr(ted_nlp, "store_dir", lambda: tmp_path)
    monkeypatch.setattr(ted_nlp.rawstore, "RAW", tmp_path)
    awards_dir = tmp_path / "ted" / "awards"
    awards_dir.mkdir(parents=True)
    (awards_dir / "2026-12.json").write_text(
        json.dumps([{"publication-number": "12345-2026", "title-proc": {"swe": "IT-drift"}}]),
        encoding="utf-8",
    )
    (tmp_path / "ted_nlp.json").write_text(
        json.dumps({"existing-1": {"text_hash": "abc", "category": "data_bi", "delivery_model": "consultancy"}}),
        encoding="utf-8",
    )
    # Invoke main() directly (previously crashed with TypeError: 'module' object is not callable)
    ted_nlp.main(["--limit", "0"])
    assert ted_nlp.load_ted_nlp()["existing-1"]["category"] == "data_bi"
