# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-16 [USER] Warehouse refactoring (jobBricks table model, lineage, naming standard): **Fas 4B (Händelser, körloggar, återstående namnbyten & UI/docs) complete** (uncommitted on `dev`). Waiting for user approval ("kör fas 5").
- 2026-12-16 [CODE] Migrated 4,439 legacy `runs.jsonl` entries into `warehouse/raw/_state/source_runs.jsonl`; removed `stg_job_assistant_ad_events`, `stg_job_assistant_runs`, `int_job_assistant_runs`, `int_job_lifecycle_events`, `int_contract_job_matches`, and `fct_ted_award_lines`.
- 2026-12-16 [CODE] Built gold facts with `contract: {enforced: true}`: `fact_source_run`, `fact_job_lifecycle_event` (unpacking `history` directly), `fact_contract_job_match`, `fact_career_board_daily`, `fact_organisation_ads_yearly`, `fact_ted_award`; renamed remaining marts (`mart_job_ad_time_to_close`, `mart_organisation_skill`, `mart_source_performance`, `mart_source_coverage_gap`). Updated exports, `ats.py`, `web_discovery.py`, `ArchitectureView.tsx`, `job-assistant.md`, and tests.
- 2026-12-16 [TOOL] `dbt build tag:job_assistant` 328/328 PASS; `dbt build tag:market` 83/83 PASS; `pytest` 315/315 PASS; `npm run data:check` valid; `status.json` + exports match baseline (only model-name metadata `$.source`/`$.method`, 1-ad Jokkmokk `dim_location` fix, 2-ad 30d drift, pre-existing tie-breakers).
- 2026-12-16 [TOOL] Tables now: gold 31 (44→31), silver 20 (24→20), bronze 21 (22→21), seeds 3, raw 2 (**77 total**, down from 95). Untracked `sprint/data-platform` leftovers still untouched.

## Open
- [USER-PENDING] Approve **Fas 5: Historiken (beslutsplan — ingen kodändring)** ("kör fas 5").
- [USER-PENDING] Apply D1 migration `0004_multi_user_accounts.sql` and set OAuth Worker secrets in Cloudflare.
- [USER-PENDING] Retire Allegora's cloud resources by hand.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
