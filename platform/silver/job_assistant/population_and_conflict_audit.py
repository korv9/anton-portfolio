"""Sprint 3.14.3 — P0 Population Reconciliation, Unclassified Audit & Cross-Source Conflict Study.

Produces `tmp/sprint314_eval/sprint314_3_audit.json` containing:
1. Full layer-by-layer population reconciliation (Bronze -> Silver -> Gold dim_job -> Delivery JSON -> Frontend),
   explaining the exact gap between `4,686` / `dim_job` canonical open IT jobs and `8,559` open non-dup source rows.
2. Mutually exclusive primary failure-reason audit of ALL unclassified open non-dup ads (`occupation_nlp == 'unknown'`).
3. Root-cause breakdown of ALL cross-source occupational conflicts and head-to-head comparison of 7
   canonical resolution strategies (including information-richness + cross-source evidence aggregation).
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from pathlib import Path

import duckdb

from helpers.job_roles import facts
from helpers.occupation_nlp import (
    NON_IT_ENGINEERING_TITLE,
    ROLE_TO_FAMILY,
    classify_occupation,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
DELIVERY_DIR = REPO_ROOT / "frontend" / "public" / "data" / "job-assistant"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

_BOILERPLATE_RE = re.compile(
    r"\b(?:vi erbjuder|om företaget|om oss|about us|equal opportunity|kollektivavtal|"
    r"friskvårdsbidrag|facklig kontaktperson|ansök redan idag|urval sker löpande|"
    r"personuppgifter|gdpr|bakgrundskontroll|säkerhetsprövning)\b",
    re.I,
)

_SWEDISH_UNSUPPORTED_COMPOUND_RE = re.compile(
    r"\b\w*(?:tekniker|ingenjör|konsult|specialist|koordinator|samordnare|handläggare|"
    r"förvaltare|strateg|arkitekt|ledare|administratör|operatör|designer|forskare)\b",
    re.I,
)

_MISSING_TAXONOMY_HINTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("integration_engineering", re.compile(r"\b(?:integration\w*|mulesoft|boomi|biztalk|api[- ]?management|edi\b)\b", re.I)),
    ("industrial_ot_automation", re.compile(r"\b(?:scada|plc|automation\w*|automationsingenjör|ot[- ]?säkerhet|industriell[- ]?it|robot\w*)\b", re.I)),
    ("erp_business_systems", re.compile(r"\b(?:erp|affärssystem|visma|fortnox|ifs\b|unit4|agresso|jeeves|monitor[- ]?erp|workday|sap\b)\b", re.I)),
    ("data_governance_steward", re.compile(r"\b(?:data[- ]?governance|data[- ]?steward|datakvalitet|data[- ]?quality|master[- ]?data|mdm\b|informationsförvaltare)\b", re.I)),
    ("technical_sales_presales_cs", re.compile(r"\b(?:pre[- ]?sales|solutions?[- ]?consultant|technical[- ]?account|customer[- ]?success|lösningskonsult|teknisk[- ]?säljare)\b", re.I)),
    ("gis_geodata", re.compile(r"\b(?:gis[- ]?(?:ingenjör|utvecklare|analytiker|specialist)|geodata|arcgis|qgis)\b", re.I)),
    ("research_academia", re.compile(r"\b(?:postdoktor|doktorand|forskare|researcher|research[- ]?engineer|phd\b)\b", re.I)),
)


def _detect_lang(text: str) -> str:
    low = f" {(text or '').lower()} "
    sv = sum(low.count(w) for w in (" och ", " att ", " för ", " med ", " som ", " till ", " på "))
    en = sum(low.count(w) for w in (" and ", " the ", " with ", " you ", " for ", " to ", " in "))
    if sv == 0 and en == 0:
        return "unknown"
    if sv >= en * 1.2:
        return "sv"
    if en >= sv * 1.2:
        return "en"
    return "mixed"


def _info_richness(title: str, body: str) -> float:
    """Information-richness score that rewards real role text and penalises boilerplate/short briefs."""
    b = (body or "").strip()
    if not b:
        return 0.0
    bp_hits = len(_BOILERPLATE_RE.findall(b))
    res = classify_occupation(title or "", b)
    # Effective non-boilerplate length (capped at 3500 chars)
    eff_len = max(0.0, min(len(b), 3500) - bp_hits * 180.0)
    return (eff_len / 500.0) + (2.0 if res.classification_method == "title_responsibility" else 0.0) + res.confidence


def resolve_canonical_occupation(versions: list[dict[str, object]], strategy: str = "evidence_aggregation") -> tuple[str, str, str]:
    """Resolve occupation across multiple source versions of the same canonical job.

    Returns (primary_role, role_family, resolution_reason).
    """
    if not versions:
        return "unknown", "unknown", "empty"

    if strategy == "source_priority":
        order = {"platsbanken": 0, "ats": 1, "jsearch": 2, "job_links": 3}
        best = min(versions, key=lambda v: order.get(str(v["source"]), 9))
        return str(best["new_role"]), str(best["new_family"]), f"src_priority:{best['source']}"

    if strategy == "longest_description":
        best = max(versions, key=lambda v: len(str(v["body"])))
        return str(best["new_role"]), str(best["new_family"]), f"longest:{best['source']}"

    if strategy == "most_informative":
        best = max(versions, key=lambda v: _info_richness(str(v["title"]), str(v["body"])))
        return str(best["new_role"]), str(best["new_family"]), f"richness:{best['source']}"

    if strategy == "jobtech_metadata":
        with_occ = [v for v in versions if str(v.get("occupation") or "").strip()]
        chosen = with_occ[0] if with_occ else versions[0]
        return str(chosen["new_role"]), str(chosen["new_family"]), "jobtech_first"

    if strategy == "confidence_weighted":
        scores: dict[str, float] = defaultdict(float)
        for v in versions:
            r = str(v["new_role"])
            if r == "unknown":
                continue
            rich = max(0.25, _info_richness(str(v["title"]), str(v["body"])))
            scores[r] += float(v["new_conf"]) * rich
        if not scores:
            return "unknown", "unknown", "all_unknown"
        ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
        top_r = ranked[0][0]
        return top_r, ROLE_TO_FAMILY.get(top_r, "unknown"), "confidence_weighted"

    if strategy == "abstain_on_conflict":
        known = {str(v["new_role"]) for v in versions if str(v["new_role"]) != "unknown"}
        if len(known) == 1:
            r = next(iter(known))
            return r, ROLE_TO_FAMILY.get(r, "unknown"), "unanimous"
        return "unknown", "unknown", "abstain_conflict"

    # Default & recommended: `evidence_aggregation`
    # Combine the most specific title + the most information-rich full description + JobTech occupation prior
    # across all versions of the same canonical job, then classify ONCE at canonical grain!
    best_body_v = max(versions, key=lambda v: _info_richness(str(v["title"]), str(v["body"])))
    # Prefer a title that yields a specific (non-unknown, non-generic-software) role hit
    best_title = str(best_body_v["title"])
    for v in versions:
        if str(v["new_method"]) in ("title_responsibility", "title_only") and str(v["new_role"]) not in ("unknown", "software"):
            best_title = str(v["title"])
            break
    occ_prior = next((str(v["occupation"]) for v in versions if str(v.get("occupation") or "").strip()), None)
    agg_res = classify_occupation(best_title, str(best_body_v["body"]), occupation=occ_prior)
    return agg_res.primary_role, agg_res.role_family, f"canonical_agg:{agg_res.classification_method}"


def main() -> None:
    t0 = time.perf_counter()
    con = duckdb.connect(str(DB_PATH), read_only=True)

    # ------------------------------------------------------------------
    # 1. P0 POPULATION RECONCILIATION (Raw/Silver -> Gold -> Delivery)
    # ------------------------------------------------------------------
    reconcil = {}
    reconcil["silver_int_job_ad_total"] = int(con.execute("SELECT count(*) FROM silver.int_job_ad").fetchone()[0])
    reconcil["silver_by_origin_open_dup"] = [
        {"source": r[0], "source_origin": r[1], "total": int(r[2]), "open_non_dup": int(r[3]), "open_non_dup_data_it": int(r[4])}
        for r in con.execute("""
            SELECT source, source_origin,
                   count(*)::bigint,
                   count(*) filter (where is_open and not is_duplicate)::bigint,
                   count(*) filter (where is_open and not is_duplicate and is_data_it)::bigint
            FROM silver.int_job_ad
            GROUP BY 1, 2 ORDER BY 5 DESC, 1, 2
        """).fetchall()
    ]
    reconcil["silver_open_non_dup_data_it_listings"] = int(con.execute("""
        SELECT count(*) FROM silver.int_job_ad WHERE is_open AND NOT is_duplicate AND is_data_it
    """).fetchone()[0])
    reconcil["silver_distinct_canonical_open_data_it"] = int(con.execute("""
        SELECT count(distinct canonical_job_id) FROM silver.int_job_ad WHERE is_open AND NOT is_duplicate AND is_data_it
    """).fetchone()[0])
    reconcil["silver_open_data_it_in_sweden_active"] = int(con.execute("""
        SELECT count(*) FROM silver.int_job_ad WHERE is_open AND NOT is_duplicate AND is_data_it AND coalesce(is_in_sweden_active, true)
    """).fetchone()[0])

    reconcil["gold_dim_job_total"] = int(con.execute("SELECT count(*) FROM gold.dim_job").fetchone()[0])
    reconcil["gold_dim_job_open_data_it"] = int(con.execute("""
        SELECT count(*) FROM gold.dim_job WHERE current_status = 'open' AND is_data_it
    """).fetchone()[0])
    reconcil["gold_dim_job_open_data_it_by_canonical_source"] = {
        str(r[0]): int(r[1])
        for r in con.execute("""
            SELECT canonical_source, count(*)::bigint
            FROM gold.dim_job WHERE current_status = 'open' AND is_data_it
            GROUP BY 1 ORDER BY 2 DESC
        """).fetchall()
    }
    reconcil["gold_dim_job_open_non_data_it"] = int(con.execute("""
        SELECT count(*) FROM gold.dim_job WHERE current_status = 'open' AND NOT coalesce(is_data_it, false)
    """).fetchone()[0])

    # Delivery JSON counts (if present locally)
    delivery_counts: dict[str, int] = {}
    for fname, key in (("ads.json", "ads"), ("links.json", "links")):
        p = DELIVERY_DIR / fname
        if p.exists():
            doc = json.loads(p.read_text(encoding="utf-8"))
            delivery_counts[fname] = len(doc.get(key) or []) if isinstance(doc, dict) else len(doc)
    feat_p = DELIVERY_DIR / "features.json"
    if feat_p.exists():
        fdoc = json.loads(feat_p.read_text(encoding="utf-8"))
        delivery_counts["features.json_facts"] = len(fdoc.get("facts") or {})
        delivery_counts["features.json_it_support"] = sum(
            1 for v in (fdoc.get("facts") or {}).values() if isinstance(v, dict) and v.get("role") == "it_support"
        )
    reconcil["delivery_local_json"] = delivery_counts

    # ------------------------------------------------------------------
    # 2. LOAD ALL OPEN NON-DUP DATA/IT LISTINGS + CANONICAL JOIN
    # ------------------------------------------------------------------
    rows = con.execute("""
        SELECT
            a.job_ad_sk,
            a.source,
            a.canonical_job_id,
            a.organisation_number,
            a.employer_as_written,
            a.title,
            coalesce(a.description, '') AS description,
            coalesce(a.brief, '') AS brief,
            a.occupation,
            a.municipality,
            a.region,
            c.role_family AS silver_role,
            c.experience_level AS silver_level,
            j.current_status AS dim_status,
            j.canonical_source AS dim_canonical_source
        FROM silver.int_job_ad a
        LEFT JOIN silver.int_job_ad_classifications c ON a.job_ad_sk = c.job_ad_sk
        LEFT JOIN gold.dim_job j ON a.canonical_job_id = j.canonical_job_id
        WHERE a.is_open AND NOT a.is_duplicate AND a.is_data_it
    """).fetchall()
    con.close()

    by_canonical: dict[str, list[dict[str, object]]] = defaultdict(list)
    unclassified_records: list[dict[str, object]] = []

    for r in rows:
        sk, src, cid, org_nr, emp, title, desc, brief, occ, muni, reg, s_role, s_lvl, dim_st, dim_csrc = r
        body = desc if len(desc) >= len(brief) else brief
        res = classify_occupation(title or "", body or "", occupation=occ)
        rec = {
            "job_ad_sk": sk,
            "source": src,
            "canonical_job_id": cid or sk,
            "organisation_number": org_nr or "",
            "employer": emp or "Unknown",
            "title": title or "",
            "body": body or "",
            "desc_len": len(desc),
            "brief_len": len(brief),
            "occupation": occ or "",
            "region": reg or "Unknown",
            "silver_role": s_role or "UNCLASSIFIED",
            "silver_level": s_lvl or "unspecified",
            "dim_status": dim_st or "missing",
            "dim_canonical_source": dim_csrc or "",
            "new_role": res.primary_role,
            "new_family": res.role_family,
            "new_method": res.classification_method,
            "new_conf": res.confidence,
            "support_ratio": res.support_vs_build_ratio,
        }
        by_canonical[str(rec["canonical_job_id"])].append(rec)

        if res.primary_role == "unknown":
            unclassified_records.append(rec)

    # ------------------------------------------------------------------
    # 3. AUDIT ALL UNCLASSIFIED ADVERTISEMENTS (Mutually Exclusive Primary Reason)
    # ------------------------------------------------------------------
    reason_counts = Counter()
    reason_by_source: dict[str, Counter[str]] = defaultdict(Counter)
    reason_by_lang = Counter()
    reason_by_level = Counter()
    missing_tax_hints = Counter()
    unclass_titles = Counter()
    unclass_employers = Counter()
    unclass_by_source = Counter()
    unclass_desc_buckets = Counter()

    for rec in unclassified_records:
        title = str(rec["title"])
        body = str(rec["body"])
        blen = len(body.strip())
        lang = _detect_lang(f"{title} {body}")
        unclass_by_source[str(rec["source"])] += 1
        unclass_titles[title.strip()] += 1
        unclass_employers[str(rec["employer"])] += 1

        if blen == 0:
            unclass_desc_buckets["0_empty"] += 1
        elif blen < 120:
            unclass_desc_buckets["1_119_truncated"] += 1
        elif blen < 400:
            unclass_desc_buckets["120_399_brief"] += 1
        else:
            unclass_desc_buckets["400_plus_full"] += 1

        # Check missing taxonomy category hints (secondary diagnostic flags)
        hint_hits = []
        full_txt = f"{title}\n{body[:2500]}"
        for h_name, h_pat in _MISSING_TAXONOMY_HINTS:
            if h_pat.search(full_txt):
                hint_hits.append(h_name)
                missing_tax_hints[h_name] += 1

        # Mutually exclusive primary failure reason
        if blen == 0:
            reason = "missing_description"
        elif blen < 120:
            reason = "truncated_description"
        elif NON_IT_ENGINEERING_TITLE.search(title):
            reason = "outside_data_it_industrial_scope"
        elif lang == "unknown":
            reason = "foreign_or_unparseable_language"
        elif hint_hits:
            reason = f"missing_taxonomy_category:{hint_hits[0]}"
        elif _SWEDISH_UNSUPPORTED_COMPOUND_RE.search(title):
            reason = "unsupported_swedish_title_compound"
        elif len(title.split()) <= 2:
            reason = "generic_short_title_weak_body"
        else:
            reason = "insufficient_occupational_evidence"

        reason_counts[reason] += 1
        reason_by_source[str(rec["source"])][reason] += 1
        reason_by_lang[lang] += 1
        reason_by_level[str(rec["silver_level"])] += 1

    # Also measure canonical-level unclassified count (on authoritative gold.dim_job open Data/IT!)
    canon_open_items = [
        (cid, vers) for cid, vers in by_canonical.items()
        if any(v["dim_status"] == "open" for v in vers)
    ]
    canon_unclass_before_silver = 0
    canon_unclass_after_agg = 0
    canon_role_dist = Counter()
    canon_fam_dist = Counter()
    for cid, vers in canon_open_items:
        # Silver canonical primary
        prim_v = next((v for v in vers if v["source"] == v["dim_canonical_source"]), vers[0])
        if prim_v["silver_role"] == "UNCLASSIFIED":
            canon_unclass_before_silver += 1
        agg_r, agg_f, _ = resolve_canonical_occupation(vers, "evidence_aggregation")
        canon_role_dist[agg_r] += 1
        canon_fam_dist[agg_f] += 1
        if agg_r == "unknown":
            canon_unclass_after_agg += 1

    # ------------------------------------------------------------------
    # 4. AUDIT ALL CROSS-SOURCE CONFLICTS & COMPARE 7 RESOLUTION STRATEGIES
    # ------------------------------------------------------------------
    multi_src = {cid: vers for cid, vers in by_canonical.items() if len({v["source"] for v in vers}) > 1}
    conflict_causes = Counter()
    conflict_pairs = Counter()
    n_conflicts_raw = 0
    n_conflicts_known_vs_known = 0
    n_conflicts_known_vs_unknown = 0
    strategy_outcomes: dict[str, Counter[str]] = defaultdict(Counter)

    for cid, vers in multi_src.items():
        roles = {str(v["new_role"]) for v in vers}
        if len(roles) > 1:
            n_conflicts_raw += 1
            known_roles = {r for r in roles if r != "unknown"}
            if "unknown" in roles and len(known_roles) == 1:
                n_conflicts_known_vs_unknown += 1
            elif len(known_roles) > 1:
                n_conflicts_known_vs_known += 1

            # Diagnose primary cause of conflict
            titles = {str(v["title"]).strip().casefold() for v in vers}
            lens = [len(str(v["body"])) for v in vers]
            has_empty_brief = min(lens) < 200 and max(lens) >= 400
            langs = {_detect_lang(f"{v['title']} {v['body']}") for v in vers}
            if has_empty_brief and "unknown" in roles:
                conflict_causes["missing_or_short_brief_on_one_source"] += 1
            elif has_empty_brief:
                conflict_causes["body_responsibility_present_on_one_source_only"] += 1
            elif len(langs) > 1 and "sv" in langs and "en" in langs:
                conflict_causes["translation_difference_sv_vs_en"] += 1
            elif len(titles) > 1:
                conflict_causes["different_source_titles"] += 1
            else:
                conflict_causes["rule_or_jobtech_prior_divergence"] += 1

            pair = " vs ".join(sorted(roles)[:2])
            conflict_pairs[pair] += 1

            for strat in (
                "source_priority",
                "longest_description",
                "most_informative",
                "jobtech_metadata",
                "evidence_aggregation",
                "confidence_weighted",
                "abstain_on_conflict",
            ):
                r_out, _, _ = resolve_canonical_occupation(vers, strat)
                strategy_outcomes[strat]["resolved_non_unknown" if r_out != "unknown" else "abstained_unknown"] += 1

    summary = {
        "reconciliation": reconcil,
        "authoritative_canonical_open_data_it": {
            "n_canonical_jobs": len(canon_open_items),
            "unclassified_before_silver": canon_unclass_before_silver,
            "unclassified_after_canonical_agg": canon_unclass_after_agg,
            "recovered_canonical_jobs": canon_unclass_before_silver - canon_unclass_after_agg,
            "role_family_distribution": dict(canon_fam_dist.most_common()),
            "primary_role_distribution": dict(canon_role_dist.most_common()),
        },
        "unclassified_audit_listing_grain": {
            "n_unclassified": len(unclassified_records),
            "by_primary_reason": dict(reason_counts.most_common()),
            "by_source": dict(unclass_by_source.most_common()),
            "by_description_completeness": dict(unclass_desc_buckets.most_common()),
            "by_language": dict(reason_by_lang.most_common()),
            "by_seniority": dict(reason_by_level.most_common()),
            "missing_taxonomy_secondary_hints": dict(missing_tax_hints.most_common()),
            "top_20_unclassified_titles": unclass_titles.most_common(20),
            "top_10_unclassified_employers": unclass_employers.most_common(10),
        },
        "cross_source_conflict_audit": {
            "multi_source_canonical_jobs_open": len(multi_src),
            "total_conflicts": n_conflicts_raw,
            "known_vs_unknown_conflicts": n_conflicts_known_vs_unknown,
            "known_vs_known_conflicts": n_conflicts_known_vs_known,
            "conflict_causes": dict(conflict_causes.most_common()),
            "top_15_conflict_pairs": conflict_pairs.most_common(15),
            "strategy_comparison": {k: dict(v) for k, v in strategy_outcomes.items()},
        },
        "runtime_seconds": round(time.perf_counter() - t0, 2),
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "sprint314_3_audit.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
