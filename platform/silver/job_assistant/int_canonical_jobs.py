"""Silver: canonical jobs deduplicated across Platsbanken, JobAd Links, ATS boards and JSearch.

Uses platform/helpers/vacancy_dedup.py so backend models and exports share the same 3-tier
deduplication hierarchy (Platsbanken/ATS requisition ID -> canonical job URL -> employer + title
+ location + 45d window), while preserving source provenance for int_job_ad / fact_job_ad.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pandas as pd

COLUMNS = [
    "canonical_job_id",
    "organisation_number",
    "employer",
    "headline",
    "normalized_title",
    "municipality",
    "region",
    "published_at",
    "first_seen_at",
    "last_seen_at",
    "application_deadline",
    "closed_at",
    "current_status",
    "canonical_source",
    "source_url",
    "application_url",
    "source_count",
    "merged_ids_json",
    "sources_json",
    "data_quality_score",
    "data_it",
]


def _clean(value):
    if value is None or pd.isna(value):
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _date_str(value) -> str | None:
    s = _clean(value)
    return s[:10] if s and len(s) >= 10 else s


def _parse_json(value) -> list:
    # DuckDB returns LIST[STRUCT] as a NumPy array through .df(). JSON stays text.
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return list(value)
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except ValueError:
            return []
    return []


def model(dbt, session):
    dbt.config(materialized="table")
    sys.path.insert(0, str(Path.cwd()))
    from helpers.employer_resolution import EmployerResolutionIndex, resolve_listing_employer
    from helpers.geography import normalize_location
    from helpers.job_content import public_url
    from helpers.vacancy_dedup import data_quality_score, deduplicate_listings, fold_text, safe_external_id

    ads_df = dbt.ref("int_job_assistant_ads").df()
    links_df = dbt.ref("int_job_links_ads").df()
    dedup_df = dbt.ref("int_job_links_dedup").df()
    ats_df = dbt.ref("int_org_career_positions").df()
    jsearch_df = dbt.ref("int_jsearch_ads").df()
    companies_df = dbt.ref("int_org_companies").df()

    intermediaries: set[str] = set()
    emp_index = EmployerResolutionIndex()
    if not companies_df.empty:
        if "intermediary" in companies_df.columns:
            intermediaries = set(
                companies_df.loc[companies_df["intermediary"] == True, "organisation_number"].dropna().astype(str)  # noqa: E712
            )
        for row in companies_df.to_dict("records"):
            org_num = _clean(row.get("organisation_number"))
            if not org_num:
                continue
            emp_index.add_organisation(
                org_num,
                legal_name=_clean(row.get("legal_name")),
                trade_name=_clean(row.get("trade_name")),
                domain=_clean(row.get("domain")),
                sni_code=_clean(row.get("sni_code")),
                is_intermediary=org_num in intermediaries,
            )
    if not ads_df.empty and {"organisation_number", "employer"}.issubset(ads_df.columns):
        for row in ads_df[["organisation_number", "employer"]].dropna().drop_duplicates().to_dict("records"):
            org_num = _clean(row.get("organisation_number"))
            emp_name = _clean(row.get("employer"))
            if org_num and emp_name:
                emp_index.add_organisation(org_num, name=emp_name, is_intermediary=org_num in intermediaries)

    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d")
    listings: list[dict] = []

    # Deduplication keeps the first match. SQL row order can change between identical runs.
    # 1. Platsbanken (canonical priority 1)
    intra_dups: dict[str, list[str]] = {}
    if not ads_df.empty:
        ordered = ads_df.sort_values(["is_open", "ad_id"], ascending=[False, True])
        for row in ordered.to_dict("records"):
            dup_of = _clean(row.get("duplicate_of"))
            ad_id = _clean(row.get("ad_id"))
            if dup_of and ad_id:
                intra_dups.setdefault(dup_of, []).append(ad_id)
                continue
            rem = _clean(row.get("removed_at"))
            if rem and rem[:10] < cutoff:
                continue
            org = _clean(row.get("organisation_number"))
            is_open = bool(row.get("is_open"))
            expired = bool(row.get("expired"))
            status = "open" if is_open else ("closed" if rem else ("expired" if expired else "closed"))
            listings.append({
                "id": ad_id,
                "source": "platsbanken",
                "headline": _clean(row.get("headline")) or "",
                "employer": _clean(row.get("employer")) or "",
                "organisation_number": org,
                "municipality": _clean(row.get("municipality")),
                "region": _clean(row.get("region")),
                "published": _date_str(row.get("published")),
                "first_seen": _clean(row.get("first_seen")),
                "last_seen": _clean(row.get("changed")) or _clean(row.get("first_seen")),
                "application_deadline": _clean(row.get("application_deadline")),
                "closed_at": rem,
                "status": status,
                "is_active": is_open,
                "url": _clean(row.get("source_url")),
                "application_url": _clean(row.get("application_url")),
                "has_text": bool(_clean(row.get("description"))),
                "intermediary": org in intermediaries if org else False,
            })

    # 2. JobAd Links (priority 2)
    link_match_map: dict[str, tuple[str | None, str]] = {}
    if not dedup_df.empty:
        for row in dedup_df.to_dict("records"):
            lid = _clean(row.get("link_id"))
            if lid:
                link_match_map[lid] = (_clean(row.get("jobstream_ad_id")), _clean(row.get("match")) or "links_only")

    if not links_df.empty:
        cur_links = links_df[links_df["is_current"] == True]  # noqa: E712
        for row in cur_links.sort_values("link_id").to_dict("records"):
            lid = _clean(row.get("link_id"))
            if not lid:
                continue
            pb_ad_id, match_kind = link_match_map.get(lid, (None, "links_only"))
            if match_kind == "platsbanken_not_in_store":
                continue
            link_items = _parse_json(row.get("links"))
            urls = [x["url"] for x in link_items if isinstance(x, dict) and public_url(x.get("url"))]
            if not urls:
                continue
            emp_name = _clean(row.get("employer")) or ""
            emp_url = _clean(row.get("employer_url"))
            cand_urls = [u for u in ([emp_url] + urls) if u]
            resolved = resolve_listing_employer(
                employer_name=emp_name,
                urls=cand_urls,
                index=emp_index,
                allow_intermediary=True,
            )
            org = resolved.get("organisation_number")
            listings.append({
                "id": safe_external_id("links-", lid),
                "source": "job_links",
                "platsbanken_id": pb_ad_id,
                "headline": _clean(row.get("headline")) or "",
                "employer": emp_name,
                "organisation_number": org,
                "municipality": _clean(row.get("municipality")),
                "region": _clean(row.get("region")),
                "published": _date_str(row.get("published")),
                "first_seen": _date_str(row.get("first_snapshot")),
                "last_seen": _date_str(row.get("last_snapshot")),
                "application_deadline": _date_str(row.get("application_deadline")) or _date_str(row.get("valid_through")),
                "closed_at": _date_str(row.get("removed_on")),
                "status": "open",
                "is_active": True,
                "url": urls[0],
                "application_url": urls[0],
                "all_urls": urls,
                "has_text": bool(_clean(row.get("brief"))),
                "intermediary": org in intermediaries if org else False,
            })

    # 3. ATS career boards (priority 3) — retain all Swedish roles (both Data/IT and non-IT)
    if not ats_df.empty:
        latest_day = ats_df["day"].max()
        seen_by_url = ats_df.groupby("url")["day"].agg(["min", "max"]).to_dict("index")
        sweden_col = "in_sweden_active" if "in_sweden_active" in ats_df.columns else "counts"
        cur_ats = ats_df[(ats_df["day"] == latest_day) & (ats_df[sweden_col] == True)].copy()  # noqa: E712
        if not cur_ats.empty:
            cur_ats = cur_ats.sort_values(
                by=[c for c in ("organisation_number", "data_it", "board") if c in cur_ats.columns],
                ascending=False,
                na_position="last",
            ).drop_duplicates(subset=["url"], keep="first")
        for row in cur_ats.sort_values("url").to_dict("records"):
            url = _clean(row.get("url"))
            if not url or not url.startswith("https://"):
                continue
            org = _clean(row.get("organisation_number"))
            muni, reg, _ = normalize_location(
                location_raw=_clean(row.get("location")),
                workplace_model=_clean(row.get("workplace_model")),
            )
            span = seen_by_url.get(row.get("url"), {})
            aid = "ats-" + hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]
            listings.append({
                "id": aid,
                "source": "ats",
                "board": _clean(row.get("board")),
                "requisition_id": _clean(row.get("requisition_id")),
                "headline": _clean(row.get("title")) or "",
                "employer": _clean(row.get("board")) or "",
                "organisation_number": org,
                "municipality": muni,
                "region": reg,
                "published": _date_str(row.get("published")),
                "first_seen": _date_str(span.get("min")),
                "last_seen": _date_str(span.get("max")),
                "application_deadline": _date_str(row.get("application_deadline")),
                "closed_at": None,
                "status": "open",
                "is_active": True,
                "url": url,
                "application_url": url,
                "has_text": bool(_clean(row.get("description"))),
                "data_it": bool(row.get("data_it")),
                "intermediary": org in intermediaries if org else False,
            })

    # 4. JSearch (priority 4)
    if not jsearch_df.empty:
        cur_js = jsearch_df[jsearch_df["is_current"] == True]  # noqa: E712
        for row in cur_js.sort_values("jsearch_id").to_dict("records"):
            jid = _clean(row.get("jsearch_id"))
            if not jid:
                continue
            urls = [u for u in _parse_json(row.get("links")) if isinstance(u, str) and u.startswith("https://")]
            if not urls:
                continue
            org = _clean(row.get("organisation_number"))
            emp_name = _clean(row.get("employer")) or ""
            pub_url = _clean(row.get("publisher_url"))
            if not org:
                resolved = resolve_listing_employer(
                    employer_name=emp_name,
                    urls=[u for u in ([pub_url] + urls) if u],
                    index=emp_index,
                    allow_intermediary=True,
                )
                org = resolved.get("organisation_number")
            muni, reg, _ = normalize_location(location_raw=_clean(row.get("city")))
            listings.append({
                "id": safe_external_id("jsearch-", jid),
                "source": "jsearch",
                "headline": _clean(row.get("title")) or "",
                "employer": emp_name,
                "organisation_number": org,
                "municipality": muni,
                "region": reg,
                "published": _date_str(row.get("posted")),
                "first_seen": _date_str(row.get("first_seen_at")),
                "last_seen": _date_str(row.get("last_seen_at")),
                "application_deadline": None,
                "closed_at": _date_str(row.get("closed_at")),
                "status": "open",
                "is_active": True,
                "url": _clean(row.get("publisher_url")) or urls[0],
                "application_url": urls[0],
                "all_urls": urls,
                "has_text": bool(_clean(row.get("brief"))),
                "intermediary": org in intermediaries if org else False,
            })

    merged = deduplicate_listings(listings, max_days_apart=45)
    out = []
    for entry in merged:
        cid = entry["id"]
        aliases = [alias for member in entry["merged_ids"] for alias in intra_dups.get(member, [])]
        merged_ids = list(dict.fromkeys(entry["merged_ids"] + aliases))
        out.append({
            "canonical_job_id": cid,
            "organisation_number": entry.get("organisation_number"),
            "employer": entry.get("employer"),
            "headline": entry.get("headline"),
            "normalized_title": fold_text(entry.get("headline")),
            "municipality": entry.get("municipality"),
            "region": entry.get("region"),
            "published_at": entry.get("published"),
            "first_seen_at": entry.get("first_seen"),
            "last_seen_at": entry.get("last_seen"),
            "application_deadline": entry.get("application_deadline"),
            "closed_at": entry.get("closed_at"),
            "current_status": entry.get("status") or "open",
            "canonical_source": entry.get("source"),
            "source_url": entry.get("url"),
            "application_url": entry.get("application_url"),
            "source_count": len(entry["sources"]),
            "merged_ids_json": json.dumps(merged_ids, ensure_ascii=False),
            "sources_json": json.dumps(entry["sources"], ensure_ascii=False),
            "data_quality_score": data_quality_score(entry),
            "data_it": bool(entry.get("data_it", True)),
        })

    if not out:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS}).astype(
            {"source_count": "int64", "data_quality_score": "float64", "data_it": "bool"}
        )
    expected_keys = set(COLUMNS)
    actual_keys = set(out[0].keys())
    if actual_keys != expected_keys:
        raise ValueError(
            f"int_canonical_jobs contract violation: missing={sorted(expected_keys - actual_keys)}, "
            f"extra={sorted(actual_keys - expected_keys)}"
        )
    frame = pd.DataFrame(out, columns=COLUMNS)
    if frame["canonical_job_id"].isna().any():
        raise ValueError("int_canonical_jobs contract violation: null canonical_job_id")
    return frame
