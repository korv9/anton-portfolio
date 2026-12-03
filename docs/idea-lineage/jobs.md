<!-- Generated from the Idea Lineage journal. Do not edit; run npm run ideas:build. -->

# Jobs

## Current direction
Teknikstacken ersätter CV-matchningen. Passform anges som antal tekniker, aldrig i procent.

## Active decisions
- Withdraw the observatories from the site — 2026-10-21, `decision-2026-11-03-003`
  Politics, the labour market, Job Intelligence, wellbeing, the AI Act and the statute book are off the site. Every old address and /companies/* redirects to #what-does-it-even-mean. frontend/src/{compliance,companies,job-intelligence} stay unrouted because compliance:check and jobs:check read them.
- The job assistant is the second flagship, refreshed hourly with an 8 h SLA — 2026-11-01, `decision-2026-11-03-017`
  Subject job_assistant in pipeline.yml. Live owner functions wait on the D1 token permission.
- Keep the hourly GitHub refresh as the production scheduler until an always-on Airflow host exists — 2026-11-02, `decision-2026-11-03-018`
  Then set JOB_ADS_SCHEDULER=airflow and JOB_ADS_PUBLISH=r2. A host budget is not approved.
- Raw job-ad answers are LOCAL_ONLY, and push refuses to overwrite keys changed in the bucket — 2026-11-02, `decision-2026-11-03-019`
- Airflow-målet stängs utan värd dygnet runt; förslaget med kostnad räcker. — 2026-11-14, `decision-2026-11-14-006`
- Teknikstacken ersätter CV-matchningen. — 2026-12-01, `decision-2026-12-01-008`
  Teknikstacken ersätter CV-matchningen. Passform anges som antal tekniker, aldrig i procent.

## Latest findings
- Marknadsvyn visar arkivdata live efter #269; veckokortet och tid-till-stängning väntar på nästa jobs-release respektive… — 2026-11-14, `finding-2026-11-14-006`
- refresh-jobs, refresh-welfare och build-warehouse har fallerat sedan 2026-11-01, 11-03 och 11-13 av fyra separata orsaker. — 2026-11-17, `finding-2026-11-17-001`
  refresh-jobs, refresh-welfare och build-warehouse har fallerat sedan 2026-11-01, 11-03 och 11-13 av fyra separata orsaker. Leveransgruppen jobs har inte slÃ¤ppts sedan 2026-10-31.
- Allegora i produktion 2026-11-17 gav 1,52 s till fÃ¶rsta svarstext och 4,3 s till verifierat svar, mÃ¤tt som median av 8 frÃ¥gor. — 2026-11-17, `finding-2026-11-17-002`
- Bolagsverket publicerar gratis veckofiler med alla digitala årsredovisningar sedan 2020, och SCB:s register med SNI. — 2026-12-01, `finding-2026-12-01-012`
  Bolagsverket publicerar gratis veckofiler med alla digitala årsredovisningar sedan 2020, och SCB:s register med SNI. Det kräver inget konto.
- JobTechs arkiv för 2020 saknar organisationsnummer, så annonser per arbetsgivare och år börjar 2021. — 2026-12-01, `finding-2026-12-01-013`
- Varsel finns bara per bransch (SNI 2025-avdelning) och månad, inte per företag. — 2026-12-01, `finding-2026-12-01-014`

## Open questions
- Får `ml/jobs` migreras till `ml/experiments`, trots att det ändrar live-tilldelningarna? — 2026-11-11, `question-2026-11-11-001`
- Ska #269 mergas så att marknadsvyns arkivkort visas live? — 2026-11-14, `question-2026-11-14-005`
- Får jag ta bort Workerns CV-rutter och radera CV:t och profilerna i D1? — 2026-12-01, `question-2026-12-01-012`
