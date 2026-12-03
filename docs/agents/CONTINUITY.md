# Continuity

The handover for the next session, nothing older. Decisions: `docs/decisions/DECISIONS.md`;
status and next steps: `docs/agents/PROJECTS.md`. Under 30 lines; replace lines, do not append history.

## Now
- 2026-12-03 [CODE] Job search chain merged: #320 (dc5b9983) and #321 (b607a4ef). Live release
  `job-assistant` f47c9256 (code b607a4ef, 9 files incl. features, employers, links, signals,
  organisations); technology filter, employer panel, `?org=` and Upcoming verified on the site.
- #320: DuckDB 2.0 memory fixes (map-entry JSON staging, no subquery in `organisation_number()`,
  Links models as tables); TED from eForms XML (`ted_results.py`, `fct_ted_award_lines`); one
  organisation name and aliases (`dim_organisation`, `mart_organisation_current`,
  `organisations.json`); one open-ad rule; R, Go, Excel in context. Docs: job-assistant.md
  "Keys, names and dates".
- #321: `dq_gate.py` read the moved `platform/pipeline.yml`, so no group had published since #316.
- 2026-12-03 all 3,016 TED eForms results uploaded to R2 `warehouse/raw/ted/results/`; the next
  scheduled refresh (`'7 */2 * * *'`) builds every award with its lots, dates and values.

- 2026-12-03 [CODE] New contract awards (Upcoming roles, `AwardsFeed.tsx`): TED XML now from the
  daily packages (`ted_results.py`; the notice pages gave GitHub's runners empty 200s, run
  47139994091), procurement and ad technology evidence (`int_ted_notice_skills`, `int_ad_skills`,
  `mart_org_skills`), `?org=` from a typed organisation number.

## Open
- [USER-PENDING] Dispatch `refresh-job-analysis.yml` (no schedule): `skill-trends.json` still
  comes from code before the one vocabulary and the text-source split.
- [USER-PENDING] Remove the Worker's CV routes and delete the CV and profile rows in D1 (cannot be
  undone).
- [USER-PENDING] R2 cleanup from an exact list Anton approves; keep `warehouse/features/experiments`.
- [USER-PENDING] Bolagsverket API credentials as `BOLAGSVERKET_CLIENT_ID`/`_SECRET`.
- Unresolved by design: 2,813 Links ads without a number, 1,253 foreign TED winners, 26 winners
  the notice names no organisation for, 57 organisations without a name, Sigma brand names.
- [TOOL] Workers Builds previews fail: build token lacks preview permission.

Python here: `PYTHONPATH=platform`. Start with `docs/agents/PROJECTS.md`, then `git status`.
