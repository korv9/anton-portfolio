<!-- Generated from the Idea Lineage journal. Do not edit; run npm run ideas:build. -->

# platform

## Current direction
Facit för branschklassningen märks av Claude, inte för hand, och redovisas som projektets tolkning.

## Active decisions
- SCB-certifikatet beställs inte. — 2026-12-01, `decision-2026-12-01-002`
  SCB-certifikatet beställs inte. Bransch tas fram med NLP.
- Namn i annonstexter tas bort med NER innan publicering. — 2026-12-01, `decision-2026-12-01-003`
  Namn i annonstexter tas bort med NER innan publicering. En text som inte är granskad publiceras inte.
- Facit för branschklassningen märks av Claude, inte för hand, och redovisas som projektets tolkning. — 2026-12-01, `decision-2026-12-01-004`

## Latest findings
- Annonser publicerade 2026-10-01 till 10-22 som stängdes före 10-23 saknas tills Q4-arkivet publiceras. — 2026-12-01, `finding-2026-12-01-004`
- granskningen av de 2 356 publicerade texterna visade att dagens regel missade: — 2026-12-01, `finding-2026-12-01-005`
- Den gamla regeln missade fackliga företrädare och namn före titeln. — 2026-12-01, `finding-2026-12-01-006`
  Den gamla regeln missade fackliga företrädare och namn före titeln. NER ersatte 3 194 namn i 549 annonser, och av 429 olika fullständiga namn var 2 inte personer.
- 1 391 av de 2 356 aktuella annonserna, alltså 59 %, kommer från konsult- eller bemanningsbolag. — 2026-12-01, `finding-2026-12-01-007`
- Bara offentlig sektor (27 av 28) och konsult/bemanning (56 av 60) klarar 85 %-spärren. — 2026-12-01, `finding-2026-12-01-008`
  Bara offentlig sektor (27 av 28) och konsult/bemanning (56 av 60) klarar 85 %-spärren. Branscher (32 av 56) publiceras inte.
- 59 % av de aktuella Data/IT-annonserna kommer från konsult- eller bemanningsbolag. — 2026-12-01, `finding-2026-12-01-009`

## Open questions
- Ska jag börja med att granska namn i annonstexterna eller med branschklassningen? — 2026-12-01, `question-2026-12-01-005`
  Ska jag börja med att granska namn i annonstexterna eller med branschklassningen? Mitt förslag är namnen först.
- Märker du cirka 100 arbetsgivare för hand som facit för branschklassningen? — 2026-12-01, `question-2026-12-01-006`
  Märker du cirka 100 arbetsgivare för hand som facit för branschklassningen? Jag kan förbereda en lista där du bara väljer bransch.
- Ska jag commita allt (Links, svep, historik, tekniker, arbetsgivare, namn, arbetsgivartyp, testbantning) och öppna en PR? — 2026-12-01, `question-2026-12-01-007`
