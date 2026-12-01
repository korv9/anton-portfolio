"""The job ad pipeline end to end on synthetic answers: the JobStream store is incremental,
idempotent and never moves its cursor back; late events never undo newer state; the daily sweep
adds only missing ads; duplicates point at one id; contact details never reach a stored text; and
JobAd Links stores a day once, keeps only Data/IT, ties ads to Platsbanken and refuses a bad day."""
import io
import json
import sys
import tarfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform/job_assistant"))
import ads as store  # noqa: E402
import features  # noqa: E402
import history  # noqa: E402
import industry  # noqa: E402
import names  # noqa: E402
import links  # noqa: E402
from portfolio.storage import rawstore  # noqa: E402

T0 = 1792500000000  # 2026-10-20 10:40 Stockholm


def ad(id, text="Vi söker en dataingenjör. Krav: Python och SQL.", at=T0, employer="Exempel AB", number="5560360793"):
    return {"id": id, "headline": "Data Engineer", "employer": {"name": employer, "organization_number": number},
            "workplace_address": {"municipality": "Stockholm"}, "description": {"text": text},
            "occupation_field": {"concept_id": store.IT_FIELD}, "publication_date": "2026-10-20T08:00:00",
            "timestamp": at, "webpage_url": f"https://arbetsformedlingen.se/platsbanken/annonser/{id}"}


def removed(id, when):
    return {"id": id, "removed": True, "removed_date": when, "occupation_field": {"concept_id": store.IT_FIELD}}


class Stream:
    """JobStream by window start; an Exception is raised instead of answering."""
    def __init__(self, answers):
        self.answers = answers

    def get(self, url, timeout, params=None):
        body = self.answers.get(url.split("date=")[1].split("&")[0], [])
        if isinstance(body, Exception):
            raise body
        return type("R", (), {"content": json.dumps(body).encode(), "raise_for_status": lambda self: None})()


def links_row(id, ssyk="2512", url="https://arbetsformedlingen.se/platsbanken/annonser/31780513"):
    return {"id": id, "ssyk_lvl4": ssyk, "hashsum": f"h{id}", "brief_description": "Brief",
            "workplace_addresses": [{"municipality": "Stockholm"}],
            "sourceLinks": [{"displayName": url.split("/")[2], "link": url}],
            "originalJobPosting": {"title": " Data  Engineer ", "hiringOrganization": {"name": "Exempel AB"}}}


def archive(rows) -> bytes:
    payload = "".join(json.dumps(r) + "\n" for r in rows).encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        info = tarfile.TarInfo(links.ARCHIVE_MEMBER)
        info.size = len(payload)
        tar.addfile(info, io.BytesIO(payload))
    return out.getvalue()


class Days:
    def __init__(self, days):
        self.days = days

    def get(self, url, timeout):
        content = self.days[url.rsplit("/", 1)[1].removesuffix(".tar.gz")]
        return type("R", (), {"content": content, "headers": {}, "raise_for_status": lambda self: None})()


def test_job_pipeline(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(store, "pause", lambda seconds: None)
    folder = tmp_path / "job_assistant"
    folder.mkdir()
    state = folder / "state.json"
    state.write_text(json.dumps({"fetched_until": "2026-10-23T12:00:00", "reconciled_on": "2026-10-23"}))
    at = lambda stamp: datetime.strptime(stamp, store.STAMP)  # noqa: E731
    clock = lambda: "2026-10-23T12:30:00+00:00"  # noqa: E731
    rows = lambda: store.load_ads(folder / "ads.json")  # noqa: E731
    cursor = lambda: json.loads(state.read_text())["fetched_until"]  # noqa: E731

    # Incremental and idempotent: an overlapping repeat adds nothing; duplicates point at one id;
    # contact details are redacted before the row is stored.
    contact = "Kontakta kim@example.com eller 070-123 45 67."
    store.run(at("2026-10-23T12:10:00"), Stream({"2026-10-23T12:00:00": [ad("7"), ad("12"), ad("8", contact)]}), clock)
    record = store.run(at("2026-10-23T12:20:00"), Stream({"2026-10-23T12:00:00": [ad("7"), ad("12"), ad("9", "Annat.")]}),
                       clock, overlap=timedelta(minutes=10))
    assert sorted(rows()) == ["12", "7", "8", "9"] and record["windows"][0]["new"] == 1
    assert rows()["12"]["duplicate_of"] == "7" and rows()["7"]["duplicate_of"] is None
    assert "@" not in rows()["8"]["description"] and rows()["8"]["contact_redactions"] == 2
    assert cursor() == "2026-10-23T12:20:00"

    # A late, older event never undoes a newer one; a removal keeps the row; the cursor never moves back.
    store.run(at("2026-10-23T12:30:00"), Stream({"2026-10-23T12:20:00": [ad("9", "Ny. Krav: Rust.", T0 + 3_600_000)]}), clock)
    late = [ad("9", "Annat.", T0), removed("9", "2026-10-20T10:50:00"), removed("8", "2026-10-23T10:00:00")]
    store.run(at("2026-10-23T12:40:00"), Stream({"2026-10-23T12:30:00": late}), clock)
    assert "Rust" in rows()["9"]["description"] and rows()["9"]["removed_at"] is None
    assert rows()["8"]["removed_at"] == "2026-10-23T10:00:00"
    store.run(at("2026-10-23T12:35:00"), Stream({}), clock, overlap=timedelta(minutes=10))
    assert cursor() == "2026-10-23T12:40:00"

    # A failed window keeps the cursor, and the next run reads it again.
    with pytest.raises(ConnectionError):
        store.run(at("2026-10-23T12:50:00"), Stream({"2026-10-23T12:40:00": ConnectionError("dropped")}), clock)
    assert cursor() == "2026-10-23T12:40:00"

    # The first run of a day sweeps JobSearch and adds only the ads the store lacks, once.
    swept = []
    monkeypatch.setattr(store, "bootstrap", lambda http, until: swept.append(until) or [ad("7", "Changed."), ad("20")])
    store.run(at("2026-10-24T00:10:00"), Stream({}), clock)
    store.run(at("2026-10-24T00:20:00"), Stream({}), clock)
    assert len(swept) == 1 and "20" in rows() and "Changed" not in rows()["7"]["description"]

    # The feature catalogue counts each ad once (a copy is left out) and ties the board's ads to their
    # features; the employer facts never key a person's number (a sole trader).
    store.run(at("2026-10-24T00:30:00"), Stream({"2026-10-24T00:20:00": [ad("30", "Databricks.", number="8001011234")]}), clock)
    catalogue, employers = features.build(rows(), {"7", "30"}, datetime(2026, 10, 24, tzinfo=timezone.utc))
    named = {f["name"]: f for f in catalogue["features"]}
    assert named["SQL"]["ads"] == 1 and named["Databricks"]["ads"] == 1  # 12 and 20 copy 7
    assert set(catalogue["ads"]) == {"7", "30"} and list(employers["employers"]) == ["5560360793"]
    assert employers["employers"]["5560360793"]["sector"] == "company"

    # The archives fill the year: a year's file, else its quarters. An archived ad is never open, its
    # text never sets a share (the archives drop bulleted lists), and the store's row wins for an id in both.
    assert history.needed(["2024", "2025", "2026-Q1", "2026-Q2"], date(2025, 12, 1), date(2026, 5, 1)) == \
        ["2025", "2026-Q1", "2026-Q2"]
    archived = {i: {**history.tag(store.project(ad(i, "Databricks i arkivet."), "x")), "published": "2026-09-01T09:00:00"}
                for i in ("7", "40")}
    catalogue, employers = features.build(rows(), {"7"}, datetime(2026, 10, 24, tzinfo=timezone.utc), archived)
    databricks = next(f for f in catalogue["features"] if f["name"] == "Databricks")
    assert (databricks["ads"], databricks["open"]) == (1, 1) and catalogue["window"]["archived_ads"] == 1
    assert catalogue["window"]["gap"] == ["2026-09-01", "2026-10-23"] and catalogue["trend"] is None

    # Names: a full name and its later first name are replaced, a tool the model calls a person and the
    # employer's own name are kept, and an unchanged ad sent again keeps its checked text.
    text = "Teamet leds av Anna Berg, Sektionschef. Anna berättar gärna mer. Krav: Jenkins. Om Exempel AB."
    fake = lambda piece: [{"entity_group": "PER", "score": .99, "start": piece.index(w), "end": piece.index(w) + len(w)}
                          for w in ("Anna Berg", "Jenkins", "Exempel AB") if w in piece]  # noqa: E731
    store.run(at("2026-10-24T00:40:00"), Stream({"2026-10-24T00:30:00": [ad("50", text)]}), clock)
    row = rows()["50"]
    assert names.check(row, fake) == 2 and row["description"].count(names.MARK) == 2
    assert "Jenkins" in row["description"] and "Exempel AB" in row["description"]
    saved = rows(); saved["50"] = row; store.save_ads(folder / "ads.json", saved)
    store.run(at("2026-10-24T00:50:00"), Stream({"2026-10-24T00:40:00": [ad("50", text)]}), clock)
    assert rows()["50"]["names_checked"] == rows()["50"]["content_hash"]

    # Employer kind: public from the number's group digit, a consultancy or staffing firm from its name
    # or its ads' talk of clients and assignments, else left to gemma (None here).
    row = lambda i, text="Vi söker en utvecklare.", employer="Exempel AB": store.project(ad(i, text, employer=employer), "x")  # noqa: E731
    assert industry.kind("2021001234", [row("60")]) == "public"
    assert industry.kind("5560000001", [row("61", employer="Exempel Bemanning AB")]) == "intermediary"
    assert industry.kind("5560000002", [row("62", "Vi söker till vår kund, ett uppdrag hos kunden.")]) == "intermediary"
    assert industry.kind("5560000003", [row("63")]) is None

    # JobAd Links: Data/IT only, the Platsbanken id read from the link, a day stored once, and a
    # shrunk day or an id twice refused without storing anything.
    days = Days({"2026-11-30": archive([links_row(str(i)) for i in range(10)] + [links_row("x", ssyk="5343"),
                                        links_row("hub", url="https://thehub.io/jobs/1")]),
                 "2026-12-01": archive([links_row("1")]), "2026-12-02": archive([links_row("1"), links_row("1")])})
    links.ingest("2026-11-30", days)
    kept, total = links.extract(days.days["2026-11-30"])
    assert total == 12 and len(kept) == 11 and "x" not in {r["link_id"] for r in kept}
    assert {r["link_id"]: r["platsbanken_id"] for r in kept}["hub"] is None and kept[0]["platsbanken_id"] == "31780513"
    with pytest.raises(ValueError, match="under half"):
        links.ingest("2026-12-01", days)
    with pytest.raises(ValueError, match="twice"):
        links.ingest("2026-12-02", days)
    assert links.stored_days() == ["2026-11-30"]
    assert links.to_fetch(["2026-11-30", "2026-12-01"], links.stored_days(), "2026-11-30", 31) == ["2026-12-01"]
