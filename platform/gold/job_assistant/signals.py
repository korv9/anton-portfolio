"""Upcoming roles: multi-horizon (7, 14, 30, 60 day) predictive hiring intelligence per employer
from the employer star, canonical jobs, TED awards and skill shifts.

    python platform/gold/job_assistant/signals.py           # writes signals.json & signals_metrics.json
    python platform/gold/job_assistant/signals.py --check <root>

Evaluates LogisticRegression and HistGradientBoostingClassifier against both a transparent
rule-based baseline and a historical frequency baseline on strictly non-overlapping temporal splits
(zero future leakage). Publishes ML probabilities only when the evaluation gate passes; failed or
sparse short horizons explicitly fall back to `rule_baseline` with gate status surfaced.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
from bisect import bisect_right
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from gold.job_assistant.signals_eval import (  # noqa: E402
    GATE,
    HORIZONS,
    evaluate_horizon,
    fit_selected,
    rule_baseline_proba,
)
from helpers.core import db as warehouse_db  # noqa: E402
from helpers.core.config import FEATURES as FEATURES_DIR, ROOT  # noqa: E402

OUT = ROOT / "frontend/public/data/job-assistant"
DATABASE = Path(os.environ.get("PORTFOLIO_DB", ROOT / "warehouse/portfolio.duckdb"))
YEAR, HORIZON, LOOKBACK, STEP, STALE = 365, 60, 90, 14, 2
FEATURES = [
    "ads_7", "ads_30", "ads_90", "ads_trend", "days_since", "prior_year",
    "ted_180", "ted_365", "ted_value_log", "ted_framework", "days_since_ted",
    "public", "links_90", "elsewhere_90", "skill_shift", "season_sin", "season_cos",
]


def grouped(rows) -> dict[str, list[str]]:
    out = defaultdict(list)
    for number, day in rows:
        out[number].append(str(day))
    return {k: sorted(v) for k, v in out.items()}


_FX_TO_SEK = {
    "SEK": 1.0,
    "EUR": 11.4,
    "USD": 10.6,
    "NOK": 0.98,
    "DKK": 1.53,
    "GBP": 13.4,
    "CHF": 12.1,
}


def _to_sek(val, currency: str | None) -> float:
    if val is None:
        return 0.0
    try:
        f = float(val)
    except (TypeError, ValueError):
        return 0.0
    if not math.isfinite(f) or f <= 0.0:
        return 0.0
    rate = _FX_TO_SEK.get((currency or "SEK").upper())
    return f * rate if rate is not None else 0.0


def star(db, today: date) -> dict:
    """What the model reads from the employer star, canonical jobs, TED awards and skills."""
    start = today - timedelta(days=YEAR)
    q = lambda sql, *a: db.execute(sql, list(a)).fetchall()  # noqa: E731
    days = grouped(q("select organisation_number, published_date from gold.fact_job_ad "
                     "where source = 'platsbanken' and not is_duplicate "
                     "and organisation_number is not null and published_date >= ?", start))
    end, covered = q("select max(published_date) filter (where source_origin = 'archive'), "
                     "min(first_seen_date) filter (where source_origin = 'store') "
                     "from gold.fact_job_ad where source = 'platsbanken' and not is_duplicate")[0]
    years = defaultdict(dict)
    for number, year, ads in q("select organisation_number, year, ad_count from gold.fact_organisation_ads_yearly"):
        years[number][str(year)] = ads
    try:
        ted_rows = q(
            "select organisation_number, published_date, awarded_value, awarded_value_currency, "
            "coalesce(is_framework_agreement, false) "
            "from gold.fact_ted_award "
            "where organisation_number is not null and published_date is not null"
        )
    except Exception:
        ted_rows = [
            (r[0], r[1], 0.0, "SEK", False)
            for r in q(
                "select organisation_number, published_date from gold.fact_ted_award "
                "where organisation_number is not null and published_date is not null"
            )
        ]
    ted = grouped([(r[0], r[1]) for r in ted_rows])
    ted_meta: dict[str, list[tuple[str, float, bool]]] = defaultdict(list)
    for num, pday, val, cur, fw in ted_rows:
        ted_meta[num].append((str(pday), _to_sek(val, cur), bool(fw)))
    for num in ted_meta:
        ted_meta[num].sort(key=lambda t: t[0])

    links = grouped(q("select organisation_number, first_seen_date from gold.fact_job_ad "
                      "where source = 'job_links' and organisation_number is not null and first_seen_date is not null"))
    try:
        elsewhere = grouped(q(
            """select j.organisation_number, j.first_seen_date
               from gold.fact_job_ad as j
               where j.source = 'job_links'
                 and j.organisation_number is not null
                 and j.first_seen_date is not null
                 and (
                     not j.is_on_platsbanken
                     or (
                         j.canonical_job_id is not null
                         and not exists (
                             select 1 from gold.fact_job_ad as pb
                             where pb.source = 'platsbanken'
                               and pb.canonical_job_id = j.canonical_job_id
                               and pb.published_date <= j.first_seen_date
                         )
                     )
                 )"""
        ))
    except Exception:
        elsewhere = grouped(q("select organisation_number, first_seen_date from gold.fact_job_ad "
                              "where source = 'job_links' and organisation_number is not null "
                              "and first_seen_date is not null and not is_on_platsbanken"))

    # Use Platsbanken historical skills only so skill_shift has identical coverage at training
    # origins and inference time (ATS skills in bridge_job_ad_skill only hold the current snapshot).
    skill_dates: dict[str, list[tuple[str, str]]] = defaultdict(list)
    try:
        for num, pday, sk in q(
            """select organisation_number, published_date, skill
               from gold.bridge_job_ad_skill
               where source = 'platsbanken' and organisation_number is not null and published_date >= ?""",
            start,
        ):
            skill_dates[num].append((str(pday), str(sk)))
    except Exception:
        pass

    day = q("select max(career_board_day) from gold.mart_organisation_current")[0][0]
    boards = {}
    if day and (today - day).days <= STALE:
        boards = dict(q("select organisation_number, career_board_open_count from gold.mart_organisation_current "
                        "where career_board_open_count is not null"))
    return {
        "start": str(start),
        "days": days,
        "years": dict(years),
        "ted": ted,
        "ted_meta": dict(ted_meta),
        "links": links,
        "elsewhere": elsewhere,
        "skill_dates": dict(skill_dates),
        "gap": (str(end), str(covered)) if end and covered and end < covered else None,
        "ats_day": str(day) if boards else None,
        "boards": boards,
        "names": dict(q("select organisation_number, name from gold.dim_organisation "
                        "where organisation_number is not null and name is not null")),
    }


def between(days: list[str], lo: date, hi: date) -> int:
    """Days in (lo, hi]."""
    return bisect_right(days, str(hi)) - bisect_right(days, str(lo))


def known_at(number: str, o: date, s: dict) -> bool:
    return (between(s["days"].get(number, []), date.fromisoformat(s["start"]) - timedelta(1), o) > 0
            or s["years"].get(number, {}).get(str(o.year - 1), 0) > 0
            or between(s["ted"].get(number, []), o - timedelta(365), o) > 0)


def describe(number: str, o: date, s: dict) -> list[float]:
    """Strictly causal feature vector at origin `o` (reads ONLY observations <= `o`)."""
    o_str = str(o)
    days, ted = s["days"].get(number, []), s["ted"].get(number, [])
    before = days[:bisect_right(days, o_str)]
    since = (o - date.fromisoformat(before[-1])).days if before else LOOKBACK + 30

    c7 = between(days, o - timedelta(7), o)
    c30 = between(days, o - timedelta(30), o)
    c90 = between(days, o - timedelta(LOOKBACK), o)
    trend = (c30 - max(0, c90 - c30) / 2.0) / (1.0 + c90)

    ted_before = ted[:bisect_right(ted, o_str)]
    since_ted = (o - date.fromisoformat(ted_before[-1])).days if ted_before else 365
    lo_365 = str(o - timedelta(365))
    recent_ted_meta = [m for m in s.get("ted_meta", {}).get(number, []) if lo_365 < m[0] <= o_str]
    ted_val_max = max((m[1] for m in recent_ted_meta), default=0.0)
    ted_fw = 1.0 if any(m[2] for m in recent_ted_meta) else 0.0

    # Skill shift: new skills seen in (o-30, o] not seen in (o-120, o-30]
    lo_30, lo_120 = str(o - timedelta(30)), str(o - timedelta(120))
    sk_rows = s.get("skill_dates", {}).get(number, [])
    recent_sk = {sk for d, sk in sk_rows if lo_30 < d <= o_str}
    prior_sk = {sk for d, sk in sk_rows if lo_120 < d <= lo_30}
    skill_shift = math.log1p(len(recent_sk - prior_sk))

    angle = 2.0 * math.pi * o.timetuple().tm_yday / 365.25
    return [
        math.log1p(c7),
        math.log1p(c30),
        math.log1p(c90),
        trend,
        min(since, LOOKBACK + 30) / (LOOKBACK + 30),
        math.log1p(s["years"].get(number, {}).get(str(o.year - 1), 0)),
        math.log1p(between(ted, o - timedelta(180), o)),
        math.log1p(between(ted, o - timedelta(365), o)),
        math.log1p(max(0.0, ted_val_max)),
        ted_fw,
        min(since_ted, 365) / 365.0,
        float(bool(number) and number[0] == "2"),
        math.log1p(between(s.get("links", {}).get(number, []), o - timedelta(LOOKBACK), o)),
        math.log1p(between(s.get("elsewhere", {}).get(number, []), o - timedelta(LOOKBACK), o)),
        skill_shift,
        math.sin(angle),
        math.cos(angle),
    ]


def origins(start: str, today: date, gap, horizon: int = HORIZON) -> list[date]:
    o, out = date.fromisoformat(start) + timedelta(LOOKBACK), []
    while o + timedelta(horizon) <= today:
        lo, hi = str(o - timedelta(LOOKBACK)), str(o + timedelta(horizon))
        if not gap or hi <= gap[0] or lo >= gap[1]:
            out.append(o)
        o += timedelta(STEP)
    return out


def table(numbers, os_, s, horizon: int = HORIZON):
    X, y, at = [], [], []
    for o in os_:
        for n in numbers:
            if known_at(n, o, s):
                X.append(describe(n, o, s))
                y.append(int(between(s["days"].get(n, []), o, o + timedelta(horizon)) > 0))
                at.append(o)
    return np.array(X), np.array(y), np.array(at)


def gate(X, y, at, os_, horizon: int = HORIZON) -> dict:
    found, _ = evaluate_horizon(X, y, at, os_, FEATURES, horizon)
    return found


def explain(number: str, today: date, s: dict) -> tuple[list[str], bool]:
    """Factual trigger explanations ('Why now?') and whether a fresh external signal exists."""
    reasons: list[str] = []
    ted_60 = between(s["ted"].get(number, []), today - timedelta(60), today)
    ted_180 = between(s["ted"].get(number, []), today - timedelta(180), today)
    ats_open = s["boards"].get(number) or 0
    elsewhere_90 = between(s.get("elsewhere", {}).get(number, []), today - timedelta(LOOKBACK), today)
    ads_30 = between(s["days"].get(number, []), today - timedelta(30), today)
    if ted_60:
        reasons.append(f"{ted_60} TED IT award{'s' if ted_60 != 1 else ''} in last 60d")
    elif ted_180:
        reasons.append(f"{ted_180} TED IT award{'s' if ted_180 != 1 else ''} in last 180d")
    if ats_open:
        reasons.append(f"{ats_open} open on career board")
    if elsewhere_90:
        reasons.append(f"{elsewhere_90} external board ad{'s' if elsewhere_90 != 1 else ''} (90d)")
    if ads_30 and len(reasons) < 3:
        reasons.append(f"{ads_30} Platsbanken ad{'s' if ads_30 != 1 else ''} in last 30d")
    fresh = bool(ted_180 or ats_open or elsewhere_90)
    return reasons[:3], fresh


def build(today: date, known: dict, s: dict) -> dict:
    """Score known employers across 7, 14, 30 and 60 day horizons with strict temporal gates."""
    numbers = sorted(set(s["days"]) | set(s["ted"]) | set(s["years"]) | set(known))
    horizons_meta: dict[str, dict] = {}
    models_by_h: dict[int, tuple[str, object | None]] = {}

    for h in HORIZONS:
        os_h = origins(s["start"], today, s["gap"], horizon=h)
        Xh, yh, ath = table(numbers, os_h, s, horizon=h)
        h_gate, selected = evaluate_horizon(Xh, yh, ath, os_h, FEATURES, h)
        horizons_meta[f"{h}d"] = h_gate
        if h_gate["passed"] and len(set(yh)) >= 2:
            models_by_h[h] = (selected, fit_selected(selected, Xh, yh))
        else:
            models_by_h[h] = ("rule_baseline", None)

    primary_gate = horizons_meta[f"{HORIZON}d"]
    out = {
        "schema_version": 2,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "origin": str(today),
        "horizon_days": HORIZON,
        "gate": primary_gate,
        "horizons_meta": horizons_meta,
        "ats_day": s["ats_day"],
        "employers": {},
    }
    if not primary_gate["passed"]:
        return out

    scored = sorted(known)
    if not scored:
        return out
    X_today = np.array([describe(n, today, s) for n in scored])
    preds: dict[int, np.ndarray] = {}
    for h in HORIZONS:
        m_name, clf = models_by_h[h]
        preds[h] = clf.predict_proba(X_today)[:, 1] if clf is not None else rule_baseline_proba(X_today, FEATURES, h)

    for idx, n in enumerate(scored):
        reasons, fresh = explain(n, today, s)
        open_count = known[n].get("open", 0)
        h_pcts = {f"{h}d": min(99, max(1, int(round(float(preds[h][idx]) * 100)))) for h in HORIZONS}
        entry = {
            "name": s["names"].get(n, known[n]["name"]),
            "percent": h_pcts[f"{HORIZON}d"],
            "open": open_count,
            "ats_open": s["boards"].get(n),
            "horizons": h_pcts,
            "method": models_by_h[HORIZON][0],
        }
        if reasons:
            entry["reasons"] = reasons
            entry["top_drivers"] = reasons
        if fresh and open_count == 0:
            entry["fresh_signal"] = True
        out["employers"][n] = entry
    return out


def problems(data: dict, employers: dict) -> list[str]:
    out = []
    rows, g = data.get("employers", {}), data.get("gate", {})
    if rows and not g.get("passed"):
        out.append("signals.json: employers published without a passed gate")
    if g.get("passed") and not all(k in g for k in ("auc", "naive_auc", "brier", "base_brier", "calibration")):
        out.append("signals.json: a passed gate without its measures")
    if any(not 1 <= e["percent"] <= 99 for e in rows.values()):
        out.append("signals.json: a percent outside 1 to 99")
    if any(e.get("ats_open") is not None and e["ats_open"] < 0 for e in rows.values()):
        out.append("signals.json: a negative career-board count")
    if not set(rows) <= set(employers.get("employers", {})):
        out.append("signals.json: an employer employers.json does not hold")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=Path, help="delivery root to check instead of writing")
    args = ap.parse_args()
    folder = (args.check / "job-assistant") if args.check else OUT
    employers = json.loads((folder / "employers.json").read_text(encoding="utf-8"))
    if args.check:
        found = problems(json.loads((folder / "signals.json").read_text(encoding="utf-8")), employers)
        print("\n".join(found) or "job-assistant signals: valid")
        sys.exit(1 if found else 0)
    today = date.today()
    with warehouse_db.connect(DATABASE) as db:
        s = star(db, today)
    data = build(today, employers["employers"], s)
    if found := problems(data, employers):
        sys.exit("\n".join(found))
    write_atomic(OUT / "signals.json", data)
    if "horizons_meta" in data:
        write_atomic(FEATURES_DIR / "signals_metrics.json", {
            "generated_at": data.get("generated_at"),
            "origin": data.get("origin"),
            "features": FEATURES,
            "horizons": data.get("horizons_meta"),
        })
    print(f"signals.json: gate {'passed' if data['gate']['passed'] else 'failed'} {data['gate']}, "
          f"{len(data['employers'])} employers", flush=True)


if __name__ == "__main__":
    main()
