"""Industry (SNI 2025), legal form and activity per employer, from SCB's company register as Bolagsverket
publishes it for free (värdefulla datamängder, a weekly bulk file; no account, no agreement).

    python platform/bronze/job_assistant/register.py      # raw/job_assistant/register.json

scb_bulkfil.zip holds one tab-separated row per legal unit (cp1252): PeOrgNr (16 + the organisation
number for a legal person), Namn (the registered name), Foretagsnamn (a trade name, often empty),
JurForm, FtgStat (1 active), Ng1..Ng5 (SNI 2025 codes, Ng1 the main one). Addresses are not kept.
The names of the codes come from SCB's SNI 2025 list (sni-2025.xlsx). Only the employers followed
here are kept: every organisation number with a Data/IT ad since 2020 (history.employer_years) or in
the store, and every winning supplier in the stored TED notices (ted_results.suppliers). A file is read again only when its ETag changes.
"""
from __future__ import annotations

import io
import json
import zipfile
from datetime import datetime, timezone

from bronze.job_assistant._store import load_ads, store_dir  # noqa: E402
from bronze.job_assistant import history, ted_results  # noqa: E402
from helpers.core.config import RAW  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402
from helpers.validation.raw_contract import write_validated_json  # noqa: E402

BULK = "https://vardefulla-datamangder.bolagsverket.se/scb/scb_bulkfil.zip"
NAMES = "https://www.scb.se/globalassets/sni-2025.xlsx"


def followed() -> set[str]:
    numbers = set(history.employer_years())
    numbers |= {n for r in load_ads(store_dir() / "ads.json").values() if (n := history.legal(r.get("organisation_number")))}
    # Sprint 3.9: include TED award winners and ATS career-board orgs (zero extra HTTP cost)
    numbers |= ted_results.suppliers()
    ats_dir = RAW / "job_ats" / "boards"
    if ats_dir.is_dir():
        for p in sorted(ats_dir.glob("*.json"))[-3:]:
            try:
                doc = json.loads(p.read_text(encoding="utf-8"))
                boards = doc.get("boards") if isinstance(doc, dict) else doc
                for b in (boards or []):
                    if isinstance(b, dict) and (n := history.legal(b.get("organisation_number"))):
                        numbers.add(n)
            except (OSError, ValueError):
                continue
    return numbers


def sni_names(xlsx: bytes) -> tuple[dict[str, str], dict[str, tuple[str, str]]]:
    """({five-digit code: name}, {two-digit division: (section letter, section name)})."""
    import openpyxl
    book = openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True)
    sheet = lambda prefix: next(ws for ws in book.worksheets if ws.title.startswith(prefix))  # noqa: E731
    sections = {r[0]: r[1] for r in list(sheet("Avdelning").iter_rows(values_only=True))[1:] if r[0]}
    divisions = {r[0]: (r[2], sections.get(r[2], "")) for r in list(sheet("Huvudgrupp").iter_rows(values_only=True))[1:] if r[0]}
    detail = {str(r[1]): r[2] for r in list(sheet("Detaljgrupp").iter_rows(values_only=True))[1:] if r[1]}
    return detail, divisions


def rows(bulk: bytes, wanted: set[str]) -> dict[str, dict]:
    with zipfile.ZipFile(io.BytesIO(bulk)) as z:
        members = [m for m in z.infolist() if not m.is_dir()]
        if len(members) != 1 or members[0].file_size > 4 * 1024**3:
            raise ValueError("expected one SCB register file up to 4 GiB")
        with z.open(members[0]) as handle:
            return _read_rows(io.TextIOWrapper(handle, encoding="cp1252", newline=""), wanted)


def _read_rows(lines, wanted: set[str]) -> dict[str, dict]:
    header = next(lines, "").rstrip("\r\n").split("\t")
    if "PeOrgNr" not in header:
        raise ValueError("SCB register missing PeOrgNr")
    out = {}
    for line in lines:
        row = dict(zip(header, line.rstrip("\r\n").split("\t")))
        number = row.get("PeOrgNr", "")
        if number.startswith("16") and number[2:] in wanted:
            out[number[2:]] = {"name": row.get("Namn") or None, "trade_name": row.get("Foretagsnamn") or None,
                               "jurform": row.get("JurForm") or None, "active": row.get("FtgStat") == "1",
                               "sni": [row[f"Ng{i}"] for i in range(1, 6) if row.get(f"Ng{i}", "").strip("0")]}
    if not out:
        raise ValueError("SCB register matched no followed employers")
    return out


def reach(companies: dict, wanted: set[str]) -> str:
    """How many followed employers, and how many TED suppliers among them, the register holds."""
    suppliers = ted_results.suppliers()
    return (f"{len(wanted & companies.keys())} of {len(wanted)} followed employers found; "
            f"TED suppliers: {len(suppliers & companies.keys())} of {len(suppliers)}")


def main() -> None:
    path = store_dir() / "register.json"
    old = ingest_run.read_status(path)
    http = rawstore.session()
    etags = {}
    for url in (BULK, NAMES):
        response = http.head(url, timeout=60, allow_redirects=True)
        response.raise_for_status()
        etags[url] = response.headers.get("ETag")
    wanted = followed()
    # A file written before names were kept (schema 1) is read again.
    if (old.get("schema_version") == 2 and old.get("companies") and all(etags.values()) and old.get("etags") == etags
            and set(old.get("companies", {})) | set(old.get("missing", [])) >= wanted):
        print(f"register: unchanged, {reach(old['companies'], wanted)}")
        return
    bulk, names = (http.get(u, timeout=(15, 120)) for u in (BULK, NAMES))
    bulk.raise_for_status(), names.raise_for_status()
    detail, divisions = sni_names(names.content)
    if not detail or not divisions:
        raise ValueError("empty SNI classification")
    found = rows(bulk.content, wanted)
    for entry in found.values():
        entry["sni"] = [{"code": c, "text": detail.get(c)} for c in entry["sni"]]
        main_code = entry["sni"][0]["code"] if entry["sni"] else ""
        section = divisions.get(main_code[:2])
        entry["section"] = {"code": section[0], "text": section[1]} if section else None
    write_validated_json(
        path,
        {"schema_version": 2, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "sources": [BULK, NAMES], "etags": etags, "companies": found,
         "missing": sorted(wanted - set(found))},
        source_id="register",
        relative_path="job_assistant/register.json",
        expected_type=dict,
        required_keys=("companies",),
        min_shrink_ratio=0.5,
    )
    print(f"register: {reach(found, wanted)}")


if __name__ == "__main__":
    main()
