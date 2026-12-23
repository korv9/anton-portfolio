"""organisations.json: every legal entity the job search knows, keyed by organisation number.

    python platform/gold/job_assistant/organisations.py
    python platform/gold/job_assistant/organisations.py --check <root>

One entry per organisation in gold.dim_organisation, from gold.mart_organisation_current and
gold.fact_ted_award. It is the one place the board takes an organisation's name from, so an
ad, the employer panel, Upcoming roles and a contract award show the same name for the same number:

    name, name_source   dim_organisation's precedence: its own ads' most used name, else its career
                        board's, else the TED winner name, else SCB's registered name
    legal_name          SCB's registered name, as SCB writes it
    aliases             every name a source wrote for the number, so a brand or older name finds it
    open                what is open now per watched source, null where the source does not cover it:
                        ads (Platsbanken, JobStream store), elsewhere (JobAd Links, not on Platsbanken,
                        tied by name), career_board (its own boards that answered on the day given)
    awards              its latest TED contract awards (at most AWARDS), dated by what each date is:
                        published (in TED), decided (award decision), signed (contract signed). value
                        is its own tenders' value, only when the notice states it per tender. kind:
                        framework, signed or award; title, lot_titles (the lots it won, titled where
                        the eForms notice gives it), skills (the technologies the procurement
                        documents name, with the words found), url (the notice in TED), first_observed,
                        place (where it is performed: scope national, eea, counties or unknown, and the
                        counties; never the buyer's address), roles (the role profiles its title and
                        descriptions read as, with the words found: a reading, not a vacancy)
    positions           open Data/IT positions on its own career boards on the latest day read, with
                        the role the title reads as, its level (facts) and the municipality its location names, if any
    skills              asked: the technologies its own Platsbanken ads named most, with how many ads;
                        open: per technology its open ads that name it now, [Platsbanken, other job
                        boards, its career board] (gold.mart_organisation_skill, the job search's vocabulary)

`sources` gives the day each source was last observed, `ted_coverage` how many award notices have
their eForms results read; `unnamed` counts the organisations known only
by number (no source gives them a name), which are left out. An organisation with only a career board
or only an award is here too, so it can be found and watched without an ad.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote as url_quote

import duckdb

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from gold.job_assistant.export_texts import iso, rows  # noqa: E402
from gold.job_assistant.places import matcher, performed  # noqa: E402
from helpers.contract_event_study import compute_employer_award_baselines  # noqa: E402
from helpers.core import db as warehouse_db  # noqa: E402
from helpers.job_roles import contract_roles, facts, role  # noqa: E402
from silver.job_assistant.ted_nlp import load_ted_nlp  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "frontend/public/data/job-assistant"
DATABASE = Path(os.environ.get("PORTFOLIO_DB", ROOT / "warehouse/portfolio.duckdb"))
AWARDS = 5
SKILLS = 12  # the technologies its ads named most, at most
# What a position says about its level: the page shows a career-board ad like any other.
LEVEL_FACTS = ("experience_level", "level_reason", "opportunity", "graduate", "graduate_quote", "junior", "senior", "years", "years_min", "years_max")
POSITIONS = 20  # open career-board positions per organisation, at most
NOTICE = "https://ted.europa.eu/en/notice/-/detail/{}"
NUMBER = re.compile(r"[2-9][0-9][2-9][0-9]{7}")


def career_positions(db) -> dict[str, list]:
    """The Data/IT positions open on each organisation's own career boards on the latest day read:
    title, link, the day first seen there, the role its title reads as (helpers.job_roles), and its
    municipality and county where its location text names a municipality the ads name; else none."""
    where = matcher(dict(db.execute(
        "select municipality, any_value(region) from gold.dim_location "
        "where municipality is not null and region is not null group by 1").fetchall()))
    out: dict[str, list] = {}
    for r in rows(db, """
            select u.organisation_number, p.title, p.location_raw as location, p.source_url as url, p.first_seen_date as first_seen, p.description
            from gold.fact_job_ad as p,
                 unnest(coalesce(p.board_organisation_numbers, [])) as u(organisation_number)
            where p.source = 'ats' and p.is_open and p.is_data_it and p.source_url like 'https://%'
            order by u.organisation_number, p.first_seen_date desc, p.title"""):
        place = where(r["location"])
        said = facts(r["title"] or "", r["description"] or "")
        level = {k: said[k] for k in LEVEL_FACTS if k in said}
        out.setdefault(r["organisation_number"], []).append({
            "title": r["title"], "url": r["url"], "first_seen": iso(r["first_seen"]),
            "role": role(r["title"] or "", "")[0], "location": r["location"],
            "municipality": place[0] if place else None, "county": place[1] if place else None,
            **({"facts": level} if level else {})})
    return out


def contract_matches_by_org(db) -> dict[str, list[dict]]:
    """Up to 5 latest explainable contract-to-job matches per organisation (non-causal indications)."""
    by_org: dict[str, list[dict]] = {}
    try:
        found = rows(db, """
            select organisation_number, publication_number, canonical_job_id,
                   days_after_award, match_score, evidence_tier, matched_skills_json, explanation
            from gold.fact_contract_job_match
            where not is_pre_award
            order by match_score desc, job_published_date desc
        """)
    except duckdb.CatalogException as exc:
        print(f"organisations: fact_contract_job_match unavailable ({exc})", file=sys.stderr)
        return {}
    for r in found:
        num = r["organisation_number"]
        bucket = by_org.setdefault(num, [])
        if len(bucket) >= AWARDS:
            continue
        bucket.append({
            "publication_number": r["publication_number"],
            "canonical_job_id": r["canonical_job_id"],
            "days_after_award": r["days_after_award"],
            "match_score": r["match_score"],
            "evidence_tier": r["evidence_tier"],
            "matched_skills": json.loads(r.get("matched_skills_json") or "[]"),
            "explanation": r["explanation"],
        })
    return by_org


def build(db, now: datetime) -> dict:
    ted_nlp = load_ted_nlp()
    awards: dict[str, list] = {}
    for r in rows(db, f"""
            select * from gold.fact_ted_award
            qualify row_number() over (partition by organisation_number
                                       order by published_date desc, publication_number desc) <= {AWARDS}
            order by organisation_number, published_date desc, publication_number desc"""):
        pub_num = r["publication_number"]
        nlp = ted_nlp.get(pub_num) or {}
        det_roles = contract_roles(
            f"{r['notice_title'] or ''} {r['notice_text'] or ''}",
            cpv_codes=r.get("cpv_codes"),
        )
        if not det_roles and nlp.get("roles"):
            nlp_quote = nlp.get("quote") or "AI"
            det_roles = [[rk, nlp_quote] for rk in nlp["roles"][:3]]
        lots_list = json.loads(r["lots_json"]) if r.get("lots_json") else []
        places_list = json.loads(r["places_json"]) if r.get("places_json") else []
        skills_list = json.loads(r["notice_skills_json"]) if r.get("notice_skills_json") else []
        award_entry = {
            "publication_number": pub_num,
            "published": iso(r["published_date"]), "decided": iso(r["winner_decision_date"]),
            "signed": iso(r["contract_signed_date"]), "buyer": r["buyer_name"],
            "buyer_number": r["buyer_organisation_number"], "lots": r["lot_count"],
            "winners": r["winners_on_notice"], "framework": r["is_framework_agreement"],
            "value": r["awarded_value"], "currency": r["awarded_value_currency"], "source": r["result_source"],
            "title": r["notice_title"],
            # framework: a framework agreement (calls under it are not observed); signed: a contract
            # whose signing the notice dates; award: an award decision without either.
            "kind": "framework" if r["is_framework_agreement"] else "signed" if r["contract_signed_date"] else "award",
            "intensity": (
                "framework"
                if r["is_framework_agreement"]
                else "unknown"
                if r["result_source"] == "search"
                else "high"
                if r.get("winners_on_notice") == 1
                else "medium"
            ),
            "lot_titles": [{"id": x["lot_id"], "title": x["title"]} for x in lots_list],
            "skills": [{"skill": x["skill"], "matched": x["matched"]} for x in skills_list],
            "url": NOTICE.format(url_quote(str(pub_num), safe="")), "first_observed": iso(r["first_observed_at"]),
            # Where it is performed (not where buyer or supplier sit), and the roles its text reads as.
            "place": performed(places_list),
            "roles": det_roles,
        }
        if nlp.get("category"):
            award_entry["category"] = nlp["category"]
        if nlp.get("delivery_model") and nlp["delivery_model"] != "unclear":
            award_entry["delivery_model"] = nlp["delivery_model"]
        awards.setdefault(r["organisation_number"], []).append(award_entry)
    positions = career_positions(db)
    matches = contract_matches_by_org(db)
    asked: dict[str, list] = {}
    open_skills: dict[str, dict] = {}
    for r in rows(db, "select * from gold.mart_organisation_skill order by organisation_number, asked desc, skill"):
        n = r["organisation_number"]
        if r["asked"]:
            asked.setdefault(n, []).append([r["skill"], r["asked"]])
        if r["open_platsbanken"] or r["open_elsewhere"] or r["open_career_board"]:
            open_skills.setdefault(n, {})[r["skill"]] = [r["open_platsbanken"], r["open_elsewhere"],
                                                         r["open_career_board"]]
    out, unnamed = {}, 0
    for r in rows(db, """
            select
                d.organisation_number,
                d.name,
                d.name_source,
                d.legal_name,
                d.aliases,
                d.sector,
                d.is_intermediary as intermediary,
                d.registered_date,
                d.has_insolvency_warning as insolvency_warning,
                d.business_description,
                d.hq_city,
                d.domain,
                m.open_ad_count as open_ads,
                m.last_ad_date as last_ad,
                m.open_elsewhere_count as open_elsewhere,
                m.career_board_count as career_boards,
                m.career_board_open_count as career_board_open
            from gold.dim_organisation as d
            join gold.mart_organisation_current as m using (organisation_sk)
            where d.organisation_number is not null
            order by d.organisation_number"""):
        number = r["organisation_number"]
        if not r["name"]:  # known only by number (no ad, board, register or TED name): not findable by name
            unnamed += 1
            continue
        entry = {
            "name": r["name"], "name_source": r["name_source"], "legal_name": r["legal_name"],
            "aliases": list(r["aliases"] or []),
            "sector": r["sector"], "intermediary": bool(r["intermediary"]),
            "open": {"ads": r["open_ads"], "elsewhere": r["open_elsewhere"],
                     "career_board": r["career_board_open"]},
            "last_ad": iso(r["last_ad"]), "career_boards": r["career_boards"],
            "awards": awards.get(number, []),
            "skills": {"asked": asked.get(number, [])[:SKILLS], "open": open_skills.get(number, {})},
            "positions": positions.get(number, [])[:POSITIONS]}
        if r.get("registered_date"):
            entry["registered_date"] = iso(r["registered_date"])
        if r.get("insolvency_warning"):
            entry["insolvency_warning"] = True
        if r.get("business_description"):
            entry["business_description"] = r["business_description"]
        if r.get("hq_city"):
            entry["hq_city"] = r["hq_city"]
        if r.get("domain"):
            entry["domain"] = r["domain"]
        if matches.get(number):
            entry["contract_matches"] = matches[number]
        out[number] = entry
    (day,) = db.execute("select max(career_board_day) from gold.mart_organisation_current").fetchone()
    (links,) = db.execute("select max(links_day) from gold.mart_organisation_current").fetchone()
    (ted,) = db.execute("select max(published_date) from gold.fact_ted_award").fetchone()
    (ads,) = db.execute("select max(first_seen_date) from gold.fact_job_ad where source = 'platsbanken' and source_origin = 'store' and not is_duplicate").fetchone()
    (notices, eforms) = db.execute("select count(distinct publication_number), count(distinct publication_number) "
                                   "filter (where result_source = 'eforms') from gold.fact_ted_award").fetchone()
    return {"schema_version": 1, "generated_at": now.isoformat(timespec="seconds"),
            "sources": {"ads": iso(ads), "elsewhere": iso(links), "career_board": iso(day), "ted": iso(ted)},
            # How many award notices have their lots, winners and contracts read from eForms; the rest
            # have only TED's search answer (source: search).
            "ted_coverage": {"notices": notices, "eforms": eforms},
            "method": "gold.dim_organisation, gold.mart_organisation_current, gold.fact_ted_award "
                      "(platform/gold/job_assistant/organisations.py)",
            "unnamed": unnamed, "organisations": out}


def problems(data: dict, employers: dict) -> list[str]:
    out = []
    orgs = data.get("organisations", {})
    if any(not NUMBER.fullmatch(n) for n in orgs):
        out.append("organisations.json: a key that is not a legal entity's number")
    if any(not o.get("name") for o in orgs.values()):
        out.append("organisations.json: an organisation without a name")
    if not set(employers.get("employers", {})) <= set(orgs):
        out.append("organisations.json: an employer of employers.json is missing")
    for o in orgs.values():
        if any(a["value"] is not None and not a["currency"] for a in o["awards"]):
            out.append("organisations.json: an award value without its currency")
            break
    return out


def build_contract_matches(db, now: datetime) -> dict:
    """Compact, allowlisted contract-to-job evidence + per-employer baselines for UpcomingDetail and AdDetail.

    Strictly non-causal, point-in-time-safe (anchored on TED published_date). Never includes raw
    descriptions, external URLs, or PII.
    """
    baselines = compute_employer_award_baselines(db)
    by_contract: dict[str, dict] = {}
    by_job: dict[str, list[dict]] = {}
    try:
        found = rows(db, """
            select
                m.publication_number,
                m.organisation_number,
                m.canonical_job_id,
                j.title as headline,
                j.municipality,
                j.current_status,
                j.canonical_source,
                j.merged_ids_json,
                m.award_ref_date,
                m.job_published_date,
                m.days_after_award,
                m.is_pre_award,
                m.is_framework_agreement,
                m.winners_on_notice,
                m.competing_contracts_count,
                m.match_score,
                m.evidence_tier,
                m.matched_skills_json,
                a.notice_title,
                a.buyer_name
            from gold.fact_contract_job_match as m
            join gold.dim_job as j using (canonical_job_id)
            left join gold.fact_ted_award as a
              on a.publication_number = m.publication_number
             and a.organisation_number = m.organisation_number
            order by
                case m.evidence_tier
                    when 'verified_reference' then 0
                    when 'strong_inferred' then 1
                    when 'weak_inferred' then 2
                    else 3
                end,
                m.match_score desc,
                m.days_after_award asc,
                m.canonical_job_id asc
        """)
    except duckdb.CatalogException as exc:
        print(f"organisations: fact_contract_job_match unavailable ({exc})", file=sys.stderr)
        found = []

    for r in found:
        ckey = f"{r['publication_number']}::{r['organisation_number']}"
        entry = by_contract.setdefault(ckey, {"pre_award_count": 0, "matches": []})
        if r.get("is_pre_award"):
            entry["pre_award_count"] += 1
            continue
        skills = json.loads(r.get("matched_skills_json") or "[]")
        merged_ids = json.loads(r.get("merged_ids_json") or "[]")
        ad_id = next((str(x) for x in merged_ids if str(x).isdigit()), None) or r["canonical_job_id"]
        if len(entry["matches"]) < 8:
            entry["matches"].append({
                "canonical_job_id": r["canonical_job_id"],
                "ad_id": ad_id,
                "headline": r.get("headline") or "",
                "municipality": r.get("municipality"),
                "job_published_date": iso(r.get("job_published_date")),
                "days_after_award": int(r["days_after_award"]),
                "match_score": float(r["match_score"]),
                "evidence_tier": r["evidence_tier"],
                "matched_skills": skills[:6],
                "competing_contracts_count": int(r.get("competing_contracts_count") or 1),
                "is_open": r.get("current_status") == "open",
            })
        if r["evidence_tier"] in ("verified_reference", "strong_inferred") and r.get("current_status") == "open":
            jbucket = by_job.setdefault(r["canonical_job_id"], [])
            if len(jbucket) < 3:
                jbucket.append({
                    "publication_number": r["publication_number"],
                    "organisation_number": r["organisation_number"],
                    "title": r.get("notice_title"),
                    "buyer": r.get("buyer_name"),
                    "published_date": iso(r.get("award_ref_date")),
                    "days_after_award": int(r["days_after_award"]),
                    "match_score": float(r["match_score"]),
                    "evidence_tier": r["evidence_tier"],
                    "matched_skills": skills[:6],
                    "is_framework_agreement": bool(r.get("is_framework_agreement")),
                    "winners_on_notice": int(r.get("winners_on_notice") or 1),
                })

    return {
        "schema_version": 1,
        "generated_at": now.isoformat(timespec="seconds"),
        "method": "gold.fact_contract_job_match, gold.fact_ted_award, helpers.contract_event_study "
                  "(platform/gold/job_assistant/organisations.py)",
        "baselines": baselines,
        "by_contract": by_contract,
        "by_job": by_job,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=Path, help="delivery root to check instead of writing")
    args = ap.parse_args()
    folder = (args.check / "job-assistant") if args.check else OUT
    employers = json.loads((folder / "employers.json").read_text(encoding="utf-8"))
    if args.check:
        found = problems(json.loads((folder / "organisations.json").read_text(encoding="utf-8")), employers)
        print("\n".join(found) or "job-assistant organisations: valid")
        sys.exit(1 if found else 0)
    now = datetime.now(timezone.utc)
    with warehouse_db.connect(DATABASE) as db:
        data = build(db, now)
        cm_data = build_contract_matches(db, now)
    if found := problems(data, employers):
        sys.exit("\n".join(found))
    write_atomic(OUT / "organisations.json", data)
    write_atomic(OUT / "contract-matches.json", cm_data)
    print(
        f"organisations.json: {len(data['organisations'])} organisations; "
        f"contract-matches.json: {len(cm_data['by_contract'])} contracts, "
        f"{len(cm_data['by_job'])} jobs, {len(cm_data['baselines'])} baselines",
        flush=True,
    )


if __name__ == "__main__":
    main()
