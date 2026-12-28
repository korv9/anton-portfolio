"""Sprint 3.14.3 — Build CC0 Redacted Modal Discovery Payload & Content-Addressed Cache Manifest.

Prepares `tmp/sprint314_eval/modal_discovery_input.json` strictly from permitted CC0 Platsbanken
advertisements (plus canonical metadata), applying PII redaction before transfer:
1. Employer-disjoint ablation split (`ablation_train` / `ablation_test`, 0 employer overlap) with
   5 text representations (`title_only`, `full_description`, `boilerplate_reduced`,
   `responsibilities_skills`, `title_plus_clean_body`).
2. Full eligible CC0 open Data/IT canonical corpus (`corpus`) for `multilingual-e5-base` embeddings,
   32D PCA clustering (KMeans + HDBSCAN), 2D UMAP projection, and 768D cosine nearest neighbors.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import duckdb
import numpy as np
from sklearn.model_selection import GroupShuffleSplit

from helpers.occupation_nlp import (
    ACTION_ANALYZE,
    ACTION_BUILD,
    ACTION_MANAGE,
    ACTION_SUPPORT_OPERATE,
    DOMAIN_OBJECTS,
    JOBTECH_OCCUPATION_PRIOR,
    ROLE_TO_FAMILY,
    classify_occupation,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
DB_PATH = REPO_ROOT / "warehouse" / "portfolio.duckdb"
OUT_DIR = REPO_ROOT / "tmp" / "sprint314_eval"

_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_PHONE_RE = re.compile(r"(?:\+46|0)\s*\d[\d\s-]{6,13}\d")
_URL_RE = re.compile(r"https?://\S+|www\.\S+", re.I)

_BOILERPLATE_SECTION_RE = re.compile(
    r"(?:^|\n)\s*(?:om oss|om företaget|about us|about the company|vad vi erbjuder|"
    r"vi erbjuder|what we offer|ansökan|how to apply|kontakt|contact|facklig|"
    r"union representative|bakgrundskontroll|gdpr|personuppgifter)\b[:\s-]*",
    re.I,
)
_SENT_SPLIT = re.compile(r"(?:\n+|[.!?]\s+)")


def redact_text(text: str) -> str:
    s = _EMAIL_RE.sub("[email]", text or "")
    s = _PHONE_RE.sub("[phone]", s)
    s = _URL_RE.sub("[url]", s)
    return " ".join(s.split())


def strip_boilerplate(text: str) -> str:
    """Remove generic company intro, benefits, GDPR, contact & application boilerplate."""
    if not text:
        return ""
    lines = text.splitlines()
    kept: list[str] = []
    skip_mode = False
    for line in lines:
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if len(s) < 60 and any(
            low.startswith(h)
            for h in (
                "om oss", "om företaget", "about us", "vi erbjuder", "vad vi erbjuder",
                "ansökan", "så ansöker du", "how to apply", "kontakt", "facklig",
                "övrigt", "personuppgifter", "gdpr", "bakgrundskontroll",
            )
        ):
            skip_mode = True
            continue
        if len(s) < 60 and any(
            low.startswith(h)
            for h in (
                "om rollen", "arbetsuppgifter", "din roll", "about the role",
                "responsibilities", "what you will do", "din profil", "vem är du",
                "kvalifikationer", "krav", "requirements", "qualifications",
            )
        ):
            skip_mode = False
        if not skip_mode:
            kept.append(s)
    cleaned = "\n".join(kept) if kept else text
    return redact_text(cleaned)[:1500]


def extract_responsibilities_and_skills(title: str, text: str) -> str:
    """Extract clauses containing action verbs or technical domain objects."""
    clauses = _SENT_SPLIT.split((text or "")[:5000])
    hits: list[str] = []
    for c in clauses:
        s = c.strip()
        if len(s) < 15:
            continue
        has_act = bool(
            ACTION_BUILD.search(s)
            or ACTION_SUPPORT_OPERATE.search(s)
            or ACTION_ANALYZE.search(s)
            or ACTION_MANAGE.search(s)
        )
        has_obj = any(pat.search(s) for _, pat in DOMAIN_OBJECTS)
        if has_act or has_obj:
            hits.append(redact_text(s))
        if len(hits) >= 12:
            break
    if not hits:
        return redact_text(f"{title}. {(text or '')[:600]}")
    return " ".join(hits)[:1200]


def _org_group(org_nr: str | None, emp: str | None, cid: str) -> str:
    raw = (org_nr or "").strip() or (emp or "").strip().casefold() or cid
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:12]


def main() -> None:
    con = duckdb.connect(str(DB_PATH), read_only=True)
    # Strictly CC0 Platsbanken open non-duplicate Data/IT ads (canonical grain!)
    rows = con.execute("""
        SELECT
            coalesce(a.canonical_job_id, a.job_ad_sk) AS cid,
            a.organisation_number,
            a.employer_as_written,
            a.title,
            coalesce(a.description, a.brief, '') AS body,
            a.occupation,
            a.municipality,
            a.region,
            c.experience_level,
            c.role_family AS silver_role
        FROM silver.int_job_ad a
        LEFT JOIN silver.int_job_ad_classifications c ON a.job_ad_sk = c.job_ad_sk
        WHERE a.source = 'platsbanken'
          AND a.is_open AND NOT a.is_duplicate AND a.is_data_it
          AND length(coalesce(a.description, a.brief, '')) >= 120
        ORDER BY cid
    """).fetchall()
    con.close()

    # Deduplicate to 1 row per canonical_job_id (keeping richest description)
    by_cid: dict[str, tuple] = {}
    for r in rows:
        cid = str(r[0])
        if cid not in by_cid or len(str(r[4])) > len(str(by_cid[cid][4])):
            by_cid[cid] = r

    corpus: list[dict[str, object]] = []
    bench_pool: list[dict[str, object]] = []

    for cid, org_nr, emp, title, body, occ, muni, reg, exp_lvl, silver_role in by_cid.values():
        t_clean = redact_text(title or "")[:180]
        b_full = redact_text(body or "")[:1500]
        b_clean = strip_boilerplate(body or "")
        b_resp = extract_responsibilities_and_skills(title or "", body or "")
        occ_res = classify_occupation(title or "", body or "", occupation=occ)
        org_g = _org_group(org_nr, emp, cid)

        text_clean = f"{t_clean}. {b_clean}"[:1600]
        content_hash = hashlib.sha256(text_clean.encode("utf-8")).hexdigest()[:16]

        corpus.append({
            "canonical_job_id": cid,
            "org_group": org_g,
            "content_hash": content_hash,
            "role_family": occ_res.role_family,
            "primary_role": occ_res.primary_role,
            "classification_method": occ_res.classification_method,
            "experience_level": exp_lvl or "unspecified",
            "source": "platsbanken",
            "title_safe": t_clean,
            "employer_safe": redact_text(emp or "Unknown")[:80],
            "location_safe": redact_text(muni or reg or "Sweden")[:60],
            "text_clean": text_clean,
        })

        # Employer-disjoint ablation pool (consensus or JobTech proxy)
        occ_key = (occ or "").strip().casefold()
        occ_role = JOBTECH_OCCUPATION_PRIOR.get(occ_key)
        if occ_res.classification_method == "title_responsibility" and occ_res.role_family != "unknown":
            y_fam = occ_res.role_family
        elif occ_role:
            y_fam = ROLE_TO_FAMILY[occ_role]
        else:
            continue

        bench_pool.append({
            "canonical_job_id": cid,
            "org_group": org_g,
            "y_family": y_fam,
            "reps": {
                "title_only": t_clean,
                "full_description": b_full,
                "boilerplate_reduced": b_clean,
                "responsibilities_skills": b_resp,
                "title_plus_clean_body": text_clean,
            },
        })

    # Keep classes with >= 15 ads
    fc = Counter(str(x["y_family"]) for x in bench_pool)
    valid = {f for f, c in fc.items() if c >= 15}
    bench_pool = [x for x in bench_pool if x["y_family"] in valid]

    groups = np.array([x["org_group"] for x in bench_pool])
    y_all = np.array([x["y_family"] for x in bench_pool])
    gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    tr_idx, te_idx = next(gss.split(bench_pool, y_all, groups=groups))

    tr_orgs = {bench_pool[i]["org_group"] for i in tr_idx}
    te_orgs = {bench_pool[i]["org_group"] for i in te_idx}
    assert len(tr_orgs & te_orgs) == 0, "Employer overlap detected!"

    payload = {
        "schema_version": "3.14.3-modal-v1",
        "source_license": "CC0-platsbanken-redacted",
        "ablation_train": [bench_pool[i] for i in tr_idx],
        "ablation_test": [bench_pool[i] for i in te_idx],
        "corpus": corpus,
    }
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_p = OUT_DIR / "modal_discovery_input.json"
    out_p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8", newline="\n")
    print(json.dumps({
        "corpus_size": len(corpus),
        "known_in_corpus": sum(1 for x in corpus if x["role_family"] != "unknown"),
        "unknown_in_corpus": sum(1 for x in corpus if x["role_family"] == "unknown"),
        "ablation_train": len(tr_idx),
        "ablation_test": len(te_idx),
        "train_employers": len(tr_orgs),
        "test_employers": len(te_orgs),
        "payload_mb": round(out_p.stat().st_size / (1024 * 1024), 2),
    }, indent=2))


if __name__ == "__main__":
    main()
