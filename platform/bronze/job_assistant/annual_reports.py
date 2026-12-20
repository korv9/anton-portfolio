"""Incrementally read Bolagsverket's weekly iXBRL ZIPs for followed employers.

    python platform/bronze/job_assistant/annual_reports.py --from-year 2023 --gigabytes 0.5

The byte limit includes listing pages, retries and incomplete downloads. Repeat the command
for older years. Each complete ZIP commits its ETag and figures in one atomic replacement of
annual_reports.json. The separate status file is advisory and never advances that checkpoint.
"""
from __future__ import annotations

import argparse
import io
import json
import math
import os
import random
import re
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections import deque
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from http.client import IncompleteRead
from typing import BinaryIO

import requests
from bronze.job_assistant._store import store_dir, write_atomic
from bronze.job_assistant.companies import archive_figures
from bronze.job_assistant.register import followed
from helpers.storage import ingest_run, rawstore
from urllib3.exceptions import HTTPError as TransportError
from urllib3.util.retry import Retry

BASE = "https://vardefulla-datamangder.bolagsverket.se/arsredovisningar-bulkfiler"
TRANSFER_SECONDS = 900
NETWORK_ERRORS = (requests.RequestException, TransportError, IncompleteRead)
SOURCE_ERRORS = (*NETWORK_ERRORS, zipfile.BadZipFile, zlib.error, ET.ParseError, ValueError, OverflowError, TimeoutError)


@dataclass
class Budget:
    deadline: float
    bytes_left: int
    retry_count: int = 0


def remaining(deadline: float) -> float:
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise TimeoutError("annual report deadline reached")
    return seconds


def transfer(
    http,
    budget: Budget,
    output: BinaryIO,
    *,
    params=None,
    key="",
    etag="",
    size=0,
    transfer_seconds: int = TRANSFER_SECONDS,
) -> None:
    """GET once plus at most one transient retry, under the same per-file deadline."""
    deadline = min(budget.deadline, time.monotonic() + transfer_seconds)
    headers = {"Accept-Encoding": "identity"}
    if etag:
        headers["If-Match"] = f'"{etag}"'
    url = f"{BASE}/{key}" if key else BASE
    for attempt in range(2):
        if budget.bytes_left <= 0:
            raise ValueError("no transfer budget left")
        seconds = remaining(deadline)
        output.seek(0)
        output.truncate()
        budget.retry_count += attempt
        try:
            with http.get(url, params=params, headers=headers, stream=True, allow_redirects=False,
                          timeout=(min(5, seconds), min(15, seconds))) as response:
                response.raise_for_status()
                if response.status_code != 200 or response.headers.get("Content-Encoding", "identity") != "identity":
                    raise ValueError("unexpected bulk response")
                if etag and response.headers.get("ETag", "").strip('"') != etag:
                    raise ValueError("bulk ETag changed since listing")
                if size and int(response.headers.get("Content-Length", size)) != size:
                    raise ValueError("bulk size changed since listing")
                # read1 does at most one underlying read. Account for partial chunks before
                # another socket read can fail, and never request more than the remaining cap.
                while budget.bytes_left > 0:
                    remaining(deadline)
                    chunk = response.raw.read1(min(256 * 1024, budget.bytes_left))
                    budget.bytes_left -= len(chunk)
                    remaining(deadline)
                    if not chunk:
                        break
                    output.write(chunk)
                    if output.tell() > (size or 1_048_576):
                        raise ValueError("oversized bulk response")
                if size and output.tell() != size:
                    raise IncompleteRead(b"", size - output.tell())
                output.seek(0)
                return
        except NETWORK_ERRORS as exc:
            # http.client can fail with extra partial bytes. urllib3 reports the cumulative
            # count as an integer, which read1 has already charged.
            if isinstance(exc, IncompleteRead) and isinstance(exc.partial, bytes):
                budget.bytes_left -= len(exc.partial)
            response = getattr(exc, "response", None)
            if response is not None and response.status_code not in (429, 500, 502, 503, 504):
                raise
            if attempt or budget.bytes_left < max(1, size):
                raise
            retry_after = Retry().get_retry_after(response) if response is not None else None
            wait = retry_after or 1 + random.random()
            if wait >= remaining(deadline):
                raise
            time.sleep(wait)


def key_year(key: str) -> int | None:
    match = re.fullmatch(r"arsredovisningar/([0-9]{4})/[0-9]+_[0-9]+\.zip", key)
    return int(match[1]) if match else None


def order(key: str) -> tuple[int, ...]:
    """Order filings numerically, including week parts such as 26_2 and 26_19."""
    return tuple(map(int, re.findall(r"[0-9]+", key)))


def listing(http, budget: Budget) -> list[tuple[str, str, int]]:
    """Validate all S3 pages before choosing work. A broken listing cannot mean 'caught up'."""
    files = {}
    marker = ""
    while True:
        page = io.BytesIO()
        params = {"prefix": "arsredovisningar/", **({"marker": marker} if marker else {})}
        transfer(http, budget, page, params=params)
        root = ET.parse(page).getroot()
        truncated = root.findtext("{*}IsTruncated")
        entries = root.findall("{*}Contents")
        if root.tag.split("}")[-1] != "ListBucketResult" or truncated not in ("true", "false") or not entries:
            raise ValueError("invalid bulk listing")
        for item in entries:
            key = item.findtext("{*}Key") or ""
            if key_year(key) is None:
                continue
            tag = (item.findtext("{*}ETag") or "").strip('"')
            size = int(item.findtext("{*}Size") or 0)
            if not tag or size <= 0 or key in files:
                raise ValueError("missing or duplicate bulk metadata")
            files[key] = (key, tag, size)
        if truncated == "false":
            if not files:
                raise ValueError("no annual report archives in listing")
            return list(files.values())
        last = entries[-1].findtext("{*}Key") or ""
        if last <= marker:
            raise ValueError("bulk listing did not advance")
        marker = last


def read(archive: BinaryIO, wanted: set[str], deadline: float, key: str, companies: dict) -> dict[str, dict]:
    """Stage selected figures in memory. An invalid report rejects the whole archive."""
    out: dict[str, dict] = {}
    with zipfile.ZipFile(archive) as bulk:
        reports = 0
        for member in bulk.infolist():
            remaining(deadline)
            match = re.fullmatch(r"(?:.*/)?([0-9]{10})_([0-9]{4}-[0-9]{2}-[0-9]{2})\.zip", member.filename)
            if not match:
                continue
            reports += 1
            number, end = match.groups()
            if number not in wanted:
                continue
            date.fromisoformat(end)
            if member.file_size > 64 * 1024 * 1024:
                raise ValueError("oversized individual report")
            own = archive_figures(bulk.read(member)).get(end) or {}
            for k, value in own.items():
                if k == "start_date":
                    if date.fromisoformat(str(value)) > date.fromisoformat(end):
                        raise ValueError("annual report start_date after year_end")
                elif k == "currency":
                    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
                        raise ValueError("invalid annual report currency")
                elif isinstance(value, (int, float)) and not isinstance(value, bool):
                    if not math.isfinite(value):
                        raise ValueError("nonfinite annual report figure")
                else:
                    raise ValueError(f"unexpected annual report value for {k}")
            previous = companies.get(number, {}).get(end, {})
            # A historical batch can arrive after a later, corrected filing.
            if order(key) < order(previous.get("file", "")):
                continue
            if previous.keys() - own.keys() - {"file", "start_date", "currency"}:
                raise ValueError("revised filing lost an existing figure")
            if own:
                out.setdefault(number, {})[end] = {**own, "file": key}
        if not reports:
            raise ValueError("no reports in bulk archive")
    return out


def category(error: Exception) -> str:
    if isinstance(error, TimeoutError):
        return "time_budget_exceeded"
    if isinstance(error, NETWORK_ERRORS):
        response = getattr(error, "response", None)
        if response is not None and (response.status_code == 429 or "Retry-After" in response.headers):
            return "rate_limited"
        return "network_error"
    return "schema_error"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--gigabytes", type=float, default=0.5, help="maximum GB transferred including failed requests")
    ap.add_argument("--from-year", type=int, default=2025, help="the first year folder to read")
    ap.add_argument("--seconds", type=int, default=2400, help="total processing time budget in seconds")
    ap.add_argument("--transfer-seconds", type=int, default=TRANSFER_SECONDS, help="per-file transfer deadline in seconds")
    ap.add_argument("--max-files", type=int, default=4, help="maximum archives attempted, including failures")
    args = ap.parse_args()
    if not math.isfinite(args.gigabytes * 1e9) or args.gigabytes < 1e-9 or min(args.seconds, args.transfer_seconds, args.max_files) < 1:
        ap.error("budgets must be positive")

    start = time.monotonic()
    effective_seconds = args.seconds
    parent_budget = os.environ.get("PORTFOLIO_STEP_TIMEOUT_SECONDS")
    if parent_budget and parent_budget.strip().isdigit():
        # Leave 30s to flush annual_reports.json and status before the parent step deadline.
        effective_seconds = min(effective_seconds, max(30, int(parent_budget.strip()) - 30))
    limit = int(args.gigabytes * 1e9)
    budget = Budget(start + effective_seconds, limit)
    path = store_dir() / "annual_reports.json"
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"read": {}, "companies": {}}
    status_path = path.with_name("annual_reports_status.json")
    previous = ingest_run.read_status(status_path)
    failures = previous.get("failed_files", {})
    oldest = previous.get("next_oldest", False)
    now = ingest_run.utc_now()
    result = {"source": "annual_reports", "started_at": now, "last_success_at": previous.get("last_success_at"),
              "source_updated_at": state.get("updated_at"), "files_attempted": 0, "files_read": 0,
              "files_remaining": None, "error_category": None}
    # No hidden adapter retries. This batch owns the byte, retry and time limits.
    http = rawstore.session(retries=0)
    try:
        wanted = followed()
        if not wanted:
            raise ValueError("no employers to follow")
        seen_followed = set(state.get("followed_seen") or [])
        newly_followed = wanted - seen_followed if seen_followed else set()
        result["newly_followed_unscanned"] = len(newly_followed)
        eligible = [f for f in listing(http, budget) if (year := key_year(f[0])) is not None and year >= args.from_year]
        if not eligible:
            raise ValueError("no annual report archives in the requested years")
        result["latest_available_file"] = max((key for key, _, _ in eligible), key=order)
        pending = [f for f in eligible if state["read"].get(f[0]) != f[1]]
        result["files_remaining"] = len(pending)
        queue = deque(sorted(pending, key=lambda f: order(f[0])))
        cooled_down = 0
        while queue and result["files_attempted"] < args.max_files:
            key, etag, size = queue.popleft() if oldest else queue.pop()
            # Estimate conservative transfer time (~0.5 MB/s) so small files can finish near budget end
            # without charging a doomed large archive to a tiny remaining slice.
            needed = min(args.transfer_seconds, max(60.0, size / 500_000.0))
            if result["files_attempted"] and (budget.deadline - time.monotonic()) < needed:
                break
            failed = failures.get(key, {})
            if failed.get("etag") == etag and failed["retry_after"] > now:
                cooled_down += 1
                continue
            if size > budget.bytes_left:
                continue
            oldest = not oldest
            result["files_attempted"] += 1
            try:
                with tempfile.TemporaryFile() as archive:
                    transfer(http, budget, archive, key=key, etag=etag, size=size, transfer_seconds=args.transfer_seconds)
                    staged = read(archive, wanted, budget.deadline, key, state["companies"])
                    remaining(budget.deadline)
            except SOURCE_ERRORS as error:
                reason = result["error_category"] = category(error)
                retry = datetime.now(UTC) + timedelta(days=1)
                failures[key] = {"etag": etag, "retry_after": retry.isoformat(timespec="seconds"), "category": reason}
                # Persist the cooldown before another download can be interrupted.
                write_atomic(status_path, {**result, "status": "degraded", "failed_files": failures, "next_oldest": oldest})
                print(f"{key}: {reason} ({type(error).__name__})", flush=True)
                if reason == "rate_limited":
                    break
                continue
            for number, periods in staged.items():
                state["companies"].setdefault(number, {}).update(periods)
            state["read"][key] = etag
            state["followed_seen"] = sorted(seen_followed | wanted)
            state.update(schema_version=1, source=BASE, updated_at=ingest_run.utc_now())
            write_atomic(path, state)
            failures.pop(key, None)
            result["source_updated_at"] = state["updated_at"]
            result["files_read"] += 1
            result["files_remaining"] -= 1
            print(f"{key}: committed, {limit - budget.bytes_left} bytes received this run", flush=True)
        if pending and not result["files_attempted"] and not result["error_category"]:
            result["error_category"] = "cooldown" if cooled_down else "byte_budget_exceeded"
    except SOURCE_ERRORS as error:
        result["error_category"] = category(error) if budget.bytes_left else "byte_budget_exceeded"
        print(f"annual reports: {result['error_category']} ({type(error).__name__})", flush=True)
    finally:
        http.close()
    complete = result["files_remaining"] == 0 and not result["error_category"]
    elapsed = round(time.monotonic() - start, 2)
    est_runs = (
        math.ceil(result["files_remaining"] / result["files_read"])
        if result["files_read"] and result["files_remaining"] is not None
        else None
    )
    result.update(last_checked_at=ingest_run.utc_now(), bytes_received=limit - budget.bytes_left,
                  latest_committed_file=max(state["read"], key=order, default=None),
                  retry_count=budget.retry_count, duration_seconds=elapsed,
                  configured_seconds=effective_seconds,
                  configured_transfer_seconds=args.transfer_seconds,
                  remaining_budget_seconds=round(max(0.0, budget.deadline - time.monotonic()), 2),
                  estimated_runs_remaining=est_runs,
                  status="succeeded" if complete else "partial_success" if result["files_read"] else "degraded")
    if complete:
        result["last_success_at"] = result["last_checked_at"]
    write_atomic(status_path, {**result, "failed_files": failures, "next_oldest": oldest})
    print(json.dumps(result), flush=True)
    return ingest_run.DEGRADED if result["error_category"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
