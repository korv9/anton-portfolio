# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`chore/engineering-workflow-sprints`, branched from `main` `92af6c0d`, uncommitted):
  - `2026-12-20 [CODE]` Consolidated cross-client agent instructions (`AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims), created `.claude/skills/sprint/SKILL.md`, added `docs/sprints/` (`README`, `METHODOLOGY`, `TEMPLATE`, `ROADMAP`, 5 reconstructed jobBricks sprints) and `docs/adr/` (3 ADRs), simplified `project-memory` and `graph-first`, and added `scripts/check_docs_workflow.py`.
  - `[USER-REVIEW]` Review uncommitted changes on `chore/engineering-workflow-sprints` and authorize commit/PR.
- **jobBricks** (`main` at `92af6c0d`, PRs `#379` & `#380` merged `2026-12-20`):
  - `2026-12-20 [CODE]` Sprints 3.0 + 3.0.1 + 3.1 (autonomous employer discovery, ATS recovery, Source Health, Overview → Map fix) merged to `main`; `refresh-job-assistant.yml` run `50620481005` dispatched. See [3.0-employer-discovery-ats-recovery.md](../sprints/jobbricks/3.0-employer-discovery-ats-recovery.md).

## Open / Blockers
- **jobBricks:** Verify `refresh-job-assistant` run `50620481005`, trigger `refresh-job-enrichment` + second-run persistence check + `data-heartbeat`, and verify live `https://antonernstsson.com/` (`PRODUCTION_VERIFIED`).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
