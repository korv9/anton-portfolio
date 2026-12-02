# Continuity

The handover for the next session, nothing older. Decisions: `docs/decisions/DECISIONS.md`;
status and next steps: `PROJECTS.md`. Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-02 [CODE] Worktree `tmp/wt-links`, branch `korv9/job-links`. Committed: 7b59c10d (job
  work). Staged, not committed: the focus on Job search and Allegora. Unstaged on top: own stack,
  CV matching removed (matches/texts/demand.json gone; role, remote and level filters read
  `features.json` `facts`), similar ads, .ics deadlines, Links-only ads, employer hiring, register,
  annual reports, varsel, Bolagsverket client; the cleanup of dead code, CSS and fonts; `platform/`
  regrouped by medallion layer (orchestration, bronze, silver, gold, helpers, schemas).
  Then, uncommitted: Upcoming roles (`signals.py` reads the employer star `dim_organisation` +
  `fct_org_*`, keyed by organisation number; gate AUC 0.88 vs 0.80), career boards (`ats.py`),
  TED (`ted.py`), JSearch behind `JSEARCH_API_KEY`; optional steps once a day, exit 3 tolerated.
  UI cuts for a minimal board proposed, not done (waiting for Anton).
  `verify:full` and `verify:delivery` pass. Anton commits when everything is done.
- After merge: `pip install -e .` once in the main checkout (package `portfolio` is now
  `helpers`), and rebuild the Airflow image.
- 2026-12-01 [CODE] New delivery groups `allegora` and `home`. Publish both once from a run that
  restored the baseline release, before any R2 deletion.

## Open
- [USER-PENDING] Remove the Worker's CV routes and delete the CV and profile rows in D1 (cannot be
  undone).
- [USER-PENDING] R2 cleanup from an exact list Anton approves; keep `warehouse/features/experiments`.
- [USER-PENDING] Bolagsverket API credentials (registered 2026-12-01) as
  `BOLAGSVERKET_CLIENT_ID`/`_SECRET`; then a first `companies.py` run to confirm the paths.
- [USER-PENDING] `JSEARCH_API_KEY` as a GitHub secret; Trustly's number in `ats_boards.csv`.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `PROJECTS.md`, then `git status`.
