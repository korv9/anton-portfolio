# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-09 [CODE] Seniority & New Grad / Junior (0–1 yr) improvements + Workers AI fallback (`job_roles.py`, `seniority.py`, `features.py`, `query.ts`, `Filters.tsx`, `GroupBar.tsx`): fixed `SENIOR` matching `"erfarenhet"`, `"upp till X år"` -> `(0, X)`, `years_min=0` preservation, preferred-vs-required years, `Junior (0–1)` filter, title fallback for `New grad`, and cached Gemma Workers AI classification (`seniority.py`, `CAP=3500` neurons/day, verbatim quote check) for unspecified ads.
- 2026-12-09 [CODE] Merged PR #347 (`cbfc445f`): Map multi-view (`Ads · Contracts · Employers`), Google OAuth PKCE + D1 multi-user + client-side CV matching, and Full Organisation ATS Sweep (`--max-boards 3000`, `304 Not Modified`).

## Open
- [USER-PENDING] Apply D1 migration `0004_multi_user_accounts.sql` (`npx wrangler d1 migrations apply job-assistant --remote`) and set `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, and optional `OWNER_GOOGLE_EMAIL` in Cloudflare Worker secrets.
- [USER-PENDING] Retire Allegora's cloud resources by hand (Cloud Run search service, `QUOTA` KV, `ALLEGORA_SEARCH_KEY`/`ANTHROPIC_API_KEY` secrets, `releases/allegora/` & `releases/home/` in R2).
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for `companies.py` only; free bulk register and annual reports are live.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
