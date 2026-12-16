"""Notices of redundancy (varsel) per SNI 2025 section and month, from Arbetsförmedlingen's monthly
national series, so the employer panel can show how its industry fares. Per employer, varsel is
not open data; this is the industry's figure and is shown as such.

    python platform/bronze/job_assistant/varsel.py      # raw/job_assistant/varsel.json

The workbook (web-varsel-bransch-199201-<last month>.xlsx) is linked from PAGE; its sheet
`Avd 202512-` counts the people a notice concerns per SNI 2025 section (A, B, ...) and month from
December 2025, the first month on SNI 2025. An empty cell is no published count and stays absent.
"""
from __future__ import annotations

import io
import re
from datetime import datetime, timezone

from bronze.job_assistant._store import store_dir, write_atomic  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

PAGE = "https://arbetsformedlingen.se/statistik/sok-statistik/tidigare-statistik-tidsserier"
SHEET = "Avd 202512-"


def workbook_url(html: str) -> str:
    found = re.findall(r'href="([^"]*web-varsel-bransch-\d{6}-\d{4}-\d{2}\.xlsx)"', html)
    if not found:
        raise ValueError(f"{PAGE}: no varsel-by-industry workbook linked")
    return "https://arbetsformedlingen.se" + found[0] if found[0].startswith("/") else found[0]


def sections(xlsx: bytes) -> tuple[list[str], dict[str, dict]]:
    """(months, {section letter: {"name", "months": {month: people}}}) from the SNI 2025 sheet."""
    import openpyxl
    rows = list(openpyxl.load_workbook(io.BytesIO(xlsx), read_only=True)[SHEET].iter_rows(values_only=True))
    header = next(i for i, r in enumerate(rows) if r and str(r[0] or "").startswith("SNI2025_AVD"))
    columns = [(i, str(m)) for i, m in enumerate(rows[header][1:], start=1) if m]
    months = [month for _, month in columns]
    out = {}
    for r in rows[header + 1:]:
        m = re.match(r"([A-U])\s*-\s*(.+)", str(r[0] or ""))
        if m:
            out[m.group(1)] = {"name": m.group(2).strip(),
                               "months": {mo: int(r[i]) for i, mo in columns if isinstance(r[i], (int, float))}}
    if not any(section["months"] for section in out.values()):
        raise ValueError(f"{SHEET}: no monthly section counts")
    return months, out


def main() -> None:
    http = rawstore.session()
    page = http.get(PAGE, timeout=(5, 15))
    page.raise_for_status()
    url = workbook_url(page.text)
    path = store_dir() / "varsel.json"
    if ingest_run.read_status(path).get("url") == url:
        print(f"varsel: unchanged ({url.rsplit('/', 1)[-1]})")
        return
    book = http.get(url, timeout=(5, 30))
    book.raise_for_status()
    months, found = sections(book.content)
    write_atomic(path, {"schema_version": 1, "url": url, "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                        "unit": "people a notice of redundancy concerns", "months": months, "sections": found})
    print(f"varsel: {len(found)} sections, {months[0]} to {months[-1]}")


if __name__ == "__main__":
    main()
