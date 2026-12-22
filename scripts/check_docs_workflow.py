"""Lightweight deterministic validator for agent instructions, skills, sprint docs, and ADRs.

Zero external dependencies, zero network access, runs in <0.1s.
Usage: python scripts/check_docs_workflow.py
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]

VALID_STATUSES = {
    "PLANNED",
    "INVESTIGATING",
    "IN_PROGRESS",
    "IMPLEMENTED",
    "VERIFIED",
    "DEPLOYED",
    "PRODUCTION_VERIFIED",
    "BLOCKED",
    "SUPERSEDED",
}
VALID_CONFIDENCE = {"VERIFIED", "PARTIALLY_VERIFIED", "RECONSTRUCTED", "UNKNOWN"}
LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)")
TABLE_FIELD_RE = re.compile(r"^\|\s*(Project|Status|Confidence)\s*\|\s*`?([A-Za-z0-9_-]+)`?", re.M)


def _check_links(path: Path, errors: list[str]) -> None:
    text = path.read_text(encoding="utf-8")
    for target in LINK_RE.findall(text):
        t = target.strip()
        if not t or t.startswith(("http://", "https://", "mailto:", "#")):
            continue
        resolved = (path.parent / t).resolve()
        if not resolved.exists():
            errors.append(f"{path.relative_to(ROOT)}: broken link -> {t}")


def main() -> int:
    errors: list[str] = []

    # 1. Verify root entry points & prevent circular @imports
    agents_md = ROOT / "AGENTS.md"
    if not agents_md.is_file():
        errors.append("Missing canonical root AGENTS.md")
    else:
        agents_text = agents_md.read_text(encoding="utf-8")
        if "@CLAUDE.md" in agents_text or "@GEMINI.md" in agents_text:
            errors.append("AGENTS.md must not circularly @import CLAUDE.md or GEMINI.md")
    for shim_name in ("CLAUDE.md", "GEMINI.md"):
        shim = ROOT / shim_name
        if not shim.is_file() or "@AGENTS.md" not in shim.read_text(encoding="utf-8"):
            errors.append(f"{shim_name} must exist and import @AGENTS.md")

    # 2. Verify repository-local skills (frontmatter + LF line endings)
    skills_dir = ROOT / ".claude" / "skills"
    skill_files = sorted(skills_dir.glob("*/SKILL.md"))
    if not skill_files:
        errors.append("No SKILL.md files found under .claude/skills/")
    catalog = skills_dir / "README.md"
    for index in (agents_md, catalog):
        listed = index.read_text(encoding="utf-8") if index.is_file() else ""
        for sf in skill_files:
            if sf.relative_to(ROOT).as_posix() not in listed:
                errors.append(f"{index.relative_to(ROOT)} does not list {sf.relative_to(ROOT).as_posix()}")
    for sf in skill_files:
        raw = sf.read_bytes()
        if b"\r\n" in raw:
            errors.append(f"{sf.relative_to(ROOT)}: CRLF line endings (expected LF)")
        text = raw.decode("utf-8")
        if not text.startswith("---\n"):
            errors.append(f"{sf.relative_to(ROOT)}: missing YAML frontmatter")
        else:
            fm = text.split("---\n", 2)[1]
            if not re.search(r"^name:\s*\S+", fm, re.M) or not re.search(r"^description:\s*\S+", fm, re.M):
                errors.append(f"{sf.relative_to(ROOT)}: frontmatter missing name or description")
        _check_links(sf, errors)

    # 3. Verify sprint docs, index consistency, metadata, and no duplicate IDs per project
    sprints_root = ROOT / "docs" / "sprints"
    for req in ("README.md", "METHODOLOGY.md", "TEMPLATE.md", "ROADMAP.md"):
        if not (sprints_root / req).is_file():
            errors.append(f"Missing required sprint doc: docs/sprints/{req}")

    index_text = (sprints_root / "README.md").read_text(encoding="utf-8") if (sprints_root / "README.md").is_file() else ""
    seen_ids: dict[str, set[str]] = {}
    for proj_dir in sorted(p for p in sprints_root.iterdir() if p.is_dir()):
        proj = proj_dir.name
        sprint_files = sorted(proj_dir.glob("*.md"))
        if not sprint_files:
            errors.append(f"Empty project sprint directory: {proj_dir.relative_to(ROOT)}")
        for sf in sprint_files:
            _check_links(sf, errors)
            rel_from_index = sf.relative_to(sprints_root).as_posix()
            if rel_from_index not in index_text:
                errors.append(f"docs/sprints/README.md does not link {rel_from_index}")
            sprint_id = sf.stem.split("-", 1)[0]
            if sprint_id in seen_ids.setdefault(proj, set()):
                errors.append(f"Duplicate sprint ID '{sprint_id}' in project '{proj}'")
            seen_ids[proj].add(sprint_id)
            fields = dict(TABLE_FIELD_RE.findall(sf.read_text(encoding="utf-8")))
            if fields.get("Project") != proj:
                errors.append(f"{sf.relative_to(ROOT)}: Project '{fields.get('Project')}' != folder '{proj}'")
            if fields.get("Status") not in VALID_STATUSES:
                errors.append(f"{sf.relative_to(ROOT)}: invalid Status '{fields.get('Status')}'")
            if fields.get("Confidence") not in VALID_CONFIDENCE:
                errors.append(f"{sf.relative_to(ROOT)}: invalid Confidence '{fields.get('Confidence')}'")

    # 4. Check internal Markdown links & LF line endings across workflow/docs/ADR files
    doc_files = [
        ROOT / "AGENTS.md",
        ROOT / "CLAUDE.md",
        ROOT / "GEMINI.md",
        ROOT / "docs" / "README.md",
        ROOT / "docs" / "agents" / "CONTINUITY.md",
        ROOT / ".claude" / "skills" / "README.md",
        *sorted(sprints_root.rglob("*.md")),
        *sorted((ROOT / "docs" / "adr").glob("*.md")),
    ]
    for df in doc_files:
        if df.is_file():
            if b"\r\n" in df.read_bytes():
                errors.append(f"{df.relative_to(ROOT)}: CRLF line endings (expected LF)")
            _check_links(df, errors)

    if errors:
        print("check_docs_workflow: FAIL")
        for err in errors:
            print(f"  - {err}")
        return 1
    print(
        f"check_docs_workflow: PASS ({len(skill_files)} skills, "
        f"{sum(len(v) for v in seen_ids.values())} sprint records, "
        f"{len(list((ROOT / 'docs' / 'adr').glob('*.md')))} ADR files)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
