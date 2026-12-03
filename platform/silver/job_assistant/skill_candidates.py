"""Technologies the ads name that the skill vocabulary (helpers/job_skills.py) does not, for review.

    python platform/silver/job_assistant/skill_candidates.py [--store PATH] [--min-ads 10]

The candidate terms come from two public lists: JobTech Taxonomy's IT skill concepts (with their
alternative labels) and Stack Overflow's most used tags. Each term is counted as the number of ads
in the JobStream store whose headline and text name it as whole words. Terms the vocabulary already
matches are left out. The report goes to tmp/skills/candidates.tsv; adding a term to the vocabulary
is a reviewed edit of platform/seeds/technology_patterns.csv, never automatic.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from collections import Counter
from pathlib import Path

import requests
from bronze.job_assistant.ads import load_ads, store_dir
from helpers.job_skills import SKILLS

ROOT = Path(__file__).resolve().parents[3]
CACHE = ROOT / "tmp/skills"
TAXONOMY = "https://taxonomy.api.jobtechdev.se/v1/taxonomy/graphql"
TAGS = "https://api.stackexchange.com/2.3/tags"
# The taxonomy's skill headlines about software, data and networks.
IT_HEADLINES = {
    "Allmänna datakunskaper", "Applikationsplattformar", "Databaser", "Integrationsplattformar",
    "Kommunikationsprotokoll", "Nätverk", "Operativsystem", "Programmerings- och systemutvecklingsverktyg",
    "Datorspråk", "CMS, innehållshanteringssystem", "Ramverk", "Styr- och utvecklingsmodeller",
    "Routingprotokoll", "Spelmotorer",
}
TOKEN = re.compile(r"\.?[0-9a-zåäöé][0-9a-zåäöé+#.\-]*")
LONGEST = 3  # words in the longest term matched


def cached(name: str, fetch) -> list:
    path = CACHE / name
    if not path.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(fetch(), ensure_ascii=False), encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))


def taxonomy_terms() -> list[str]:
    query = ('{concepts(type:"skill-headline"){preferred_label '
             'narrower(type:"skill"){preferred_label alternative_labels}}}')
    tree = cached("taxonomy.json", lambda: requests.get(TAXONOMY, params={"query": query}, timeout=90)
                  .json()["data"]["concepts"])
    out = []
    for head in tree:
        if head["preferred_label"] not in IT_HEADLINES:
            continue
        for skill in head["narrower"]:
            for label in [skill["preferred_label"], *(skill.get("alternative_labels") or [])]:
                # "Oracle, databashanterare" names Oracle; "Hibernate, ramverk/Java, ramverk" names Hibernate.
                out.append(re.sub(r"\s*\(.*?\)", "", label.split(",")[0]).strip())
    return out


def tag_terms(pages: int = 30) -> list[str]:
    def fetch():
        tags = []
        for page in range(1, pages + 1):
            body = requests.get(TAGS, params={"order": "desc", "sort": "popular", "site": "stackoverflow",
                                              "pagesize": 100, "page": page}, timeout=30).json()
            tags += [t["name"] for t in body.get("items", [])]
            if not body.get("has_more"):
                break
            time.sleep(body.get("backoff", 0) + 0.2)
        return tags
    names = cached("stackoverflow.json", fetch)
    # "apache-kafka" is written "Kafka" as often; "snowflake-cloud-data-platform" as "Snowflake".
    short = [re.sub(r"^apache-|-(?:cloud-data-platform|framework|js)$", "", t) for t in names]
    return [t.replace("-", " ") for t in {*names, *short}]


def tokens(text: str) -> list[str]:
    return [t.rstrip(".-") for t in TOKEN.findall(text.casefold())]


def grams(text: str) -> set[str]:
    words = tokens(text)
    return {" ".join(words[i:i + n]) for n in range(1, LONGEST + 1) for i in range(len(words) - n + 1)}


def known(term: str) -> bool:
    return any(re.fullmatch(pattern, term, re.IGNORECASE) for _, pattern in SKILLS.values())


def candidates(ads: list[dict], terms: dict[str, str], min_ads: int) -> list[tuple[str, int, str]]:
    keys = {" ".join(tokens(t)): source for t, source in terms.items()}
    keys = {k: s for k, s in keys.items() if k and len(k) > 1 and k.count(" ") < LONGEST and not known(k)}
    counts = Counter()
    for ad in ads:
        counts.update(keys.keys() & grams(f"{ad.get('headline') or ''}\n{ad.get('description') or ''}"))
    return sorted(((k, n, keys[k]) for k, n in counts.items() if n >= min_ads), key=lambda x: (-x[1], x[0]))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", type=Path, default=store_dir() / "ads.json")
    ap.add_argument("--min-ads", type=int, default=10)
    args = ap.parse_args()
    ads = list(load_ads(args.store).values())
    terms = {t: "stackoverflow" for t in tag_terms()} | {t: "taxonomy" for t in taxonomy_terms()}
    rows = candidates(ads, terms, args.min_ads)
    out = CACHE / "candidates.tsv"
    out.write_text("term\tads\tsource\n" + "".join(f"{t}\t{n}\t{s}\n" for t, n, s in rows), encoding="utf-8")
    print(f"{len(ads)} ads, {len(terms)} terms, {len(rows)} candidates with >= {args.min_ads} ads: {out}")


def _check() -> None:
    ads = [{"headline": "Data Engineer", "description": "Snowflake, Apache Kafka och Python."},
           {"headline": "Utvecklare", "description": "Vi använder snowflake."}]
    got = {t: n for t, n, _ in candidates(ads, {"Snowflake": "t", "Apache Kafka": "t", "Python": "t"}, 1)}
    assert got == {"snowflake": 2, "apache kafka": 1}, got  # Python is in the vocabulary already


if __name__ == "__main__":
    _check()
    main()
