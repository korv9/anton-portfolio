---
name: sprint
description: Reusable engineering sprint workflow for planning, executing, resuming, reviewing, verifying, closing, and recommending sprints across any portfolio project. Activate ONLY for explicit sprint requests (e.g. "start/continue/plan/review/verify/close Sprint X", "write a sprint prompt", "what sprint next"). Never activate for ordinary bug fixes, minor UI tweaks, read-only technical questions, or generic /goal tasks outside sprint work.
---

# Sprint Management Skill

Manage structured engineering sprints across any project in this repository (`jobbricks`, `allegora`, or future portfolio projects) without adding bureaucracy to ordinary tasks.

Authoritative references (do not duplicate them here):
- Process, lifecycle, and evidence standards: `docs/sprints/METHODOLOGY.md`
- Sprint record template: `docs/sprints/TEMPLATE.md`
- Chronological index: `docs/sprints/README.md`
- Proposed priorities: `docs/sprints/ROADMAP.md`
- Running checks, waiting for CI, evidence reuse, delegation: `.claude/skills/execution-efficiency/SKILL.md`

## Activation & Non-Activation Rules

**Activate ONLY when the user explicitly requests sprint work**, such as:
- Starting, continuing, reviewing, verifying, or closing a numbered/named sprint (`"Start Sprint 3.2"`, `"Continue the current Jobbricks sprint"`, `"Close Sprint 3.1"`).
- Planning a sprint, recommending the next sprint, viewing sprint history, or generating a sprint prompt (`"Plan the next sprint for Allegora"`, `"Write a goal prompt for Sprint 3.2"`, `"What should we develop next?"`).
- Invoking `/sprint <operation>` (where supported by the client) or equivalent natural language in English or Swedish.

**Do NOT activate when:**
- The request is a minor bug fix, CSS/copy tweak, single-file refactor, or small feature (`TASK` mode).
- The request is a read-only question or investigation (`EXPLORE` mode, e.g. `"Why is JSearch cached?"`).
- The user uses `/goal` for an ordinary task (`"/goal Improve the performance of this SQL query"`).
- The user mentions an earlier sprint only as background context, or explicitly says `"Outside the current sprint, ..."`.

Explicit user instructions always take precedence over automatic mode selection.

## Supported Operations

Use natural language (English or Swedish) in any client, or `/sprint <op>` where the client supports skill commands:

| Operation | Behavior | Side Effects Allowed |
|---|---|---|
| `plan` | Investigate codebase, establish baseline, apply the 4 pre-planning questions in `METHODOLOGY.md`, output a concise sprint plan. | **Read-only** (no code edits, no sprint start). |
| `start` | Identify `<project>` and `<id>`, create/open `docs/sprints/<project>/<id>-<slug>.md` from `TEMPLATE.md`, register it in `docs/sprints/README.md`, record starting commit & baseline, execute authorized scope, update doc at meaningful milestones only. | Authorized implementation + sprint doc + index registration. |
| `continue` | Read `docs/agents/CONTINUITY.md`, active sprint doc, and `git status`/`git diff`; reconcile completed vs remaining work; resume without restarting or discarding uncommitted edits. | Authorized continuation + milestone updates. |
| `status` | Report project, sprint, objective, completed vs remaining acceptance criteria, blockers, branch/commit, and next action. | **Read-only** (never edit files to display status). |
| `review` | Independent engineering review (correctness, data quality, security, maintainability, tests, acceptance criteria) with file + line evidence. | **Read-only** (do not auto-fix unless asked). |
| `verify` | Run applicable checks (`verify:quick`, `verify:full`, `verify:delivery`, dbt, browser) and distinguish `locally verified`, `CI verified`, `merged`, `deployed`, `production verified`, `blocked`, `unverified`. | Verification runs only. |
| `close` | Reconcile acceptance criteria, record verified outcomes and unresolved limitations, update `docs/sprints/README.md` and `docs/agents/CONTINUITY.md`. Complete the full report and give the short chat summary (`METHODOLOGY.md` section 8). Never auto-deploy or auto-merge. | Sprint doc, index, continuity updates. |
| `history` | Summarize past sprints from `docs/sprints/README.md` (filter by project/status/area); open individual files only when needed. | **Read-only**. |
| `next` | Evaluate current code, `ROADMAP.md`, production evidence, and known limitations; return ranked recommendations with effort/value/risk. | **Read-only** (do not start implementation). |
| `prompt` | Generate an engineering prompt (English unless requested otherwise) for a fresh agent session: goal, specific requirements, acceptance criteria. Point to `AGENTS.md` for shared workflow rules instead of repeating them. | **Read-only** (output prompt text only). |

## Context Loading Strategy (Progressive Disclosure)

1. Load `AGENTS.md` (already in context) + `docs/agents/CONTINUITY.md`.
2. Read `docs/sprints/README.md` to locate the target project's sprint file (do **not** load unrelated projects' sprints).
3. Load only the active sprint file (`docs/sprints/<project>/<id>-<slug>.md`) and directly relevant architecture docs.
4. Load `docs/sprints/METHODOLOGY.md` or `TEMPLATE.md` only when planning, starting, or closing a sprint.
5. Never load every historical sprint file into context.

## Evidence, Milestones & Delivery Boundaries

- **Milestone-only updates:** Update the sprint doc at sprint init, baseline, major decision, key implementation/root-cause milestone, verification, deployment/production check, handover, and closure. Never edit it after every small command.
- **No fabricated data:** Label every metric with population, timestamp, environment (`local` vs `pilot` vs `production`), and source. Mark retrospective facts with `VERIFIED`, `PARTIALLY_VERIFIED`, `RECONSTRUCTED`, or `UNKNOWN`.
- **Delivery boundaries:** Respect repository commit/push/merge/deploy authorization rules in `AGENTS.md`. Never weaken security, privacy, or quality gates, and never edit `docs/agents/PROJECTS.md` unless the owner explicitly asks.
