# Continuity

The handover for the next session, nothing older. Status and next steps: `docs/agents/PROJECTS.md`.
Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-03 [CODE] Job search chain merged (`#320` dc5b9983, `#321` b607a4ef): `dq_gate.py` fixed
  for `platform/orchestration/pipeline.yml`; live `job-assistant` release `f47c9256` (9 files incl.
  `organisations.json`, `signals.json`, `features.json`, `employers.json`, `links.json`) running
  on `7 */2 * * *`, with 3,016 TED eForms XML results in R2 `warehouse/raw/ted/results/`.
- 2026-12-04 [CODE] Cleanup wave: Idea Lineage system removed, `docs/` and `PROJECTS.md` updated.

## Open
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still
  comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Run `ops-setup-job-assistant.yml` (applies `0002_remove_cv_records.sql`) to delete legacy CV, profile and label rows in D1 (cannot be undone).
- [USER-PENDING] R2 cleanup from an exact list Anton approves; keep `warehouse/features/experiments`.
- [USER-PENDING] Optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID`/`_SECRET`) for
  `companies.py` only; free bulk register and annual reports are live.
- Unresolved by design: 2,813 Links ads without a number, 1,253 foreign TED winners, 26 winners
  the notice names no organisation for, 57 organisations without a name, Sigma brand names.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
