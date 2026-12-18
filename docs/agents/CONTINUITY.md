# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-18 [CODE] Execution time limit & annual-report backlog upgrade on `feat/execution-time-limits` (from `origin/main` `0f53249c`):
  - Maximized GitHub Actions runner capacity (`360m` default in `run-subject.yml`, `pipeline_lanes.py` clamped `<=360m` with `20m` reserve, `PORTFOLIO_JOB_TIMEOUT_MINUTES` + `PORTFOLIO_STEP_TIMEOUT_SECONDS` deadline propagation in `pipeline.py`).
  - Removed legacy 45m enrichment cap (`job_enrichment.ingest_timeout: 45 -> 240`), raised ATS polling (`1080s -> 2700s`, dynamic checkpoint margin), and fixed the `annual_reports.py` 150s transfer bottleneck (`TRANSFER_SECONDS: 150 -> 900`, `--seconds 2400`, `--gigabytes 2.0`, `--max-files 12`, outer `2700s`, size-aware budget guard, socket inactivity kept `<=5s/15s`).
  - Extended observability (`timeout_seconds`, `remaining_budget_seconds`, `estimated_runs_remaining`, `retry_count`) in `annual_reports_status.json`, `pipeline_quality.py`, and `runs.py`. Preserved `data-refresh` writer lock (`queue: max`), Bolagsverket `skipped_disabled`, and Tavily 400/mo API cap.
- 2026-12-18 [TOOL] Verifying via `verify:full` + `verify:delivery` before PR merge and live production rollout.

## Open
- [NEXT] Merge `feat/execution-time-limits` -> `dev` -> `main`, trigger `refresh-job-enrichment` -> `refresh-job-assistant` -> `data-heartbeat`, and confirm measurable annual-report backlog reduction in production.
- [USER-PENDING] Obtain valid Bolagsverket credentials later and set `BOLAGSVERKET_ENABLED=true`; decide Phase 5 (`history.duckdb`); apply D1 `0004` + Cloudflare OAuth/Owner Diagnostics secrets.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
