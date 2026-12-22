"""The results of each TED contract award notice ted.py found, read from the notice's eForms XML.

    python platform/bronze/job_assistant/ted_results.py [--limit 12]

TED's search API returns a notice's lots, tenders, winners and contracts as separate flat lists
that are not paired (notice 834667-2026: nine winner identifiers, four lots, the names repeated
per lot), so it cannot say who won which lot, for what value, or when the contract was signed.
The notice's eForms XML (https://ted.europa.eu/en/notice/<number>/xml) holds those relations:

    LotResult (a lot's outcome: selec-w a winner chosen, clos-nw / open-nw none)
      -> LotTender (a winning tender: its value, its lot) -> TenderingParty -> Tenderer (organisation)
      -> SettledContract (award decision date, signing date, contract reference, framework or not)

The XML comes from TED's daily packages (https://ted.europa.eu/packages/daily/<year><issue>, every
notice of one Official Journal S issue, about 17 MB), found through the search API's `ojs-number`.
The notice's own page (above) answered GitHub's runners with an empty 200 (run 47139994091: 0 of
400), while the search API answered them; a notice a package lacks is still asked for alone.

Each notice is stored once, projected to those relations, as raw/ted/results/<number>.json with
the XML's SHA-256, `source_url` (the package and the file in it) and `first_observed`, the time
this pipeline first held it. Contact names, e-mail addresses, telephone numbers and street addresses
in the XML are never kept. At most --limit packages are read a run, the newest notices first; a
notice that fails is not stored, stays to do and is described in results_status.json (status,
content type, bytes, XML root), with the coverage: wanted, stored, left. A refused search request
stops the run with exit 3 (an optional source: the stored notices stay, the subject goes on).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from bronze.job_assistant._store import write_atomic  # noqa: E402
from helpers.employer_resolution import normalize_org_number  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

SOURCE = "ted"
XML = "https://ted.europa.eu/en/notice/{}/xml"
# The Official Journal S of a day as one archive of every notice's XML (TED's daily packages).
PACKAGE = "https://ted.europa.eu/packages/daily/{}"
SEARCH = "https://api.ted.europa.eu/v3/notices/search"
DEGRADED = ingest_run.DEGRADED
# 2: procedure and lot titles; 3: where the contract is performed (BT-5071 NUTS, BT-727 anyw-cou
# for the whole country). A notice stored with an older projection is read again after the new
# notices, its first_observed kept.
SCHEMA = 3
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


def performed(element) -> list[dict]:
    """Where a procurement or lot is performed (cac:RealizedLocation): a NUTS code (SE110 is Stockholm
    county), anyw-cou (anywhere in the country) or anyw-eea, and the city where given. Not the buyer's
    or the supplier's address, which say where they sit."""
    out = []
    for place in element.findall("cac:ProcurementProject/cac:RealizedLocation", NS):
        out.append({"nuts": text(place, "cac:Address/cbc:CountrySubentityCode"),
                    "anywhere": text(place, "cac:Address/cbc:Region"),
                    "city": text(place, "cac:Address/cbc:CityName")})
    return out


def parse(xml: bytes) -> dict:
    """The notice's results as relations, without any contact or address."""
    root = ET.fromstring(xml)
    result = root.find(".//efac:NoticeResult", NS)
    if result is None or result.find("efac:LotResult", NS) is None:
        raise ET.ParseError("expected TED eForms notice with lot results")
    organisations = {}
    for org in root.findall(".//efac:Organizations/efac:Organization/efac:Company", NS):
        ref = text(org, "cac:PartyIdentification/cbc:ID")
        if ref:
            organisations[ref] = {"company_id": text(org, "cac:PartyLegalEntity/cbc:CompanyID"),
                                  "name": text(org, "cac:PartyName/cbc:Name"),
                                  "country": text(org, "cac:PostalAddress/cac:Country/cbc:IdentificationCode"),
                                  "size": text(org, "efbc:CompanySizeCode")}
    lots, tenders, contracts, parties = [], {}, {}, {}
    titles = {text(lot, "cbc:ID"): text(lot, "cac:ProcurementProject/cbc:Name")
              for lot in root.findall("cac:ProcurementProjectLot", NS)}
    places = {text(lot, "cbc:ID"): performed(lot) for lot in root.findall("cac:ProcurementProjectLot", NS)}
    if result is not None:
        for lot in result.findall("efac:LotResult", NS):
            lot_id = text(lot, "efac:TenderLot/cbc:ID")
            lots.append({"result_id": text(lot, "cbc:ID"), "lot_id": lot_id, "title": titles.get(lot_id),
                         "places": places.get(lot_id) or [],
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
    return {"schema_version": SCHEMA,
            "notice_type": text(root, "cbc:NoticeTypeCode"),
            "notice_version": text(root, "cbc:VersionID"),
            "procedure_id": text(root, "cbc:ContractFolderID"),
            "title": text(root, "cac:ProcurementProject/cbc:Name"),
            "places": performed(root),
            "published_date": day(text(root, ".//efac:Publication/efbc:PublicationDate")),
            "dispatch_date": day(text(root, "cbc:IssueDate")),
            "buyers": ids(root, "cac:ContractingParty/cac:Party/cac:PartyIdentification/cbc:ID"),
            "notice_value": amount(result, "cbc:TotalAmount"),
            "framework_max_value": amount(result, "efbc:OverallMaximumFrameworkContractsAmount"),
            "organisations": organisations, "lots": lots, "tenders": tenders, "contracts": contracts,
            "parties": parties}


def winners(notice: dict) -> tuple[set[str], int]:
    """(organisation numbers of a stored notice's winning suppliers, winners it does not resolve).

    The same path and number rule as silver's int_org_ted_awards: a lot with a chosen winner
    (selec-w) -> its tenders -> each tender's party -> the party's organisations -> company_id.
    A foreign or personal identifier is left out. A reference that leads nowhere, or a party
    without organisations, is counted. A structure parse() does not write raises ValueError."""
    lots, *tables = (notice.get(k) for k in ("lots", "tenders", "parties", "organisations"))
    if not (isinstance(lots, list) and all(isinstance(lot, dict) for lot in lots)
            and all(isinstance(table, dict) for table in tables)):
        raise ValueError(f"TED results notice {notice.get('publication_number')}: unsupported structure")
    tenders, parties, organisations = tables
    numbers, unresolved = set(), 0
    for ref in {t for lot in lots if lot.get("status") == "selec-w" for t in lot.get("tenders") or []}:
        party = parties.get((tenders.get(ref) or {}).get("party_id"))
        if not party:
            unresolved += 1
            continue
        for member in party:
            organisation = organisations.get(member["org_ref"])
            if organisation is None:
                unresolved += 1
            elif number := normalize_org_number(organisation["company_id"]):
                numbers.add(number)
    return numbers, unresolved


def suppliers() -> set[str]:
    """Every winning supplier in the stored notices."""
    numbers, unresolved, notices = set(), 0, 0
    for path in sorted((rawstore.RAW / SOURCE / "results").glob("*.json")):
        try:
            found, missing = winners(json.loads(path.read_text(encoding="utf-8")))
        except json.JSONDecodeError as error:
            raise ValueError(f"TED results notice {path.stem}: unreadable JSON") from error
        numbers |= found
        unresolved += missing
        notices += 1
    print(f"TED suppliers: {len(numbers)} from {notices} notices, {unresolved} unresolved winners", flush=True)
    return numbers


def wanted() -> dict[str, str | None]:
    """Every notice number in the stored search answers, newest month first, with its Official
    Journal S issue where the answer has it (ted.py asks for ojs-number)."""
    out = {}
    for path in sorted((rawstore.RAW / SOURCE / "awards").glob("*.json"), reverse=True):
        out |= {n["publication-number"]: n.get("ojs-number") for n in json.loads(path.read_text(encoding="utf-8"))}
    return out


def describe(response, url: str) -> dict:
    """What an answer was, to tell a failed fetch (status, empty body, an HTML page) from a parse error."""
    body = response.content or b""
    root = None
    try:
        root = ET.fromstring(body).tag.split("}")[-1] if body else None
    except ET.ParseError:
        root = "unparsed"
    return {"url": url, "status": response.status_code, "content_type": response.headers.get("content-type"),
            "bytes": len(body), "root": root}


def issues(http, numbers: list[str]) -> dict[str, str]:
    """Each notice's Official Journal S issue ("233/2026"), from TED's search API in batches."""
    out = {}
    for i in range(0, len(numbers), 100):
        batch = numbers[i:i + 100]
        response = http.post(SEARCH, json={"query": f"publication-number IN ({' '.join(batch)})",
                                           "fields": ["publication-number", "ojs-number"], "limit": 250},
                             timeout=(10, 30))
        response.raise_for_status()
        out |= {n["publication-number"]: n["ojs-number"] for n in response.json()["notices"] if n.get("ojs-number")}
    return out


def package_url(issue: str) -> str:
    number, year = issue.split("/")
    return PACKAGE.format(f"{year}{int(number):05d}")


def member(number: str) -> str:
    """The file a daily package holds a notice in: 834667-2026 is 00834667_2026.xml."""
    serial, year = number.split("-")
    return f"{int(serial):08d}_{year}.xml"


def keep(number: str, xml: bytes, url: str, stamp: str) -> None:
    path = rawstore.RAW / SOURCE / "results" / f"{number}.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    notice = {"publication_number": number, **parse(xml), "xml_sha256": hashlib.sha256(xml).hexdigest(),
              "source_url": url, "first_observed": old.get("first_observed") or stamp}
    payload = json.dumps(notice, ensure_ascii=False, sort_keys=True).encode("utf-8")
    rawstore.store(SOURCE, f"results/{number}.json", payload, url=url)


def run(limit: int, http=None, stamp: str | None = None) -> dict:
    """Read the notices not stored yet, newest first, from at most `limit` daily packages; a notice
    a package lacks is asked for alone. A notice that fails stays to do, its answer described."""
    http = http or rawstore.session()
    stamp = stamp or datetime.now(timezone.utc).isoformat(timespec="seconds")
    every = wanted()
    versions = {p.stem: json.loads(p.read_text(encoding="utf-8")).get("schema_version", 1)
                for p in (rawstore.RAW / SOURCE / "results").glob("*.json")}
    stored = {n for n, v in versions.items() if v >= SCHEMA}
    # New notices first, then those stored with an older projection, each list newest first.
    todo = [n for n in every if n not in versions] + [n for n in every if n in versions and n not in stored]
    where = {n: every[n] for n in todo if every[n]}
    if missing := [n for n in todo if n not in where]:
        where |= issues(http, missing)
    by_issue: dict[str, list[str]] = {}
    for number in todo:
        by_issue.setdefault(where.get(number, ""), []).append(number)
    read, failed, packages, done = 0, [], 0, set()
    for issue, numbers in by_issue.items():
        if packages >= limit:
            break
        found = {}
        if issue:
            packages += 1
            url = package_url(issue)
            response = http.get(url, timeout=(10, 45))
            if response.status_code == 200 and response.content[:2] == b"\x1f\x8b":
                with tarfile.open(fileobj=io.BytesIO(response.content)) as archive:
                    names = {m.name.rsplit("/", 1)[-1]: m for m in archive.getmembers()}
                    for number in numbers:
                        if (m := names.get(member(number))) and m.isfile() and m.size <= 64 * 1024**2:
                            found[number] = (archive.extractfile(m).read(), f"{url}#{m.name}")
            else:
                failed.append({"package": issue, **describe(response, url)})
        for number in numbers:
            xml, url = found.get(number) or (None, XML.format(number))
            if xml is None:
                response = http.get(url, timeout=(10, 30))
                xml = response.content if response.status_code == 200 else b""
                time.sleep(0.5)
            try:
                keep(number, xml, url, stamp)
                read += 1
                done.add(number)
            except ET.ParseError:  # nothing stored: the notice stays to do
                failed.append({"number": number, **(describe(response, url) if not found.get(number) else
                                                     {"url": url, "root": "unparsed"})})
    # Coverage: notices with no eForms results yet, and notices whose stored results are an older
    # projection (their lots and winners are read; titles are missing).
    new_left = sum(1 for n in todo if n not in versions and n not in done)
    older_left = sum(1 for n in todo if n in versions and n not in done)
    return {"notices_wanted": len(every), "notices_current": len(stored) + read, "notices_read": read,
            "notices_left": new_left + older_left, "new_left": new_left, "older_projection_left": older_left,
            "packages_read": packages, "failed": failed[:50], "failed_count": len(failed)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=12, help="daily packages a run")
    args = ap.parse_args()
    stamp = ingest_run.utc_now()
    status_path = rawstore.RAW / SOURCE / "results_status.json"
    try:
        found = run(args.limit, stamp=stamp)
    except Exception as error:  # an optional source: record, keep what is stored, do not stop the subject
        ingest_run.record_error(status_path, error, stamp=stamp, preserve_previous=False)
        print(f"TED results failed, stored notices kept: {type(error).__name__}", file=sys.stderr)
        sys.exit(ingest_run.DEGRADED)
    if found["failed_count"]:
        write_atomic(status_path, {**found, "last_error": stamp, "error": "TED package or notice unavailable"})
        sys.exit(DEGRADED)
    ingest_run.record_ok(status_path, found, stamp=stamp)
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
    assert got["lots"][0] == {"result_id": "RES-1", "lot_id": "LOT-1", "title": None, "places": [], "status": "selec-w",
                              "tenders": ["TEN-1"], "contracts": [], "framework_max_value": None}, got["lots"]
    assert got["tenders"]["TEN-1"]["value"] == {"amount": 100.0, "currency": "SEK"}
    assert got["contracts"]["CON-1"]["award_date"] == "2026-08-14" and got["contracts"]["CON-1"]["tenders"] == ["TEN-1"]
    assert got["parties"]["TPA-1"] == [{"org_ref": "ORG-2", "lead": False}]
    assert "Secret" not in json.dumps(got), "contacts are never kept"


if __name__ == "__main__":
    _check()
    main()
