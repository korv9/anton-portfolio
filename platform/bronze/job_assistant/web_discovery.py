"""Budget-gated, targeted Web Discovery across the entire Swedish labour market.

    python platform/bronze/job_assistant/web_discovery.py

Safely disabled (no-op, zero network requests) unless both WEB_DISCOVERY_PROVIDER
(brave|serper|exa|tavily) and WEB_DISCOVERY_API_KEY are configured. Enforces a hard per-run
query cap, a monthly budget persisted in checkpoints, deterministic query rotation, and SSRF
validation on every extracted URL before handing discovered ATS boards/domains to ats.py via
warehouse/raw/job_ats/web_candidates.json.
"""
from __future__ import annotations

import calendar
import json
import os
import sys
import time
from datetime import date, timedelta
from urllib.parse import urlparse

from bronze.job_assistant import ats, ats_discover
from bronze.job_assistant._store import write_atomic
from helpers.core import db as warehouse_db
from helpers.core.config import DATABASE, load_env
from helpers.storage import ingest_run, rawstore

SOURCE = "web_discovery"
DEGRADED = ingest_run.DEGRADED
PROVIDERS = frozenset({"brave", "serper", "exa", "tavily"})
HARD_MAX_QUERIES_PER_RUN = 50
DEFAULT_MAX_QUERIES = 20
DEFAULT_MONTHLY_CAP = 400
QUERY_COOLDOWN_DAYS = 7
ZERO_HIT_COOLDOWN_DAYS = 30

ATS_PATTERNS = (
    "site:teamtailor.com/jobs",
    "site:varbi.com",
    "site:myworkdayjobs.com",
    "site:jobylon.com",
    "site:jobs.lever.co",
    "site:jobs.ashbyhq.com",
    "site:recruitee.com",
    "site:pinpointhq.com",
    "site:bamboohr.com/careers",
    "site:jobs.smartrecruiters.com",
    "site:apply.workable.com",
    "site:boards.greenhouse.io",
    '"/karriar"',
    '"/lediga-jobb"',
)
SECTOR_TERMS = (
    "sjuksköterska OR vård",
    "industri OR ingenjör OR operatör",
    "logistik OR lager",
    "ekonomi OR jurist",
    "offentlig förvaltning OR kommun",
    "bygg OR anläggning",
    "data engineer OR utvecklare",
    "devops OR cloud OR platform engineer",
    "analytics engineer OR BI OR SQL",
)
DEFAULT_REGIONS = (
    "Stockholm", "Göteborg", "Malmö", "Uppsala", "Linköping",
    "Örebro", "Västerås", "Umeå", "Luleå", "Jönköping",
    "Helsingborg", "Norrköping", "Lund", "Karlstad", "Sundsvall", "Växjö",
)


def _warehouse_hints() -> tuple[list[str], list[tuple[str, str]]]:
    """Read coverage gap regions and unresolved high-priority employers (from persisted inventory or DuckDB)."""
    regions: list[str] = []
    employers: list[tuple[str, str]] = []

    # 1. Prefer persisted offline employer discovery inventory (works on raw-only CI runners too!)
    disc_resolved: set[str] = set()
    disc_state_path = rawstore.RAW / "_state" / "ats_discover_state.json"
    if disc_state_path.is_file():
        try:
            ds = json.loads(disc_state_path.read_text(encoding="utf-8"))
            if isinstance(ds, dict):
                disc_resolved = {str(k) for k, v in ds.items() if isinstance(v, dict) and v.get("board")}
        except (OSError, ValueError):
            pass

    inv_path = rawstore.RAW / "_state" / "employer_discovery.json"
    if inv_path.is_file():
        try:
            inv = json.loads(inv_path.read_text(encoding="utf-8"))
            from bronze.job_assistant.employer_discovery import select_discovery_queue

            queue = select_discovery_queue(inv, mode="tavily_domain", limit=35, include_intermediaries=False)
            employers = [
                (r["org_number"], r["name"])
                for r in queue
                if r.get("org_number") and r.get("name") and str(r["org_number"]) not in disc_resolved
            ][:25]
        except Exception:
            pass

    if not DATABASE.is_file():
        return regions, employers
    try:
        with warehouse_db.connect(DATABASE) as con:
            reg_rows = con.execute(
                "select dimension_key from gold.mart_source_coverage_gap "
                "where dimension_type = 'region' and dimension_key <> 'Okänt län' "
                "order by gap_rank asc limit 10"
            ).fetchall()
            regions = [str(r[0]) for r in reg_rows if r and r[0]]
            if not employers:
                emp_rows = con.execute(
                    "select d.organisation_number, d.name "
                    "from gold.dim_organisation as d "
                    "join gold.mart_organisation_current as m using (organisation_sk) "
                    "where d.organisation_number is not null and d.name is not null "
                    "and not coalesce(d.is_intermediary, false) "
                    "and d.domain is null and m.career_board_count = 0 "
                    "order by (m.ted_award_count + m.ad_count) desc, d.name asc limit 25"
                ).fetchall()
                employers = [(str(r[0]), str(r[1])) for r in emp_rows if r and r[0] and r[1]]
    except Exception:
        pass
    return regions, employers


def build_query_pool(
    *,
    gap_regions: list[str] | None = None,
    unresolved_employers: list[tuple[str, str]] | None = None,
) -> list[dict]:
    """Deterministically build a broad, deduplicated Swedish labour-market discovery query pool."""
    regions = gap_regions if gap_regions else list(DEFAULT_REGIONS)
    pool: list[dict] = []
    seen_queries: set[str] = set()

    def _add(item: dict) -> None:
        q = item["query"].strip()
        if q and q not in seen_queries:
            seen_queries.add(q)
            pool.append(item)

    # Prioritise unresolved Swedish employers first when warehouse hints are available.
    for org_num, name in (unresolved_employers or [])[:25]:
        _add({
            "query": f'"{name}" (karriär OR "lediga jobb" OR teamtailor OR workday OR jobylon)',
            "kind": "employer",
            "organisation_number": org_num,
            "employer": name,
        })
    # Two rotated passes across ATS platforms, sectors/occupations, and underrepresented regions.
    for pass_idx in range(2):
        for idx, pattern in enumerate(ATS_PATTERNS):
            sector = SECTOR_TERMS[(idx + pass_idx * 3) % len(SECTOR_TERMS)]
            region = regions[(idx + pass_idx * 5) % len(regions)]
            _add({"query": f"{pattern} ({sector}) {region} Sverige", "kind": "sector_region"})
    for region in regions[:8]:
        _add({"query": f'site:varbi.com "{region}" lediga jobb', "kind": "public_sector"})
    return pool


def select_batch(
    pool: list[dict],
    cursor: int,
    max_queries: int,
    *,
    recent_queries: dict[str, str] | None = None,
    zero_hit_queries: dict[str, str] | None = None,
    today: str | None = None,
    cooldown_days: int = QUERY_COOLDOWN_DAYS,
    zero_hit_cooldown_days: int = ZERO_HIT_COOLDOWN_DAYS,
) -> tuple[list[dict], int]:
    """Select up to `max_queries` rotated queries from `pool`, skipping recently executed & cached zero-hit queries."""
    if not pool or max_queries <= 0:
        return [], cursor
    n = len(pool)
    start = cursor % n
    cutoff = (date.fromisoformat(today) - timedelta(days=cooldown_days)).isoformat() if today and cooldown_days > 0 else None
    zero_cutoff = (
        (date.fromisoformat(today) - timedelta(days=zero_hit_cooldown_days)).isoformat()
        if today and zero_hit_cooldown_days > 0
        else None
    )
    history_map = recent_queries or {}
    zero_map = zero_hit_queries or {}
    batch: list[dict] = []
    scanned = 0
    while scanned < n and len(batch) < max_queries:
        item = pool[(start + scanned) % n]
        scanned += 1
        last_zero = zero_map.get(item["query"])
        if zero_cutoff and last_zero and last_zero > zero_cutoff:
            continue
        last_run = history_map.get(item["query"])
        if cutoff and last_run and last_run > cutoff:
            continue
        batch.append(item)
    return batch, (start + scanned) % n


def _daily_budget_cap(day: str, remaining_month: int) -> int:
    """Pace the remaining monthly query budget evenly across the remaining days in the month."""
    d = date.fromisoformat(day)
    days_in_month = calendar.monthrange(d.year, d.month)[1]
    days_left = max(1, days_in_month - d.day + 1)
    return max(1, (remaining_month + days_left - 1) // days_left)


def _prune_query_history(history_map: dict[str, str], day: str, keep_days: int = 30) -> dict[str, str]:
    cutoff = (date.fromisoformat(day) - timedelta(days=keep_days)).isoformat()
    return {q: d for q, d in history_map.items() if isinstance(d, str) and d >= cutoff}


def search_provider(http, provider: str, api_key: str, query: str) -> list[str]:
    """Query the configured search API and return extracted result URLs."""
    if provider == "brave":
        resp = http.get(
            "https://api.search.brave.com/res/v1/web/search",
            params={"q": query, "country": "SE", "count": 10},
            headers={"X-Subscription-Token": api_key, "Accept": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        return [r.get("url") for r in ((resp.json().get("web") or {}).get("results") or []) if r.get("url")]
    if provider == "serper":
        resp = http.post(
            "https://google.serper.dev/search",
            json={"q": query, "gl": "se", "num": 10},
            headers={"X-API-KEY": api_key, "Content-Type": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        return [r.get("link") for r in (resp.json().get("organic") or []) if r.get("link")]
    if provider == "exa":
        resp = http.post(
            "https://api.exa.ai/search",
            json={"query": query, "numResults": 10},
            headers={"x-api-key": api_key, "Content-Type": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        return [r.get("url") for r in (resp.json().get("results") or []) if r.get("url")]
    if provider == "tavily":
        resp = http.post(
            "https://api.tavily.com/search",
            json={"query": query, "max_results": 10, "search_depth": "basic", "country": "sweden"},
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            timeout=30,
        )
        resp.raise_for_status()
        return [r.get("url") for r in (resp.json().get("results") or []) if r.get("url")]
    raise ValueError(f"Unsupported WEB_DISCOVERY_PROVIDER: {provider!r}")


def extract_candidates(urls: list[str], *, org_num: str | None = None, employer: str | None = None) -> list[dict]:
    """Filter URLs through the SSRF guard and extract direct ATS boards or company career domains."""
    out: list[dict] = []
    seen: dict[str, int] = {}
    for url in urls:
        try:
            ats_discover.validate_public_url(url, resolve_dns=False)
        except ats_discover.UnsafeUrlError:
            continue
        board = ats.boards_in(url)
        host = (urlparse(url).hostname or "").lower().removeprefix("www.")
        if not board and (not host or ats_discover._is_non_company_host(host)):
            continue
        key = f"{board[0]}/{board[1]}" if board else host
        if not key:
            continue
        if key in seen:
            # Prefer a career-path URL over a generic homepage for the same company host.
            idx = seen[key]
            if not board and ats_discover.CAREER_PATH_RE.search(url) and not ats_discover.CAREER_PATH_RE.search(out[idx]["url"]):
                out[idx]["url"] = url
            continue
        seen[key] = len(out)
        out.append({
            "board": f"{board[0]}/{board[1]}" if board else None,
            "system": board[0] if board else None,
            "slug": board[1] if board else None,
            "domain": host or None,
            "url": url,
            "organisation_number": org_num,
            "employer": employer,
        })
    return out


_LAST_SKIP_REASON: str | None = None


def run(
    *,
    http=None,
    provider: str | None = None,
    api_key: str | None = None,
    max_queries: int | None = None,
    monthly_cap: int | None = None,
    today: str | None = None,
    pool: list[dict] | None = None,
    pace: bool | None = None,
) -> dict | None:
    """Run one budget-gated Web Discovery batch; returns None when disabled, paced, or capped."""
    global _LAST_SKIP_REASON
    _LAST_SKIP_REASON = None
    prov = (provider if provider is not None else os.environ.get("WEB_DISCOVERY_PROVIDER", "disabled")).strip().lower()
    key = api_key if api_key is not None else os.environ.get("WEB_DISCOVERY_API_KEY", "").strip()
    if prov not in PROVIDERS or not key:
        _LAST_SKIP_REASON = "disabled_or_missing_key"
        print("web_discovery: disabled or missing WEB_DISCOVERY_API_KEY, nothing fetched", flush=True)
        return None

    day = today or date.today().isoformat()
    month_key = f"monthly_budget:{day[:7]}"
    cap_run = max(1, min(HARD_MAX_QUERIES_PER_RUN, int(max_queries or os.environ.get("WEB_DISCOVERY_MAX_QUERIES") or DEFAULT_MAX_QUERIES)))
    cap_month = max(1, int(monthly_cap or os.environ.get("WEB_DISCOVERY_MONTHLY_CAP") or DEFAULT_MONTHLY_CAP))

    month_cp = ingest_run.get_checkpoint(SOURCE, month_key)
    used_month = int((month_cp or {}).get("checkpoint_value") or 0)
    remaining = max(0, cap_month - used_month)
    if remaining <= 0:
        _LAST_SKIP_REASON = "monthly_budget_exhausted"
        print(f"web_discovery: monthly cap {cap_month} reached ({used_month} used)", flush=True)
        return None

    status_path = rawstore.RAW / SOURCE / "status.json"
    prev_status = ingest_run.read_status(status_path)
    query_history = _prune_query_history(prev_status.get("query_history") or {}, day)
    query_zero_hits = _prune_query_history(
        prev_status.get("query_zero_hits") or {}, day, keep_days=ZERO_HIT_COOLDOWN_DAYS + 7
    )
    used_today = int(prev_status.get("used_today") or 0) if prev_status.get("day") == day else 0

    # Pace monthly budget smoothly across remaining days unless caller explicitly specifies max_queries.
    use_pacing = (max_queries is None) if pace is None else pace
    run_budget = min(cap_run, remaining)
    if use_pacing:
        daily_cap = _daily_budget_cap(day, remaining + used_today)
        remaining_today = max(0, daily_cap - used_today)
        if remaining_today <= 0:
            _LAST_SKIP_REASON = "daily_pacing_limit"
            print(f"web_discovery: daily pacing limit reached ({used_today}/{daily_cap} today, {remaining} left this month)", flush=True)
            return None
        run_budget = min(run_budget, remaining_today)

    cursor_cp = ingest_run.get_checkpoint(SOURCE, "query_cursor")
    cursor = int((cursor_cp or {}).get("checkpoint_value") or 0)
    if pool is None:
        gap_regions, unresolved = _warehouse_hints()
        pool = build_query_pool(gap_regions=gap_regions, unresolved_employers=unresolved)
    batch, planned_next_cursor = select_batch(
        pool, cursor, run_budget, recent_queries=query_history, zero_hit_queries=query_zero_hits, today=day,
    )
    if not batch:
        _LAST_SKIP_REASON = "queries_in_cooldown"
        print("web_discovery: all pooled queries are within cooldown window, nothing fetched", flush=True)
        return None

    http = http or rawstore.session()
    candidates_path = rawstore.RAW / "job_ats" / "web_candidates.json"
    existing = ingest_run.read_status(candidates_path).get("candidates") or []
    by_key = {(c.get("board") or c.get("domain")): c for c in existing if (c.get("board") or c.get("domain"))}

    executed = 0
    new_boards = 0
    new_candidates = 0
    raw_hits = []
    category_stats: dict[str, dict[str, int]] = {}
    for ck_name, ck_vals in (prev_status.get("category_stats") or {}).items():
        if isinstance(ck_vals, dict):
            category_stats[str(ck_name)] = {
                "queries": int(ck_vals.get("queries") or 0),
                "zero_hits": int(ck_vals.get("zero_hits") or 0),
                "new_candidates": int(ck_vals.get("new_candidates") or 0),
                "new_boards": int(ck_vals.get("new_boards") or 0),
            }
    soft_deadline = time.monotonic() + 75.0
    try:
        for item in batch:
            if executed > 0 and time.monotonic() >= soft_deadline:
                break
            urls = search_provider(http, prov, key, item["query"])
            executed += 1
            query_history[item["query"]] = day
            kind = str(item.get("kind") or "other")
            cat_bucket = category_stats.setdefault(kind, {"queries": 0, "zero_hits": 0, "new_candidates": 0, "new_boards": 0})
            cat_bucket["queries"] += 1
            found = extract_candidates(urls, org_num=item.get("organisation_number"), employer=item.get("employer"))
            if not found:
                query_zero_hits[item["query"]] = day
                cat_bucket["zero_hits"] += 1
            else:
                query_zero_hits.pop(item["query"], None)
            raw_hits.append({"query": item["query"], "kind": kind, "hits": len(found)})
            for cand in found:
                ck = cand.get("board") or cand.get("domain")
                if ck and ck not in by_key:
                    by_key[ck] = {**cand, "discovered_on": day}
                    new_candidates += 1
                    cat_bucket["new_candidates"] += 1
                    if cand.get("board"):
                        new_boards += 1
                        cat_bucket["new_boards"] += 1
    finally:
        if executed > 0:
            actual_next_cursor = planned_next_cursor if executed == len(batch) else (cursor + executed) % len(pool)
            new_used_month = used_month + executed
            new_remaining = max(0, cap_month - new_used_month)
            payload = json.dumps({"day": day, "provider": prov, "queries": raw_hits}, ensure_ascii=False).encode("utf-8")
            rawstore.store(SOURCE, f"{day}/results.json", payload, url=f"web-discovery://{prov}/{day}")
            write_atomic(candidates_path, {"day": day, "candidates": sorted(by_key.values(), key=lambda c: c.get("board") or c.get("domain") or "")})
            write_atomic(status_path, {
                "day": day,
                "provider": prov,
                "queries": executed,
                "used_today": used_today + executed,
                "new_candidates": new_candidates,
                "new_boards": new_boards,
                "total_candidates": len(by_key),
                "used_month": new_used_month,
                "monthly_cap": cap_month,
                "remaining_budget": new_remaining,
                "next_cursor": actual_next_cursor,
                "category_stats": category_stats,
                "query_history": _prune_query_history(query_history, day),
                "query_zero_hits": _prune_query_history(query_zero_hits, day, keep_days=ZERO_HIT_COOLDOWN_DAYS + 7),
            })
            ingest_run.commit_checkpoint(SOURCE, partition_key=month_key, checkpoint_type="cursor", checkpoint_value=str(new_used_month), status="ok")
            ingest_run.commit_checkpoint(SOURCE, partition_key="query_cursor", checkpoint_type="cursor", checkpoint_value=str(actual_next_cursor), status="ok")

    final_cursor = planned_next_cursor if executed == len(batch) else (cursor + executed) % len(pool)
    return {
        "day": day,
        "queries": executed,
        "new_candidates": new_candidates,
        "new_boards": new_boards,
        "total_candidates": len(by_key),
        "used_month": used_month + executed,
        "remaining_budget": max(0, cap_month - (used_month + executed)),
        "next_cursor": final_cursor,
    }


def main() -> None:
    load_env()
    run_id = ingest_run.new_run_id()
    started = ingest_run.utc_now()
    cp_before = (ingest_run.get_checkpoint(SOURCE, "query_cursor") or {}).get("checkpoint_value")
    try:
        res = run()
    except Exception as error:
        ingest_run.record_checkpoint_failure(SOURCE, partition_key="query_cursor", last_run_id=run_id, status="degraded")
        ingest_run.record_source_run(
            run_id=run_id, source_id=SOURCE, started_at=started, outcome="degraded",
            cursor_before=cp_before, cursor_after=cp_before,
            error_code=type(error).__name__, error_message=str(error),
        )
        print(f"web_discovery failed: {type(error).__name__}", file=sys.stderr, flush=True)
        sys.exit(DEGRADED)
    if res is None:
        ingest_run.record_source_run(
            run_id=run_id, source_id=SOURCE, started_at=started, outcome="skipped_cached",
            cursor_before=cp_before, cursor_after=cp_before,
            cache_reason=_LAST_SKIP_REASON or "daily_pacing_limit",
        )
    else:
        ingest_run.record_source_run(
            run_id=run_id, source_id=SOURCE, started_at=started, outcome="succeeded",
            records_fetched=res["queries"], records_new=res["new_boards"],
            cursor_before=cp_before, cursor_after=str(res["next_cursor"]),
        )
        print(f"web_discovery: {res}", flush=True)


if __name__ == "__main__":
    main()
