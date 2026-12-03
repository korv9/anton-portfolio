"""One skill vocabulary for CVs and job ads: platform/seeds/technology_patterns.csv (helpers/job_content.py).

Evidence levels, strongest first:
- practical: named in a line of an employment or internship (LIA) entry;
- education_or_project: named in an education entry or an own or thesis project;
- listed: named only in the CV's skills list or summary, with no line that says where it was used;
- interest: an owner wish without documented experience (never read from the CV).
"""
from __future__ import annotations

import re

from helpers.job_content import SKILLS  # noqa: E402,F401

LEVELS = ("practical", "education_or_project", "listed", "interest")


def find_skills(text: str) -> list[tuple[str, str]]:
    """(skill, matched words) for every taxonomy skill the text names."""
    out = []
    for skill, (_, pattern) in SKILLS.items():
        m = re.search(pattern, text, re.I)
        if m:
            out.append((skill, m.group()))
    return out


