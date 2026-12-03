# Projects

What each project is, where it stands and what comes next, in the owner's words. This file is
Anton's: an agent reads it first and changes it only when Anton asks for the change in the
conversation. If the code disagrees with a line here, the agent reports the difference and leaves
the line alone.

What was decided and why: `docs/decisions/DECISIONS.md`. Where the last session stopped:
`docs/agents/CONTINUITY.md`. Per-project history: `docs/idea-lineage/`.

The site has two projects (decided 2026-12-01); every other project was removed with its code,
runs and data.

### jobs · Job search
Every open Data/IT job ad in Sweden, for one job seeker's search. Ads come from JobTech's
JobStream (every ten minutes with Airflow, hourly as fallback), a daily JobSearch sweep and
JobAd Links (other job boards, daily), with JobTech's archives for the year before. The board
searches and filters by technology, employer kind, place, role and level; an opened ad shows the
whole text, with names removed, and the employer's facts beneath it; ads can be saved, marked
applied and closed.

- Status: live. Technology filter and employer panel built 2026-12-01; a year of ads loaded. Own
  stack, the CV matching removed, similar ads, deadlines to the calendar and the employer's
  hiring, register, annual reports and industry varsel built on `korv9/job-links`, not merged.
- Code and data: `platform/{bronze,silver,gold}/job_assistant/`, `frontend/src/job-assistant/`,
  `worker/jobs.ts`, `docs/products/jobs/job-assistant.md`.
- Next: Bolagsverket's register facts once the API credentials arrive.

### ask-the-law · Allegora
Questions about Swedish law and the EU AI Act, answered with quotes checked word for word
against the legal text and retold as a fable with a moral. A search service on Cloud Run returns
the nearest paragraphs of every law and ordinance in force; a Cloudflare Worker streams the
answer and marks each quote once it is checked.

- Status: live.
- Code and data: `worker/ask.ts`, `worker/quotes.ts`, `frontend/src/lawqa/`,
  `platform/gold/allegora/`, `docs/products/allegora/allegora-gcp.md`.
- Next: not recorded.
