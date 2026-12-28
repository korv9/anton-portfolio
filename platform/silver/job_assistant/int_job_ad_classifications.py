"""Silver: deterministic + confidence-gated ML fallback + cached-AI role, seniority, graduate,
internship, and 5-state workplace classifications for all non-duplicate Data/IT ads in int_job_ad.

Reuses platform/helpers/job_roles.py (deterministic rules) and platform/helpers/role_ml.py
(confidence-gated TF-IDF + LogisticRegression fallback at p >= 0.60) so SQL Gold marts and
frontend exports share one versioned classification layer without duplicating regex logic in SQL.
Never treats missing experience requirements as junior. opportunity_type keeps placements, theses and
student jobs apart from junior employment; level_reason says which evidence gave the level. is_graduate is
not a level: it says that the ad welcomes new graduates, and graduate_evidence holds the sentence.
"""
from __future__ import annotations

import json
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
    "role_source",
    "role_confidence",
    "experience_level",
    "level_reason",
    "opportunity_type",
    "is_graduate",
    "graduate_evidence",
    "is_internship",
    "is_junior_role",
    "is_remote",
    "work_mode",
    "classifier_version",
]

def _clean_str(val) -> str:
    if val is None or pd.isna(val):
        return ""
    return str(val).strip()


def _load_ai_seniority(repo_root: Path) -> dict[str, dict]:
    candidates = (
        Path.cwd() / "warehouse" / "raw" / "job_assistant" / "seniority.json",
        repo_root / "warehouse" / "raw" / "job_assistant" / "seniority.json",
        Path.cwd().parent / "warehouse" / "raw" / "job_assistant" / "seniority.json",
    )
    for candidate in candidates:
        if candidate.exists():
            try:
                data = json.loads(candidate.read_text(encoding="utf-8"))
                ads = data.get("ads") if isinstance(data, dict) else None
                if isinstance(ads, dict):
                    return ads
            except Exception:
                pass
    return {}


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame({c: pd.Series(dtype="object") for c in COLUMNS}).astype(
        {
            "is_open": "bool",
            "is_graduate": "bool",
            "is_internship": "bool",
            "is_junior_role": "bool",
            "is_remote": "bool",
        }
    )


def model(dbt, session):
    dbt.config(materialized="table")
    sys.path.insert(0, str(Path.cwd()))
    from helpers.job_roles import CLASSIFIER_VERSION, STUDENT, classify_workplace, facts, graduate_welcome, with_ai
    from helpers.occupation_nlp import classify_occupation
    from helpers.role_ml import RoleMLClassifier

    df = dbt.ref("int_job_ad").df()
    if df.empty:
        return _empty_frame()

    sub = df[(df["is_duplicate"] == False) & (df["is_data_it"] == True)].sort_values("job_ad_sk")  # noqa: E712
    if sub.empty:
        return _empty_frame()

    ai_cache = _load_ai_seniority(Path.cwd().parent)

    # Pass 1: deterministic rules + cached AI seniority/role
    records: list[dict] = []
    train_titles: list[str] = []
    train_bodies: list[str] = []
    train_labels: list[str] = []
    fallback_indices: list[int] = []
    fallback_titles: list[str] = []
    fallback_bodies: list[str] = []

    for row in sub[
        ["job_ad_sk", "organisation_number", "source", "raw_external_id", "published_date", "is_open", "title", "description", "brief", "workplace_model"]
    ].itertuples(index=False):
        job_ad_sk, org_num, src, raw_ext_id, pub_date, is_open, title, desc, brief, wp = row
        title_s = _clean_str(title)
        body_s = _clean_str(desc) or _clean_str(brief)
        wp_s = _clean_str(wp)

        ai = ai_cache.get(str(raw_ext_id)) if src == "platsbanken" and raw_ext_id else None
        ai = ai if isinstance(ai, dict) else None
        f = with_ai(facts(title_s, body_s, wp_s or None), ai)
        wm = classify_workplace(body_s, wp_s or None)
        role_family = f.get("role")
        role_source = "rule" if role_family else None
        role_confidence = 1.0 if role_family else None
        exp_level = f.get("experience_level")
        is_grad = bool(f.get("graduate"))
        is_rem = wm == "remote"

        ai_role_s = str((ai or {}).get("role") or "")
        if not role_family and ai_role_s and ai_role_s != "other":
            role_family = ai_role_s
            role_source = "ai_cache"
            role_confidence = 0.85

        if not role_family:
            occ_res = classify_occupation(title_s, body_s)
            if occ_res.role_family and occ_res.role_family != "unknown" and occ_res.confidence >= 0.60:
                role_family = occ_res.role_family
                role_source = "occupation_nlp"
                role_confidence = round(float(occ_res.confidence), 3)

        opportunity = f.get("opportunity")
        is_student = opportunity in STUDENT
        # A mid or senior ad that also welcomes graduates is no junior role in the employer statistics.
        is_junior_role = (exp_level == "junior" or (is_grad and exp_level is None)) and not is_student

        idx = len(records)
        if role_source == "rule" and role_family:
            train_titles.append(title_s)
            train_bodies.append(body_s)
            train_labels.append(role_family)
        elif role_family is None and (title_s or body_s):
            fallback_indices.append(idx)
            fallback_titles.append(title_s)
            fallback_bodies.append(body_s)

        records.append({
            "job_ad_sk": str(job_ad_sk),
            "organisation_number": None if (org_num is None or pd.isna(org_num)) else str(org_num),
            "source": str(src),
            "published_date": None if (pub_date is None or pd.isna(pub_date)) else pub_date,
            "is_open": bool(is_open),
            "role_family": role_family,
            "role_source": role_source,
            "role_confidence": role_confidence,
            "experience_level": exp_level,
            "level_reason": f.get("level_reason"),
            "opportunity_type": opportunity or "employment",
            "is_graduate": is_grad and not is_student,
            "graduate_evidence": graduate_welcome(title_s, body_s)[0] if is_grad and not is_student else None,
            "is_internship": is_student and opportunity != "student_job",
            "is_junior_role": is_junior_role,
            "is_remote": is_rem,
            "work_mode": wm,
            "classifier_version": CLASSIFIER_VERSION,
        })

    # Pass 2: confidence-gated ML fallback (p >= 0.60) on ads left unclassified by deterministic rules
    if fallback_indices and train_labels:
        clf = RoleMLClassifier()
        if clf.fit(train_titles, train_bodies, train_labels):
            preds = clf.predict_batch(fallback_titles, fallback_bodies)
            for idx, pred in zip(fallback_indices, preds):
                if pred.role_family is not None:
                    records[idx]["role_family"] = pred.role_family
                    records[idx]["role_source"] = "ml_fallback"
                    records[idx]["role_confidence"] = pred.confidence

    if records:
        expected_keys = set(COLUMNS)
        actual_keys = set(records[0].keys())
        if actual_keys != expected_keys:
            raise ValueError(
                f"int_job_ad_classifications contract violation: missing={sorted(expected_keys - actual_keys)}, "
                f"extra={sorted(actual_keys - expected_keys)}"
            )
    frame = pd.DataFrame(records, columns=COLUMNS)
    if not frame.empty and frame["job_ad_sk"].isna().any():
        raise ValueError("int_job_ad_classifications contract violation: null job_ad_sk")
    return frame
