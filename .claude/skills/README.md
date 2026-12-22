# Skills

Repository-local skill catalog. `AGENTS.md` defines when each skill loads — never read the whole catalog as a mandatory checklist.

## In this repository (portable across Claude Code, Codex, Gemini CLI)

| Skill | Path | Purpose & Activation |
|---|---|---|
| `sprint` | `.claude/skills/sprint/SKILL.md` | Reusable sprint planning, execution, resumption, review, verification, closure, history, and prompt generation (`SPRINT` mode only). |
| `execution-efficiency` | `.claude/skills/execution-efficiency/SKILL.md` | Running long commands once, waiting for CI, short trustworthy results, evidence reuse and bounded delegation (`TASK` and `SPRINT`). |
| `project-memory` | `.claude/skills/project-memory/SKILL.md` | Ownership of `PROJECTS.md`, `CONTINUITY.md`, and `design-system.md`, plus multi-project handover rules (`SPRINT` / handover only). |
| `graph-first` | `.claude/skills/graph-first/SKILL.md` | Optional Graphify navigation index — load only when `graphify-out/graph.json` exists and the task spans multiple modules. |
| `de-ai-writing` | `.claude/skills/de-ai-writing/SKILL.md` | Rewriting published prose against Wikipedia's *Signs of AI writing* using `python .claude/skills/de-ai-writing/scripts/check_ai_signs.py`. |

## Optional user-level skills (`~/.claude/skills/`, not in repository)

Machine-local third-party skills (`ponytail`, `diagram-design`, `web-design-guidelines`, `frontend-design-principles`, `taste-skill`) are optional and never required for repository workflows or CI.
