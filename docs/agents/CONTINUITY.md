# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-09 [CODE] Full Organisation ATS Sweep & High-Scale Conditional Polling (`ats_discover.py`, `ats.py`, `ats_adapters.py`, `pipeline.yml`): 3-tier incremental discovery queue (`_state/ats_discover_state.json`, 30d/90d revisit, `--max-orgs 500`, `--discover-only`), 3-step SSRF-safe + `robots.txt` detection (incl. `jsonld_career_page`), `ETag`/`If-Modified-Since` → `304 Not Modified`, tightened Tier 0, and `--max-boards 3000`.
- 2026-12-09 [CODE] `jobBricks` (`#jobbricks`) Phase A–C multi-user Google Auth (`0004_multi_user_accounts.sql`, `worker/auth.ts`, `worker/jobs.ts`), client-side CV matching (`cvParser.ts`, `cvMatch.ts`, `CvPanel.tsx`, `taxonomy.ts`), and `Ads · Contracts · Employers` Map views (`mapBricks.ts`, `BrickLightbox.tsx`).
- 2026-12-08 [CODE] Allegora, `home` backdrop and ITSM card removed (#345); Graduate experience filter added (#346).

## Open
- [USER-PENDING] Apply D1 migration `0004_multi_user_accounts.sql` (`npx wrangler d1 migrations apply job-assistant --remote`) and set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and optional `OWNER_GOOGLE_EMAIL` in Cloudflare Worker secrets.
- [USER-PENDING] Retire Allegora's cloud resources by hand (Cloud Run search service, `QUOTA` KV, `ALLEGORA_SEARCH_KEY`/`ANTHROPIC_API_KEY` secrets, `releases/allegora/` & `releases/home/` in R2).
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for `companies.py` only; free bulk register and annual reports are live.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
