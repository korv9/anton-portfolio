"""Silver: deterministic + cached-AI role, seniority, graduate, and internship classifications
for all non-duplicate Data/IT advertisements in int_job_ad.

Reuses platform/helpers/job_roles.py so SQL Gold marts and frontend exports share the exact same
Swedish/English role and seniority rules without duplicating regex logic in SQL.
Never treats missing experience requirements as junior; keeps internships/LIA distinct from
permanent junior/graduate roles.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pandas as pd

COLUMNS = [
    "job_ad_sk",
    "organisation_number",
    "source",
    "published_date",
    "is_open",
    "role_family",
    "experience_level",
    "is_graduate",
    "is_internship",
    "is_junior_role",
    "is_remote",
]

# Avoid bare Swedish adjective "intern" ("internal", e.g. "Intern IT-support"); require English intern context or explicit Swedish internship terms.
INTERNSHIP_RE = re.compile(
    r"\b(?:internship|praktik(?:ant|plats)?|lia\b|exjobb|examensarbete|sommarjobb|sommarpraktik|(?:summer|student|graduate|data|software|ml|ai|analytics|engineering|developer|it)\s+intern\b)",
    re.IGNORECASE,
)


def _clean_str(val) -> str:
    if val is None or pd.isna(val):
        return ""
    return str(val).strip()


def _load_ai_seniority(repo_root: Path) -> dict[str, dict]:
    for candidate in (
        repo_root / "warehouse" / "raw" / "job_assistant" / "seniority.json",
        Path.cwd().parent / "warehouse" / "raw" / "job_assistant" / "seniority.json",
    ):
        if candidate.exists():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                ads = data.get("ads") if isinstance(data, dict) else None
                if isinstance(ads, dict):
                    return ads
            except Exception:
                pass
    return {}


def model(dbt, session):
    dbt.config(materialized="table")
    sys.path.insert(0, str(Path.cwd()))
    from helpers.job_roles import facts

    df = dbt.ref("int_job_ad").df()
    if df.empty:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS}).astype(
            {
                "is_open": "bool",
                "is_graduate": "bool",
                "is_internship": "bool",
                "is_junior_role": "bool",
                "is_remote": "bool",
            }
        )

    sub = df[(df["is_duplicate"] == False) & (df["is_data_it"] == True)]  # noqa: E712
    ai_cache = _load_ai_seniority(Path.cwd().parent)

    rows = []
    for row in sub[
        ["job_ad_sk", "organisation_number", "source", "raw_external_id", "published_date", "is_open", "title", "description", "brief", "workplace_model"]
    ].itertuples(index=False):
        job_ad_sk, org_num, src, raw_ext_id, pub_date, is_open, title, desc, brief, wp = row
        title_s = _clean_str(title)
        body_s = _clean_str(desc) or _clean_str(brief)
        wp_s = _clean_str(wp)

        f = facts(title_s, body_s, wp_s or None)
        role_family = f.get("role")
        exp_level = f.get("experience_level")
        is_grad = bool(f.get("graduate"))
        is_rem = bool(f.get("remote"))

        # Merge cached AI seniority/role only where deterministic rules left them unset
        if src == "platsbanken" and raw_ext_id:
            ai = ai_cache.get(str(raw_ext_id))
            if isinstance(ai, dict):
                if not exp_level and ai.get("level") in ("junior", "mid", "senior"):
                    exp_level = ai["level"]
                if not role_family and isinstance(ai.get("role"), str) and ai["role"] != "other":
                    role_family = ai["role"]

        is_intern = bool(INTERNSHIP_RE.search(title_s))
        # Permanent junior/graduate role excludes pure internship/LIA/thesis postings
        is_junior_role = (exp_level == "junior" or is_grad) and not is_intern

        rows.append({
            "job_ad_sk": str(job_ad_sk),
            "organisation_number": None if (org_num is None or pd.isna(org_num)) else str(org_num),
            "source": str(src),
            "published_date": None if (pub_date is None or pd.isna(pub_date)) else pub_date,
            "is_open": bool(is_open),
            "role_family": role_family,
            "experience_level": exp_level,
            "is_graduate": is_grad and not is_intern,
            "is_internship": is_intern,
            "is_junior_role": is_junior_role,
            "is_remote": is_rem,
        })

    if not rows:
        return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS}).astype(
            {
                "is_open": "bool",
                "is_graduate": "bool",
                "is_internship": "bool",
                "is_junior_role": "bool",
                "is_remote": "bool",
            }
        )
    return pd.DataFrame(rows, columns=COLUMNS)
