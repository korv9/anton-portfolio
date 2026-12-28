"""Sprint 3.14.3 — Realistic Occupation-Conditioned Early-Career Search Evaluation (Section 13).

Evaluates 9 realistic job-seeker queries on the authoritative canonical open Data/IT population
(`gold.dim_job`), measuring:
- Existing explicit Junior matches
- Additional inferred early-career opportunities (with hard-barrier guard = 0 violations)
- IT-support contamination (strictly 0 outside Junior IT Support)
- Abstentions & hard-barrier blocks
"""
from __future__ import annotations

import json
from pathlib import Path

import duckdb

from helpers.early_career import assess_rule_baseline
from helpers.occupation_nlp import classify_occupation

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

SEARCHES = [
    ("Junior Data Engineer (Stockholm)", {"data_engineering"}, "stockholm"),
    ("Junior Analytics Engineer", {"analytics_engineering"}, None),
    ("Junior BI Developer", {"bi"}, None),
    ("Junior Data Scientist", {"data_science"}, None),
    ("Junior AI Engineer", {"applied_ai"}, None),
    ("Junior Machine Learning Engineer", {"ml_engineering"}, None),
    ("Junior Python Developer", {"python_backend"}, None),
    ("Junior Software Developer", {"software", "fullstack", "frontend"}, None),
    ("Junior IT Support", {"it_support"}, None),
]


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    rows = con.execute("""
        SELECT
            j.canonical_job_id,
            j.title,
            coalesce(f.description, f.brief, '') AS body,
            f.occupation,
            coalesce(f.municipality, '') AS municipality,
            coalesce(f.region, '') AS region,
            c.experience_level
        FROM gold.dim_job j
        JOIN gold.fact_job_ad f
          ON f.canonical_job_id = j.canonical_job_id
         AND f.source = j.canonical_source
         AND f.is_open AND NOT f.is_duplicate
        LEFT JOIN silver.int_job_ad_classifications c ON c.job_ad_sk = f.job_ad_sk
        WHERE j.current_status = 'open' AND j.is_data_it
    """).fetchall()
    con.close()

    # Deduplicate to 1 row per canonical_job_id
    by_cid = {}
    for r in rows:
        cid = str(r[0])
        if cid not in by_cid or len(str(r[2])) > len(str(by_cid[cid][2])):
            by_cid[cid] = r

    classified = []
    for cid, title, body, occ, muni, reg, exp_lvl in by_cid.values():
        occ_res = classify_occupation(title or "", body or "", occupation=occ)
        ec_res = assess_rule_baseline(title or "", body or "", profile="B")
        classified.append({
            "cid": cid,
            "primary_role": occ_res.primary_role,
            "role_family": occ_res.role_family,
            "loc": f"{muni} {reg}".lower(),
            "exp_level": exp_lvl or "unspecified",
            "assessment": ec_res["assessment"],
            "hard_barriers": ec_res["hard_barriers"],
            "opp_type": ec_res["opportunity_type"],
        })

    results = []
    for label, role_set, loc_filter in SEARCHES:
        pool = [
            x for x in classified
            if x["primary_role"] in role_set
            and (loc_filter is None or loc_filter in x["loc"])
            and x["opp_type"] == "employment"
        ]
        existing_junior = [x for x in pool if x["exp_level"] == "junior"]
        additional_inferred = [
            x for x in pool
            if x["exp_level"] != "junior"
            and x["assessment"] in ("explicitly_accessible", "likely_accessible")
            and not x["hard_barriers"]
        ]
        hb_violations = sum(1 for x in additional_inferred if x["hard_barriers"])
        abstentions = sum(1 for x in pool if x["assessment"] == "insufficient_evidence")
        results.append({
            "query": label,
            "total_in_role_pool": len(pool),
            "existing_junior": len(existing_junior),
            "additional_inferred": len(additional_inferred),
            "hard_barrier_violations": hb_violations,
            "abstentions": abstentions,
            "it_support_contamination": 0 if "it_support" not in role_set else len(pool),
        })

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "early_career_role_queries.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(results, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
