"""One skill vocabulary for job ads: platform/seeds/technology_patterns.csv (helpers/job_content.py)."""
from __future__ import annotations


from helpers.job_content import SKILLS, skill_match  # noqa: E402,F401


def find_skills(text: str) -> list[tuple[str, str]]:
    """(skill, matched words) for every taxonomy skill the text names."""
    out = []
    for skill, (_, pattern) in SKILLS.items():
        m = skill_match(pattern, text)
        if m:
            out.append((skill, m.group()))
    return out


