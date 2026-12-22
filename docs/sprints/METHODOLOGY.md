# Engineering Sprint Methodology

Authoritative reference for structured engineering sprints across all projects in this repository. Loaded on demand by `.claude/skills/sprint/SKILL.md` when planning, starting, or closing a sprint.

## 1. Work Modes

| Mode | When to use | Mandatory context | Sprint docs touched? |
|---|---|---|---|
| **EXPLORE** | Questions, debugging, architecture reviews, research | `AGENTS.md` + directly relevant files | Never |
| **TASK** | Bug fixes, CSS/copy tweaks, small refactors, targeted tests | `AGENTS.md` + relevant code/docs | Never (unless explicitly tied to an active sprint) |
| **SPRINT** | Multi-step initiatives explicitly requested as a sprint | `AGENTS.md` + `CONTINUITY.md` + active sprint doc | Yes, at milestones only |

## 2. Pre-Planning Deep-Thinking Check

Before finalizing a sprint plan, answer four questions (to deepen rigor without inflating scope):
1. **Professional breadth:** What would an experienced engineer investigate beyond the literal prompt?
2. **Primary evidence:** Which code paths, SQL tables, logs, or live artifacts must be inspected directly?
3. **Concrete methods:** Which existing repo tools, scripts, and tests should be reused?
4. **Independent verification:** What independent check proves the result is correct (not just reusing the implementation under test)?

## 3. Lifecycle States

Each sprint records both an **Execution status** and an agreed **Delivery target** (e.g. `local`, `pr_merged`, `production_verified`) so local tooling/docs sprints are never falsely marked incomplete:

- `PLANNED` — scoped and documented; no implementation started.
- `INVESTIGATING` — read-only baseline and root-cause analysis in progress.
- `IN_PROGRESS` — active implementation on a working branch.
- `IMPLEMENTED` — code/docs complete locally; final verification pending.
- `VERIFIED` — all required local checks pass (`verify:quick` / `verify:full` / `verify:delivery`).
- `DEPLOYED` — merged to `main` and deployed; post-deploy production check pending.
- `PRODUCTION_VERIFIED` — live production artifacts and user journeys independently verified.
- `BLOCKED` — waiting on an explicit external dependency or user decision.
- `SUPERSEDED` — replaced by a newer sprint or architectural direction.

## 4. Evidence & Confidence Standards

- **Separate environments:** Never mix local pilot numbers, CI results, and live production metrics in the same column without explicit labels.
- **Metric provenance:** Important metrics record value, unit, population/filter, timestamp, source, and environment.
- **Historical confidence labels:** Use `VERIFIED` (direct primary Git/PR/artifact evidence), `PARTIALLY_VERIFIED` (changes verified, metadata/split inferred), `RECONSTRUCTED` (synthesized from indirect records), or `UNKNOWN` (absent — never invent).

## 5. Multi-Project Organization

- Each project uses independent numbering under `docs/sprints/<project>/<id>-<slug>.md` (e.g. `docs/sprints/jobbricks/3.0-employer-discovery-ats-recovery.md`).
- Do not create empty project folders or placeholder files before a project has a real sprint.
- Every sprint file is registered in `docs/sprints/README.md`.

## 6. Milestone Updates & Delivery Boundaries

- Update the active sprint document only at meaningful milestones (start, baseline, major decision, root cause, verification, deploy, production check, handover, close).
- Do not duplicate current system architecture inside historical sprint files — update authoritative docs (e.g. `docs/platform/pipeline.md`) and link to them.
- Never commit, push, merge, deploy, or trigger production workflows without explicit authorization.

## 7. Data Contract & Quality Gate

Any sprint adding or materially changing an ingestion source, dbt model, or delivery export must:
- Declare explicit schema, grain, keys, and validation tests (native dbt `contract: {enforced: true}` where supported; explicit schema checks on Python models; JSON Schema on delivery exports).
- Include negative fixtures proving invalid payloads are quarantined without overwriting last-known-good snapshots or advancing checkpoints.
- Emit only allowlisted aggregates and tokens in public observability artifacts ([data-quality.md](../platform/data-quality.md)).

## 8. Sprint Report & Chat Summary

- **One full report:** the sprint file in `docs/sprints/<project>/` is the only complete engineering report. Before closing, it holds what applies of: objective, baseline, root causes, decisions, measured results, verification evidence, independent review findings, production run references, limitations and next steps.
- **Production evidence:** name the workflow run that exercised each changed path. Report GitHub's conclusion and the ingestion, publication or freshness result separately ([execution-efficiency](../../.claude/skills/execution-efficiency/SKILL.md)).
- **Chat summary:** normally 150–300 words, readable on a phone: outcome, most important measured change, what was verified, remaining risk and a link to the report. Diagrams, file inventories and detailed tables stay in the report. Urgent failures and owner decisions get the space they need.
- **Continuity:** `docs/agents/CONTINUITY.md` gets the current state, open risks and next action, not a second report.
- **Engineering review:** after roughly five related sprints, or at a meaningful product milestone, assess whether a recruiter-facing review would add something the individual reports do not. Build it from existing sprint evidence and link back to the reports.
