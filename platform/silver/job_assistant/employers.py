"""Employer aggregation and enrichment for the job assistant's company panel (employers.json).

Extracted from features.py so ad feature extraction and employer dossier aggregation stay modular
and independently testable. Uses the same Stockholm-time deadline rule as int_job_assistant_ads.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from statistics import median
from zoneinfo import ZoneInfo

from bronze.job_assistant import history
from bronze.job_assistant.ads import store_dir
from helpers.job_content import instant
from helpers.storage import ingest_run

STOCKHOLM = ZoneInfo("Europe/Stockholm")
# The group digit of a Swedish organisation number (Skatteverket SKV 709).
SECTORS = {
    "2": "public",
    "5": "company",
    "7": "cooperative",
    "8": "nonprofit",
    "9": "partnership",
    "6": "partnership",
    "3": "foreign",
}


def companies() -> dict[str, dict]:
    """Per organisation number: SCB SNI industry (register.py), Bolagsverket bulk annual reports
    (annual_reports.py), and Bolagsverket API answers (companies.py, taking precedence when present).
    """
    out: dict[str, dict] = {}
    reg = ingest_run.read_status(store_dir() / "register.json").get("companies") or {}
    for n, c in reg.items():
        out[n] = {"sni": c.get("sni", []), "section": c.get("section")}
    rep = ingest_run.read_status(store_dir() / "annual_reports.json").get("companies") or {}
    for n, periods in rep.items():
        out.setdefault(n, {})["years"] = [
            {"year_end": end, **{k: v for k, v in f.items() if k != "file"}}
            for end, f in sorted(periods.items())
        ]
    api_data = ingest_run.read_status(store_dir() / "companies.json").get("companies") or {}
    if api_data:
        from bronze.job_assistant import companies as api
        for n, c in api_data.items():
            entry = out.setdefault(n, {})
            entry.update({k: v for k, v in {"sni": c.get("sni"), "years": api.years(c)}.items() if v})
    return out


def published_kinds() -> dict[str, str]:
    """Employer kinds of industry.py's classes that passed its gate (raw/job_assistant/industry.json)."""
    data = ingest_run.read_status(store_dir() / "industry.json")
    published = set(data.get("published") or [])
    return {
        n: v["industry"]
        for n, v in (data.get("employers") or {}).items()
        if isinstance(v, dict) and v.get("industry") in published
    }


def varsel_payload() -> dict | None:
    """Industry redundancy notices per SNI 2025 section and month (varsel.py), if available."""
    data = ingest_run.read_status(store_dir() / "varsel.json")
    if not data:
        return None
    return {k: v for k, v in data.items() if k in ("url", "months", "sections", "unit")}


def passed(ad: dict, now: datetime) -> bool:
    """True when the application deadline (Stockholm local time) has passed at `now`."""
    deadline = instant(ad.get("application_deadline"), deadline=True)
    if deadline is None:
        return False
    return deadline.astimezone(STOCKHOLM) < now.astimezone(STOCKHOLM)


def add_hiring(found: dict, counted: dict, store_ads: list[dict], archive_end: str | None, today) -> None:
    """Each employer's Data/IT ads per publication year from history.FIRST_YEAR: the archives' counts
    (history.employer_years) and, after the last archive, the store's ads. The current year is partial.
    """
    after = Counter(
        (history.legal(r.get("organisation_number")), history.day(r)[:4])
        for r in store_ads
        if not archive_end or history.day(r) > archive_end
    )
    years = [str(y) for y in range(history.FIRST_YEAR, today.year + 1)]
    for number, e in found["employers"].items():
        per = counted.get(number, {})
        e["hiring"] = [[y, per.get(y, 0) + after[(number, y)]] for y in years]
    found["hiring"] = {
        "years": years,
        "partial": str(today.year),
        "archives_until": archive_end,
        "method": (
            "Data/IT ads per publication year: JobTech's archives counted per organisation "
            "number, each ad once, and after the last archive the store's ads. Ads posted, "
            "not people hired; the current year is not complete."
        ),
    }


def build_employers(
    ads: list[dict],
    names: dict,
    roles: dict,
    now: datetime,
    stamp: str,
    live: set,
    kinds: dict,
    register: dict | None = None,
) -> dict:
    """Aggregate per-employer facts for employers.json (legal entities only)."""
    today = now.date()
    first = min((history.day(r) for r in ads), default=str(today))[:7]
    months = [
        m
        for m in (
            f"{(today.year * 12 + today.month - 1 - i) // 12}-{(today.month - 1 - i) % 12 + 1:02d}"
            for i in range(11, -1, -1)
        )
        if m >= first
    ]
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in ads:
        number = history.legal(r.get("organisation_number"))
        if number:
            groups[number].append(r)
    out = {}
    for number, rows in groups.items():
        per_month = Counter(history.day(r)[:7] for r in rows)
        stayed = [
            (datetime.fromisoformat(r["removed_at"][:10]) - datetime.fromisoformat(history.day(r))).days
            for r in rows
            if r.get("removed_at")
        ]
        employer_names = Counter(r["employer"] for r in rows if r.get("employer"))
        out[number] = {
            "name": employer_names.most_common(1)[0][0] if employer_names else "",
            "sector": SECTORS.get(number[0], "other"),
            "intermediary": kinds.get(number) == "intermediary",
            "ads": len(rows),
            "open": sum(
                1 for r in rows if r["id"] in live and not r.get("removed_at") and not passed(r, now)
            ),
            "first": min(history.day(r) for r in rows),
            "last": max(history.day(r) for r in rows),
            "months": [per_month[m] for m in months],
            "roles": Counter(roles[r["id"]] for r in rows if roles[r["id"]] != "other").most_common(4),
            "features": Counter(f for r in rows if r["id"] in live for f in names[r["id"]]).most_common(8),
            "municipalities": Counter(r["municipality"] for r in rows if r.get("municipality")).most_common(4),
            "median_days_up": median(stayed) if len(stayed) >= 3 else None,
            **{k: v for k, v in (register or {}).get(number, {}).items() if v},
        }
    return {
        "schema_version": 1,
        "generated_at": stamp,
        "months": months,
        "method": (
            "Facts from each employer's own Data/IT ads in the window, each ad once. sector: the group "
            "digit of the organisation number (2 public, 5 limited company, 7 cooperative, 8 non-profit "
            "or foundation, 6 and 9 partnership, 3 foreign). intermediary: a consultancy or staffing firm by "
            "industry.py, a class that passed its gate. sni, form and years (net turnover, the year's result "
            "and average employees per financial year): Bolagsverket's register and digital annual "
            "reports, absent until fetched. median_days_up: publication to removal "
            "over at least three removed ads. features: the store's ads only (the archives leave out bulleted "
            "lists). Sole traders, whose number is a personal identity "
            "number, are left out."
        ),
        "employers": out,
    }
