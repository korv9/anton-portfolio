# scripts

Repository tools run by npm scripts and CI. None of them installs, deletes or deploys.

| Script | Run with | What it does |
|---|---|---|
| `verify.mjs` | `npm run verify:quick\|full\|delivery` | The verification levels in [development.md](../docs/platform/development.md); logs under `tmp/checks/` |
| `run_summary.py` | `python scripts/run_summary.py RUN_ID` | Summarises a GitHub Actions run, including pipeline stages that failed inside a successful run; full log under `tmp/checks/` |
| `preflight.py` | called by `verify.mjs` | Checks free disk space and installed dependencies |
| `workspaces.py` | `npm run workspaces` | Reports worktrees that look merged and clean; removes nothing |
| `check_security_headers.py` | `python scripts/check_security_headers.py URL` | Checks a deployed site's HTTPS headers and HTTP redirect |
| `npm_audit.mjs` | `node scripts/npm_audit.mjs` | Runs `npm audit` at moderate and above, failing on any unaccepted or expired advisory |
| `goals.mjs` | `npm run goals [-- URL]` | Opens every product route on desktop and phone against the site-wide checks in [design-system.md](../docs/site/design-system.md#validation) |
| `sync_taxonomy.mjs` | `node scripts/sync_taxonomy.mjs` | Syncs technology patterns from `platform/seeds/technology_patterns.csv` into `frontend/src/jobs/taxonomy.ts` |
