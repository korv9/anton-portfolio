---
name: project-memory
description: Governs ownership of PROJECTS.md, CONTINUITY.md, and design-system.md plus multi-project session handovers. Use for SPRINT handovers, resuming interrupted work, or when the owner changes project status or design rules. Do not load for minor read-only questions or one-file bug fixes.
---

# Project Memory & Multi-Project Continuity

Three files, one owner each. Facts live in one place; the others link to it.

| File | Owner | Holds | Changed by |
|---|---|---|---|
| `docs/agents/PROJECTS.md` | Owner | Project purpose, high-level status, and next step | Agent **only** when the owner explicitly asks in the conversation |
| `docs/agents/CONTINUITY.md` | Agent | Active handover (`Active Work`, `Open / Blockers`) under ~35 lines | Agent at handover; replace stale lines, never append history |
| `docs/site/design-system.md` | Owner | Design rules in force | Agent **only** when the owner asks to change a design rule |

## Session Start (SPRINT / Handover Only)

1. Read `docs/agents/CONTINUITY.md` and the relevant project section in `docs/agents/PROJECTS.md`.
2. Verify active branch, commit, and uncommitted files (`git status`) before building on them.
3. If `docs/agents/PROJECTS.md` disagrees with the code, note the difference in your reply and leave `PROJECTS.md` unchanged.

## Multi-Project Handover Format

Before stopping substantial or interrupted work, update only the relevant project's bullet(s) in `docs/agents/CONTINUITY.md` (preserving unrelated active projects):
- Include: project name, active sprint/initiative (if any), branch + base commit, what is implemented/uncommitted, verification state, blockers, next concrete action, and link to the authoritative sprint doc (`docs/sprints/<project>/...`).
- Tag lines with provenance: `[CODE]`, `[TOOL]`, `[PILOT]`, `[USER]`, `[USER-PENDING]`, `[USER-REVIEW]`.
- Delete finished items once merged and verified; never append transcripts, prompts, secrets, or private profiles.
