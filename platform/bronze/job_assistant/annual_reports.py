"""Net turnover, the year's result and average employees per employer and financial year, from the
digitally filed annual reports Bolagsverket publishes for free as weekly bulk files (from 2020).

    python platform/bronze/job_assistant/annual_reports.py               # up to --gigabytes of new files
    python platform/bronze/job_assistant/annual_reports.py --gigabytes 0 # every file not read yet
    python platform/bronze/job_assistant/annual_reports.py --gigabytes 0 --from-year 2020  # the whole archive

The files are listed at BASE (an S3 bucket listing, `arsredovisningar/<year>/<week>_<n>.zip`, about
140 GB from 2020 to 2026, a few files a week since). By default the folders from 2025 are read: the
financial years 2024 and 2025; --from-year reaches further back. Each holds one ZIP per report, named
`<organisation number>_<period end>.zip`, with the report's iXBRL files; companies.archive_figures
reads them. Only the employers register.followed names are read. A file is read once (its key and
ETag are recorded) and nothing of it is kept but the figures: raw/job_assistant/annual_reports.json,
written after every file so an interrupted run resumes. A later filing for the same period replaces
an earlier one.
"""
from __future__ import annotations

import argparse
import json
import re
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import requests

from bronze.job_assistant._store import store_dir, write_atomic  # noqa: E402
from bronze.job_assistant.companies import archive_figures  # noqa: E402
from bronze.job_assistant.register import followed  # noqa: E402
from helpers.storage import rawstore  # noqa: E402

BASE = "https://vardefulla-datamangder.bolagsverket.se/arsredovisningar-bulkfiler"


def listing(http) -> list[tuple[str, str, int]]:
    """(key, ETag, bytes) of every bulk file, oldest first."""
    out, marker = [], ""
    while True:
        params = {"prefix": "arsredovisningar/", **({"marker": marker} if marker else {})}
        text = http.get(BASE, params=params, timeout=60).text
        found = re.findall(r"<Key>([^<]+)</Key>.*?<ETag>([^<]+)</ETag>\s*<Size>(\d+)</Size>", text, re.S)
        out += [(k, e.replace("&#34;", "").strip('"'), int(s)) for k, e, s in found]
        if "<IsTruncated>true</IsTruncated>" not in text or not found:
            return sorted(out)
        marker = found[-1][0]


def read(path: Path, wanted: set[str]) -> dict[str, dict]:
    """{organisation number: {period end: figures}} of the wanted companies in one bulk file."""
    out: dict[str, dict] = {}
    with zipfile.ZipFile(path) as bulk:
        for name in bulk.namelist():
            m = re.match(r"(?:.*/)?(\d{10})_(\d{4}-\d{2}-\d{2})\.zip$", name)
            if not m or m.group(1) not in wanted:
                continue
            figures = archive_figures(bulk.read(name))
            own = figures.get(m.group(2)) or {}
            if own:
                out.setdefault(m.group(1), {})[m.group(2)] = own
    return out


def key_year(key: str) -> int | None:
    """Extract the 4-digit year segment from an S3 bulk key like arsredovisningar/2025/01_1.zip."""
    parts = key.split("/")
    if len(parts) < 3 or key.endswith("/") or not re.fullmatch(r"\d{4}", parts[1]):
        return None
    return int(parts[1])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gigabytes", type=float, default=2.0, help="new bytes to read this run; 0 for all")
    ap.add_argument("--from-year", type=int, default=2025, help="the first year folder to read")
    args = ap.parse_args()
    path = store_dir() / "annual_reports.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"read": {}, "companies": {}}
    http = rawstore.session()
    wanted = followed()
    todo = [
        f for f in listing(http)
        if state["read"].get(f[0]) != f[1] and (year := key_year(f[0])) is not None and year >= args.from_year
    ]
    budget, used, done, failed = args.gigabytes * 1e9, 0, 0, 0
    for key, etag, size in todo:
        if budget and used + size > budget and done:
            break
        ok = False
        for attempt in range(2):
            try:
                with tempfile.TemporaryDirectory() as folder:
                    local = Path(folder) / "bulk.zip"
                    with http.get(f"{BASE}/{key}", stream=True, timeout=(30, 300)) as r, local.open("wb") as out:
                        r.raise_for_status()
                        for chunk in r.iter_content(1 << 20):
                            out.write(chunk)
                    for number, periods in read(local, wanted).items():
                        for end, figures in periods.items():
                            state["companies"].setdefault(number, {})[end] = {**figures, "file": key}
                ok = True
                break
            except (requests.RequestException, zipfile.BadZipFile, OSError) as exc:
                if attempt == 0:
                    print(f"{key}: transient download error ({exc}), retrying once", flush=True)
                else:
                    print(f"{key}: skipped after retry ({exc})", flush=True)
                    failed += 1
        if not ok:
            continue
        state["read"][key] = etag
        state.update(schema_version=1, source=BASE, updated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        write_atomic(path, state)
        used, done = used + size, done + 1
        print(f"{key}: read ({used / 1e9:.1f} GB this run)", flush=True)
    print(f"annual reports: {done} files read, {failed} failed, {len(todo) - done} left, {len(state['companies'])} employers with figures")


if __name__ == "__main__":
    main()
