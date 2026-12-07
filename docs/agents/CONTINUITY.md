# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-07 [CODE] Steg 1–5 implemented for `job_assistant`:
  - D1 migration `worker/migrations/0003_allow_preferences_kind.sql` widens `records.kind` CHECK for `'preferences'`.
  - JSearch daily snapshots (`raw/job_jsearch/positions/<day>.jsonl.gz`, `stg_jsearch_ads`, `int_jsearch_ads`).
  - Backend canonicalization (`vacancy_dedup.py` → `int_canonical_jobs.py`/`mart_canonical_jobs` with `data_it`, `int_job_source_references`/`bridge_job_source_references`, `export.py` Airflow legacy removed).
  - Unified `checkpoints` (`raw/_state/checkpoints.json`), `source_runs` (`raw/_state/source_runs.jsonl`, `stg_source_runs`, `int_source_runs`, synced via `pipeline.yml` `_state`), and `int_job_lifecycle_events` / `fct_job_lifecycle_events`.
  - Direct ATS expansion (Workday CXS, Jobylon, Breezy HR, ReachMee via `ats_adapters.py`), PII-redacted ATS text + metadata (`int_ad_skills`), SSRF guard & HTML detection (`ats_discover.py`), `domain` on `dim_organisation`, `links.py --all-ssyk`, Source Intelligence (`mart_source_intelligence`, `mart_market_coverage_gaps`, `source-intelligence.json`), and budget-gated `web_discovery.py`.
  - Explainable non-causal contract-to-job matching (`int_contract_job_matches`/`fct_contract_job_matches`, surfaced in `organisations.json`), multi-horizon `signals.py` (7/14/30/60d, LR vs HistGB vs `rule_baseline`, strict temporal gates, `signals_metrics.json`), and signal-driven adaptive polling in `ats.py`.

## Open
- [USER-PENDING] Run `ops-setup-job-assistant.yml` to apply D1 migrations `0002_remove_cv_records.sql` and `0003_allow_preferences_kind.sql`.
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] R2 cleanup from an exact list Anton approves; keep `warehouse/features/experiments`.
- [USER-PENDING] Optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for `companies.py` only; free bulk register and annual reports are live.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
