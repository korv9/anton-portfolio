"""TED eForms results (ted_results.py): each winning tender paired with its lot, its tendering
organisations and its contract, a consortium kept as one party, a lot without a winner kept, and
each notice read once."""
from __future__ import annotations

import io
import json
import tarfile


from bronze.job_assistant import ted_results
from helpers.storage import rawstore

NOTICE = b"""<N xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
  xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
  xmlns:efac="http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1"
  xmlns:efbc="http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1">
 <cbc:IssueDate>2026-11-28+01:00</cbc:IssueDate><cbc:NoticeTypeCode>can-standard</cbc:NoticeTypeCode>
 <cac:ContractingParty><cac:Party><cac:PartyIdentification><cbc:ID>ORG-1</cbc:ID></cac:PartyIdentification>
 </cac:Party></cac:ContractingParty>
 <efac:Organizations>
  <efac:Organization><efac:Company><cac:PartyIdentification><cbc:ID>ORG-1</cbc:ID></cac:PartyIdentification>
   <cac:PartyName><cbc:Name>Kommunen</cbc:Name></cac:PartyName><cac:PartyLegalEntity><cbc:CompanyID>212000-0142</cbc:CompanyID>
   </cac:PartyLegalEntity><cac:Contact><cbc:ElectronicMail>someone@example.se</cbc:ElectronicMail></cac:Contact>
  </efac:Company></efac:Organization>
  <efac:Organization><efac:Company><cac:PartyIdentification><cbc:ID>ORG-2</cbc:ID></cac:PartyIdentification>
   <cac:PartyName><cbc:Name>A AB</cbc:Name></cac:PartyName><cac:PartyLegalEntity><cbc:CompanyID>5560360793</cbc:CompanyID>
   </cac:PartyLegalEntity></efac:Company></efac:Organization>
  <efac:Organization><efac:Company><cac:PartyIdentification><cbc:ID>ORG-3</cbc:ID></cac:PartyIdentification>
   <cac:PartyName><cbc:Name>B AB</cbc:Name></cac:PartyName></efac:Company></efac:Organization>
 </efac:Organizations>
 <efac:NoticeResult>
  <cbc:TotalAmount currencyID="SEK">900</cbc:TotalAmount>
  <efac:LotResult><cbc:ID>RES-1</cbc:ID><cbc:TenderResultCode>selec-w</cbc:TenderResultCode>
   <efac:LotTender><cbc:ID>TEN-1</cbc:ID></efac:LotTender><efac:LotTender><cbc:ID>TEN-2</cbc:ID></efac:LotTender>
   <efac:SettledContract><cbc:ID>CON-1</cbc:ID></efac:SettledContract>
   <efac:TenderLot><cbc:ID>LOT-1</cbc:ID></efac:TenderLot></efac:LotResult>
  <efac:LotResult><cbc:ID>RES-2</cbc:ID><cbc:TenderResultCode>clos-nw</cbc:TenderResultCode>
   <efac:TenderLot><cbc:ID>LOT-2</cbc:ID></efac:TenderLot></efac:LotResult>
  <efac:LotTender><cbc:ID>TEN-1</cbc:ID><cac:LegalMonetaryTotal><cbc:PayableAmount currencyID="SEK">300</cbc:PayableAmount>
   </cac:LegalMonetaryTotal><efac:TenderingParty><cbc:ID>TPA-1</cbc:ID></efac:TenderingParty>
   <efac:TenderLot><cbc:ID>LOT-1</cbc:ID></efac:TenderLot></efac:LotTender>
  <efac:LotTender><cbc:ID>TEN-2</cbc:ID><efac:TenderingParty><cbc:ID>TPA-2</cbc:ID></efac:TenderingParty>
   <efac:TenderLot><cbc:ID>LOT-1</cbc:ID></efac:TenderLot></efac:LotTender>
  <efac:SettledContract><cbc:ID>CON-1</cbc:ID><cbc:AwardDate>2026-10-01Z</cbc:AwardDate>
   <cbc:IssueDate>2026-10-20Z</cbc:IssueDate><efac:ContractReference><cbc:ID>K-1</cbc:ID></efac:ContractReference>
   <efac:LotTender><cbc:ID>TEN-1</cbc:ID></efac:LotTender></efac:SettledContract>
  <efac:TenderingParty><cbc:ID>TPA-1</cbc:ID><efac:Tenderer><cbc:ID>ORG-2</cbc:ID></efac:Tenderer></efac:TenderingParty>
  <efac:TenderingParty><cbc:ID>TPA-2</cbc:ID><efac:Tenderer><cbc:ID>ORG-2</cbc:ID>
   <efbc:GroupLeadIndicator>true</efbc:GroupLeadIndicator></efac:Tenderer>
   <efac:Tenderer><cbc:ID>ORG-3</cbc:ID></efac:Tenderer></efac:TenderingParty>
 </efac:NoticeResult>
 <efac:Publication><efbc:PublicationDate>2026-12-01+01:00</efbc:PublicationDate></efac:Publication>
</N>"""


def test_parse_pairs_lots_tenders_parties_and_contracts():
    ted_results._check()
    got = ted_results.parse(NOTICE)
    assert got["published_date"] == "2026-12-01" and got["dispatch_date"] == "2026-11-28"
    assert got["notice_value"] == {"amount": 900.0, "currency": "SEK"}
    assert [(x["lot_id"], x["status"], x["tenders"]) for x in got["lots"]] == [
        ("LOT-1", "selec-w", ["TEN-1", "TEN-2"]), ("LOT-2", "clos-nw", [])]
    assert got["tenders"]["TEN-1"]["value"] == {"amount": 300.0, "currency": "SEK"}
    assert got["tenders"]["TEN-2"]["value"] is None  # no value stated: never taken from the notice total
    assert got["contracts"]["CON-1"] == {"reference": "K-1", "award_date": "2026-10-01", "signed_date": "2026-10-20",
                                         "framework": False, "tenders": ["TEN-1"]}
    # A consortium is one party with two organisations, its lead marked.
    assert got["parties"]["TPA-2"] == [{"org_ref": "ORG-2", "lead": True}, {"org_ref": "ORG-3", "lead": False}]
    assert got["organisations"]["ORG-2"]["company_id"] == "5560360793"
    assert "someone@example.se" not in json.dumps(got)


class Answer:
    def __init__(self, body=b"", status: int = 200, json_body=None, content_type="application/xml"):
        self.content, self.status_code, self._json = body, status, json_body
        self.headers = {"content-type": content_type}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


def package(files: dict[str, bytes]) -> bytes:
    """A daily package: a gzip'd tar of one issue's notices."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, body in files.items():
            info = tarfile.TarInfo(f"20261201_233/{name}")
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    return out.getvalue()


class Http:
    """The search API answers each notice's issue; GETs answer from `pages` by URL."""
    def __init__(self, issues: dict[str, str], pages: dict[str, Answer]):
        self.issues, self.pages, self.urls = issues, pages, []

    def post(self, url, json=None, **kw):
        asked = json["query"].split("(")[1].rstrip(")").split()
        return Answer(json_body={"notices": [{"publication-number": n, "ojs-number": self.issues[n]}
                                             for n in asked if n in self.issues]})

    def get(self, url, **kw):
        self.urls.append(url)
        return self.pages.get(url, Answer(b"", 404))


def test_notices_come_from_the_daily_package_once_newest_first(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.time, "sleep", lambda s: None)
    (tmp_path / "ted/awards").mkdir(parents=True)
    (tmp_path / "ted/awards/2026-11.json").write_text(json.dumps([{"publication-number": "3-2026"}]))
    (tmp_path / "ted/awards/2026-12.json").write_text(json.dumps(
        [{"publication-number": "1-2026"}, {"publication-number": "2-2026"}]))
    issues = {"1-2026": "233/2026", "2-2026": "233/2026", "3-2026": "200/2026"}
    day = "https://ted.europa.eu/packages/daily/202600233"
    pages = {day: Answer(package({"00000001_2026.xml": NOTICE}), content_type="application/gzip"),
             # 2-2026 is not in the package: asked alone, and its page answers an empty 200, as
             # ted.europa.eu answered GitHub's runners in run 47139994091.
             "https://ted.europa.eu/en/notice/2-2026/xml": Answer(b"", 200, content_type="text/html")}
    http = Http(issues, pages)
    got = ted_results.run(1, http, stamp="2026-12-03T18:00:00+00:00")
    assert http.urls[0] == day  # the newest month's issue first, one package for its notices
    assert got["notices_read"] == 1 and got["notices_left"] == 2 and got["packages_read"] == 1
    assert got["failed"] == [{"number": "2-2026", "url": "https://ted.europa.eu/en/notice/2-2026/xml",
                              "status": 200, "content_type": "text/html", "bytes": 0, "root": None}]
    stored = json.loads((tmp_path / "ted/results/1-2026.json").read_text(encoding="utf-8"))
    assert stored["source_url"] == f"{day}#20261201_233/00000001_2026.xml"
    assert stored["first_observed"] == "2026-12-03T18:00:00+00:00" and len(stored["xml_sha256"]) == 64
    # Again: the stored notice is not read twice; the failed one is still to do.
    again = ted_results.run(5, Http(issues, pages), stamp="2026-12-04T00:00:00+00:00")
    assert again["notices_current"] == 1 and again["notices_left"] == 2 and again["new_left"] == 2
    assert json.loads((tmp_path / "ted/results/1-2026.json").read_text(encoding="utf-8"))["first_observed"]         == "2026-12-03T18:00:00+00:00"
    assert ted_results.member("834667-2026") == "00834667_2026.xml"
    assert ted_results.package_url("3/2025") == "https://ted.europa.eu/packages/daily/202500003"


def test_an_older_projection_is_read_again_after_new_notices(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.time, "sleep", lambda s: None)
    (tmp_path / "ted/awards").mkdir(parents=True)
    (tmp_path / "ted/results").mkdir(parents=True)
    (tmp_path / "ted/awards/2026-12.json").write_text(json.dumps([{"publication-number": "1-2026"}]))
    (tmp_path / "ted/results/1-2026.json").write_text(json.dumps(
        {"schema_version": 1, "publication_number": "1-2026", "first_observed": "2026-12-01T00:00:00+00:00"}))
    day = "https://ted.europa.eu/packages/daily/202600233"
    pages = {day: Answer(package({"00000001_2026.xml": NOTICE}), content_type="application/gzip")}
    got = ted_results.run(5, Http({"1-2026": "233/2026"}, pages), stamp="2026-12-05T00:00:00+00:00")
    assert got["notices_read"] == 1 and got["older_projection_left"] == 0
    stored = json.loads((tmp_path / "ted/results/1-2026.json").read_text(encoding="utf-8"))
    assert stored["schema_version"] == ted_results.SCHEMA and "title" in stored
    assert stored["first_observed"] == "2026-12-01T00:00:00+00:00"  # when first held, not re-read
