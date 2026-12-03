"""The results of each TED contract award notice ted.py found, read from the notice's eForms XML.

    python platform/bronze/job_assistant/ted_results.py [--limit 400]

TED's search API returns a notice's lots, tenders, winners and contracts as separate flat lists
that are not paired (notice 834667-2026: nine winner identifiers, four lots, the names repeated
per lot), so it cannot say who won which lot, for what value, or when the contract was signed.
The notice's eForms XML (https://ted.europa.eu/en/notice/<number>/xml) holds those relations:

    LotResult (a lot's outcome: selec-w a winner chosen, clos-nw / open-nw none)
      -> LotTender (a winning tender: its value, its lot) -> TenderingParty -> Tenderer (organisation)
      -> SettledContract (award decision date, signing date, contract reference, framework or not)

Each notice is stored once, projected to those relations, as raw/ted/results/<number>.json with
the XML's URL and SHA-256 in the provenance line. Contact names, e-mail addresses, telephone
numbers and street addresses in the XML are never kept. An empty or broken XML answer is listed
as unreadable and asked again next run. At most --limit notices are read a run;
the rest wait for the next one. A refused or failing request stops the run with exit 3 (an
optional source: the stored notices stay, the subject goes on).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

SOURCE = "ted"
XML = "https://ted.europa.eu/en/notice/{}/xml"
DEGRADED = 3
NS = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "efac": "http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1",
    "efbc": "http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1",
}


def text(element, path: str) -> str | None:
    found = element.find(path, NS) if element is not None else None
    return found.text.strip() if found is not None and found.text and found.text.strip() else None


def ids(element, path: str) -> list[str]:
    return [e.text.strip() for e in element.findall(path, NS) if e.text and e.text.strip()]


def amount(element, path: str) -> dict | None:
    found = element.find(path, NS) if element is not None else None
    if found is None or not (found.text or "").strip():
        return None
    return {"amount": float(found.text), "currency": found.get("currencyID")}


def day(value: str | None) -> str | None:
    """eForms dates carry a zone ("2026-08-14Z", "2026-12-01+01:00"); the day is what they state."""
    return value[:10] if value else None


def parse(xml: bytes) -> dict:
    """The notice's results as relations, without any contact or address."""
    root = ET.fromstring(xml)
    result = root.find(".//efac:NoticeResult", NS)
    organisations = {}
    for org in root.findall(".//efac:Organizations/efac:Organization/efac:Company", NS):
        ref = text(org, "cac:PartyIdentification/cbc:ID")
        if ref:
            organisations[ref] = {"company_id": text(org, "cac:PartyLegalEntity/cbc:CompanyID"),
                                  "name": text(org, "cac:PartyName/cbc:Name"),
                                  "country": text(org, "cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
                                  "size": text(org, "efbc:CompanySizeCode")}
    lots, tenders, contracts, parties = [], {}, {}, {}
    if result is not None:
        for lot in result.findall("efac:LotResult", NS):
            lots.append({"result_id": text(lot, "cbc:ID"), "lot_id": text(lot, "efac:TenderLot/cbc:ID"),
                         "status": text(lot, "cbc:TenderResultCode"),
                         "tenders": ids(lot, "efac:LotTender/cbc:ID"),
                         "contracts": ids(lot, "efac:SettledContract/cbc:ID"),
                         "framework_max_value": amount(lot, "efac:FrameworkAgreementValues/cbc:MaximumValueAmount")})
        for tender in result.findall("efac:LotTender", NS):
            tenders[text(tender, "cbc:ID")] = {"lot_id": text(tender, "efac:TenderLot/cbc:ID"),
                                               "party_id": text(tender, "efac:TenderingParty/cbc:ID"),
                                               "value": amount(tender, "cac:LegalMonetaryTotal/cbc:PayableAmount"),
                                               "rank": text(tender, "cbc:RankCode")}
        for contract in result.findall("efac:SettledContract", NS):
            contracts[text(contract, "cbc:ID")] = {
                "reference": text(contract, "efac:ContractReference/cbc:ID"),
                "award_date": day(text(contract, "cbc:AwardDate")),
                "signed_date": day(text(contract, "cbc:IssueDate")),
                "framework": text(contract, "efbc:ContractFrameworkIndicator") == "true",
                "tenders": ids(contract, "efac:LotTender/cbc:ID")}
        for party in result.findall("efac:TenderingParty", NS):
            parties[text(party, "cbc:ID")] = [
                {"org_ref": text(t, "cbc:ID"), "lead": text(t, "efbc:GroupLeadIndicator") == "true"}
                for t in party.findall("efac:Tenderer", NS)]
    return {"schema_version": 1,
            "notice_type": text(root, "cbc:NoticeTypeCode"),
            "notice_version": text(root, "cbc:VersionID"),
            "procedure_id": text(root, "cbc:ContractFolderID"),
            "published_date": day(text(root, ".//efac:Publication/efbc:PublicationDate")),
            "dispatch_date": day(text(root, "cbc:IssueDate")),
            "buyers": ids(root, "cac:ContractingParty/cac:Party/cac:PartyIdentification/cbc:ID"),
            "notice_value": amount(result, "cbc:TotalAmount"),
            "framework_max_value": amount(result, "efbc:OverallMaximumFrameworkContractsAmount"),
            "organisations": organisations, "lots": lots, "tenders": tenders, "contracts": contracts,
            "parties": parties}


def wanted() -> list[str]:
    """Every notice number in the stored search answers, newest month first."""
    out = []
    for path in sorted((rawstore.RAW / SOURCE / "awards").glob("*.json"), reverse=True):
        out += [n["publication-number"] for n in json.loads(path.read_text(encoding="utf-8"))]
    return out


def run(limit: int, http=None) -> dict:
    http = http or rawstore.session()
    stored = {p.stem for p in (rawstore.RAW / SOURCE / "results").glob("*.json")}
    todo = [n for n in wanted() if n not in stored]
    unreadable = []
    for number in todo[:limit]:
        url = XML.format(number)
        response = http.get(url, timeout=60)
        response.raise_for_status()
        try:
            notice = {"publication_number": number, **parse(response.content)}
        except ET.ParseError:  # an empty or broken answer: nothing stored, asked again next run
            unreadable.append(number)
            continue
        notice["xml_sha256"] = hashlib.sha256(response.content).hexdigest()
        payload = json.dumps(notice, ensure_ascii=False, sort_keys=True).encode("utf-8")
        rawstore.store(SOURCE, f"results/{number}.json", payload, url=url)
        time.sleep(0.5)
    return {"notices_read": min(limit, len(todo)) - len(unreadable), "notices_left": max(0, len(todo) - limit),
            "unreadable": unreadable}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=400)
    args = ap.parse_args()
    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    status_path = rawstore.RAW / SOURCE / "results_status.json"
    try:
        found = run(args.limit)
    except Exception as error:  # an optional source: record, keep what is stored, do not stop the subject
        write_atomic(status_path, {"last_error": stamp, "error": f"{type(error).__name__}: {str(error)[:300]}"})
        print(f"TED results failed, stored notices kept: {type(error).__name__}: {error}", file=sys.stderr)
        sys.exit(DEGRADED)
    write_atomic(status_path, {"last_ok": stamp, **found})
    print(f"TED results: {found}", flush=True)


def _check() -> None:
    xml = b"""<N xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
      xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
      xmlns:efac="http://data.europa.eu/p27/eforms-ubl-extension-aggregate-components/1"
      xmlns:efbc="http://data.europa.eu/p27/eforms-ubl-extension-basic-components/1">
      <cbc:NoticeTypeCode>can-standard</cbc:NoticeTypeCode><efac:Organizations><efac:Organization><efac:Company>
      <cac:PartyIdentification><cbc:ID>ORG-2</cbc:ID></cac:PartyIdentification><cac:PartyName><cbc:Name>A AB</cbc:Name>
      </cac:PartyName><cac:PartyLegalEntity><cbc:CompanyID>556036-0793</cbc:CompanyID></cac:PartyLegalEntity>
      <cac:Contact><cbc:Name>Secret Person</cbc:Name></cac:Contact></efac:Company></efac:Organization></efac:Organizations>
      <efac:NoticeResult><efac:LotResult><cbc:ID>RES-1</cbc:ID><cbc:TenderResultCode>selec-w</cbc:TenderResultCode>
      <efac:LotTender><cbc:ID>TEN-1</cbc:ID></efac:LotTender><efac:TenderLot><cbc:ID>LOT-1</cbc:ID></efac:TenderLot>
      </efac:LotResult><efac:LotTender><cbc:ID>TEN-1</cbc:ID><cac:LegalMonetaryTotal><cbc:PayableAmount currencyID="SEK">
      100</cbc:PayableAmount></cac:LegalMonetaryTotal><efac:TenderingParty><cbc:ID>TPA-1</cbc:ID></efac:TenderingParty>
      <efac:TenderLot><cbc:ID>LOT-1</cbc:ID></efac:TenderLot></efac:LotTender><efac:SettledContract><cbc:ID>CON-1</cbc:ID>
      <cbc:AwardDate>2026-08-14Z</cbc:AwardDate><cbc:IssueDate>2026-09-14Z</cbc:IssueDate><efac:LotTender><cbc:ID>TEN-1
      </cbc:ID></efac:LotTender></efac:SettledContract><efac:TenderingParty><cbc:ID>TPA-1</cbc:ID><efac:Tenderer>
      <cbc:ID>ORG-2</cbc:ID></efac:Tenderer></efac:TenderingParty></efac:NoticeResult></N>"""
    got = parse(xml)
    assert got["lots"][0] == {"result_id": "RES-1", "lot_id": "LOT-1", "status": "selec-w", "tenders": ["TEN-1"],
                              "contracts": [], "framework_max_value": None}, got["lots"]
    assert got["tenders"]["TEN-1"]["value"] == {"amount": 100.0, "currency": "SEK"}
    assert got["contracts"]["CON-1"]["award_date"] == "2026-08-14" and got["contracts"]["CON-1"]["tenders"] == ["TEN-1"]
    assert got["parties"]["TPA-1"] == [{"org_ref": "ORG-2", "lead": False}]
    assert "Secret" not in json.dumps(got), "contacts are never kept"


if __name__ == "__main__":
    _check()
    main()
