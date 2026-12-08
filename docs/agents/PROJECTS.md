# Projects

What each project is, where it stands and what comes next, in the owner's words. This file is
Anton's: an agent reads it first and changes it only when Anton asks for the change in the
conversation. If the code disagrees with a line here, the agent reports the difference and leaves
the line alone.

Where the last session stopped: `docs/agents/CONTINUITY.md`.

The site is Anton's portfolio with one demo project, jobBricks (decided 2026-12-08). Allegora,
the debate backdrop and the ITSM project card were removed with their code, runs and data; the
thesis stays under Education on the start page.

### jobs · jobBricks (Job search)
Every open Data/IT job ad in Sweden, for one job seeker's search. Ads come from JobTech's
JobStream (every two hours in GitHub Actions, `7 */2 * * *`; Airflow retired), a daily JobSearch
sweep and JobAd Links (other job boards, daily), with JobTech's archives for the year before.
Employer context comes from SCB's company register, Bolagsverket's free weekly bulk annual
reports, Arbetsförmedlingen's industry varsel, employers' ATS career boards and TED contract
awards, unified in `organisations.json`. The board searches and filters by own technology stack
(CV matching removed), employer kind, place (Stockholms län default scope), role profiles and
level; an opened ad shows the whole text with names removed, similar ads, saved deadlines to
the calendar (`.ics`), and the employer's facts beneath it; ads can be saved, marked applied and
closed, and Watch employers (`#jobs?tab=upcoming`) lists career-board positions, TED awards and
hiring signals.

- Status: live. The `#jobs` work on `korv9/job-links` is merged (`#320`, `#321`): own stack with CV
  matching removed, similar ads, calendar deadlines, role profiles with Stockholm default scope,
  SCB register, Bolagsverket annual reports, industry varsel, TED awards, ATS career boards,
  hiring signals and `organisations.json`, running on 2-hourly GitHub Actions (`7 */2 * * *`).
- Code and data: `platform/{bronze,silver,gold}/job_assistant/`, `frontend/src/jobs/`,
  `worker/jobs.ts`, `docs/products/jobs/job-assistant.md`.
- Next: optional Bolagsverket API credentials (`BOLAGSVERKET_CLIENT_ID` /
  `BOLAGSVERKET_CLIENT_SECRET`) for `companies.py` live lookups only; SCB's company register and
  bulk annual reports already run from free weekly bulk files.
