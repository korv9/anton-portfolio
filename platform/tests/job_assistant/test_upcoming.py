"""Upcoming roles: career boards (ats.py), TED awards (ted.py), JSearch (jsearch.py) and the
forecast (signals.py)."""
from __future__ import annotations

import gzip
import json
from datetime import date, timedelta

import numpy as np
import pytest

from bronze.job_assistant import ats, jsearch, ted
from gold.job_assistant import signals
from helpers.storage import rawstore


class Answer:
    def __init__(self, body, status=200):
        self.content = json.dumps(body).encode() if not isinstance(body, bytes) else body
        self.status_code, self.headers, self.url = status, {}, "https://example.test"
        self.text = self.content.decode("utf-8", "replace")

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return json.loads(self.content)


class Http:
    """Answers in order; records each request's JSON body."""
    def __init__(self, *answers):
        self.answers, self.bodies = list(answers), []

    def get(self, url, **kw):
        return self.answers.pop(0)

    def post(self, url, json=None, **kw):
        self.bodies.append(json)
        return self.answers.pop(0)


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    for module in (ats, ted, jsearch):
        monkeypatch.setattr(module.rawstore, "RAW", tmp_path)
    return tmp_path


def test_board_links():
    assert ats.boards_in("https://cambio.teamtailor.com/jobs/1-x") == ("teamtailor", "cambio")
    assert ats.boards_in("https://job-boards.eu.greenhouse.io/Mentimeter/jobs/5") == ("greenhouse", "mentimeter")
    assert ats.boards_in("https://jobs.lever.co/spotify/abc") == ("lever", "spotify")
    assert ats.boards_in("https://jobs.ashbyhq.com/trustly/x") == ("ashby", "trustly")
    assert ats.boards_in("https://jobs.smartrecruiters.com/AFRY/744-x?oga=true") == ("smartrecruiters", "AFRY")
    assert ats.boards_in("https://app.teamtailor.com/x") is None
    assert ats.boards_in("https://example.com") is None


def test_found_boards_ties_numbers_by_name_and_ranks_them():
    ads = {"1": {"employer": "Cambio AB", "organisation_number": "5565783767",
                 "application_url": "https://cambio.teamtailor.com/jobs/1"}}
    links = [{"employer": "Cambio", "links": [{"url": "https://jobs.lever.co/cambio/1"}]}]
    found = ats.found_boards(ads, links, [{"system": "ashby", "slug": "x", "organisation_number": "", "employer": "X"}],
                             [{"employer": "cambio ab", "links": ["https://jobs.ashbyhq.com/cambio/2"]}])
    assert found[("teamtailor", "cambio")]["sources"] == ["store"]
    assert found[("lever", "cambio")]["organisation_number"] == "5565783767"
    assert found[("ashby", "cambio")]["sources"] == ["jsearch"]
    assert ats.rank(found)[-1] == ("ashby", "x")  # no number: cut first


def test_titles():
    data_it = lambda t: ats.posting(t, "Lund", "Sweden", None, None, "u")["data_it"]  # noqa: E731
    assert data_it("Data Engineer") and data_it("Mjukvaruutvecklare") and data_it("Test Automation Engineer")
    assert not data_it("Mechanical Engineer") and not data_it("Security Guard") and not data_it("Account Executive")


def test_feeds_parse():
    rss = b"""<rss xmlns:tt="https://teamtailor.com/locations"><channel><item><title>Data Engineer</title>
    <pubDate>Fri, 27 Nov 2026 16:14:01 +0100</pubDate><link>https://a.teamtailor.com/jobs/1</link>
    <remoteStatus>fully</remoteStatus><tt:locations><tt:location><tt:city>Lund</tt:city>
    <tt:country>Sweden</tt:country></tt:location></tt:locations></item></channel></rss>"""
    [p] = ats.teamtailor(rss)
    assert p == {"title": "Data Engineer", "location": "Lund", "country": "Sweden", "remote": True,
                 "published": "2026-11-27", "url": "https://a.teamtailor.com/jobs/1", "sweden": True, "data_it": True}
    [g] = ats.lever(json.dumps([{"text": "Account Executive", "country": "US", "workplaceType": "hybrid",
                                 "categories": {"location": "New York"}, "createdAt": 0, "hostedUrl": "u"}]).encode())
    assert (g["sweden"], g["data_it"], g["remote"]) == (False, False, False)


def test_ats_day_rows_failures_truncation_and_once_a_day(raw, monkeypatch):
    found = {("smartrecruiters", "A"): {"organisation_number": "5565783767", "employer": "A", "sources": ["store"]},
             ("lever", "b"): {"organisation_number": None, "employer": "B", "sources": ["job_links"]}}
    monkeypatch.setattr(ats, "found_boards", lambda *a: found)
    monkeypatch.setattr(ats, "load_ads", lambda path: {})
    monkeypatch.setattr(ats, "ROBOTS_CHECKED", frozenset())  # robots.txt has a test of its own
    sr = {"totalFound": 150, "content": [{"name": "Data Engineer", "location": {"city": "Lund", "country": "se"},
                                          "id": "1", "company": {"identifier": "A"}}]}
    got = ats.run(Http(Answer(sr), Answer({}, 500), Answer([])), day="2026-12-02")  # lever is ranked second
    assert got == {"day": "2026-12-02", "boards": 2, "failed": 1, "not_modified": 0, "cut": 0, "positions": 0}
    boards = [json.loads(x) for x in gzip.decompress((raw / "job_ats/boards/2026-12-02.jsonl.gz").read_bytes()).splitlines()]
    assert [(b["board"], b["status"], b["truncated"]) for b in boards] == [
        ("smartrecruiters/A", "failed", True), ("lever/b", "ok", False)]
    assert ats.run(Http(), day="2026-12-02")["skipped"]


@pytest.mark.parametrize(("system", "answer"), [
    ("greenhouse", Answer({})),
    ("greenhouse", Answer({"jobs": [], "meta": {"total": 1}})),
    ("greenhouse", Answer({"jobs": [{"title": "Engineer"}]})),
    ("lever", Answer({})),
    ("lever", Answer([], 206)),
    ("teamtailor", Answer(b"<html/>")),
    ("varbi", Answer(b"<html/>")),
    ("reachmee", Answer([])),
])
def test_unverified_feeds_are_not_empty_successes(raw, system, answer):
    with pytest.raises(ValueError):
        ats.read_board(Http(answer), system, "acme")


@pytest.mark.parametrize("prev", [
    {},
    {"etag": "v1", "positions": [], "last_complete_at": "2026-12-01"},
    {"verified": True, "positions": [], "last_complete_at": "2026-12-01"},
    {"verified": True, "etag": "v1", "positions": [{}], "last_complete_at": "2026-12-01"},
])
def test_unsolicited_304_fails(raw, prev):
    with pytest.raises(ValueError):
        ats.read_board_conditional(Http(Answer([], 304)), "lever", "acme", prev_state=prev)


def test_discovery_only_and_resumable_polling(raw, monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(ats, "load_ads", lambda path: {})
    monkeypatch.setattr(ats, "hand_list", list)
    monkeypatch.setattr(ats, "_priority_orgs", lambda day: (set(), set()))
    state = raw / "_state"
    state.mkdir()
    (state / "ats_discover_state.json").write_text(json.dumps({
        "5565783767": {"board": "lever/a"}, "5560125790": {"board": "lever/b"},
        "5560125791": {"board": "lever/c"},
    }))
    day = "2026-12-02"
    result = ats.run(Http(), day=day, discover_only=True)
    assert result["boards_discovered"] == 3 and result["discover_only"]
    ticks = iter([0, 0, 1, 960])
    with monkeypatch.context() as patch:
        patch.setenv("PORTFOLIO_STEP_TIMEOUT_SECONDS", "1050")
        patch.setattr(ats, "time", SimpleNamespace(monotonic=lambda: next(ticks)))
        with pytest.raises(TimeoutError):
            ats.run(Http(Answer([]), Answer({}, 500)), day=day)
    assert not (raw / "job_ats/positions" / f"{day}.jsonl.gz").exists()
    assert not (raw / "job_ats/boards" / f"{day}.jsonl.gz").exists()
    result = ats.run(Http(Answer([])), day=day)
    assert result["boards"] == 3 and result["failed"] == 1
    assert ats.run(Http(), day=day)["skipped"]


def test_single_rate_limit_retry_is_bounded(monkeypatch):
    waits = []
    monkeypatch.setattr(ats.time, "sleep", waits.append)
    limited = Answer({}, 429)
    limited.headers["Retry-After"] = "999999"
    http = Http(limited, limited, Answer([]))
    with pytest.raises(RuntimeError, match="429"):
        ats._get_with_retry(http, "https://example.test/jobs")
    assert waits == [5] and len(http.answers) == 1


def test_discovery_only_preserves_poll_checkpoint(raw, monkeypatch):
    monkeypatch.setattr(ats.sys, "argv", ["ats.py", "--discover-only", "--max-orgs", "0"])
    monkeypatch.setattr(ats, "load_ads", lambda path: {})
    ats.main()
    assert ats.ingest_run.get_checkpoint("ats_discovery")["checkpoint_value"]
    assert not ats.ingest_run.get_checkpoint("ats_boards")
    assert not (raw / "job_ats/status.json").exists()


def test_workday_short_page_is_truncated(raw):
    partial = {"total": 2, "jobPostings": [{"title": "Engineer", "externalPath": "/job/1"}]}
    _, truncated = ats.read_board(Http(Answer(partial)), "workday", "wd3|tenant|site")
    assert truncated


def test_ted_pages_and_degraded_exit(raw, monkeypatch):
    monkeypatch.setattr(ted, "PAGE", 2)
    monkeypatch.setattr(ted.time, "sleep", lambda s: None)
    page = lambda n, total: Answer({"notices": [{"publication-number": str(i)} for i in range(n)],  # noqa: E731
                                    "totalNoticeCount": total})
    http = Http(page(2, 3), Answer({"notices": [{"publication-number": "2"}], "totalNoticeCount": 3}))
    notices, pages = ted.fetch_month(http, "2026-01")
    assert (len(notices), pages) == (3, 2)
    assert "publication-date>=20260101 AND publication-date<20260201" in http.bodies[0]["query"]
    with pytest.raises(ValueError, match="read of 5"):
        ted.fetch_month(Http(page(1, 5)), "2026-01")
    with pytest.raises(ValueError, match="duplicate"):
        ted.fetch_month(Http(page(2, 3), page(1, 3)), "2026-01")
    with pytest.raises(ValueError, match="changed"):
        ted.fetch_month(Http(page(2, 3), page(0, 2)), "2026-01")
    with pytest.raises(ValueError, match="totalNoticeCount"):
        ted.fetch_month(Http(Answer({"notices": []})), "2026-01")
    assert ted.months("2025-11", date(2026, 1, 5)) == ["2025-11", "2025-12", "2026-01"]
    assert ted.settled("2025-11", date(2025, 12, 8)) and not ted.settled("2025-11", date(2025, 12, 7))
    monkeypatch.setattr(ted, "run", lambda since: (_ for _ in ()).throw(RuntimeError("TED down")))
    monkeypatch.setattr("sys.argv", ["ted.py"])
    with pytest.raises(SystemExit) as stop:
        ted.main()
    assert stop.value.code == ted.DEGRADED
    assert "RuntimeError" == json.loads((raw / "ted/status.json").read_text())["error"]


def test_jsearch_key_day_and_degraded_exit(raw, monkeypatch):
    monkeypatch.delenv("JSEARCH_API_KEY", raising=False)
    assert jsearch.run(http=object()) is None
    (raw / "job_jsearch").mkdir()
    (raw / "job_jsearch/jobs.json").write_text(json.dumps({"day": date.today().isoformat(), "jobs": [{"id": "1", "day": date.today().isoformat()}]}))
    assert jsearch.run(http=object(), key="k") is None  # read today already
    assert jsearch.project({"job_id": "1", "job_apply_link": "https://jobs.lever.co/a/1",
                            "apply_options": [{"apply_link": "http://x"}]})["links"] == ["https://jobs.lever.co/a/1"]
    monkeypatch.setattr(jsearch, "load_env", lambda: None)
    monkeypatch.setattr(jsearch, "run", lambda: (_ for _ in ()).throw(RuntimeError("429")))
    with pytest.raises(SystemExit) as stop:
        jsearch.main()
    assert stop.value.code == jsearch.DEGRADED


def test_origins_skip_the_gap():
    found = signals.origins("2025-12-02", date(2026, 12, 2), ("2026-10-01", "2026-10-23"))
    assert found[0] == date(2026, 3, 2)
    for o in found:
        assert str(o + timedelta(signals.HORIZON)) <= "2026-10-01" or str(o - timedelta(signals.LOOKBACK)) >= "2026-10-23"


def test_only_employers_known_at_the_origin():
    s = {"start": "2026-01-01", "days": {"5565783767": ["2026-05-01"]}, "years": {}, "ted": {}}
    assert not signals.known_at("5565783767", date(2026, 4, 1), s)  # its first ad is after the origin
    assert signals.known_at("5565783767", date(2026, 5, 2), s)
    assert signals.known_at("5565783767", date(2026, 4, 1), {**s, "years": {"5565783767": {"2025": 3}}})


def test_gate_passes_a_real_signal_and_fails_noise():
    rng = np.random.default_rng(1)
    os_ = [date(2026, 1, 1) + timedelta(14 * i) for i in range(20)]
    at = np.repeat(os_, 300)
    X = rng.normal(size=(len(at), len(signals.FEATURES)))
    y = (rng.random(len(at)) < 1 / (1 + np.exp(-2.5 * X[:, 1] - 2.5 * X[:, 7]))).astype(int)
    assert signals.gate(X, y, at, os_)["passed"]
    assert not signals.gate(X, rng.integers(0, 2, len(at)), at, os_)["passed"]


def test_signals_problems():
    employers = {"employers": {"5565783767": {}}}
    measures = {"passed": True, "auc": .8, "naive_auc": .7, "brier": .1, "base_brier": .2, "calibration": 0}
    ok = {"gate": measures, "employers": {"5565783767": {"percent": 40, "ats_open": None}}}
    assert signals.problems(ok, employers) == []
    assert signals.problems({**ok, "gate": {"passed": False}}, employers)
    assert signals.problems({**ok, "gate": {"passed": True}}, employers) == ["signals.json: a passed gate without its measures"]
    assert signals.problems({"gate": measures, "employers": {"1": {"percent": 100}}}, employers) == [
        "signals.json: a percent outside 1 to 99", "signals.json: an employer employers.json does not hold"]


def test_links_refused_day_is_skipped_and_server_failure_is_tolerated(tmp_path, monkeypatch):
    from bronze.job_assistant import links
    monkeypatch.setattr(links.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(links.rawstore, "session", lambda: Http(*[Answer(b"index")] * 3))
    monkeypatch.setattr(links, "published_days", lambda html: ["2026-06-15", "2026-06-16", "2026-06-17"])
    monkeypatch.setattr(links, "stored_days", lambda: ["2026-06-15"])
    read = []

    def ingest(day, http):
        read.append(day)
        if day == "2026-06-16":
            raise ValueError("181 Data/IT rows, under half of the day before")

    monkeypatch.setattr(links, "ingest", ingest)
    monkeypatch.setattr("sys.argv", ["links.py"])
    links.main()
    assert read == ["2026-06-16", "2026-06-17"]
    assert "2026-06-16" in json.loads((tmp_path / "job_links/refused.json").read_text())
    read.clear()
    links.main()  # the refused day is not fetched again
    assert read == ["2026-06-17"]
    monkeypatch.setattr(links, "ingest", lambda day, http: (_ for _ in ()).throw(ConnectionError("down")))
    with pytest.raises(SystemExit) as stop:
        links.main()
    assert stop.value.code == links.DEGRADED


def test_history_counts_each_fact_from_the_day_it_was_public():
    """Looking back at an origin, a TED award counts from its publication in TED, not from the earlier
    award decision or contract signing, and a JobAd Links ad from its first snapshot."""
    import duckdb
    db = duckdb.connect()
    db.execute("create schema gold")
    db.execute("create table gold.fact_job_ad as "
               "select 'platsbanken' as source, 'store' as source_origin, '5560360793' as organisation_number, "
               "date '2026-05-01' as published_date, date '2026-05-01' as first_seen_date, false as is_duplicate, true as is_on_platsbanken "
               "union all "
               "select 'job_links', 'store', '5560360793', date '2026-06-05', date '2026-06-05', false, false")
    db.execute("create table gold.fact_organisation_ads_yearly (organisation_number varchar, year int, ad_count int)")
    db.execute("create table gold.fact_ted_award as select '5560360793' as organisation_number, "
               "date '2026-06-10' as published_date, date '2026-04-01' as winner_decision_date, "
               "date '2026-04-20' as contract_signed_date")
    db.execute("create table gold.mart_organisation_current (organisation_number varchar, "
               "career_board_open_count int, career_board_day date)")
    db.execute("create table gold.dim_organisation as select '5560360793' as organisation_number, 'SAAB AB' as name")
    s = signals.star(db, date(2026, 12, 1))
    assert s["ted"] == {"5560360793": ["2026-06-10"]}  # published, not decided or signed
    x = dict(zip(signals.FEATURES, signals.describe("5560360793", date(2026, 6, 1), s)))
    assert x["ted_180"] == 0 and x["links_90"] == 0  # not yet public on 2026-06-01
    x = dict(zip(signals.FEATURES, signals.describe("5560360793", date(2026, 6, 15), s)))
    assert x["ted_180"] > 0 and x["links_90"] > 0
    assert s["names"] == {"5560360793": "SAAB AB"} and s["boards"] == {}
