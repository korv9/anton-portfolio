# Continuity

The handover for the next session, nothing older. Decisions: `docs/decisions/DECISIONS.md`;
status and next steps: `docs/agents/PROJECTS.md`. Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-02 [CODE] Worktree `tmp/wt-links`, branch `korv9/job-links`. Committed: 7b59c10d (job
  work). Staged, not committed: the focus on Job search and Allegora. Unstaged on top: own stack,
  CV matching removed (matches/texts/demand.json gone; role, remote and level filters read
  `features.json` `facts`), similar ads, .ics deadlines, Links-only ads, employer hiring, register,
  annual reports, varsel, Bolagsverket client; the cleanup of dead code, CSS and fonts; `platform/`
  regrouped by medallion layer (orchestration, bronze, silver, gold, helpers, schemas).
  Also: employer star (`dim_organisation`, `fct_org_*`), Upcoming roles (`signals.py`), career boards,
  TED, JSearch (`/search-v2`); Airflow removed. All in PR #316 (korv9/job-links), to merge when CI passes.
  UI cuts for a minimal board proposed, not done (waiting for Anton).
- 2026-12-03 [CODE] Branch `korv9/tidy`, uncommitted: the tests #316 dropped are back and pass
  (security, architecture, legal, law corpora, design-system, one-look, live-delivery); the employer
  star's org keying moved to silver (`int_org_*`); psutil removed; README stack section.
- After merge: `pip install -e .` once in the main checkout (package `portfolio` is now
  `helpers`). Airflow is removed; the job flow runs in GitHub Actions every two hours.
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

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
