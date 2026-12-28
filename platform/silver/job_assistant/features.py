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
Employer aggregation lives in silver/job_assistant/employers.py.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from bronze.job_assistant import history  # noqa: E402
from bronze.job_assistant.ads import duplicates, load_ads, store_dir, write_atomic  # noqa: E402
from helpers import early_career  # noqa: E402
from helpers.job_content import redact, required_languages, requirements, requires_clearance, team_building_signal, work_mode  # noqa: E402
from helpers.job_roles import facts, role, with_ai  # noqa: E402
from helpers.job_skills import SKILLS, find_skills  # noqa: E402
from silver.job_assistant.seniority import load_cached as load_ai_seniority  # noqa: E402
from silver.job_assistant.employers import (  # noqa: E402
    SECTORS,
    add_hiring,
    build_employers as employers,
    companies,
    passed,
    published_kinds,
    varsel_payload,
)

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "frontend/public/data/job-assistant"
YEAR = 365  # days in the window
MIN_MONTH = 500  # archive ads in a month for it to count as full in the trend

__all__ = [
    "SECTORS",
    "ad_facts",
    "add_hiring",
    "build",
    "companies",
    "employers",
    "full_months",
    "marks",
    "passed",
    "problems",
    "published_kinds",
]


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
            a, b = has[r] + 0.5, n - has[r] + 0.5
            c, d = total - has[r] + 0.5, len(ads) - n - (total - has[r]) + 0.5
            z = math.log(a * d / (b * c)) / math.sqrt(1 / a + 1 / b + 1 / c + 1 / d)
            if z >= 2:
                out[feature].append([r, round(z, 1)])
    return {f: sorted(v, key=lambda x: -x[1])[:3] for f, v in out.items()}


def full_months(rows: list[dict], start: str) -> list[str]:
    """The months with at least MIN_MONTH ads, from the first that begins in the window."""
    per = Counter(history.day(r)[:7] for r in rows)
    return sorted(m for m, n in per.items() if n >= MIN_MONTH and f"{m}-01" >= start[:8] + "01")


def ad_facts(row: dict, skill_names: set[str], ai_entry: dict | None = None) -> dict:
    """Compact per-ad facts for features.json, omitting false and empty values."""
    headline = row.get("headline") or ""
    description = row.get("description") or ""
    text = f"{headline}\n{description}" if headline else description
    out = facts(headline, description, row.get("workplace_model"))
    out = with_ai(out, ai_entry)
    if ai_entry:
        ai_role = ai_entry.get("role")
        if "role" not in out and isinstance(ai_role, str) and ai_role:
            out["role"] = ai_role
    mode = work_mode(text, row.get("workplace_model"))
    if mode:
        out["work_mode"] = mode
        if mode == "hybrid":
            out.pop("remote", None)
        elif mode == "remote":
            out["remote"] = True
    if requires_clearance(text):
        out["clearance"] = True
    if langs := required_languages(text):
        out["languages"] = langs
    if (
        (not row.get("content_hash") or row.get("names_checked") == row.get("content_hash"))
        and (signal_quote := team_building_signal(description))
    ):
        out["team_signal"] = signal_quote
    if skill_names or row.get("must_have") or row.get("nice_to_have"):
        subset = {s: SKILLS[s] for s in skill_names if s in SKILLS}
        reqs = requirements(description, row, skills=subset)["requirements"]
        req = sorted({x["label"] for x in reqs if x["strength"] == "required"} & skill_names)
        pref = sorted(({x["label"] for x in reqs if x["strength"] == "preferred"} & skill_names) - set(req))
        if req:
            out["required"] = req
        if pref:
            out["preferred"] = pref
    if out.get("experience_level") != "junior":
        if ec := early_career.compact_public_summary(headline, description, existing_facts=out):
            out["early_career"] = ec
    return {k: v for k, v in out.items() if v is not None and v is not False and v != [] and v != ""}


def build(store: dict, board_ids: set, now: datetime, archived: dict | None = None) -> tuple[dict, dict]:
    """board_ids: the ads of the ads.json export.py wrote, whose features the board gets.
    archived: history.load's rows, tagged with `features` and `role`; the store's row wins.
    """
    archived = archived or {}
    today = now.date()
    start = str(today - timedelta(days=YEAR))
    merged = {k: dict(v) for k, v in {**archived, **store}.items()}
    duplicates(merged)
    window = [r for r in merged.values() if history.day(r) >= start]
    live = {r["id"] for r in window if r["id"] in store}
    names = {
        r["id"]: (
            set(r["features"])
            if r["id"] not in live
            else {s for s, _ in find_skills(f"{r['headline']}\n{r.get('description') or ''}")}
        )
        for r in window
    }
    ads = [r for r in window if not r.get("duplicate_of")]
    roles = {
        r["id"]: r["role"] if r["id"] not in live else role(r["headline"], r.get("description") or "")[0]
        for r in ads
    }
    full = [r for r in ads if r["id"] in live]
    old = [r for r in ads if r["id"] not in live]
    months = full_months(old, start)
    early = [r for r in old if history.day(r)[:7] in months[:3]] if len(months) >= 6 else []
    late = [r for r in old if history.day(r)[:7] in months[-3:]] if len(months) >= 6 else []
    count = lambda rows, f: sum(f in names[r["id"]] for r in rows)  # noqa: E731
    share = lambda rows, f: round(count(rows, f) / len(rows), 4) if rows else None  # noqa: E731
    open_ads = [r for r in full if not r.get("removed_at")]
    marked = marks(full, names, roles)
    catalogue = [
        {
            "name": f,
            "kind": SKILLS[f][0],
            "ads": count(full, f),
            "share": share(full, f),
            "open": count(open_ads, f),
            "share_before": share(early, f),
            "share_recent": share(late, f),
            "roles": marked.get(f, []),
        }
        for f in sorted({f for r in ads for f in names[r["id"]]})
    ]
    catalogue.sort(key=lambda x: (-x["ads"], -(x["share_recent"] or 0), x["name"]))
    index = {c["name"]: i for i, c in enumerate(catalogue)}
    board = {
        r["id"]: sorted(index[f] for f in names[r["id"]] if f in index)
        for r in window
        if r["id"] in board_ids
    }
    stamp = now.isoformat(timespec="seconds")
    covered_dates = [r["first_seen"][:10] for r in store.values() if r.get("first_seen")]
    covered = min(covered_dates) if covered_dates else str(today)
    archive_end = max((history.day(r) for r in old), default=None)
    ai_seniority = load_ai_seniority()
    features = {
        "schema_version": 1,
        "generated_at": stamp,
        "window": {
            "from": start,
            "to": str(today),
            "ads": len(ads),
            "store_ads": len(full),
            "store_from": min((history.day(r) for r in full), default=None),
            "archived_ads": len(old),
            "archives_until": archive_end,
            "gap": [archive_end, covered] if archive_end and archive_end < covered else None,
        },
        "trend": (
            {"before": months[:3], "recent": months[-3:], "before_ads": len(early), "recent_ads": len(late)}
            if early
            else None
        ),
        "method": (
            "A feature is a skill of the job assistant's vocabulary named in an ad's headline or text, each "
            "ad counted once. share, open and roles: the store's ads, which carry the whole text. "
            "share_before against share_recent: JobTech's archives, their first three full months in the "
            "window against their last three (trend); the archives leave out an ad's bulleted lists, so "
            "their shares are lower than the store's and only compared with each other. roles: role "
            "families whose ads name it more often than the other ads, a log odds ratio with z of at "
            "least 2. Between the last archive and the store's first run (gap) only the ads still open "
            "at that run exist."
        ),
        "features": catalogue,
        "ads": {k: v for k, v in board.items() if v},
        "facts": {
            r["id"]: f
            for r in window
            if r["id"] in board_ids and (f := ad_facts(r, names[r["id"]], ai_seniority.get(r["id"])))
        },
    }
    kinds = published_kinds()
    features["intermediaries"] = sorted(n for n, k in kinds.items() if k == "intermediary")
    found = employers(ads, names, roles, now, stamp, live, kinds, companies())
    add_hiring(found, history.employer_years(), [r for r in ads if r["id"] in live], archive_end, today)
    if varsel := varsel_payload():
        found["varsel"] = varsel
    return features, found


def _fact_problems(features: dict) -> list[str]:
    catalogue_names = [f["name"] for f in features.get("features", [])]
    ad_skills = {
        ad_id: {catalogue_names[i] for i in idxs if 0 <= i < len(catalogue_names)}
        for ad_id, idxs in (features.get("ads") or {}).items()
    }
    for ad_id, fact in (features.get("facts") or {}).items():
        if not isinstance(fact, dict):
            return [f"features.json: fact for {ad_id} is not an object"]
        if "work_mode" in fact and fact["work_mode"] not in ("remote", "hybrid", "onsite"):
            return [f"features.json: invalid work_mode for {ad_id}"]
        if "clearance" in fact and not isinstance(fact["clearance"], bool):
            return [f"features.json: invalid clearance for {ad_id}"]
        if "languages" in fact and (
            not isinstance(fact["languages"], list)
            or not all(isinstance(lang, str) and len(lang) >= 2 for lang in fact["languages"])
        ):
            return [f"features.json: invalid languages for {ad_id}"]
        if "team_signal" in fact:
            sig = fact["team_signal"]
            if not isinstance(sig, str) or not sig.strip():
                return [f"features.json: invalid team_signal for {ad_id}"]
            if redact(sig)[1]:
                return [f"features.json: PII leaked in team_signal for {ad_id}"]
        if "early_career" in fact:
            ec = fact["early_career"]
            if (
                not isinstance(ec, dict)
                or ec.get("assessment") not in ("explicitly_accessible", "likely_accessible")
                or not isinstance(ec.get("signals"), list)
                or not ec["signals"]
                or not isinstance(ec.get("quote"), str)
                or not ec["quote"].strip()
            ):
                return [f"features.json: invalid early_career for {ad_id}"]
            if redact(ec["quote"])[1]:
                return [f"features.json: PII leaked in early_career.quote for {ad_id}"]
        skills_for_ad = ad_skills.get(ad_id, set())
        for key in ("required", "preferred"):
            if key in fact:
                vals = fact[key]
                if not isinstance(vals, list) or not all(isinstance(s, str) for s in vals):
                    return [f"features.json: invalid {key} list for {ad_id}"]
                if not set(vals) <= skills_for_ad:
                    return [f"features.json: {key} skill for {ad_id} not in ad skills"]
        if set(fact.get("required") or ()) & set(fact.get("preferred") or ()):
            return [f"features.json: overlapping required and preferred skills for {ad_id}"]
    return []


def problems(features: dict, employers_data: dict, ads: dict) -> list[str]:
    out = []
    if not features.get("features"):
        out.append("features.json: no features")
    max_idx = max((i for v in features.get("ads", {}).values() for i in v), default=-1)
    if len(features.get("features", [])) and max_idx >= len(features["features"]):
        out.append("features.json: an ad points past the catalogue")
    ids = {a["id"] for a in ads.get("ads", [])}
    if ids and not set(features.get("ads", {})) <= ids:
        out.append("features.json: features for an ad the board does not hold")
    if (ids or (features.get("window") or {}).get("ads")) and not employers_data.get("employers"):
        out.append("employers.json: no employers")
    out.extend(_fact_problems(features))
    for number in employers_data.get("employers", {}):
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
    features, found_employers = build(
        load_ads(store_dir() / "ads.json"), {a["id"] for a in board["ads"]}, now, archived
    )
    found = problems(features, found_employers, board)
    if found:
        sys.exit("\n".join(found))
    write_atomic(OUT / "features.json", features)
    write_atomic(OUT / "employers.json", found_employers)
    print(
        f"{OUT}: {len(features['features'])} features over {features['window']['ads']} ads "
        f"({features['window']['store_ads']} with whole text), {len(found_employers['employers'])} employers"
    )


if __name__ == "__main__":
    main()
