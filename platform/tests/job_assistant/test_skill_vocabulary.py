"""The one technology vocabulary (platform/seeds/technology_patterns.csv) reads the same in the board's
search (helpers.job_skills.find_skills, Python re) and in the trends (bridge_job_skills, DuckDB RE2 on
lower-cased text). Ambiguous names are tried on wording from real ads: R is not R&D, Go is not go-live,
Excel is not "to excel", Spark is not PySpark."""
from __future__ import annotations

import csv
from pathlib import Path

import duckdb
import pytest

from helpers.job_skills import SKILLS, find_skills

SEED = Path(__file__).resolve().parents[2] / "seeds/technology_patterns.csv"

# (text from an ad, skill, whether it names the skill)
CASES = [
    ("Experience with Python, R or similar analytical tools.", "R", True),
    ("goda kodkunskaper i Stata, R eller Python", "R", True),
    ("RStudio och Shiny", "R", True),
    ("Our dynamic Pro Robotics R&D team", "R", False),
    ("Teknisk projektledare inom R&D", "R", False),
    ("SW Developer - Python/Go/AWS", "Go", True),
    ("microservices using Java, Go, or Kotlin", "Go", True),
    ("Erfarenhet av Golang", "Go", True),
    ("Ansvara för go-live och go to market", "Go", False),
    ("ms project, primavera, and Excel", "Excel", True),
    ("konvertera Excel-makron och VBA-skript", "Excel", True),
    ("To excel in this position, you will need", "Excel", False),
    ("Python, SQL och Apache Spark", "Spark", True),
    ("Databricks med PySpark", "Spark", False),
    ("Databricks med PySpark", "PySpark", True),
    ("Senior iOS Engineer (Swift / SwiftUI)", "Swift", True),
    ("C# och .NET", "C#", True),
    ("C# och .NET", ".NET", True),
    ("Spring 2026 startar vi", "Spring", False),
    ("Java och Spring Boot", "Spring", True),
]


def test_every_pattern_compiles_in_both_engines():
    rows = list(csv.DictReader(SEED.open(encoding="utf-8")))
    assert len({r["skill"] for r in rows}) == len(rows), "one row per skill"
    assert {r["skill"]: (r["kind"], r["pattern"]) for r in rows} == SKILLS
    with duckdb.connect() as db:
        for r in rows:
            assert "\x08" not in r["pattern"], r["skill"]
            db.execute("select regexp_matches('x', ?)", [r["pattern"]])


@pytest.mark.parametrize(("text", "skill", "named"), CASES)
def test_ambiguous_names_read_the_same_in_search_and_trends(text, skill, named):
    found = dict(find_skills(text))
    assert (skill in found) is named, (text, found)
    if named:
        assert found[skill].strip().lower() in text.lower()  # the matched words come from the text
    with duckdb.connect() as db:
        (hit,) = db.execute("select regexp_matches(lower(?), ?)", [text, SKILLS[skill][1]]).fetchone()
    assert hit is named, (text, skill)
