# Continuity

Active multi-project handover. Replace stale lines instead of appending history (keep under ~35 lines).
Sprint history lives in [docs/sprints/README.md](../sprints/README.md); owner project overview is in [PROJECTS.md](PROJECTS.md).

## Active Work
- **engineering-workflow** (`main` at `ba5c88d7`, PRs `#381` & `#382` merged `2026-12-20`):
  - `2026-12-20 [DOCS]` Canonical `AGENTS.md` + `CLAUDE.md`/`GEMINI.md` shims, `.claude/skills/sprint/SKILL.md`, `docs/sprints/`, `docs/adr/`, and `scripts/check_docs_workflow.py` merged to `main`.
- **jobBricks** (`main` at `d1d973b1`, release `383f5f0d77160bb2` activated `2026-12-21T19:36:18Z`, catalog `3ea09f47`):
  - `2026-12-21 [PROD]` Sprint 3.9 `PRODUCTION_VERIFIED` (`#420`, `#421`, run `50879007319`): Lifted live Employer Brick coverage `92.5%→94.2%` (`5,456 / 5,792`: JobAd Links `0%→52.0%` [`+93`], JSearch `41.2%→57.6%`, Platsbanken `99.6%`, ATS `91.7%`) via deterministic `resolve_listing_employer()` with Swedish `å/ä/ö` preservation (`Håbo != Habo`) & custom ATS hostname matching; fixed SNI 2025 `business_model` (`consulting 0→1,765`, `unknown 0→1,858`, `staffing 1,106→604`, `product_or_direct 4,564`) + `business_model_source` + `industry_group` + `1,018` employers with observed hiring capabilities; expanded `register.py:followed()` for TED/ATS orgs; fixed 3 bugs in `EmployerBrick.tsx`, added `unknown` + capability filters in `EmployersView.tsx`, and added PII-safe read-only Identity Review Queue (top targets: `smartrecruiters/SopraSteria1` 80, `ashby/bjakcareer` 47, `Sigma` 22, `SEB` 10) + 3 statistical monitors in Data Platform; verified with 320-case 100% precision eval. See [3.9-employer-identity-classification.md](../sprints/jobbricks/3.9-employer-identity-classification.md).
  - `2026-12-21 [PROD]` Sprint 3.8 `PRODUCTION_VERIFIED` (`#416`, `#417`, run `50862684964`): Fixed TED/eForms SettledContract fallback (`96.0%` decision / `81.1%` signed) and multi-winner value guard (`501→0` inflated); PIT `fact_contract_job_match` + employer-clustered event study (`-0.24 pp`, `p=0.764`, ML verdict `not ready`); live `contract-matches.json` + Data Platform `Contracts` tab. See [3.8-contract-job-intelligence.md](../sprints/jobbricks/3.8-contract-job-intelligence.md).

## Open / Blockers
- **jobBricks:** Statistical DQ monitors (`15` checks, `3/5` observations recorded in R2) will activate full MAD alerting automatically after 2 more scheduled runs; CDN edge cache on `platform-catalog.json?v=0` refreshes automatically on TTL.
- **jobBricks `[USER-PENDING]`:** Bolagsverket API credentials (`BOLAGSVERKET_ENABLED=false`); Phase 5 (`history.duckdb`); Cloudflare D1 `0004` + OAuth/Owner Diagnostics secrets.
