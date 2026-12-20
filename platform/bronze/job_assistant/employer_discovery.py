"""Unified offline evidence extraction and resumable employer discovery inventory.

Extracts official company domains, career-page hints, and direct ATS board links from all already-
stored datasets (DuckDB warehouse, JobAd Links, Platsbanken/JobTech raw payloads, JSearch, ATS
boards, SCB register, and prior discovery states) BEFORE making any external web or Tavily requests.

Persists a compact, idempotent inventory at ``warehouse/raw/_state/employer_discovery.json`` that is
shared across ``job_assistant`` (Data Platform intelligence) and ``job_enrichment`` (deterministic
career-page discovery, ATS verification, and Tavily fallback — even on raw-only CI runners).
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import gzip
import json
from pathlib import Path
import sys
from typing import Any

import duckdb

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from helpers.employer_resolution import (
    CONFIDENCE_AMBIGUOUS,
    CONFIDENCE_CANDIDATE,
    CONFIDENCE_HIGH,
    CONFIDENCE_REJECTED,
    CONFIDENCE_VERIFIED,
    classify_intermediary,
    domain_matches_company_name,
    normalize_company_domain,
    normalize_company_name,
    normalize_org_number,
    root_domain,
    score_employer_priority,
)
from bronze.job_assistant._store import write_atomic
from helpers.core.config import DATABASE
from helpers.storage import rawstore

ROOT = Path(__file__).resolve().parents[3]
RAW_ROOT = rawstore.RAW
WAREHOUSE_PATH = DATABASE
INVENTORY_PATH = RAW_ROOT / "_state" / "employer_discovery.json"
SHARED_PORTAL_ORG_THRESHOLD = 3
SCHEMA_VERSION = 1

# Source reliability ranking (lower = stronger evidence for an official employer domain).
DOMAIN_SOURCE_RANK = {
    "ats_custom_board": 1,
    "ats_jsonld_board": 1,
    "verified_website": 1,
    "jobtech_raw_employer_url": 2,
    "job_links_employer_url": 2,
    "platsbanken_application_url": 3,
    "jsearch_link": 3,
    "web_discovery": 4,
    "warehouse_domain": 4,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _today_str() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _read_json(path: Path) -> Any:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_json(path: Path, payload: dict) -> None:
    write_atomic(path, payload)


def _detect_ats_url(url: str | None) -> tuple[str, str] | None:
    """Delegate ATS URL parsing to ats_discover without circular import at module import time."""
    if not url or not isinstance(url, str):
        return None
    from bronze.job_assistant import ats_discover

    return ats_discover.detect_board_from_url(url)


def _build_unique_name_index(orgs: dict[str, dict]) -> dict[str, str]:
    """Collision-safe normalized name -> organisation_number index (ambiguous keys are dropped)."""
    index: dict[str, str | None] = {}
    for org_nr, info in orgs.items():
        names = [info.get("name"), info.get("legal_name"), info.get("trade_name")]
        for alias in info.get("aliases") or []:
            names.append(alias)
        seen_keys: set[str] = set()
        for raw_name in names:
            key = normalize_company_name(raw_name)
            if not key or len(key) < 3 or key in seen_keys:
                continue
            seen_keys.add(key)
            if key not in index:
                index[key] = org_nr
            elif index[key] != org_nr:
                index[key] = None  # Ambiguous collision: never guess
    return {k: v for k, v in index.items() if v is not None}


def _load_employers_from_duckdb(warehouse_path: Path) -> dict[str, dict]:
    """Load legal employers and hiring metrics from DuckDB when available."""
    orgs: dict[str, dict] = {}
    if not warehouse_path.exists():
        return orgs
    con = None
    try:
        con = duckdb.connect(str(warehouse_path), read_only=True)
        rows = con.execute("""
            select
                o.organisation_number,
                o.name,
                o.legal_name,
                o.trade_name,
                o.aliases,
                o.domain,
                o.legal_form,
                o.sni_code,
                o.sni_text,
                o.hq_city,
                coalesce(o.is_intermediary, false) as is_intermediary,
                coalesce(m.open_ad_count, 0) as open_ads,
                coalesce(m.ad_count, 0) as historical_ads,
                coalesce(m.ted_award_count, 0) as ted_awards,
                coalesce(m.career_board_count, 0) as career_board_count
            from gold.dim_organisation as o
            left join gold.mart_organisation_current as m using (organisation_number)
            where o.organisation_number is not null
        """).fetchall()
        for row in rows:
            org_nr = normalize_org_number(row[0])
            if not org_nr:
                continue
            legal_form = row[6] or ""
            is_public = any(
                tok in legal_form.lower()
                for tok in ("kommun", "region", "landsting", "statlig", "myndighet")
            ) or org_nr.startswith(("2021", "2120", "2321"))
            orgs[org_nr] = {
                "org_number": org_nr,
                "name": row[1] or row[2] or row[3] or org_nr,
                "legal_name": row[2],
                "trade_name": row[3],
                "aliases": list(row[4] or [])[:10],
                "warehouse_domain": row[5],
                "legal_form": legal_form,
                "sni_code": row[7],
                "sni_text": row[8],
                "hq_city": row[9],
                "is_intermediary_flag": bool(row[10]),
                "is_public_sector": is_public,
                "open_ads": int(row[11] or 0),
                "historical_ads": int(row[12] or 0),
                "ted_awards": int(row[13] or 0),
                "has_active_ats_in_warehouse": int(row[14] or 0) > 0,
            }
    except duckdb.Error:
        pass
    finally:
        if con is not None:
            con.close()
    return orgs


def _load_employers_from_raw(raw_root: Path, orgs: dict[str, dict]) -> None:
    """Supplement employer registry from raw SCB register.json and ads.json (for raw-only CI runs)."""
    reg = _read_json(raw_root / "job_assistant" / "register.json")
    if isinstance(reg, dict):
        companies = reg.get("companies") if isinstance(reg.get("companies"), dict) else reg
        for raw_nr, info in (companies or {}).items():
            if not isinstance(info, dict):
                continue
            org_nr = normalize_org_number(raw_nr)
            if not org_nr:
                continue
            existing = orgs.get(org_nr)
            legal_form = info.get("jurform") or info.get("legal_form") or ""
            is_public = any(
                tok in str(legal_form).lower()
                for tok in ("kommun", "region", "landsting", "statlig", "myndighet")
            ) or org_nr.startswith(("2021", "2120", "2321"))
            if existing is None:
                orgs[org_nr] = {
                    "org_number": org_nr,
                    "name": info.get("trade_name") or info.get("name") or org_nr,
                    "legal_name": info.get("name"),
                    "trade_name": info.get("trade_name"),
                    "aliases": [],
                    "warehouse_domain": None,
                    "legal_form": str(legal_form),
                    "sni_code": info.get("sni"),
                    "sni_text": info.get("sni_text"),
                    "hq_city": None,
                    "is_intermediary_flag": False,
                    "is_public_sector": is_public,
                    "open_ads": 0,
                    "historical_ads": 0,
                    "ted_awards": 0,
                    "has_active_ats_in_warehouse": False,
                }
            else:
                existing["sni_code"] = existing.get("sni_code") or info.get("sni")
                existing["legal_name"] = existing.get("legal_name") or info.get("name")
                existing["trade_name"] = existing.get("trade_name") or info.get("trade_name")

    ads_doc = _read_json(raw_root / "job_assistant" / "ads.json")
    if isinstance(ads_doc, dict):
        ad_rows = ads_doc.get("ads") if isinstance(ads_doc.get("ads"), list) else []
        counts: Counter[str] = Counter()
        names_by_org: dict[str, str] = {}
        for ad in ad_rows:
            if not isinstance(ad, dict):
                continue
            org_nr = normalize_org_number(ad.get("organisation_number"))
            if not org_nr:
                continue
            counts[org_nr] += 1
            if ad.get("employer") and org_nr not in names_by_org:
                names_by_org[org_nr] = str(ad["employer"])
        for org_nr, cnt in counts.items():
            if org_nr not in orgs:
                orgs[org_nr] = {
                    "org_number": org_nr,
                    "name": names_by_org.get(org_nr, org_nr),
                    "legal_name": None,
                    "trade_name": None,
                    "aliases": [],
                    "warehouse_domain": None,
                    "legal_form": "",
                    "sni_code": None,
                    "sni_text": None,
                    "hq_city": None,
                    "is_intermediary_flag": False,
                    "is_public_sector": org_nr.startswith(("2021", "2120", "2321")),
                    "open_ads": cnt,
                    "historical_ads": cnt,
                    "ted_awards": 0,
                    "has_active_ats_in_warehouse": False,
                }
            elif orgs[org_nr]["open_ads"] == 0:
                orgs[org_nr]["open_ads"] = cnt


def _seed_employers_from_existing(existing_inventory: dict | None, orgs: dict[str, dict]) -> None:
    """When DuckDB is absent (raw-only CI runners), preserve prior warehouse metrics & employer universe."""
    prev_emps = (existing_inventory or {}).get("employers")
    if not isinstance(prev_emps, dict):
        return
    for raw_nr, rec in prev_emps.items():
        if not isinstance(rec, dict):
            continue
        org_nr = normalize_org_number(raw_nr)
        if not org_nr or org_nr in orgs:
            continue
        orgs[org_nr] = {
            "org_number": org_nr,
            "name": rec.get("name") or org_nr,
            "legal_name": None,
            "trade_name": None,
            "aliases": [],
            "warehouse_domain": rec.get("domain"),
            "legal_form": "",
            "sni_code": rec.get("sni_code"),
            "sni_text": None,
            "hq_city": rec.get("hq_city"),
            "is_intermediary_flag": bool(rec.get("is_intermediary")),
            "is_public_sector": bool(rec.get("is_public_sector")),
            "open_ads": int(rec.get("open_ads") or 0),
            "historical_ads": int(rec.get("historical_ads") or 0),
            "ted_awards": int(rec.get("ted_awards") or 0),
            "has_active_ats_in_warehouse": rec.get("lifecycle_state") in ("active", "verified", "verified_empty"),
        }


def extract_offline_evidence(
    *,
    raw_root: Path = RAW_ROOT,
    warehouse_path: Path = WAREHOUSE_PATH,
    existing_inventory: dict | None = None,
) -> dict:
    """Extract all offline domain, career-page, and ATS evidence across stored sources.

    Returns the complete normalized inventory dict ready to persist to ``_state/employer_discovery.json``.
    """
    orgs = _load_employers_from_duckdb(warehouse_path)
    if not orgs:
        _seed_employers_from_existing(existing_inventory, orgs)
    _load_employers_from_raw(raw_root, orgs)
    name_index = _build_unique_name_index(orgs)

    # Track per-org evidence: domain_evidence[org][domain] = set of source tags
    domain_evidence: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    # Track per-org direct ATS board detections: ats_evidence[org][board_key] = {source, url}
    ats_evidence: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
    # Track how many distinct orgs claim each domain (to reject shared portals)
    domain_orgs: dict[str, set[str]] = defaultdict(set)
    # Track raw source extraction counts
    source_stats: Counter[str] = Counter()

    def _record_url(org_nr: str | None, url: str | None, source_tag: str) -> None:
        if not org_nr or not url or org_nr not in orgs:
            return
        hit = _detect_ats_url(url)
        if hit:
            system, slug = hit
            board_key = f"{system}/{slug}"
            if board_key not in ats_evidence[org_nr]:
                ats_evidence[org_nr][board_key] = {"source": source_tag, "system": system, "slug": slug}
                source_stats[f"ats_from_{source_tag}"] += 1
            if system == "teamtailor_custom":
                dom = normalize_company_domain(slug)
                if dom:
                    domain_evidence[org_nr][dom].add("ats_custom_board")
                    domain_orgs[dom].add(org_nr)
            elif system == "jsonld_career_page":
                from urllib.parse import unquote

                dom = normalize_company_domain(unquote(slug))
                if dom:
                    domain_evidence[org_nr][dom].add("ats_jsonld_board")
                    domain_orgs[dom].add(org_nr)
            return

        dom = normalize_company_domain(url)
        if dom:
            if dom not in domain_evidence[org_nr]:
                source_stats[f"domain_from_{source_tag}"] += 1
            domain_evidence[org_nr][dom].add(source_tag)
            domain_orgs[dom].add(org_nr)

    # 1. Existing warehouse domains (re-validated through normalize_company_domain!)
    for org_nr, info in orgs.items():
        if info.get("warehouse_domain"):
            dom = normalize_company_domain(info["warehouse_domain"])
            if dom:
                domain_evidence[org_nr][dom].add("warehouse_domain")
                domain_orgs[dom].add(org_nr)

    # 2. DuckDB offline tables: int_job_links_ads (employer_url + links), stg_job_assistant_ads, stg_jsearch_ads, stg_ats_boards
    ad_id_to_org: dict[str, str] = {}
    if warehouse_path.exists():
        con = None
        try:
            con = duckdb.connect(str(warehouse_path), read_only=True)
            # Platsbanken ads (application_url + ad_id -> org map for job_links)
            try:
                for ad_id, raw_nr, app_url in con.execute("""
                    select ad_id, organisation_number, application_url
                    from bronze.stg_job_assistant_ads
                """).fetchall():
                    org_nr = normalize_org_number(raw_nr)
                    if not org_nr:
                        continue
                    if ad_id:
                        ad_id_to_org[str(ad_id)] = org_nr
                    if app_url:
                        _record_url(org_nr, app_url, "platsbanken_application_url")
            except duckdb.Error:
                pass

            # JobAd Links (employer_url + links[] across full history in int_job_links_ads!)
            try:
                for pb_id, emp_name, emp_url, links in con.execute("""
                    select platsbanken_id, employer, employer_url, links
                    from silver.int_job_links_ads
                    where employer_url is not null or len(links) > 0
                """).fetchall():
                    org_nr = ad_id_to_org.get(str(pb_id)) if pb_id else None
                    if not org_nr and emp_name:
                        org_nr = name_index.get(normalize_company_name(emp_name))
                    if not org_nr:
                        continue
                    if emp_url:
                        _record_url(org_nr, emp_url, "job_links_employer_url")
                    for link in links or []:
                        if isinstance(link, dict) and link.get("url"):
                            _record_url(org_nr, link["url"], "job_links_url")
            except duckdb.Error:
                pass

            # JSearch ads
            try:
                for raw_nr, emp_name, links in con.execute("""
                    select organisation_number, employer, links
                    from bronze.stg_jsearch_ads
                """).fetchall():
                    org_nr = normalize_org_number(raw_nr) or (
                        name_index.get(normalize_company_name(emp_name)) if emp_name else None
                    )
                    if not org_nr:
                        continue
                    for link in links or []:
                        if isinstance(link, dict) and link.get("url"):
                            _record_url(org_nr, link["url"], "jsearch_link")
            except duckdb.Error:
                pass

            # Existing ATS boards from fact_career_board_daily
            try:
                for raw_nr, board, b_status, b_pos in con.execute("""
                    with latest as (select max(date_day) as d from gold.fact_career_board_daily)
                    select organisation_number, board, status, position_count
                    from gold.fact_career_board_daily, latest
                    where date_day = latest.d and board is not null
                """).fetchall():
                    org_nr = normalize_org_number(raw_nr)
                    if not org_nr or org_nr not in orgs or "/" not in str(board):
                        continue
                    system, slug = str(board).split("/", 1)
                    existing_ev = ats_evidence[org_nr].get(str(board))
                    first_method = (
                        existing_ev.get("source")
                        if isinstance(existing_ev, dict) and existing_ev.get("source") not in (None, "warehouse_ats_board")
                        else "warehouse_ats_board"
                    )
                    ats_evidence[org_nr][str(board)] = {
                        "source": first_method,
                        "system": system,
                        "slug": slug,
                        "wh_status": b_status,
                        "wh_positions": int(b_pos or 0),
                    }
                    if system == "teamtailor_custom":
                        dom = normalize_company_domain(slug)
                        if dom:
                            domain_evidence[org_nr][dom].add("ats_custom_board")
                            domain_orgs[dom].add(org_nr)
            except duckdb.Error:
                pass
        except duckdb.Error:
            pass
        finally:
            if con is not None:
                con.close()

    # 3. Raw ads.json (application_url + employer_url — works even without DuckDB)
    ads_doc = _read_json(raw_root / "job_assistant" / "ads.json")
    if isinstance(ads_doc, dict):
        for ad in ads_doc.get("ads") or []:
            if not isinstance(ad, dict):
                continue
            org_nr = normalize_org_number(ad.get("organisation_number"))
            if not org_nr:
                continue
            if ad.get("id"):
                ad_id_to_org[str(ad["id"])] = org_nr
            if ad.get("employer_url"):
                _record_url(org_nr, ad["employer_url"], "jobtech_raw_employer_url")
            if ad.get("application_url"):
                _record_url(org_nr, ad["application_url"], "platsbanken_application_url")

    # 4. Raw JobTech payloads (warehouse/raw/job_assistant/raw/*.json) for employer.url
    raw_ads_dir = raw_root / "job_assistant" / "raw"
    if raw_ads_dir.exists():
        for path in sorted(raw_ads_dir.glob("*.json"))[-60:]:
            payload = _read_json(path)
            items = payload if isinstance(payload, list) else (payload.get("hits") if isinstance(payload, dict) else None)
            if not isinstance(items, list):
                continue
            for ad in items:
                if not isinstance(ad, dict):
                    continue
                emp = ad.get("employer") if isinstance(ad.get("employer"), dict) else {}
                org_nr = normalize_org_number(emp.get("organization_number"))
                if not org_nr:
                    continue
                if emp.get("url"):
                    _record_url(org_nr, emp["url"], "jobtech_raw_employer_url")
                app = ad.get("application_details") if isinstance(ad.get("application_details"), dict) else {}
                if app.get("url"):
                    _record_url(org_nr, app["url"], "platsbanken_application_url")

    # 5. Raw job_links/ats_discovery_latest.json & latest daily snapshot if DuckDB wasn't available
    links_disc = _read_json(raw_root / "job_links" / "ats_discovery_latest.json")
    if isinstance(links_disc, dict):
        for item in links_disc.get("boards") or []:
            if not isinstance(item, dict):
                continue
            org_nr = normalize_org_number(item.get("organisation_number"))
            if not org_nr:
                matched_orgs = {
                    ad_id_to_org[str(pb_id)]
                    for pb_id in (item.get("platsbanken_ids") or ())
                    if str(pb_id) in ad_id_to_org
                }
                if len(matched_orgs) == 1:
                    org_nr = next(iter(matched_orgs))
                elif len(matched_orgs) > 1:
                    continue
            if not org_nr:
                org_nr = name_index.get(normalize_company_name(item.get("employer")))
            if not org_nr or org_nr not in orgs:
                continue
            if item.get("url"):
                _record_url(org_nr, item["url"], "job_links_all")
            elif item.get("system") and item.get("slug"):
                b_key = f"{item['system']}/{item['slug']}"
                if b_key not in ats_evidence[org_nr]:
                    ats_evidence[org_nr][b_key] = {
                        "source": "job_links_all",
                        "system": str(item["system"]),
                        "slug": str(item["slug"]),
                    }
            for emp_u in item.get("employer_urls") or ():
                if isinstance(emp_u, str) and emp_u.startswith("http"):
                    _record_url(org_nr, emp_u, "job_links_employer_url")

    if not warehouse_path.exists():
        links_dir = raw_root / "job_links" / "data_it"
        if links_dir.exists():
            for gz in sorted(links_dir.glob("*.jsonl.gz"))[-14:]:
                try:
                    with gzip.open(gz, "rt", encoding="utf-8") as handle:
                        for line in handle:
                            if not line.strip():
                                continue
                            row = json.loads(line)
                            org_nr = ad_id_to_org.get(str(row.get("platsbanken_id") or "")) or name_index.get(
                                normalize_company_name(row.get("employer"))
                            )
                            if not org_nr:
                                continue
                            if row.get("employer_url"):
                                _record_url(org_nr, row["employer_url"], "job_links_employer_url")
                            for link in row.get("links") or []:
                                if isinstance(link, dict) and link.get("url"):
                                    _record_url(org_nr, link["url"], "job_links_url")
                except (OSError, ValueError):
                    continue

    # 6. Web discovery candidates & prior ats_discover_state.json & board_state.json
    web_cands = _read_json(raw_root / "job_ats" / "web_candidates.json")
    if isinstance(web_cands, dict):
        for cand in web_cands.get("candidates") or []:
            if not isinstance(cand, dict):
                continue
            org_nr = normalize_org_number(cand.get("organisation_number")) or name_index.get(
                normalize_company_name(cand.get("employer"))
            )
            if not org_nr:
                continue
            if cand.get("url"):
                _record_url(org_nr, cand["url"], "web_discovery")
            elif cand.get("domain"):
                _record_url(org_nr, cand["domain"], "web_discovery")

    disc_state = _read_json(raw_root / "_state" / "ats_discover_state.json") or {}
    board_state = _read_json(raw_root / "_state" / "board_state.json") or {}

    if isinstance(disc_state, dict):
        for raw_nr, entry in disc_state.items():
            org_nr = normalize_org_number(raw_nr)
            if not org_nr or not isinstance(entry, dict) or org_nr not in orgs:
                continue
            if entry.get("detected_url"):
                _record_url(org_nr, entry["detected_url"], entry.get("discovery_method") or "ats_discover_state")
            if entry.get("board") and "/" in str(entry["board"]):
                b_key = str(entry["board"])
                system, slug = b_key.split("/", 1)
                prev_meta = ats_evidence[org_nr].get(b_key) or {}
                ats_evidence[org_nr][b_key] = {
                    **prev_meta,
                    "source": entry.get("discovery_method") or prev_meta.get("source") or "ats_discover_state",
                    "system": system,
                    "slug": slug,
                }

    # Identify shared portals claimed by >= SHARED_PORTAL_ORG_THRESHOLD distinct orgs
    shared_portals = {dom for dom, claimers in domain_orgs.items() if len(claimers) >= SHARED_PORTAL_ORG_THRESHOLD}

    # Build unified per-employer discovery records (merging prior probe metadata when present)
    prev_employers = (existing_inventory or {}).get("employers") or {}
    employers_out: dict[str, dict] = {}
    summary = Counter()
    method_counts = Counter()
    pattern_counts = Counter()

    for org_nr, info in orgs.items():
        prev = prev_employers.get(org_nr) if isinstance(prev_employers, dict) else None
        is_intermediary, agency_reason = classify_intermediary(
            is_intermediary_flag=bool(info.get("is_intermediary_flag")),
            sni_code=info.get("sni_code"),
            name=info.get("name"),
            domain=info.get("warehouse_domain"),
        )

        # Pick best official domain (excluding shared portals)
        best_domain: str | None = None
        best_domain_source: str | None = None
        domain_confidence = CONFIDENCE_REJECTED
        rejected_shared = 0

        candidates = domain_evidence.get(org_nr) or {}
        ranked: list[tuple[int, int, str, str]] = []
        for dom, srcs in candidates.items():
            if dom in shared_portals:
                rejected_shared += 1
                continue
            best_src = min(srcs, key=lambda s: DOMAIN_SOURCE_RANK.get(s, 99))
            rank = DOMAIN_SOURCE_RANK.get(best_src, 99)
            name_match = domain_matches_company_name(dom, info.get("name"), info.get("legal_name"), info.get("trade_name"))
            ranked.append((rank, 0 if name_match else 1, dom, best_src))

        if ranked:
            ranked.sort()
            best_rank, match_pen, best_domain, best_domain_source = ranked[0]
            if best_rank == 1:
                domain_confidence = CONFIDENCE_VERIFIED
            elif best_rank == 2 and match_pen == 0:
                domain_confidence = CONFIDENCE_HIGH
            elif best_rank == 2:
                domain_confidence = CONFIDENCE_CANDIDATE
            elif match_pen == 0:
                domain_confidence = CONFIDENCE_HIGH
            else:
                domain_confidence = CONFIDENCE_CANDIDATE
        elif rejected_shared > 0:
            domain_confidence = CONFIDENCE_REJECTED
        else:
            domain_confidence = None

        # Preserve verified domain from prior inventory if offline only found a weaker candidate (or none)
        if prev and prev.get("domain"):
            prev_dom = normalize_company_domain(prev.get("domain"))
            prev_conf = prev.get("domain_confidence")
            if prev_dom and prev_dom not in shared_portals:
                if not best_domain or (prev_conf == CONFIDENCE_VERIFIED and domain_confidence != CONFIDENCE_VERIFIED):
                    best_domain = prev_dom
                    best_domain_source = prev.get("domain_source") or "verified_website"
                    domain_confidence = prev_conf or CONFIDENCE_CANDIDATE

        # Resolve ATS boards and lifecycle state
        boards = ats_evidence.get(org_nr) or {}
        if prev and prev.get("ats_board") and prev["ats_board"] not in boards:
            if "/" in str(prev["ats_board"]):
                sys_name, sl = str(prev["ats_board"]).split("/", 1)
                boards[str(prev["ats_board"])] = {
                    "source": prev.get("discovery_method") or "deterministic_probe",
                    "system": sys_name,
                    "slug": sl,
                }

        chosen_board: str | None = None
        chosen_system: str | None = None
        discovery_method: str | None = None
        lifecycle_state = "unprobed"
        health_state = "none"

        if boards:
            # Prefer a board that is already active/verified in board_state.json or fact_career_board_daily
            def _board_rank(item: tuple[str, dict]) -> tuple[int, str]:
                b_key, b_meta = item
                bs = board_state.get(b_key) if isinstance(board_state, dict) else None
                if isinstance(bs, dict) and bs.get("verified") and len(bs.get("positions") or []) > 0:
                    return (0, b_key)
                if b_meta.get("wh_status") == "ok" and int(b_meta.get("wh_positions") or 0) > 0:
                    return (0, b_key)
                if isinstance(bs, dict) and bs.get("verified"):
                    return (1, b_key)
                if b_meta.get("wh_status") == "ok":
                    return (1, b_key)
                if isinstance(bs, dict) and bs.get("gone"):
                    return (4, b_key)
                return (2, b_key)

            chosen_board, meta = sorted(boards.items(), key=_board_rank)[0]
            chosen_system = meta.get("system")
            discovery_method = meta.get("source")
            bs = board_state.get(chosen_board) if isinstance(board_state, dict) else None
            if isinstance(bs, dict):
                if bs.get("verified"):
                    pos_cnt = len(bs.get("positions") or [])
                    lifecycle_state = "active" if pos_cnt > 0 else "verified_empty"
                    health_state = "active" if pos_cnt > 0 else "valid_empty"
                elif bs.get("gone"):
                    lifecycle_state = "detected"
                    health_state = "gone"
                elif bs.get("last_error_status") == 429:
                    lifecycle_state = "verification_pending"
                    health_state = "rate_limited"
                elif bs.get("last_error_status") in (401, 403):
                    lifecycle_state = "verification_pending"
                    health_state = "access_restricted"
                elif bs.get("consecutive_failures", 0) > 0:
                    lifecycle_state = "verification_pending"
                    health_state = "failed"
                else:
                    lifecycle_state = "verification_pending"
                    health_state = "pending"
            elif meta.get("wh_status") == "ok":
                pos_cnt = int(meta.get("wh_positions") or 0)
                lifecycle_state = "active" if pos_cnt > 0 else "verified_empty"
                health_state = "active" if pos_cnt > 0 else "valid_empty"
            elif chosen_system == "reachmee":
                lifecycle_state = "detected"
                health_state = "unsupported"
            else:
                lifecycle_state = "detected"
                health_state = "pending"
        elif isinstance(disc_state, dict) and org_nr in disc_state:
            ds = disc_state[org_nr]
            if isinstance(ds, dict) and ds.get("probe_status") == "no_board":
                lifecycle_state = "probed_no_ats"
                health_state = "none"
        elif prev and prev.get("lifecycle_state") in ("probed_no_ats", "probe_failed"):
            lifecycle_state = prev["lifecycle_state"]
            health_state = prev.get("health_state") or "none"
            discovery_method = prev.get("discovery_method")

        has_ats = lifecycle_state in ("active", "verified", "verified_empty", "detected", "verification_pending")
        prio = score_employer_priority(
            open_ads=info["open_ads"],
            historical_ads=info["historical_ads"],
            ted_awards=info["ted_awards"],
            has_domain=best_domain is not None,
            has_ats=has_ats,
            is_intermediary=is_intermediary,
            is_public_sector=info["is_public_sector"],
            has_org_number=True,
        )

        # Next recommended action
        if lifecycle_state == "active":
            next_step = "monitor_active_board"
        elif lifecycle_state == "verified_empty":
            next_step = "monitor_empty_board"
        elif lifecycle_state in ("detected", "verification_pending"):
            next_step = "verify_ats_board"
        elif best_domain is not None:
            next_step = "probe_career_page"
        elif is_intermediary:
            next_step = "deprioritized_agency"
        else:
            next_step = "tavily_domain_discovery"

        ds_entry = disc_state.get(org_nr) if isinstance(disc_state, dict) and isinstance(disc_state.get(org_nr), dict) else None
        prev_checked = (prev or {}).get("last_checked_at") or (prev or {}).get("last_attempt_at")
        ds_checked = (ds_entry.get("last_attempt_at") or ds_entry.get("last_probed_at")) if ds_entry else None
        freshest_checked = max([d for d in (prev_checked, ds_checked) if isinstance(d, str)], default=None)
        ds_is_fresher = bool(ds_entry and (not isinstance(prev_checked, str) or (isinstance(ds_checked, str) and ds_checked >= prev_checked)))
        if chosen_board is not None:
            merged_failure = None
            merged_pattern = (
                (ds_entry.get("career_page_pattern") if ds_is_fresher else None)
                or (prev or {}).get("career_page_pattern")
                or ("jsonld_listing" if chosen_system == "jsonld_career_page" else ("unsupported_portal" if chosen_system == "reachmee" else "ats_feed"))
            )
        elif ds_is_fresher:
            merged_failure = ds_entry.get("failure_category")
            merged_pattern = ds_entry.get("career_page_pattern") or (prev or {}).get("career_page_pattern")
        else:
            merged_failure = (prev or {}).get("failure_category")
            merged_pattern = (prev or {}).get("career_page_pattern")
        merged_career_page = bool((prev or {}).get("career_page_found")) or bool(ds_entry and ds_entry.get("career_page_found"))
        merged_next_eligible = (
            (ds_entry.get("next_eligible_at") if ds_is_fresher else None)
            or (prev or {}).get("next_eligible_at")
            or (ds_entry.get("next_eligible_at") if ds_entry else None)
        )
        merged_attempts = max(
            int((prev or {}).get("attempt_count") or 0),
            int((ds_entry or {}).get("attempt_count") or 0),
        )
        today_str = _today_str()
        if next_step == "probe_career_page":
            if freshest_checked and str(freshest_checked)[:10] == today_str:
                queue_status = "processed_today"
            elif merged_next_eligible and str(merged_next_eligible)[:10] > today_str:
                queue_status = "cooldown"
            else:
                queue_status = "eligible"
        elif next_step in ("monitor_active_board", "monitor_empty_board"):
            queue_status = "resolved"
        else:
            queue_status = "waiting"

        # Prefer immutable board_state first_discovery_method when available
        bs_chosen = board_state.get(chosen_board) if (chosen_board and isinstance(board_state, dict)) else None
        if isinstance(bs_chosen, dict) and bs_chosen.get("first_discovery_method"):
            discovery_method = bs_chosen["first_discovery_method"]

        record = {
            "org_number": org_nr,
            "name": str(info["name"])[:120],
            "hq_city": str(info["hq_city"])[:64] if info.get("hq_city") else None,
            "sni_code": info.get("sni_code"),
            "is_intermediary": is_intermediary,
            "agency_reason": agency_reason,
            "is_public_sector": info["is_public_sector"],
            "open_ads": info["open_ads"],
            "historical_ads": info["historical_ads"],
            "ted_awards": info["ted_awards"],
            "domain": best_domain,
            "root_domain": root_domain(best_domain) if best_domain else None,
            "domain_source": best_domain_source,
            "domain_confidence": domain_confidence,
            "ats_board": chosen_board,
            "ats_system": chosen_system,
            "discovery_method": discovery_method,
            "lifecycle_state": lifecycle_state,
            "health_state": health_state,
            "failure_category": merged_failure,
            "career_page_found": merged_career_page,
            "career_page_pattern": merged_pattern,
            "last_checked_at": freshest_checked,
            "last_attempt_at": freshest_checked,
            "next_eligible_at": merged_next_eligible,
            "attempt_count": merged_attempts,
            "queue_status": queue_status,
            "priority_score": prio["score"],
            "priority_tier": prio["tier"],
            "priority_reasons": prio["reasons"],
            "next_step": next_step,
        }
        employers_out[org_nr] = record

        summary["total_employers"] += 1
        if is_intermediary:
            summary["intermediaries"] += 1
        if best_domain:
            summary["with_domain"] += 1
            if domain_confidence in (CONFIDENCE_VERIFIED, CONFIDENCE_HIGH):
                summary["with_high_confidence_domain"] += 1
        if chosen_board:
            summary["with_ats_detected"] += 1
        if lifecycle_state in ("active", "verified", "verified_empty"):
            summary["with_ats_verified"] += 1
        if lifecycle_state == "active":
            summary["with_ats_active"] += 1
        if next_step == "probe_career_page":
            summary["ready_for_career_probe"] += 1
            if queue_status == "eligible":
                summary["eligible_for_career_probe_now"] += 1
            elif queue_status == "cooldown":
                summary["in_cooldown"] += 1
            elif queue_status == "processed_today":
                summary["processed_today"] += 1
        elif next_step == "tavily_domain_discovery":
            summary["needs_web_discovery"] += 1
        if freshest_checked and str(freshest_checked)[:10] == today_str:
            summary["probed_today_total"] += 1
        if discovery_method:
            method_counts[discovery_method] += 1
        if merged_pattern and chosen_board is None:
            pattern_counts[merged_pattern] += 1

    return {
        "schema": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "day": _today_str(),
        "summary": dict(summary),
        "shared_portals_rejected": sorted(shared_portals),
        "source_extraction": dict(source_stats),
        "method_counts": dict(method_counts),
        "unsupported_patterns": dict(pattern_counts),
        "employers": employers_out,
    }


def select_discovery_queue(
    inventory: dict,
    *,
    mode: str = "career_probe",
    limit: int = 200,
    include_intermediaries: bool = False,
    today: str | None = None,
) -> list[dict]:
    """Return prioritized employers ready for deterministic career-page probing or Tavily fallback."""
    employers = (inventory or {}).get("employers") or {}
    check_day = today or _today_str()
    out: list[dict] = []
    for rec in employers.values():
        if not isinstance(rec, dict):
            continue
        if not include_intermediaries and rec.get("is_intermediary"):
            continue
        if mode == "career_probe":
            if rec.get("next_step") != "probe_career_page" or not rec.get("domain"):
                continue
            next_elig = rec.get("next_eligible_at")
            if isinstance(next_elig, str) and next_elig[:10] > check_day:
                continue
        elif mode == "tavily_domain":
            if rec.get("next_step") != "tavily_domain_discovery":
                continue
        elif mode == "verify_ats":
            if rec.get("next_step") != "verify_ats_board" or not rec.get("ats_board"):
                continue
        out.append(rec)
    out.sort(
        key=lambda r: (
            0 if int(r.get("attempt_count") or 0) == 0 else 1,
            str(r.get("next_eligible_at") or "0000-00-00")[:10] if int(r.get("attempt_count") or 0) > 0 else "0000-00-00",
            -float(r.get("priority_score") or 0),
            -int(r.get("open_ads") or 0),
            r["org_number"],
        )
    )
    return out[:limit]


def run_offline_extraction(
    *,
    raw_root: Path = RAW_ROOT,
    warehouse_path: Path = WAREHOUSE_PATH,
    inventory_path: Path | None = None,
) -> dict:
    """Run offline extraction, merge with existing inventory, and persist atomically."""
    out_path = inventory_path or (raw_root / "_state" / "employer_discovery.json")
    existing = _read_json(out_path)
    inventory = extract_offline_evidence(
        raw_root=raw_root,
        warehouse_path=warehouse_path,
        existing_inventory=existing if isinstance(existing, dict) else None,
    )
    _write_json(out_path, inventory)
    return inventory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline employer discovery & evidence inventory")
    parser.add_argument("--offline-only", action="store_true", help="Extract offline evidence only (no HTTP)")
    parser.add_argument("--show-top", type=int, default=0, help="Print top N career-probe targets")
    args = parser.parse_args(argv)

    inventory = run_offline_extraction()
    s = inventory["summary"]
    print(
        f"employer_discovery: {s.get('total_employers', 0)} employers, "
        f"{s.get('with_domain', 0)} domains ({s.get('with_high_confidence_domain', 0)} high/verified), "
        f"{s.get('with_ats_detected', 0)} ATS detected ({s.get('with_ats_active', 0)} active), "
        f"{s.get('ready_for_career_probe', 0)} ready for career-page probe, "
        f"{len(inventory['shared_portals_rejected'])} shared portals rejected"
    )
    if args.show_top > 0:
        for row in select_discovery_queue(inventory, mode="career_probe", limit=args.show_top):
            print(
                f"  {row['org_number']} {row['name']} | domain={row['domain']} "
                f"({row['domain_confidence']}) | score={row['priority_score']} | {row['priority_reasons']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
