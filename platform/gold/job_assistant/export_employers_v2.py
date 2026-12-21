"""Export lightweight employer intelligence index + 64 hash-bucketed detail shards.

    python platform/gold/job_assistant/export_employers_v2.py
    python platform/gold/job_assistant/export_employers_v2.py --check frontend/public/data

Reads Gold marts (`mart_employer_intelligence`, `mart_employer_financial_yearly`,
`mart_organisation_skill`, `fact_job_ad`, `dim_location`, `fact_ted_award`) and writes:
  - <out>/employers/index.json          (~0.8-1.2 MB compact directory index)
  - <out>/employers/shards/00..3f.json  (64 hash-bucketed detail shards, ~30-80 KB each)

Every row in `index.json` carries `shard_path` ("employers/shards/<xx>.json"), which
`helpers/publish/release.py` validates automatically via `check_references()`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from helpers.core.db import connect

REPO = Path(__file__).resolve().parents[3]
DEFAULT_OUT = REPO / "frontend" / "public" / "data" / "job-assistant"
SHARD_COUNT = 64


def shard_id_for(org_number: str) -> str:
    digest = hashlib.sha256(org_number.encode("utf-8")).digest()
    return f"{digest[0] % SHARD_COUNT:02x}"


def _parse_json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        val = json.loads(raw)
        return val if isinstance(val, list) else []
    except ValueError:
        return []


def _iso(val) -> str | None:
    if val is None:
        return None
    if hasattr(val, "isoformat"):
        return val.isoformat()[:10]
    s = str(val).strip()
    return s[:10] if s else None


def _num(val, digits: int | None = None):
    if val is None:
        return None
    f = float(val)
    if digits is None:
        return int(round(f)) if abs(f - round(f)) < 1e-6 else round(f, 2)
    return round(f, digits)


def build_payloads(con) -> tuple[dict, dict[str, dict]]:
    """Query Gold marts and return (index_doc, {shard_id: shard_doc})."""
    as_of_row = con.execute(
        "select max(published_date) from gold.fact_job_ad where not is_duplicate and is_data_it and published_date <= current_date + interval 1 day"
    ).fetchone()
    as_of_date = _iso(as_of_row[0]) if as_of_row else datetime.now(timezone.utc).strftime("%Y-%m-%d")

    emp_rows = con.execute("""
        select
            organisation_number, name, legal_name, domain, sector, legal_form,
            business_model, business_model_source, industry_group, sni_code, sni_text,
            primary_municipality, primary_region, municipality_count,
            open_total, open_platsbanken, open_career_board, open_elsewhere,
            ads_7d, ads_30d, ads_90d, ads_12m, ads_historical_total, active_months_12m,
            first_ad_date, last_ad_date, hiring_status,
            open_junior_count, junior_ads_12m, junior_ads_total,
            graduate_ads_12m, internship_ads_12m, last_junior_ad_date, junior_share_12m,
            top_roles_json, top_junior_roles_json, observed_capabilities_json,
            latest_report_year, financial_years_count,
            latest_revenue, latest_profit, latest_employees, profit_margin, revenue_per_employee,
            is_comparable_yoy, revenue_yoy_pct, employees_yoy_delta, employees_yoy_pct,
            workforce_size_band, is_workforce_growing, is_revenue_growing,
            ted_award_count, ted_awards_12m, ted_direct_single_winner_count,
            ted_framework_or_multi_winner_count, ted_distinct_buyers,
            ted_single_winner_sek_total, last_award_date
        from gold.mart_employer_intelligence
        where ads_historical_total > 0 or open_total > 0 or ted_award_count > 0
        order by open_total desc, ads_12m desc, ted_award_count desc, organisation_number asc
    """).fetchall()

    eligible_orgs = {r[0] for r in emp_rows}

    # Skills per org (from mart_organisation_skill)
    skills_by_org: dict[str, list[dict]] = defaultdict(list)
    for org, skill, asked, last_asked, op_pb, op_el, op_cb in con.execute("""
        select
            organisation_number, skill,
            coalesce(asked, 0)::bigint, last_asked,
            coalesce(open_platsbanken, 0)::bigint,
            coalesce(open_elsewhere, 0)::bigint,
            coalesce(open_career_board, 0)::bigint
        from gold.mart_organisation_skill
        where organisation_number is not null and skill is not null
        order by organisation_number, (coalesce(open_platsbanken, 0) + coalesce(open_elsewhere, 0) + coalesce(open_career_board, 0)) desc, asked desc, skill asc
    """).fetchall():
        if org not in eligible_orgs:
            continue
        if len(skills_by_org[org]) < 25:
            skills_by_org[org].append({
                "skill": str(skill),
                "asked": int(asked),
                "open": int(op_pb + op_el + op_cb),
                "last_asked": _iso(last_asked),
            })

    # Monthly hiring history (last 24 months relative to as_of_date) per org
    monthly_by_org: dict[str, list[dict]] = defaultdict(list)
    for org, ym, cnt, j_cnt in con.execute("""
        select
            f.organisation_number,
            strftime(f.published_date, '%Y-%m') as ym,
            count(*)::bigint as cnt,
            count(*) filter (where coalesce(c.is_junior_role, false))::bigint as j_cnt
        from gold.fact_job_ad as f
        left join silver.int_job_ad_classifications as c using (job_ad_sk)
        where f.organisation_number is not null
          and not f.is_duplicate
          and f.is_data_it
          and not (f.source = 'job_links' and coalesce(f.is_on_platsbanken, false))
          and f.published_date is not null
          and f.published_date >= cast(? as date) - interval 24 month
          and f.published_date <= cast(? as date)
        group by 1, 2
        order by 1, 2
    """, [as_of_date, as_of_date]).fetchall():
        if org in eligible_orgs:
            monthly_by_org[org].append({"month": ym, "ads": int(cnt), "junior": int(j_cnt)})

    # Top locations per org
    locs_by_org: dict[str, list[dict]] = defaultdict(list)
    for org, muni, reg, cnt in con.execute("""
        select
            f.organisation_number, l.municipality, l.region, count(*)::bigint as cnt
        from gold.fact_job_ad as f
        join gold.dim_location as l using (location_sk)
        where f.organisation_number is not null
          and not f.is_duplicate
          and f.is_data_it
          and not (f.source = 'job_links' and coalesce(f.is_on_platsbanken, false))
          and l.municipality is not null
        group by 1, 2, 3
        order by 1, 4 desc, 2 asc
    """).fetchall():
        if org in eligible_orgs and len(locs_by_org[org]) < 8:
            locs_by_org[org].append({"municipality": muni, "region": reg, "ads": int(cnt)})

    # Multi-year financials per org
    fin_by_org: dict[str, list[dict]] = defaultdict(list)
    for (
        org, y_end, f_yr, rev, prof, emp, pm, rpe, prev_y, gap, comp, rev_yoy, emp_d, emp_yoy
    ) in con.execute("""
        select
            organisation_number, year_end, fiscal_year, revenue, profit, employees,
            profit_margin, revenue_per_employee, prev_year_end, period_gap_days,
            is_comparable_yoy, revenue_yoy_pct, employees_yoy_delta, employees_yoy_pct
        from gold.mart_employer_financial_yearly
        order by organisation_number, year_end asc
    """).fetchall():
        if org in eligible_orgs:
            fin_by_org[org].append({
                "year_end": _iso(y_end),
                "fiscal_year": int(f_yr),
                "revenue": _num(rev, 0),
                "profit": _num(prof, 0),
                "employees": _num(emp, 1),
                "profit_margin": _num(pm, 4),
                "revenue_per_employee": _num(rpe, 0),
                "period_gap_days": int(gap) if gap is not None else None,
                "is_comparable_yoy": bool(comp),
                "revenue_yoy_pct": _num(rev_yoy, 4),
                "employees_yoy_delta": _num(emp_d, 1),
                "employees_yoy_pct": _num(emp_yoy, 4),
            })

    # Recent TED awards per org (up to 10, strictly distinguishing single-winner vs framework/multi-winner)
    awards_by_org: dict[str, list[dict]] = defaultdict(list)
    for (
        org, pub_no, pub_dt, signed_dt, is_fw, winners, val, cur, n_val, n_cur, buyer, title, skills_json
    ) in con.execute("""
        select
            organisation_number, publication_number, published_date, contract_signed_date,
            coalesce(is_framework_agreement, false), coalesce(winners_on_notice, 1),
            awarded_value, awarded_value_currency, notice_value, notice_currency,
            buyer_name, notice_title, notice_skills_json
        from gold.fact_ted_award
        where organisation_number is not null
        order by organisation_number, published_date desc, publication_number desc
    """).fetchall():
        if org not in eligible_orgs or len(awards_by_org[org]) >= 10:
            continue
        is_single_direct = (not is_fw) and int(winners) == 1
        valid_cur = str(cur).upper() if cur and str(cur).upper() in ("SEK", "EUR", "USD", "NOK", "DKK") else None
        valid_ncur = str(n_cur).upper() if n_cur and str(n_cur).upper() in ("SEK", "EUR", "USD", "NOK", "DKK") else None
        has_pos_val = val is not None and float(val) > 0 and valid_cur is not None
        has_pos_nval = n_val is not None and float(n_val) > 0 and valid_ncur is not None
        awards_by_org[org].append({
            "publication_number": str(pub_no),
            "published_date": _iso(pub_dt),
            "contract_signed_date": _iso(signed_dt),
            "buyer": str(buyer)[:120] if buyer else None,
            "title": str(title)[:180] if title else None,
            "is_framework": bool(is_fw),
            "winners_on_notice": int(winners),
            "value_kind": "single_winner_award" if (is_single_direct and has_pos_val) else ("shared_notice_ceiling" if has_pos_nval else "unavailable"),
            "value": _num(val, 0) if (is_single_direct and has_pos_val) else (_num(n_val, 0) if has_pos_nval else None),
            "currency": valid_cur if (is_single_direct and has_pos_val) else (valid_ncur if has_pos_nval else None),
            "skills": _parse_json_list(skills_json)[:8],
        })

    index_items: list[dict] = []
    shards: dict[str, dict[str, dict]] = {f"{i:02x}": {} for i in range(SHARD_COUNT)}

    for r in emp_rows:
        (
            org, name, legal_name, domain, sector, legal_form,
            biz_model, biz_model_src, industry, sni_code, sni_text,
            city, region, muni_cnt,
            open_tot, open_pb, open_cb, open_el,
            ads_7d, ads_30d, ads_90d, ads_12m, ads_hist, active_m_12m,
            first_ad, last_ad, hiring_status,
            j_open, j_12m, j_tot, grad_12m, intern_12m, last_j_ad, j_share,
            top_roles_j, top_j_roles_j, obs_caps_j,
            rep_yr, fin_cnt,
            rev, prof, emp, pm, rpe,
            comp_yoy, rev_yoy, emp_delta, emp_yoy,
            size_band, emp_grow, rev_grow,
            ted_cnt, ted_12m, ted_direct, ted_fw, ted_buyers, ted_sek, last_aw,
        ) = r

        sid = shard_id_for(org)
        shard_rel = f"employers/shards/{sid}.json"
        org_skills = skills_by_org.get(org, [])
        top_roles = _parse_json_list(top_roles_j)
        top_j_roles = _parse_json_list(top_j_roles_j)
        obs_caps = _parse_json_list(obs_caps_j)
        cap_slugs = [x["capability"] for x in obs_caps if isinstance(x, dict) and x.get("capability")]

        raw_item = {
            "org": org,
            "name": name or legal_name or org,
            "legal_name": legal_name if legal_name and legal_name != name else None,
            "domain": domain,
            "sector": sector if sector != "unknown" else None,
            "business_model": biz_model if biz_model != "unknown" else None,
            "industry": industry if industry != "Unknown" else None,
            "size_band": size_band if size_band != "unknown" else None,
            "city": city,
            "region": region,
            "open": int(open_tot),
            "open_pb": int(open_pb) or None,
            "open_ats": int(open_cb) or None,
            "open_links": int(open_el) or None,
            "ads_30d": int(ads_30d) or None,
            "ads_12m": int(ads_12m) or None,
            "ads_total": int(ads_hist) or None,
            "last_ad": _iso(last_ad),
            "hiring_status": hiring_status,
            "junior_open": int(j_open) or None,
            "junior_12m": int(j_12m) or None,
            "junior_total": int(j_tot) or None,
            "grad_12m": int(grad_12m) or None,
            "intern_12m": int(intern_12m) or None,
            "junior_share_12m": _num(j_share, 4),
            "top_roles": [x["role"] for x in top_roles[:3] if isinstance(x, dict) and x.get("role")] or None,
            "top_skills": [s["skill"] for s in org_skills[:8]] or None,
            "capabilities": cap_slugs or None,
            "fin_years": int(fin_cnt) or None,
            "is_comparable_yoy": True if comp_yoy else None,
            "report_year": int(rep_yr) if rep_yr is not None else None,
            "employees": _num(emp, 0),
            "emp_yoy_delta": _num(emp_delta, 1),
            "emp_yoy_pct": _num(emp_yoy, 4),
            "revenue": _num(rev, 0),
            "rev_yoy_pct": _num(rev_yoy, 4),
            "profit_margin": _num(pm, 4),
            "is_workforce_growing": True if emp_grow else None,
            "is_revenue_growing": True if rev_grow else None,
            "ted_count": int(ted_cnt) or None,
            "ted_12m": int(ted_12m) or None,
            "ted_direct": int(ted_direct) or None,
            "ted_framework": int(ted_fw) or None,
            "ted_buyers": int(ted_buyers) or None,
            "ted_sek": _num(ted_sek, 0),
            "last_award": _iso(last_aw),
            "shard_path": shard_rel,
        }
        index_items.append({k: v for k, v in raw_item.items() if v is not None})

        shards[sid][org] = {
            "org": org,
            "name": name or legal_name or org,
            "legal_name": legal_name,
            "domain": domain,
            "sector": sector,
            "legal_form": legal_form,
            "business_model": biz_model,
            "business_model_source": biz_model_src,
            "industry": industry,
            "sni_code": sni_code,
            "sni_text": sni_text,
            "sni_version": "SNI 2025" if sni_code else None,
            "capabilities": obs_caps,
            "size_band": size_band,
            "primary_municipality": city,
            "primary_region": region,
            "municipality_count": int(muni_cnt),
            "hiring": {
                "status": hiring_status,
                "open_total": int(open_tot),
                "open_platsbanken": int(open_pb),
                "open_career_board": int(open_cb),
                "open_elsewhere": int(open_el),
                "ads_7d": int(ads_7d),
                "ads_30d": int(ads_30d),
                "ads_90d": int(ads_90d),
                "ads_12m": int(ads_12m),
                "ads_historical_total": int(ads_hist),
                "active_months_12m": int(active_m_12m),
                "first_ad_date": _iso(first_ad),
                "last_ad_date": _iso(last_ad),
                "monthly": monthly_by_org.get(org, []),
            },
            "junior": {
                "open_junior_count": int(j_open),
                "junior_ads_12m": int(j_12m),
                "junior_ads_total": int(j_tot),
                "graduate_ads_12m": int(grad_12m),
                "internship_ads_12m": int(intern_12m),
                "last_junior_ad_date": _iso(last_j_ad),
                "junior_share_12m": _num(j_share, 4),
                "top_junior_roles": top_j_roles,
            },
            "roles": top_roles,
            "skills": org_skills,
            "locations": locs_by_org.get(org, []),
            "financials": {
                "latest_report_year": int(rep_yr) if rep_yr is not None else None,
                "years_available": int(fin_cnt),
                "is_comparable_yoy": bool(comp_yoy),
                "latest_revenue": _num(rev, 0),
                "latest_profit": _num(prof, 0),
                "latest_employees": _num(emp, 1),
                "profit_margin": _num(pm, 4),
                "revenue_per_employee": _num(rpe, 0),
                "revenue_yoy_pct": _num(rev_yoy, 4),
                "employees_yoy_delta": _num(emp_delta, 1),
                "employees_yoy_pct": _num(emp_yoy, 4),
                "is_workforce_growing": bool(emp_grow),
                "is_revenue_growing": bool(rev_grow),
                "years": fin_by_org.get(org, []),
            },
            "contracts": {
                "award_count": int(ted_cnt),
                "awards_12m": int(ted_12m),
                "direct_single_winner_count": int(ted_direct),
                "framework_or_multi_winner_count": int(ted_fw),
                "distinct_buyers": int(ted_buyers),
                "single_winner_sek_total": _num(ted_sek, 0),
                "last_award_date": _iso(last_aw),
                "awards": awards_by_org.get(org, []),
            },
            "provenance": {
                "as_of_date": as_of_date,
                "first_ad_date": _iso(first_ad),
                "last_ad_date": _iso(last_ad),
                "financial_years_count": int(fin_cnt),
                "currency": "SEK",
            },
        }

    index_doc = {
        "schema_version": 1,
        "as_of_date": as_of_date,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "shard_count": SHARD_COUNT,
        "summary": {
            "eligible_employers": len(index_items),
            "hiring_now": sum(1 for x in index_items if (x.get("open") or 0) > 0),
            "historically_active_zero_open": sum(1 for x in index_items if (x.get("open") or 0) == 0 and (x.get("ads_total") or 0) > 0),
            "with_junior_history": sum(1 for x in index_items if (x.get("junior_total") or 0) > 0),
            "with_skills": sum(1 for x in index_items if len(x.get("top_skills") or ()) > 0),
            "with_comparable_financials": sum(1 for x in index_items if x.get("is_comparable_yoy")),
            "with_workforce_growth": sum(1 for x in index_items if x.get("is_workforce_growing")),
            "with_revenue_growth": sum(1 for x in index_items if x.get("is_revenue_growing")),
            "with_contracts": sum(1 for x in index_items if (x.get("ted_count") or 0) > 0),
        },
        "employers": index_items,
    }
    shard_docs = {
        sid: {
            "schema_version": 1,
            "shard": sid,
            "as_of_date": as_of_date,
            "employers": body,
        }
        for sid, body in shards.items()
    }
    return index_doc, shard_docs


def export(out_dir: Path = DEFAULT_OUT) -> dict:
    emp_dir = out_dir / "employers"
    shards_dir = emp_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    with connect(read_only=True) as con:
        index_doc, shard_docs = build_payloads(con)
    index_path = emp_dir / "index.json"
    index_bytes = json.dumps(index_doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    index_path.write_bytes(index_bytes)
    shard_sizes = []
    for sid, doc in shard_docs.items():
        p = shards_dir / f"{sid}.json"
        b = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        p.write_bytes(b)
        shard_sizes.append(len(b))
    print(
        f"export_employers_v2: {len(index_doc['employers'])} employers -> "
        f"index.json ({len(index_bytes)/1024:.1f} KB) + {len(shard_docs)} shards "
        f"(avg {sum(shard_sizes)/max(1,len(shard_sizes))/1024:.1f} KB, max {max(shard_sizes)/1024:.1f} KB)",
        flush=True,
    )
    return index_doc


def check(root: Path) -> None:
    emp_dir = root / "job-assistant" / "employers"
    index_path = emp_dir / "index.json"
    if not index_path.exists():
        raise FileNotFoundError(f"Missing required employers/index.json at {index_path}")
    doc = json.loads(index_path.read_text(encoding="utf-8"))
    items = doc.get("employers")
    if not isinstance(items, list) or not items:
        raise ValueError("employers/index.json must contain a non-empty employers list")
    seen_orgs: set[str] = set()
    referenced_shards: set[str] = set()
    for item in items:
        org = item.get("org")
        if not org or org in seen_orgs:
            raise ValueError(f"Duplicate or missing org in employers/index.json: {org!r}")
        seen_orgs.add(org)
        sp = item.get("shard_path")
        if not isinstance(sp, str) or not sp.startswith("employers/shards/"):
            raise ValueError(f"Invalid shard_path for {org}: {sp!r}")
        referenced_shards.add(sp)
    for sp in sorted(referenced_shards):
        p = root / "job-assistant" / sp
        if not p.exists():
            raise ValueError(f"Missing referenced employer shard: {sp}")
        shard = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(shard.get("employers"), dict):
            raise ValueError(f"Invalid shard payload: {sp}")
    print(f"export_employers_v2 --check: PASS ({len(seen_orgs)} employers across {len(referenced_shards)} shards)", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--check", type=Path, default=None)
    args = parser.parse_args()
    if args.check:
        check(args.check)
    else:
        export(args.out)


if __name__ == "__main__":
    main()
