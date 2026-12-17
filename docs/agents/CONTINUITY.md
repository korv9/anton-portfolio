# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-17 [CODE] Rebased onto dev and synced main. Re-export stored texts with the updated phone check. The board keeps a source link for withheld text. Team signals now use the shared contact detector. Existing published bytes need the next validated refresh.
- 2026-12-17 [CODE] Integrated Data Platform with dev 375ddfad for PR #371. The generated lineage view replaces ArchitectureView. Retain the deduplication, redaction and dependency fixes.
- 2026-12-17 [TOOL] Catalog history now retains test outcomes per model and labels sample NULL percentages. Simulated 12 publications, replay and rewind. Eight catalog tests, nine platform browser cases (Chromium 1254 override) and verify:quick passed. Concurrent job pipeline edits left untouched.
- 2026-12-16 [CODE] Warehouse phases 1–4B are in dev a37c5330, ahead of origin/main 35da99cc. The refactor moved 4,439 legacy runs to raw/_state/source_runs.jsonl. Keep the new dim_job, fact_job_ad, fact_source_run and fact_job_lifecycle_event contracts.
- 2026-12-16 [CODE] Sprint 1.5 on sprint/platform-warehouse builds on a37c5330. Data Platform replaces the static ER view. See docs/platform/pipeline.md for catalog publishing, run history, private owner setup and recovery. Core runs every four hours and enrichment every six.
- 2026-12-16 [TOOL] Checked 46 models, 822 columns and 25 table counts against an isolated DuckDB copy. The local job build has 281 passing tests. Platsbanken last_seen_date can precede first_seen_date because it uses the upstream change date. The inspector explains this.
- 2026-12-16 [TOOL] Local verify:full and verify:delivery passed in tmp/control-check (331 Python, 51 Node, 21 browser journeys, one opt-in live test skipped, built CSP passed). Screenshots and engineering report in tmp/control. No cloud writes, push or deployment.

## Open
- [NEXT] Validate release matching, public CORS, failed-run collection, private R2 isolation and owner sessions after authorised rollout. Review retention of unreferenced status/platform/ objects. Check history once multiple snapshots exist.
- [USER-PENDING] Approve **Fas 5: Historiken (beslutsplan — ingen kodändring)** ("kör fas 5").
- [USER-PENDING] Apply D1 migration `0004_multi_user_accounts.sql` and set OAuth Worker secrets in Cloudflare.
- [USER-PENDING] Retire Allegora's cloud resources by hand.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
