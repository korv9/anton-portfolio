"""TED eForms results (ted_results.py): each winning tender paired with its lot, its tendering
organisations and its contract, a consortium kept as one party, a lot without a winner kept, and
each notice read once."""
from __future__ import annotations

import json

import pytest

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
    def __init__(self, body: bytes, status: int = 200):
        self.content, self.status_code = body, status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class Http:
    def __init__(self, *answers):
        self.answers, self.urls = list(answers), []

    def get(self, url, **kw):
        self.urls.append(url)
        return self.answers.pop(0)


def test_each_notice_is_read_once_up_to_the_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.rawstore, "RAW", tmp_path)
    monkeypatch.setattr(ted_results.time, "sleep", lambda s: None)
    (tmp_path / "ted/awards").mkdir(parents=True)
    (tmp_path / "ted/awards/2026-12.json").write_text(json.dumps(
        [{"publication-number": "1-2026"}, {"publication-number": "2-2026"}]))
    http = Http(Answer(NOTICE))
    assert ted_results.run(1, http) == {"notices_read": 1, "notices_left": 1, "unreadable": []}
    stored = json.loads((tmp_path / "ted/results/1-2026.json").read_text(encoding="utf-8"))
    assert stored["publication_number"] == "1-2026" and len(stored["xml_sha256"]) == 64
    # An empty answer (TED gave one in run 47129620501) is skipped, not fatal, and asked again.
    assert ted_results.run(5, Http(Answer(b""))) == {"notices_read": 0, "notices_left": 0, "unreadable": ["2-2026"]}
    http = Http(Answer(NOTICE))
    assert ted_results.run(5, http) == {"notices_read": 1, "notices_left": 0, "unreadable": []}
    assert http.urls == ["https://ted.europa.eu/en/notice/2-2026/xml"]
    # Nothing left: no request is made (Http() has no answer to give).
    assert ted_results.run(5, Http()) == {"notices_read": 0, "notices_left": 0, "unreadable": []}
    # A refused request (429) stops the run; main() turns that into exit 3.
    (tmp_path / "ted/results/2-2026.json").unlink()
    with pytest.raises(RuntimeError):
        ted_results.run(5, Http(Answer(b"", 429)))
