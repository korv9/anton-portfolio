# Continuity

The handover for the next session, nothing older. Decisions: `docs/decisions/DECISIONS.md`;
status and next steps: `docs/agents/PROJECTS.md`. Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-03 [CODE] Worktree `tmp/wt-links`, branch `korv9/links-memory` on main c988761e, not
  committed: the Job search chain. Since the DuckDB 2.0 bump every job refresh failed in dbt (OOM):
  JSON staging now unnests map entries, `organisation_number()` has no subquery, Links models are
  tables. TED read lot by lot from eForms XML (`ted_results.py`, `stg_ted_results`,
  `int_ted_award_lines`, `fct_ted_award_lines`); dates renamed (`published_date`, decision,
  signing). One organisation name (`dim_organisation`), SCB registered name, aliases,
  `mart_organisation_current`, `organisations.json`; `?org=` filter; Upcoming shows verified events
  without a forecast; R, Go, Excel patterns; one open-ad rule. Docs: job-assistant.md "Keys, names
  and dates". verify:full 11/11, verify:delivery, dbt 104/104 on the R2 raw files.
- Live `job-assistant` release (7b43abe4, code 4286fb73) still lacks features, employers, links,
  signals and organisations: it updates only after this branch is merged and a refresh succeeds.
- `register.json` is schema 2 (names); the first run on main reads the bulk file again (71 MB).
  `ted_results.py` reads 400 notices a run, so main needs about eight runs to cover 3,016.

## Open
- [USER-PENDING] Commit, PR and merge `korv9/links-memory`; then dispatch refresh-job-assistant.
- [USER-PENDING] Remove the Worker's CV routes and delete the CV and profile rows in D1 (cannot be
  undone).
- [USER-PENDING] R2 cleanup from an exact list Anton approves; keep `warehouse/features/experiments`.
- [USER-PENDING] Bolagsverket API credentials as `BOLAGSVERKET_CLIENT_ID`/`_SECRET`.
- [USER-PENDING] `JSEARCH_API_KEY` as a GitHub secret (no JSearch data in R2 yet).
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
