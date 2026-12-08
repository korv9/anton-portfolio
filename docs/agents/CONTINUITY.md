# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-08 [CODE] Branch `remove-allegora-portfolio-readme`: Allegora removed end to end (frontend,
  Worker routes, `platform/{bronze,silver,gold}` law code, `allegora-grid.yml`, docs), the home debate
  backdrop and its `home` delivery group, and the ITSM project card. README rewritten as the
  portfolio with jobBricks as the demo. The 300-line file rule is gone from `CLAUDE.md`.

## Open
- [USER-PENDING] Retire Allegora's cloud resources by hand: the Cloud Run search service, the
  `QUOTA` KV namespace, the `ALLEGORA_SEARCH_KEY` and `ANTHROPIC_API_KEY` Worker secrets, and the
  `releases/allegora/` and `releases/home/` prefixes in R2 (from an exact list Anton approves).
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for `companies.py` only; free bulk register and annual reports are live.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
