"""Lightweight statistical Data Quality monitoring persisted under warehouse/raw/_state/.

Persists compact numeric quality observations to `raw/_state/quality_observations.jsonl`
(idempotent by `dataset`, bounded to 180 observations ~30 days at 4h cadence, zero PII/URLs)
and evaluates current metrics against trailing history using robust Median + MAD with
materiality floors, exact zero-baseline integrity checks, and explicit `insufficient_history`
gating (< 5 prior observations).
"""
from __future__ import annotations

import json
import math
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

MAX_HISTORY = 180
TRAILING_WINDOW = 60
MIN_HISTORY = 5

# Allowlisted monitor specifications:
# kind: 'volume' (count), 'rate' (0-100 percentage), or 'zero_integrity' (exact > 0 => critical)
MONITOR_SPECS: tuple[dict[str, Any], ...] = (
    {"id": "open_it_total", "metric": "Active canonical Data/IT jobs", "domain": "jobs", "kind": "volume", "unit": "jobs"},
    {"id": "open_it_platsbanken", "metric": "Platsbanken open Data/IT jobs", "domain": "jobs", "kind": "volume", "unit": "jobs"},
    {"id": "open_it_ats", "metric": "ATS open Data/IT jobs", "domain": "jobs", "kind": "volume", "unit": "jobs"},
    {"id": "open_it_job_links", "metric": "JobAd Links open Data/IT jobs", "domain": "jobs", "kind": "volume", "unit": "jobs"},
    {"id": "ats_verified_boards", "metric": "Verified ATS boards (OK)", "domain": "ats", "kind": "volume", "unit": "boards"},
    {"id": "ats_link_rate_pct", "metric": "ATS boards linked to Swedish org.nr", "domain": "employers", "kind": "rate", "unit": "%"},
    {"id": "geo_municipality_resolved_pct", "metric": "Active IT ads with resolved municipality", "domain": "geography", "kind": "rate", "unit": "%"},
    {"id": "employer_org_verified_pct", "metric": "Registered employers with verified org.nr", "domain": "employers", "kind": "rate", "unit": "%"},
    {"id": "missing_municipality_open", "metric": "Open IT ads missing municipality", "domain": "geography", "kind": "volume", "unit": "ads"},
    {"id": "unresolved_employer_open", "metric": "Open IT ads without verified org.nr", "domain": "employers", "kind": "volume", "unit": "ads"},
    {"id": "orphaned_canonical_refs", "metric": "Orphaned canonical job references", "domain": "integrity", "kind": "zero_integrity", "unit": "rows"},
    {"id": "malformed_org_number", "metric": "Malformed organisation numbers in Gold", "domain": "integrity", "kind": "zero_integrity", "unit": "rows"},
    {"id": "role_classified_pct", "metric": "Active IT ads with classified role family", "domain": "classification", "kind": "rate", "unit": "%"},
    {"id": "seniority_classified_pct", "metric": "Active IT ads with classified seniority", "domain": "classification", "kind": "rate", "unit": "%"},
    {"id": "work_mode_classified_pct", "metric": "Active IT ads with classified work mode", "domain": "classification", "kind": "rate", "unit": "%"},
    {"id": "employer_brick_coverage_pct", "metric": "Open IT ads with Employer Brick", "domain": "employers", "kind": "rate", "unit": "%"},
    {"id": "employer_biz_model_classified_pct", "metric": "Employers with classified business model", "domain": "employers", "kind": "rate", "unit": "%"},
    {"id": "employer_industry_classified_pct", "metric": "Employers with classified SNI 2025 industry", "domain": "employers", "kind": "rate", "unit": "%"},
    {"id": "schema_breaking_changes", "metric": "Breaking warehouse schema changes", "domain": "integrity", "kind": "zero_integrity", "unit": "changes"},
    {"id": "quarantined_records_24h", "metric": "Quarantined raw payloads (24h)", "domain": "integrity", "kind": "volume", "unit": "events"},
)


def _state_path(raw_root: Path) -> Path:
    return raw_root / "_state" / "quality_observations.jsonl"


def load_observations(raw_root: Path) -> list[dict[str, Any]]:
    path = _state_path(raw_root)
    if not path.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
            if isinstance(rec, dict) and isinstance(rec.get("metrics"), dict):
                out.append(rec)
        except ValueError:
            continue
    return out


def save_observation(
    raw_root: Path,
    *,
    dataset: str,
    metrics: dict[str, float | int | None],
    ts: str | None = None,
) -> list[dict[str, Any]]:
    """Idempotently upsert one observation keyed by `dataset`, bounded to MAX_HISTORY rows."""
    clean_metrics = {
        k: round(float(v), 4)
        for k, v in metrics.items()
        if v is not None and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
    }
    stamp = ts or datetime.now(timezone.utc).isoformat(timespec="seconds")
    prior = [r for r in load_observations(raw_root) if r.get("dataset") != dataset]
    record = {
        "ts": stamp,
        "day": stamp[:10],
        "dataset": str(dataset),
        "metrics": clean_metrics,
    }
    updated = (prior + [record])[-MAX_HISTORY:]
    path = _state_path(raw_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".jsonl.tmp")
    tmp.write_text(
        "\n".join(json.dumps(r, allow_nan=False, separators=(",", ":")) for r in updated) + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)
    return updated


def evaluate_metric(
    spec: dict[str, Any],
    observed: float | int | None,
    history: list[float],
    *,
    min_history: int = MIN_HISTORY,
) -> dict[str, Any]:
    """Evaluate one metric against trailing history using MAD + materiality floors."""
    kind = spec["kind"]
    obs_val = round(float(observed), 2) if observed is not None else None
    hist = [float(x) for x in history[-TRAILING_WINDOW:] if x is not None]
    n_hist = len(hist)

    if kind == "zero_integrity":
        if obs_val is None:
            status = "insufficient_history"
            note = "Integrity metric unavailable in current build."
        elif obs_val == 0:
            status = "ok"
            note = None
        else:
            status = "critical"
            note = f"Expected 0 integrity violations; observed {int(obs_val)}."
        return {
            "id": spec["id"],
            "metric": spec["metric"],
            "domain": spec["domain"],
            "observed": obs_val,
            "unit": spec["unit"],
            "expected_low": 0.0,
            "expected_high": 0.0,
            "method": "exact_zero_contract",
            "status": status,
            "history_count": n_hist,
            "min_history": 0,
            "note": note,
        }

    if obs_val is None:
        return {
            "id": spec["id"],
            "metric": spec["metric"],
            "domain": spec["domain"],
            "observed": None,
            "unit": spec["unit"],
            "expected_low": None,
            "expected_high": None,
            "method": "rolling_median_mad",
            "status": "insufficient_history",
            "history_count": n_hist,
            "min_history": min_history,
            "note": "Metric unavailable in current build.",
        }

    if n_hist < min_history:
        return {
            "id": spec["id"],
            "metric": spec["metric"],
            "domain": spec["domain"],
            "observed": obs_val,
            "unit": spec["unit"],
            "expected_low": None,
            "expected_high": None,
            "method": "rolling_median_mad",
            "status": "insufficient_history",
            "history_count": n_hist,
            "min_history": min_history,
            "note": f"Collecting baseline ({n_hist}/{min_history} prior runs before statistical alerting activates).",
        }

    med = statistics.median(hist)
    mad = statistics.median([abs(x - med) for x in hist])
    sigma = 1.4826 * mad
    diff = abs(obs_val - med)

    if kind == "rate":
        warn_floor = 3.0
        crit_floor = 7.0
        half_band = max(warn_floor, 3.5 * sigma)
        exp_low = round(max(0.0, med - half_band), 2)
        exp_high = round(min(100.0, med + half_band), 2)
    else:
        warn_floor = max(25.0, 0.12 * abs(med))
        crit_floor = max(40.0, 0.25 * abs(med))
        half_band = max(warn_floor, 3.5 * sigma)
        exp_low = round(max(0.0, med - half_band), 1)
        exp_high = round(med + half_band, 1)

    z = (diff / sigma) if sigma > 0 else float("inf")
    if diff >= crit_floor and (sigma == 0 or z >= 5.0):
        status = "critical"
        note = f"Observed {obs_val} breached critical threshold beyond expected range [{exp_low}, {exp_high}] (baseline median {round(med, 2)})."
    elif diff >= warn_floor and (sigma == 0 or z >= 3.5):
        status = "warn"
        note = f"Observed {obs_val} shifted beyond warning band [{exp_low}, {exp_high}] (baseline median {round(med, 2)})."
    else:
        status = "ok"
        note = None

    return {
        "id": spec["id"],
        "metric": spec["metric"],
        "domain": spec["domain"],
        "observed": obs_val,
        "unit": spec["unit"],
        "expected_low": exp_low,
        "expected_high": exp_high,
        "method": "rolling_median_mad",
        "status": status,
        "history_count": n_hist,
        "min_history": min_history,
        "note": note,
    }


def extract_current_metrics(
    *,
    reconciliation: dict[str, Any],
    employer_coverage: dict[str, Any],
    ats_health: dict[str, Any],
    geographic_quality: dict[str, Any],
    quality_diagnostics: list[dict[str, Any]],
    classification_quality: dict[str, Any] | None = None,
    schema_drift: dict[str, Any] | None = None,
    quarantine_summary: dict[str, Any] | None = None,
) -> dict[str, float | int | None]:
    rec_sum = reconciliation.get("summary") or {}
    rec_by_src = {s.get("source"): s for s in (reconciliation.get("sources") or []) if isinstance(s, dict)}
    emp_sum = employer_coverage.get("summary") or {}
    id_qual = employer_coverage.get("identity_quality") or {}
    brick_av = employer_coverage.get("brick_availability") or {}
    emp_cls = employer_coverage.get("classification_quality") or {}
    ats_grain = ats_health.get("grain_summary") or {}
    geo_sum = geographic_quality.get("summary") or {}
    diag = {q.get("id"): q.get("count") for q in quality_diagnostics if isinstance(q, dict)}
    cls_ov = (classification_quality or {}).get("overview") or {}

    total_reg = emp_sum.get("total_registered") or 0
    ver_org = emp_sum.get("verified_org_number") or 0
    org_ver_pct = round(100.0 * ver_org / total_reg, 1) if total_reg > 0 else None

    return {
        "open_it_total": rec_sum.get("dim_job_open_it"),
        "open_it_platsbanken": (rec_by_src.get("platsbanken") or {}).get("open_relevant_rows"),
        "open_it_ats": (rec_by_src.get("ats") or {}).get("open_relevant_rows"),
        "open_it_job_links": (rec_by_src.get("job_links") or {}).get("open_relevant_rows"),
        "ats_verified_boards": ats_grain.get("verified_boards"),
        "ats_link_rate_pct": id_qual.get("ats_link_rate_pct"),
        "geo_municipality_resolved_pct": geo_sum.get("municipality_pct"),
        "employer_org_verified_pct": org_ver_pct,
        "missing_municipality_open": diag.get("missing_municipality_open"),
        "unresolved_employer_open": diag.get("unresolved_employer_open"),
        "orphaned_canonical_refs": diag.get("orphaned_canonical_refs"),
        "malformed_org_number": id_qual.get("malformed_org_number"),
        "role_classified_pct": cls_ov.get("role_classified_pct"),
        "seniority_classified_pct": cls_ov.get("seniority_classified_pct"),
        "work_mode_classified_pct": cls_ov.get("work_mode_classified_pct"),
        "employer_brick_coverage_pct": brick_av.get("coverage_pct"),
        "employer_biz_model_classified_pct": emp_cls.get("business_model_pct"),
        "employer_industry_classified_pct": emp_cls.get("industry_pct"),
        "schema_breaking_changes": (schema_drift or {}).get("breaking_count"),
        "quarantined_records_24h": (quarantine_summary or {}).get("last_24h"),
    }


def evaluate_and_record(
    raw_root: Path,
    *,
    dataset: str,
    current_metrics: dict[str, float | int | None],
    persist: bool = True,
) -> dict[str, Any]:
    """Evaluate all monitors against prior history, then idempotently record current observation."""
    prior_records = [r for r in load_observations(raw_root) if r.get("dataset") != dataset]
    checks: list[dict[str, Any]] = []
    counts = {"ok": 0, "warn": 0, "critical": 0, "insufficient_history": 0}
    for spec in MONITOR_SPECS:
        mid = spec["id"]
        hist = [
            float(r["metrics"][mid])
            for r in prior_records
            if isinstance(r.get("metrics"), dict) and r["metrics"].get(mid) is not None
        ]
        result = evaluate_metric(spec, current_metrics.get(mid), hist)
        counts[result["status"]] = counts.get(result["status"], 0) + 1
        checks.append(result)

    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    total_recorded = len(prior_records)
    if persist:
        updated = save_observation(raw_root, dataset=dataset, metrics=current_metrics, ts=stamp)
        total_recorded = len(updated)

    return {
        "generated_at": stamp,
        "observations_recorded": total_recorded,
        "summary": counts,
        "checks": checks,
    }
