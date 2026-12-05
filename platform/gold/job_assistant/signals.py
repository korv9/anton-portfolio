"""Upcoming roles: per employer the chance, in percent, that it posts a Data/IT ad in the next 60
days, from the employer star (dim_organisation and its facts, keyed by organisation number).

    python platform/gold/job_assistant/signals.py           # writes signals.json
    python platform/gold/job_assistant/signals.py --check <root>

Read from the warehouse the dbt step built: fct_org_job_ads (the Data/IT ads of the 365-day window,
copies once), fct_org_year_ads (ads per year before it), fct_org_ted_awards (public IT contracts
won), fct_org_link_ads (other job boards' ads, tied by name) and fct_org_career_board_days /
fct_org_career_positions (the career boards' latest day). At an origin day o an employer is
described by
    ads in the 30 and 90 days before o, days since its last ad, its ads the year before o's year,
    TED awards in the 180 and 365 days before o, whether it is a public body, and its JobAd Links
    ads (all job boards) and those not on Platsbanken first seen in the 90 days before o;
and the outcome is whether it published an ad in the 60 days after o. The employers at o are those
known by then: an ad in the window before o, ads the year before, or an award in the year before.
Origins are every 14 days where the 90 days before and the 60 after lie in the window and outside
the gap between the last archive and the store's first run, whose missing ads would read as none.

Tested on the last third of the origins, fitted on the origins whose 60-day outcome ends before the
first of them. Gate: AUC at least 0.70 and not below ranking by ads in the last 90 days alone, a
Brier score below the base rate's, and a mean prediction within 5 points of the observed rate. Only
when it passes is the model refitted on every origin and today's chance published (1 to 99 %);
otherwise signals.json carries the gate and no employers. Career-board positions are shown beside
the chance, null where the employer has no board that answered within two days, and are not in the
model: there is no history of them yet.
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
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score

from bronze.job_assistant.ads import write_atomic  # noqa: E402
from helpers.core import db as warehouse_db  # noqa: E402
from helpers.core.config import ROOT  # noqa: E402

OUT = ROOT / "frontend/public/data/job-assistant"
DATABASE = Path(os.environ.get("PORTFOLIO_DB", ROOT / "warehouse/portfolio.duckdb"))
YEAR, HORIZON, LOOKBACK, STEP, STALE = 365, 60, 90, 14, 2
GATE = {"auc": 0.70, "calibration": 0.05}
FEATURES = ["ads_30", "ads_90", "days_since", "prior_year", "ted_180", "ted_365", "public", "links_90", "elsewhere_90"]


def grouped(rows) -> dict[str, list[str]]:
    out = defaultdict(list)
    for number, day in rows:
        out[number].append(str(day))
    return {k: sorted(v) for k, v in out.items()}


def star(db, today: date) -> dict:
    """What the model reads from the employer star."""
    start = today - timedelta(days=YEAR)
    q = lambda sql, *a: db.execute(sql, list(a)).fetchall()  # noqa: E731
    days = grouped(q("select organisation_number, published_date from gold.fct_org_job_ads "
                     "where organisation_number is not null and published_date >= ?", start))
    end, covered = q("select max(published_date) filter (where source = 'archive'), "
                     "min(first_seen_date) filter (where source = 'store') from gold.fct_org_job_ads")[0]
    years = defaultdict(dict)
    for number, year, ads in q("select organisation_number, year, ads from gold.fct_org_year_ads"):
        years[number][str(year)] = ads
    # A TED award counts from the notice's publication, the first day it was public.
    ted = grouped(q("select organisation_number, published_date from gold.fct_org_ted_awards"))
    # JobAd Links ads count from the first snapshot that held them, the day they could be known.
    links = grouped(q("select organisation_number, first_seen_date from gold.fct_org_link_ads "
                      "where organisation_number is not null and first_seen_date is not null"))
    elsewhere = grouped(q("select organisation_number, first_seen_date from gold.fct_org_link_ads "
                          "where organisation_number is not null and first_seen_date is not null "
                          "and not on_platsbanken"))
    # The career-board count is mart_organisation_current's, the same organisations.json shows.
    day = q("select max(career_board_day) from gold.mart_organisation_current")[0][0]
    boards = {}
    if day and (today - day).days <= STALE:
        boards = dict(q("select organisation_number, career_board_open from gold.mart_organisation_current "
                        "where career_board_open is not null"))
    return {"start": str(start), "days": days, "years": dict(years), "ted": ted, "links": links, "elsewhere": elsewhere,
            "gap": (str(end), str(covered)) if end and covered and end < covered else None,
            "ats_day": str(day) if boards else None, "boards": boards,
            # dim_organisation's name, the one organisations.json and the employer panel show.
            "names": dict(q("select organisation_number, name from gold.dim_organisation where name is not null"))}


def between(days: list[str], lo: date, hi: date) -> int:
    """Days in (lo, hi]."""
    return bisect_right(days, str(hi)) - bisect_right(days, str(lo))


def known_at(number: str, o: date, s: dict) -> bool:
    return (between(s["days"].get(number, []), date.fromisoformat(s["start"]) - timedelta(1), o) > 0
            or s["years"].get(number, {}).get(str(o.year - 1), 0) > 0
            or between(s["ted"].get(number, []), o - timedelta(365), o) > 0)


def describe(number: str, o: date, s: dict) -> list[float]:
    days, ted = s["days"].get(number, []), s["ted"].get(number, [])
    before = days[:bisect_right(days, str(o))]
    since = (o - date.fromisoformat(before[-1])).days if before else LOOKBACK + 30
    return [math.log1p(between(days, o - timedelta(30), o)), math.log1p(between(days, o - timedelta(LOOKBACK), o)),
            min(since, LOOKBACK + 30) / (LOOKBACK + 30), math.log1p(s["years"].get(number, {}).get(str(o.year - 1), 0)),
            math.log1p(between(ted, o - timedelta(180), o)), math.log1p(between(ted, o - timedelta(365), o)),
            float(number[0] == "2"),
            math.log1p(between(s.get("links", {}).get(number, []), o - timedelta(LOOKBACK), o)),
            math.log1p(between(s.get("elsewhere", {}).get(number, []), o - timedelta(LOOKBACK), o))]


def origins(start: str, today: date, gap) -> list[date]:
    o, out = date.fromisoformat(start) + timedelta(LOOKBACK), []
    while o + timedelta(HORIZON) <= today:
        lo, hi = str(o - timedelta(LOOKBACK)), str(o + timedelta(HORIZON))
        if not gap or hi <= gap[0] or lo >= gap[1]:
            out.append(o)
        o += timedelta(STEP)
    return out


def table(numbers, os_, s):
    X, y, at = [], [], []
    for o in os_:
        for n in numbers:
            if known_at(n, o, s):
                X.append(describe(n, o, s))
                y.append(int(between(s["days"].get(n, []), o, o + timedelta(HORIZON)) > 0))
                at.append(o)
    return np.array(X), np.array(y), np.array(at)


def gate(X, y, at, os_) -> dict:
    # The last third of the origins test; training keeps the origins whose outcome ends before them.
    test_from = os_[-max(1, len(os_) // 3)]
    last_train = max((o for o in os_ if o + timedelta(HORIZON) <= test_from), default=None)
    if last_train is None:
        return {"passed": False, "reason": f"{len(os_)} origins: too few for a test after the training outcomes"}
    train, test = at <= last_train, at >= test_from
    if len(set(y[train])) < 2 or len(set(y[test])) < 2:
        return {"passed": False, "reason": "one outcome only in training or test"}
    model = LogisticRegression(max_iter=1000).fit(X[train], y[train])
    p = model.predict_proba(X[test])[:, 1]
    found = {"auc": round(roc_auc_score(y[test], p), 3),
             "naive_auc": round(roc_auc_score(y[test], X[test][:, FEATURES.index("ads_90")]), 3),
             "brier": round(brier_score_loss(y[test], p), 4),
             "base_brier": round(brier_score_loss(y[test], np.full(len(p), y[train].mean())), 4),
             "calibration": round(float(p.mean() - y[test].mean()), 3),
             "train_rows": int(train.sum()), "test_rows": int(test.sum()), "test_rate": round(float(y[test].mean()), 3),
             "train_origins": [str(os_[0]), str(last_train)], "test_origins": [str(test_from), str(os_[-1])]}
    found["passed"] = bool(found["auc"] >= GATE["auc"] and found["auc"] >= found["naive_auc"]
                           and found["brier"] < found["base_brier"] and abs(found["calibration"]) <= GATE["calibration"])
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
    """known: employers.json's employers (names and open ads); only they are scored."""
    numbers = sorted(set(s["days"]) | set(s["ted"]) | set(s["years"]) | set(known))
    os_ = origins(s["start"], today, s["gap"])
    X, y, at = table(numbers, os_, s)
    result = gate(X, y, at, os_) if len(os_) and len(y) else {"passed": False, "reason": "no origin"}
    out = {"schema_version": 2, "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "origin": str(today), "horizon_days": HORIZON, "gate": result, "ats_day": s["ats_day"], "employers": {}}
    if not result["passed"]:
        return out
    model = LogisticRegression(max_iter=1000).fit(X, y)
    scored = sorted(known)
    if not scored:
        return out
    for n, p in zip(scored, model.predict_proba(np.array([describe(n, today, s) for n in scored]))[:, 1]):
        reasons, fresh = explain(n, today, s)
        open_count = known[n].get("open", 0)
        entry = {
            "name": s["names"].get(n, known[n]["name"]),
            "percent": min(99, max(1, int(round(p * 100)))),
            "open": open_count,
            "ats_open": s["boards"].get(n),
        }
        if reasons:
            entry["reasons"] = reasons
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
    print(f"signals.json: gate {'passed' if data['gate']['passed'] else 'failed'} {data['gate']}, "
          f"{len(data['employers'])} employers", flush=True)


if __name__ == "__main__":
    main()
