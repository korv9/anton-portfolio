# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-16 [USER] Beta reliability sprint. No commit, push, deployment, production mutation or checkpoint reset.
- 2026-12-16 [CODE] Uncommitted on reliability/jobbricks-public-beta from origin/main 7d08770c. See docs/platform/pipeline.md. Hourly JobStream, six-hour raw enrichment, shared writer lock. Required failures block releases. Conditional storage writes, recoverable snapshots and stronger freshness checks.
- 2026-12-16 [CODE] Preserve review IDs via strong aliases only. See docs/products/jobs/job-assistant.md before any D1 migration. Keep the existing OAuth, CV and seniority features.
- 2026-12-16 [TOOL] All five requested cancellations and 49716776085 had 45-minute annotations. 49582796197 published before timeout. Last observed cursor 15 Dec 15:57 UTC, stale. Only 2 of 10 scheduled successes in week ending 15 Dec 20:39 UTC.
- 2026-12-16 [TOOL] Isolated verify:full and verify:delivery passed. Local dbt 275 nodes (217 tests). Old local export blocked as stale. Ignored tmp/beta* holds evidence. No live write tests or CI for this branch.

## Open
- [USER-PENDING] Review and authorize rollout. Verify conditional writes in isolation, record prior release, observe core then enrichment then core. Investigate missed schedules independently of heartbeat. Track 30 days of freshness, failures and review continuity.
- [USER-PENDING] Apply D1 migration `0004_multi_user_accounts.sql` (`npx wrangler d1 migrations apply job-assistant --remote`) and set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and optional `OWNER_GOOGLE_EMAIL` in Cloudflare Worker secrets.
- [USER-PENDING] Retire Allegora's cloud resources by hand (Cloud Run search service, `QUOTA` KV, `ALLEGORA_SEARCH_KEY`/`ANTHROPIC_API_KEY` secrets, `releases/allegora/` & `releases/home/` in R2).
- [USER-PENDING] Dispatch `run-subject.yml` with `subjects=jobs_analysis`: `skill-trends.json` still comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Check repeated 401s for optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for `companies.py` only; free bulk register and annual reports are live.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
