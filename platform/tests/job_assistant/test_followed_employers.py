"""The employers SCB's register and the annual reports follow (register.followed): the winners of the
stored TED notices reach both, beside the employers the job ads bring.

The notice is synthetic, in the shape ted_results.parse() stores: tenders, parties and organisations
are objects keyed by the notice's own references, and a lot names its winning tenders by reference."""
import copy
import io
import json
import zipfile
from types import SimpleNamespace

import openpyxl
import pytest
from bronze.job_assistant import annual_reports, register, ted_results
from helpers.storage import ingest_run, rawstore

from test_annual_reports import page, response, zipped

BUYER, FIRST, SECOND, LOSER, AD_EMPLOYER = "2120009994", "5569000010", "5569000028", "5569000036", "5569000044"

NOTICE = {
    "publication_number": "1-2026", "schema_version": 3, "buyers": ["ORG-1"],
    "organisations": {
        "ORG-1": {"company_id": "212000-9994", "name": "Buyer", "country": "SWE", "size": None},
        "ORG-2": {"company_id": "556900-0010", "name": "First AB", "country": "SWE", "size": None},
        # A VAT number, as some notices write it.
        "ORG-3": {"company_id": f"SE{SECOND}01", "name": "Second AB", "country": "SWE", "size": None},
        "ORG-4": {"company_id": LOSER, "name": "Loser AB", "country": "SWE", "size": None},
        "ORG-5": {"company_id": "DE123456789", "name": "Foreign GmbH", "country": "DEU", "size": None}},
    "parties": {"TPA-1": [{"org_ref": "ORG-2", "lead": False}],
                "TPA-2": [{"org_ref": "ORG-3", "lead": True}, {"org_ref": "ORG-2", "lead": False},
                          {"org_ref": "ORG-5", "lead": False}],
                "TPA-4": [{"org_ref": "ORG-4", "lead": False}]},
    "tenders": {"TEN-1": {"lot_id": "LOT-1", "party_id": "TPA-1", "rank": None, "value": None},
                "TEN-2": {"lot_id": "LOT-1", "party_id": "TPA-2", "rank": None, "value": None},
                "TEN-4": {"lot_id": "LOT-2", "party_id": "TPA-4", "rank": None, "value": None}},
    "contracts": {},
    "lots": [{"lot_id": "LOT-1", "status": "selec-w", "tenders": ["TEN-1", "TEN-2"]},
             {"lot_id": "LOT-3", "status": "selec-w", "tenders": ["TEN-1"]},
             # Closed without a winner, yet the notice lists a tender (26 stored lots do).
             {"lot_id": "LOT-2", "status": "clos-nw", "tenders": ["TEN-4"]}]}


@pytest.fixture
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(register, "RAW", tmp_path)
    (tmp_path / "job_assistant").mkdir()
    (tmp_path / "job_assistant/ads.json").write_text(json.dumps([{"id": "1", "organisation_number": AD_EMPLOYER}]))
    (tmp_path / "ted/results").mkdir(parents=True)
    store(tmp_path, NOTICE)
    return tmp_path


def store(raw, notice):
    (raw / f"ted/results/{notice['publication_number']}.json").write_text(json.dumps(notice), encoding="utf-8")


def test_followed_is_the_ad_employers_and_every_winning_supplier(raw):
    # Not the buyer, the tenderer of a lot without a winner, or the foreign member of the consortium.
    assert register.followed() == {AD_EMPLOYER, FIRST, SECOND}


def test_a_notice_without_winners_is_valid_and_adds_nobody(raw, capsys):
    store(raw, {**NOTICE, "lots": [{"lot_id": "LOT-1", "status": "clos-nw", "tenders": []}],
                "tenders": {}, "parties": {}})
    assert register.followed() == {AD_EMPLOYER}
    assert "0 unresolved" in capsys.readouterr().out


@pytest.mark.parametrize("break_it", [
    lambda n: n["tenders"].pop("TEN-2"),
    lambda n: n["tenders"]["TEN-2"].update(party_id=None),
    lambda n: n["parties"].pop("TPA-2"),
    lambda n: n["parties"].update({"TPA-2": []}),
    lambda n: n["organisations"].pop("ORG-3"),
])
def test_an_unresolved_reference_is_counted_and_the_other_winner_kept(raw, capsys, break_it):
    notice = copy.deepcopy(NOTICE)
    break_it(notice)
    store(raw, notice)
    assert register.followed() == {AD_EMPLOYER, FIRST}
    assert "1 unresolved" in capsys.readouterr().out


@pytest.mark.parametrize("change", [
    {"tenders": [{"winners": [{"org_id": FIRST}]}]}, {"parties": []}, {"organisations": None},
    {"lots": {}}, {"lots": ["LOT-1"]}])
def test_an_unsupported_structure_names_the_notice(raw, change):
    store(raw, {**NOTICE, **change})
    with pytest.raises(ValueError, match="1-2026"):
        register.followed()


def test_the_reader_follows_what_the_writer_stores():
    from test_ted_results import NOTICE as XML
    # TPA-2 also names ORG-3, whose notice entry has no company identifier.
    assert ted_results.winners(ted_results.parse(XML)) == ({"5560360793"}, 0)


def sni_workbook():
    book = openpyxl.Workbook()
    for title, rows in (("Avdelning", [("kod", "namn"), ("K", "IT")]),
                        ("Huvudgrupp", [("kod", "namn", "avd"), ("62", "Data", "K")]),
                        ("Detaljgrupp", [("x", "kod", "namn"), (None, "62100", "Programmering")])):
        sheet = book.create_sheet(title)
        for row in rows:
            sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_scb_register_stores_the_winning_suppliers(raw, monkeypatch, capsys):
    header = "PeOrgNr\tNamn\tForetagsnamn\tJurForm\tFtgStat\tNg1\n"
    lines = "".join(f"16{n}\tName {n}\t\t49\t1\t62100\n" for n in (AD_EMPLOYER, FIRST, BUYER, LOSER))
    answers = {register.BULK: zipped({"scb.txt": (header + lines).encode("cp1252")}), register.NAMES: sni_workbook()}

    def answer(url, **_):
        return SimpleNamespace(headers={"ETag": url}, content=answers[url], raise_for_status=lambda: None)
    monkeypatch.setattr(rawstore, "session", lambda: SimpleNamespace(head=answer, get=answer))
    register.main()
    stored = json.loads((raw / "job_assistant/register.json").read_text(encoding="utf-8"))
    assert set(stored["companies"]) == {AD_EMPLOYER, FIRST} and stored["missing"] == [SECOND]
    assert "register: 2 of 3 followed employers found; TED suppliers: 1 of 2" in capsys.readouterr().out
    register.main()
    assert "register: unchanged, 2 of 3 followed employers found; TED suppliers: 1 of 2" in capsys.readouterr().out


def test_annual_reports_read_a_winning_suppliers_filing(raw, monkeypatch):
    report = b"""<html xmlns:x="urn:xbrl"><x:context id="p"><x:startDate>2024-01-01</x:startDate>
      <x:endDate>2024-12-31</x:endDate></x:context>
      <x:nonFraction name="Nettoomsattning" contextRef="p">200</x:nonFraction></html>"""
    archive = zipped({f"{n}_2024-12-31.zip": zipped({"report.xhtml": report}) for n in (SECOND, BUYER)})
    queued = [response(page(("arsredovisningar/2025/26_1.zip", "v1", archive))), response(archive)]
    monkeypatch.setattr(annual_reports.rawstore, "session", lambda *, retries: SimpleNamespace(
        get=lambda url, **_: queued.pop(0), close=lambda: None))
    monkeypatch.setattr("sys.argv", ["annual_reports.py"])
    assert annual_reports.main() == 0
    stored = json.loads((raw / "job_assistant/annual_reports.json").read_text(encoding="utf-8"))
    assert set(stored["companies"]) == {SECOND}
    assert stored["followed_seen"] == sorted({AD_EMPLOYER, FIRST, SECOND})
    status = ingest_run.read_status(raw / "job_assistant/annual_reports_status.json")
    assert (status["status"], status["files_read"], status["files_remaining"]) == ("succeeded", 1, 0)
