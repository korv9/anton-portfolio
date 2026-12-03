<!-- Generated from the Idea Lineage journal. Do not edit; run npm run ideas:build. -->

# Politics

## Current direction
Politics, the labour market, Job Intelligence, wellbeing, the AI Act and the statute book are off the site. Every old address and /companies/* redirects to #what-does-it-even-mean. frontend/src/{compliance,companies,job-intelligence} stay unrouted because compliance:check and jobs:check read them.

## Active decisions
- Open the concept layer with Concept Journey — 2026-10-07, `decision-2026-10-07-006`
  Follow one concept at a time through stories, philosophy, Riksdag speeches and the AI Act; the constellation stays as the exploring view.
- Withdraw the observatories from the site — 2026-10-21, `decision-2026-11-03-003`
  Politics, the labour market, Job Intelligence, wellbeing, the AI Act and the statute book are off the site. Every old address and /companies/* redirects to #what-does-it-even-mean. frontend/src/{compliance,companies,job-intelligence} stay unrouted because compliance:check and jobs:check read them.
- Riksdag moral-foundation shares stay unpublished until the owner's review passes the gate — 2026-10-22, `decision-2026-11-03-009`
  The owner labels tmp/mf-review.csv (300 sentence passages); python -m ml.moral.riksdag gate compares the single-rater F1 with the majority-gold English F1 before score may run.
- Startsidan ändras inte. — 2026-12-01, `decision-2026-12-01-007`
  Startsidan ändras inte. Bara projektsidan och menyn visar enbart Jobbsök och Allegora.

## Latest findings
- Future-oriented Riksdag speeches rose from 17.8 % (1994) to 21.9 % *(tentative)* — 2026-10-20, `finding-2026-11-03-002`
  Within future talk, security rose from 27 % to 39 % (break 2017) and crisis from 10 % to 18 % (break 2008). Limitation: the first run skipped session 1999/2000 through a six-digit regex, fixed in 71761a09, and 21.9 % is the partial year 2026.
- government_defeat failed the amended gate: 0.646 against title-procedure flags at 0.661 — 2026-11-01, `finding-2026-11-03-005`
  Difference -0.015 (-0.041 to +0.010), run 20261101-0258. It is off Cluster Visuals. polarization passed its speaker-shuffle retest: 33 of 33 sessions, mean AUC 0.649.
- `verify:delivery` var trasig. *(tentative)* — 2026-12-02, `finding-2026-12-02-001`
  `verify:delivery` var trasig. Skripten `data:check` och `politics:check` saknades i `package.json`. Nu kör `data:check` kontrollerna `export.py --check` och `features.py --check`.

## Open questions
- Får jag commita (först jobbarbetet, sedan fokuseringen) och öppna PR:er? — 2026-12-01, `question-2026-12-01-009`
