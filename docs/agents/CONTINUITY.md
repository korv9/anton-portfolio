# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `ba5c88d7`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `c852edba`, release `44df6b7e4bf1a8e1` activated `2026-12-22T14:06:28Z`, catalog `00e7c03e`):
  - `2026-12-23 [BRANCH]` Sprints 3.11.1 and 3.12 are committed on `sprint/3.12-semantic-seniority`, not pushed: corrected level rules, recovered ad texts, and a shadow model that nothing published reads. Waiting for the owner: push or not, and 160 ads to review by hand. See [3.12-semantic-seniority.md](../sprints/jobbricks/3.12-semantic-seniority.md).
  - `2026-12-23 [PR]` Sprint 3.11 is merged to `dev` (`#444`); `#445` to `main` is open with a failed `Workers Builds` check that nobody has looked into.
  - `2026-12-23 [PROD]` Sprint 3.10.1 `PRODUCTION_VERIFIED` (`#441`, `#442`): flat phone design, bricks that filter and unfold, New jobs feed. The JSearch `first_seen` fix waits for the next `job_assistant` release. See [3.10.1-mobile-design-new-jobs.md](../sprints/jobbricks/3.10.1-mobile-design-new-jobs.md).
  - `2026-12-23 [LIVE]` Sprint 3.10 is live; `preview.json` and the smaller `ads.json` wait for the next `job_assistant` release.
  - `2026-12-22 [PROD]` Sprint 3.9.2 `PRODUCTION_VERIFIED` (`#425`, `#426`, `#427`, run `51073694119`): Added nested raw payload validation + shrink/corrupt-cache guards (`raw_contract.py`, `rawstore.py`, `register.py`, `industry.py`, `seniority.py`) and privacy-safe `_state/quarantine.jsonl` (`quarantine.py`); lifted native dbt `contract: {enforced: true}` from `18/49` to `35/50` (`19/19` = 100% Gold, `371/371` Gold cols typed; `8/15` Bronze; `8/16` Silver; `349/349` dbt tests passing, `0` skipped/not_evaluated) + Python Silver assertions + `assert_silver_reconciliation.sql`; added `contract_coverage`, R2-persisted `schema_drift` (`50` models `baseline_initialized`), `quarantine_summary`, `layer_reconciliation`, 2 statistical monitors (`16 ok / 4 init`), compact `Quality.tsx` view, `docs/platform/data-quality.md`, ADR 0004, README Engineering History, and permanent `AGENTS.md` contract rules. Live: `6,029` open Data/IT jobs (`94.3%` Employer Brick). See [3.9.2-medallion-data-contracts.md](../sprints/jobbricks/3.9.2-medallion-data-contracts.md).
  - `2026-12-21 [PROD]` Sprint 3.9 `PRODUCTION_VERIFIED` (`#420`, `#421`, run `50879007319`): Lifted live Employer Brick coverage `92.5%→94.2%` (`JobAd Links 0%→52.0%`, `JSearch 41.2%→57.6%`), fixed Swedish `å/ä/ö` normalization (`Håbo != Habo`), SNI 2025 `business_model` (`consulting 0→1,765`, `unknown 0→1,858`) + `1,018` orgs w/ capabilities, and PII-safe Identity Review Queue. See [3.9-employer-identity-classification.md](../sprints/jobbricks/3.9-employer-identity-classification.md).

## Open / Blockers
- **jobBricks:** Statistical DQ monitors (`16 ok / 0 warn / 0 crit / 4 init`) auto-activate full MAD alerting on new monitors (`schema_breaking_changes`, `quarantined_records_24h`) as observations accumulate; `schema_baseline.json` initialized cleanly in R2.
- **jobBricks `[OPEN INCIDENT]`:** Bolagsverket's bulk host returned something other than its files to GitHub Actions (`BadZipFile` / `ParseError`, runs `51095007267`, `51198115397`). `register.py` and `annual_reports.py` paused `2026-12-23`, not resolved: see [pipeline.md](../platform/pipeline.md#open-incident-bolagsverket-bulk-files).
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
