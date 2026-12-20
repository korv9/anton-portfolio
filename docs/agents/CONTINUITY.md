# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `4edf1e59`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `4edf1e59`, release `154a92064358f633` activated `2026-12-20T17:21:45Z`, catalog `7d752f23`):
  - `2026-12-20 [PROD]` Sprint 3.4 `PRODUCTION_VERIFIED` (`#394`, `#395`, run `50655466942`): Precision-first employer MDM (`100.0%` precision / `0` FP on 200-case eval), `employer_overrides.csv`, Silver ATS board/position org.nr resolution (`672→735` linked boards, `+63`, `798` employers with ATS, `unresolved_employer_open` `533→395`, `-25.9%`), 290-municipality `geography.py` (`missing_municipality_open` `405→204`, `-49.6%`, `93.3%` active IT municipality resolution), JSearch 200/mo budget safeguard, zero-fanout & zero-orphan dbt DQ tests, and Employer/Geo Quality Data Platform UI. See [3.4-employer-identity-mdm-quality.md](../sprints/jobbricks/3.4-employer-identity-mdm-quality.md).

## Open / Blockers
- **jobBricks:** Next UTC day (`2026-12-21`) scheduled enrichment/ATS poll will verify Workday 25 / Varbi 15 / Teamtailor 19 daily poll recovery and populate `jsearch_budget` in `status.json`; `1,087` eligible orgs remain in the rotating queue (~8 runs).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
