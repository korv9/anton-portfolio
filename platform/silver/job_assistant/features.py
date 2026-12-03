"""The feature catalogue and the employer facts, from the Data/IT ads of the last 365 days: JobTech's
archives (history.py) and the JobStream store (ads.py), for the feature filter and the company panel.

    python platform/silver/job_assistant/features.py           # writes features.json and employers.json
    python platform/silver/job_assistant/features.py --check <root>

The archives' description.text leaves out an ad's bulleted lists, where requirements and tools
mostly stand: of the 752 ads in both sources on 2026-12-01 the archive text named Python in 106,
the store's in 173. So archive and store texts are never compared with each other:
- share, open and roles (the importance of a feature) come from the store's ads, which carry the
  whole text;
- the trend compares the archives' first three full months in the window with their last three,
  the same text on both sides (`trend`);
- counts that need no text (ads per month, roles from the title, places) use both sources.
features.json also gives the features of every ad on the board, so the board filters on one.
employers.json: per legal entity (organisation number; a person's number is never published) its
name, sector from the number's group digit, ads per month, open ads, roles, top features (store
ads), municipalities and the median days its removed ads stayed up. No workplace or address.
An ad in both sources counts once, as the store has it, and only store ads can be open.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

from bronze.job_assistant.ads import duplicates, load_ads, store_dir, write_atomic  # noqa: E402
from bronze.job_assistant import history  # noqa: E402
from helpers.job_content import instant  # noqa: E402
from helpers.job_roles import facts, role  # noqa: E402
from helpers.job_skills import SKILLS, find_skills  # noqa: E402

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "frontend/public/data/job-assistant"
YEAR = 365  # days in the window
MIN_MONTH = 500  # archive ads in a month for it to count as full in the trend
# The group digit of a Swedish organisation number (Skatteverket SKV 709).
SECTORS = {"2": "public", "5": "company", "7": "cooperative", "8": "nonprofit", "9": "partnership",
           "6": "partnership", "3": "foreign"}


def marks(ads: list[dict], names: dict[str, set], roles: dict[str, str]) -> dict[str, list]:
    """Per feature the role families whose ads name it clearly more often than the other ads."""
    by_role = Counter(roles[a["id"]] for a in ads)
    out = defaultdict(list)
    for feature in {f for fs in names.values() for f in fs}:
        has = Counter(roles[a["id"]] for a in ads if feature in names[a["id"]])
        total = sum(has.values())
        for r, n in by_role.items():
            if r == "other":
                continue
            a, b = has[r] + .5, n - has[r] + .5
            c, d = total - has[r] + .5, len(ads) - n - (total - has[r]) + .5
            z = math.log(a * d / (b * c)) / math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
            if z >= 2:
                out[feature].append([r, round(z, 1)])
    return {f: sorted(v, key=lambda x: -x[1])[:3] for f, v in out.items()}


def full_months(rows: list[dict], start: str) -> list[str]:
    """The months with at least MIN_MONTH ads, from the first that begins in the window."""
    per = Counter(history.day(r)[:7] for r in rows)
    return sorted(m for m, n in per.items() if n >= MIN_MONTH and f"{m}-01" >= start[:8] + "01")


def build(store: dict, board_ids: set, now: datetime, archived: dict | None = None) -> tuple[dict, dict]:
    """board_ids: the ads of the ads.json export.py wrote, whose features the board gets.
    archived: history.load's rows, tagged with `features` and `role`; the store's row wins."""
    archived = archived or {}
    today = now.date()
    start = str(today - timedelta(days=YEAR))
    merged = {k: dict(v) for k, v in {**archived, **store}.items()}
    duplicates(merged)
    window = [r for r in merged.values() if history.day(r) >= start]
    live = {r["id"] for r in window if r["id"] in store}
    names = {r["id"]: (set(r["features"]) if r["id"] not in live else
                       {s for s, _ in find_skills(f"{r['headline']}\n{r.get('description') or ''}")}) for r in window}
    ads = [r for r in window if not r.get("duplicate_of")]
    roles = {r["id"]: r["role"] if r["id"] not in live else role(r["headline"], r.get("description") or "")[0]
             for r in ads}
    full = [r for r in ads if r["id"] in live]
    old = [r for r in ads if r["id"] not in live]
    months = full_months(old, start)
    early = [r for r in old if history.day(r)[:7] in months[:3]] if len(months) >= 6 else []
    late = [r for r in old if history.day(r)[:7] in months[-3:]] if len(months) >= 6 else []
    count = lambda rows, f: sum(f in names[r["id"]] for r in rows)  # noqa: E731
    share = lambda rows, f: round(count(rows, f) / len(rows), 4) if rows else None  # noqa: E731
    open_ads = [r for r in full if not r.get("removed_at")]
    marked = marks(full, names, roles)
    catalogue = [{
        "name": f, "kind": SKILLS[f][0], "ads": count(full, f), "share": share(full, f), "open": count(open_ads, f),
        "share_before": share(early, f), "share_recent": share(late, f), "roles": marked.get(f, []),
    } for f in sorted({f for r in ads for f in names[r["id"]]})]
    catalogue.sort(key=lambda x: (-x["ads"], -(x["share_recent"] or 0), x["name"]))
    index = {c["name"]: i for i, c in enumerate(catalogue)}
    board = {r["id"]: sorted(index[f] for f in names[r["id"]] if f in index) for r in window if r["id"] in board_ids}
    stamp = now.isoformat(timespec="seconds")
    covered = min(r["first_seen"] for r in store.values())[:10]
    archive_end = max((history.day(r) for r in old), default=None)
    features = {
        "schema_version": 1, "generated_at": stamp,
        "window": {"from": start, "to": str(today), "ads": len(ads), "store_ads": len(full),
                   "store_from": min((history.day(r) for r in full), default=None), "archived_ads": len(old),
                   "archives_until": archive_end,
                   "gap": [archive_end, covered] if archive_end and archive_end < covered else None},
        "trend": {"before": months[:3], "recent": months[-3:], "before_ads": len(early), "recent_ads": len(late)}
                 if early else None,
        "method": ("A feature is a skill of the job assistant's vocabulary named in an ad's headline or text, each "
                   "ad counted once. share, open and roles: the store's ads, which carry the whole text. "
                   "share_before against share_recent: JobTech's archives, their first three full months in the "
                   "window against their last three (trend); the archives leave out an ad's bulleted lists, so "
                   "their shares are lower than the store's and only compared with each other. roles: role "
                   "families whose ads name it more often than the other ads, a log odds ratio with z of at "
                   "least 2. Between the last archive and the store's first run (gap) only the ads still open "
                   "at that run exist."),
        "features": catalogue, "ads": {k: v for k, v in board.items() if v},
        # Per board ad its role, full remote work and seniority (helpers/job_roles.py), for the filters.
        "facts": {r["id"]: f for r in window if r["id"] in board_ids
                  and (f := facts(r["headline"], r.get("description") or "", r.get("workplace_model")))},
    }
    kinds = published_kinds()
    features["intermediaries"] = sorted(n for n, k in kinds.items() if k == "intermediary")
    found = employers(ads, names, roles, today, stamp, live, kinds, companies())
    add_hiring(found, history.employer_years(), [r for r in ads if r["id"] in live], archive_end, today)
    if (store_dir() / "varsel.json").exists():
        # Notices of redundancy per SNI 2025 section and month (varsel.py): the industry's, never one
        # employer's; the panel reads them by the employer's section.
        found["varsel"] = {k: v for k, v in json.loads((store_dir() / "varsel.json").read_text(encoding="utf-8")).items()
                           if k in ("url", "months", "sections", "unit")}
    return features, found


def add_hiring(found: dict, counted: dict, store_ads: list[dict], archive_end: str | None, today) -> None:
    """Each employer's Data/IT ads per publication year from history.FIRST_YEAR: the archives' counts
    (history.employer_years) and, after the last archive, the store's ads. The current year is partial."""
    after = Counter((history.legal(r.get("organisation_number")), history.day(r)[:4]) for r in store_ads
                    if not archive_end or history.day(r) > archive_end)
    years = [str(y) for y in range(history.FIRST_YEAR, today.year + 1)]
    for number, e in found["employers"].items():
        per = counted.get(number, {})
        e["hiring"] = [[y, per.get(y, 0) + after[(number, y)]] for y in years]
    found["hiring"] = {"years": years, "partial": str(today.year), "archives_until": archive_end,
                       "method": ("Data/IT ads per publication year: JobTech's archives counted per organisation "
                                  "number, each ad once, and after the last archive the store's ads. Ads posted, "
                                  "not people hired; the current year is not complete.")}


def companies() -> dict[str, dict]:
    """Per organisation number, what is fetched: SNI industry and its section (register.py, SCB's
    register), the annual reports' years (annual_reports.py, Bolagsverket's bulk files), and where the
    API was used (companies.py) its answers, which then take precedence."""
    read = lambda name: json.loads((store_dir() / name).read_text(encoding="utf-8"))  # noqa: E731
    out: dict[str, dict] = {}
    if (store_dir() / "register.json").exists():
        for n, c in read("register.json")["companies"].items():
            out[n] = {"sni": c.get("sni", []), "section": c.get("section")}
    if (store_dir() / "annual_reports.json").exists():
        for n, periods in read("annual_reports.json")["companies"].items():
            out.setdefault(n, {})["years"] = [{"year_end": end, **{k: v for k, v in f.items() if k != "file"}}
                                              for end, f in sorted(periods.items())]
    if (store_dir() / "companies.json").exists():
        from bronze.job_assistant import companies as api
        for n, c in read("companies.json")["companies"].items():
            entry = out.setdefault(n, {})
            entry.update({k: v for k, v in {"sni": c.get("sni"), "years": api.years(c)}.items() if v})
    return out


def published_kinds() -> dict[str, str]:
    """Employer kinds of industry.py's classes that passed its gate (raw/job_assistant/industry.json)."""
    path = store_dir() / "industry.json"
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {n: v["industry"] for n, v in data["employers"].items() if v.get("industry") in data.get("published", [])}


def passed(ad: dict, today) -> bool:
    """The application deadline, a Stockholm local time, passed before today began."""
    deadline = instant(ad.get("application_deadline"), deadline=True)
    return deadline is not None and deadline.astimezone(ZoneInfo("Europe/Stockholm")).date() < today


def employers(ads: list[dict], names: dict, roles: dict, today, stamp: str, live: set, kinds: dict,
              register: dict | None = None) -> dict:
    # The months the window covers, at most twelve: a month before it would read as no ads.
    first = min(history.day(r) for r in ads)[:7]
    months = [m for m in (f"{(today.year * 12 + today.month - 1 - i) // 12}-{(today.month - 1 - i) % 12 + 1:02d}"
                          for i in range(11, -1, -1)) if m >= first]
    groups = defaultdict(list)
    for r in ads:
        number = history.legal(r.get("organisation_number"))
        if number:
            groups[number].append(r)
    out = {}
    for number, rows in groups.items():
        per_month = Counter(history.day(r)[:7] for r in rows)
        stayed = [(datetime.fromisoformat(r["removed_at"][:10]) - datetime.fromisoformat(history.day(r))).days
                  for r in rows if r.get("removed_at")]
        out[number] = {
            "name": Counter(r["employer"] for r in rows).most_common(1)[0][0],
            "sector": SECTORS.get(number[0], "other"),
            "intermediary": kinds.get(number) == "intermediary",
            # Open by the board's rule (int_job_ads_all is_open): not removed, deadline not passed.
            "ads": len(rows), "open": sum(1 for r in rows if r["id"] in live and not r.get("removed_at")
                                          and not passed(r, today)),
            "first": min(history.day(r) for r in rows), "last": max(history.day(r) for r in rows),
            "months": [per_month[m] for m in months],
            "roles": Counter(roles[r["id"]] for r in rows if roles[r["id"]] != "other").most_common(4),
            "features": Counter(f for r in rows if r["id"] in live for f in names[r["id"]]).most_common(8),
            "municipalities": Counter(r["municipality"] for r in rows if r.get("municipality")).most_common(4),
            "median_days_up": median(stayed) if len(stayed) >= 3 else None,
            # From Bolagsverket (companies.py): SNI industry and the annual reports' years; absent
            # until fetched, and for an employer without a digital annual report.
            **{k: v for k, v in (register or {}).get(number, {}).items() if v},
        }
    return {"schema_version": 1, "generated_at": stamp, "months": months,
            "method": ("Facts from each employer's own Data/IT ads in the window, each ad once. sector: the group "
                       "digit of the organisation number (2 public, 5 limited company, 7 cooperative, 8 non-profit "
                       "or foundation, 6 and 9 partnership, 3 foreign). intermediary: a consultancy or staffing firm by "
                       "industry.py, a class that passed its gate. sni, form and years (net turnover, the year's result "
                       "and average employees per financial year): Bolagsverket's register and digital annual "
                       "reports, absent until fetched. median_days_up: publication to removal "
                       "over at least three removed ads. features: the store's ads only (the archives leave out bulleted "
                       "lists). Sole traders, whose number is a personal identity "
                       "number, are left out."),
            "employers": out}


def problems(features: dict, employers: dict, ads: dict) -> list[str]:
    out = []
    if not features.get("features"):
        out.append("features.json: no features")
    if len(features.get("features", [])) and max(i for v in features["ads"].values() for i in v) >= len(features["features"]):
        out.append("features.json: an ad points past the catalogue")
    ids = {a["id"] for a in ads.get("ads", [])}
    if ids and not set(features.get("ads", {})) <= ids:
        out.append("features.json: features for an ad the board does not hold")
    for number in employers.get("employers", {}):
        if history.legal(number) != number:
            out.append(f"employers.json: {number[:2]}…: not a legal entity's organisation number")
            break
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", type=Path, help="delivery root to check instead of writing")
    args = ap.parse_args()
    folder = (args.check / "job-assistant") if args.check else OUT
    read = lambda n: json.loads((folder / n).read_text(encoding="utf-8"))  # noqa: E731
    if args.check:
        found = problems(read("features.json"), read("employers.json"), read("ads.json"))
        print("\n".join(found) or "job-assistant features: valid")
        sys.exit(1 if found else 0)
    board = read("ads.json")
    now = datetime.now(timezone.utc)
    archived = history.load(str(now.date() - timedelta(days=YEAR)))
    features, found_employers = build(load_ads(store_dir() / "ads.json"), {a["id"] for a in board["ads"]}, now,
                                      archived)
    found = problems(features, found_employers, board)
    if found:
        sys.exit("\n".join(found))
    write_atomic(OUT / "features.json", features)
    write_atomic(OUT / "employers.json", found_employers)
    print(f"{OUT}: {len(features['features'])} features over {features['window']['ads']} ads "
          f"({features['window']['store_ads']} with whole text), {len(found_employers['employers'])} employers")


if __name__ == "__main__":
    main()
