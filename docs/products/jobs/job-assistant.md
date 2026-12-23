# Job search

The job search is a public tool for one job seeker: every open Data/IT job ad in Sweden, from
Arbetsförmedlingen and other job boards, with the reader's own technologies as the measure of fit.
The fit is a count ("4 of 6 technologies in your stack"), never a percentage or a chance of being
hired. The CV matching it started with was removed on 2026-12-01.

## Architecture

| Layer                | What                                                                                                                                                                                                                                                                                                                                            | Where                                                                                    |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| Sources              | JobTech JobSearch (daily reconciliation) and JobStream (every four hours), JobAd Links (daily), JobTech's archives (yearly and quarterly), SCB's company register and Bolagsverket's annual reports (weekly bulk files), Arbetsförmedlingen's varsel statistics (monthly), employers' career boards (daily), TED contract awards (monthly), JSearch (daily, with a key) | `platform/bronze/job_assistant/`                                                         |
| Raw                  | Every answer with its provenance line; the ad store, the run log and the derived files below                                                                                                                                                                                                                                                    | `warehouse/raw/job_assistant/`                                                           |
| Bronze, silver, gold | Ads, ad events, runs, the Links snapshots and their tie to the store                                                                                                                                                                                                                                                                            | `platform/{bronze,silver,gold}/job_assistant/`                                           |
| Delivery             | `job-assistant/{ads,status,texts-remaining,time-to-close,features,employers,links,signals,organisations}.json`, checked, released as the group `job-assistant`                                                                                                                                                                                                | `export.py`, `features.py`, `signals.py`, `organisations.py`, `platform/configs/delivery/job-assistant.json` |
| Owner records        | The owner's marks (saved, applied, closed)                                                                                                                                                                                                                                                                                                      | Worker and D1                                                                            |

Open [Data Platform](../../platform/pipeline.md#data-platform) from jobBricks or follow "How was this job processed?" on an ad. The inspector links available source references, match rules and classification outputs to the published job. A missing trace means evidence was unavailable. The former architecture route opens generated model lineage.

The `job_assistant` build runs every four hours and reads stored secondary data. A separate `job_enrichment`
run every six hours updates those inputs. Both use the same writer lock. See the
[pipeline guide](../../platform/pipeline.md) for budgets, failure handling and recovery.

## The board

- Role and place come first (`ScopeBar.tsx`, `scope.ts`). Role is one of eight profiles (Data
  Engineer, Analytics Engineer, Data Analyst, BI developer, Data Scientist, ML Engineer, Frontend
  developer, Systems developer), each a set of role categories of `platform/helpers/job_roles.py`
  (`PROFILES`). Place is Stockholms län when none is chosen; the whole country (`place=sverige`),
  another county or a municipality of the chosen county is one pick away. Both live in the address,
  are kept when the view changes, and an old link's role category or `place=remote` still opens.
  The line under them says the choice and how many current ads it holds.
- Core technologies (`shares.ts`, `CoreShares.tsx`): at most eight languages, databases, cloud
  services and platforms, with the share of the current Platsbanken ads in the role and place
  whose whole text names each (`features.json`). External ads, removed, expired and duplicate ads
  are not counted. For Data Engineer, Databricks and Microsoft Fabric are always listed so they
  can be compared. The base is said; under 20 ads the shares are marked as uncertain, and an empty
  choice says so. A click adds the technology to My stack, which sorts and never changes a share.
- Lists: All (the default), Saved, Applied, Closed; free-text search. Saved, Applied and Closed
  hold every marked ad whatever the role and place. An old link's `list=good` opens All.
- Filters: required technologies (an ad must name all chosen), employer (consultancy or staffing
  firm or not), level and work form. Role, full remote work and level come from `features.json`
  `facts`, read from each ad by the rules in `platform/helpers/job_roles.py`: the role from the
  title first, junior wording, a senior or lead title, and the most years of experience asked.
  "Not senior" is no senior title and at most two years asked, so an ad that names no years does
  not pass. Each ad in the list names the chosen technologies it mentions.
- My stack (`stack.ts`, `StackPicker.tsx`): the reader picks technologies from the catalogue; the
  choice is kept in the address (`?stack=Python,SQL`) and on the device. An ad is strong when the
  stack covers at least two of its technologies and three quarters of them, possible at half,
  stretch at one, outside at none. "Learn next" lists the technologies that would make the most
  ads a good fit.
- An opened ad: the whole text with names removed, its technologies (those in the stack marked),
  similar ads (`similar.ts`: the most technologies in common), and the employer panel.
- Saved ads' deadlines download as an iCalendar file (`ics.ts`), built in the browser.
- Ads only other job boards carry (`links.json`) are listed with links to those boards, with
  JobTech's short summary but not the ad's text. Their technologies and facts come from the
  headline, the summary and the competences JobTech's enrichment found.
- Full remote is JobTech's workplace model "Distansarbete" where JobSearch gives it (the daily
  sweep sets it on every held ad), else full-remote wording in the text. Hybrid is on site.
- Watch employers (`?tab=upcoming`): see below.
- Account, CV matching & operations (`?tab=profile`, `ProfileView.tsx`, `AccountCard.tsx`, `CvPanel.tsx`, `Sections.tsx`):
  guests save marks, preferences and CV profiles in `localStorage`; signing in with Google (`GET /api/auth/google/login`,
  PKCE OAuth 2.0 with `HttpOnly` `__Host-session` cookie) syncs local marks via `POST /api/jobs/reviews/sync`
  and persists per-user reviews (`user_job_reviews`), preferences (`user_preferences`) and structured CV profiles
  (`user_cvs` via `GET/PUT/DELETE /api/jobs/cv`) in D1 (`0004_multi_user_accounts.sql`). Client-side CV parsing
  (`cvParser.ts`, synced from `platform/seeds/technology_patterns.csv` via `scripts/sync_taxonomy.mjs`) and
  explainable 0–100% matching (`cvMatch.ts`) run locally in the browser; raw CV text is optional and off by default,
  and `DELETE /api/auth/account` permanently removes the account and all D1 rows via `ON DELETE CASCADE`.
  Also shows the last fetch/publication timestamps and 7-day UTC run table (`status.json`). Legacy
  `Authorization: Bearer <JOB_ASSIST_TOKEN>` remains supported in `worker/jobs.ts` via `resolveActor()`.

### New jobs

`#jobbricks?tab=ads&view=new` lists the newest open ads per Swedish day, on phones and in shared
links. It reads the same merged vacancies as Map and List (`frontend/src/jobs/newJobs.ts`).

| Source says | Shown as |
|---|---|
| Publication date with a time | That day, with the time |
| Publication date only, or midnight | That day, without a time |
| Publication date later than our first sighting | The day it was first seen, "Published again" with the source's date |
| No publication date | "No publication date", below the days, "Found" with the day we first saw it |

- The day an ad was changed is never used.
- An old ad from a newly connected source keeps its old publication date, so it is not new.
- A date in the future is left out until it arrives.
- "Last 24 hours" counts hours for ads with a time. An ad with only a date is kept if any part of
  its day may fall within them. 7 and 30 days are calendar days.
- "All jobs" ignores the reader's filters. Changing a filter in the view switches to "Match my
  choices".
- "Since my last visit" keeps a cutoff in `localStorage` (`jobbricks-visit`): when the data of the
  previous visit was built. It moves only when complete data has loaded and the reader has been
  away for four hours, or when they choose "Mark all as seen". Ads found after the cutoff count,
  unless they were published more than a week before it. Where a source states only the day it was
  found, the day of the cutoff counts too: an ad may appear twice rather than be missed.

## Ingestion, duplicates and removal

`platform/bronze/job_assistant/ads.py` is scheduled every four hours in `refresh-job-assistant.yml`, as the
`job_assistant` subject of `platform/orchestration/pipeline.yml`. The first run reads every current Data/IT ad
from JobSearch, one publication day at a time over the last 190 days, longer than an ad stays
open, with the client in `platform/bronze/jobtech/ingest_jobs.py`. JobStream's snapshot is not used: it ignores the
occupation filter and returns about 40,000 ads. Later runs ask JobStream for every change since
the stored cursor, in windows of at most six hours, as `ingest_stream.py` does. JobStream indexes
some ads well after their own timestamp, later than the ten-minute overlap reaches back, so the
first run of each day repeats the JobSearch sweep and adds the current ads the store lacks; ads it
already holds are left to the stream. The gap was found by comparing the store with JobAd Links:
on 2026-12-01 the store held 2,414 of the 2,633 current Data/IT ads, and after the sweep 2,562 (the
rest are ads the search returns for Data/IT that JobTech files under another field). Each answer is
stored with its provenance line (`platform/helpers/storage/rawstore.py`) under its own source,
`job_assistant`, so its fetch log never mixes with the market subject's. These answers hold
recruiters' e-mail addresses and phone numbers before redaction, so `warehouse_store.py` never
pushes `raw/job_assistant/raw/` (`LOCAL_ONLY`); runs resume from the redacted `ads.json`. Earlier
pushes put `stream-*.json.gz` answers in the public bucket under `warehouse/raw/job_assistant/raw/`.
Found 2026-11-02; the push side is fixed, and the stored objects stay until the owner deletes them. The text projection and
contact redaction come from `platform/helpers/job_content.py`. E-mail addresses and phone numbers
("070 123 45 67", "073 - 123 45 67", "(08) 123 45 67", "+46 (0)70 123 45 67") become
"[kontaktuppgift utelämnad]". A name of two to four capitalised words becomes
"[kontaktperson utelämnad]" when a contact word or role comes before it ("Kontakta", "rekryterare",
"Unionen:") or a redacted contact detail sits beside it. Each run applies the current redaction to
stored texts as well, so a wider pattern covers ads stored before it, and the export refuses
`texts-remaining.json` with an e-mail address, phone number or marked name left.

The redaction has known limits. A one-word name stays, because it cannot be told from an employer
("Kontakta Försvarsmakten"). So does a full name with no contact word or detail beside it, and a
name made of words on the exclusion list for titles, teams and companies (`NOT_A_NAME`).

- The key is the JobTech ad id. A changed ad replaces its row when its content hash differs, and
  the old version is noted in the row's history. An unchanged repeat does nothing.
- Ads with the same employer, title and text hash under different ids form one duplicate group;
  the list shows the group once.
- A `removed` record sets the removed time. So does a change that moves the ad out of the Data/IT
  occupation field (history event `left_field`). The row stays so the owner's review status and
  note still have something to point at. An ad that comes back after removal is reopened.
- A passed application deadline sets `expired` in the list. JobTech gives the deadline as a
  Stockholm local timestamp, usually 23:59:59, and the ad expires when that moment has passed.
- The store is written atomically before the cursor moves. A run that stops halfway asks for the
  same window again, and the id plus hash rule makes that harmless.

### JobAd Links

`platform/bronze/job_assistant/links.py` adds the ads that other job boards share with Arbetsförmedlingen
(JobTech's JobAd Links): studentjob.se, ingenjorsjobb.se, thehub.io, ledigajobb.se, workmatch,
intenso and offentligajobb.se. JobTech publishes one snapshot a day of every current ad, about
40,000 ads in a 38 MB archive at `data.arbetsformedlingen.se/annonser/jobtechlinks/<day>.tar.gz`.
The search API is not used: it stops at offset 2,000 and its pages overlap.

- A day is fetched once. Its Data/IT extract (SSYK groups 2511–2519 and 3511–3515, about 3,100
  ads) is stored as `raw/job_links/data_it/<day>.jsonl.gz`; the archive is not kept, and its URL,
  SHA-256, size and row count are in the manifest line. Each run fetches the days published since
  the last stored one, at most 31.
- A snapshot with no Data/IT rows, under half the previous day's, or with an id twice is refused,
  and nothing is stored for that day.
- Silver turns the snapshots into one row per ad (`int_job_links_ads`): its latest content, the
  first and last day it was seen, the day it was removed and how many versions its content had.
- `int_job_links_dedup` ties each ad to the JobStream store. One whose links include a Platsbanken
  ad is matched on that id (`platsbanken`, about 2,300 of 3,100 current ads). One that links a
  Platsbanken ad the store does not hold is `platsbanken_not_in_store` (about 600): Links
  classifies occupations with its own model, and Arbetsförmedlingen files most of these under
  another field. Without a Platsbanken link, an ad with the same employer and headline key in the
  same municipality, published within 30 days, is `probable` (about 15). The rest, about 190, are
  `links_only`: ads only the other boards carry. Their text is a brief of about 250 characters;
  the full ad is behind the board's link.

## Security of writes

Reads of the delivered JSON files are public. Reads and writes of the owner's statuses and notes
sit next to named employers, so both require a Worker secret, `JOB_ASSIST_TOKEN`, sent as a bearer
token, and responses carry `Cache-Control: no-store`. The routes are in `worker/jobs.ts` under
`/api/jobs/`. The Worker compares the token in constant time, as SHA-256 digests, and refuses any
request whose `Origin` header names another site. A missing or wrong token gets 401 and changes
nothing. All job routes use the rate limit of 20 requests a minute per visitor, counted apart for
reads and writes (`jobs-read:<ip>`, `jobs-write:<ip>`) so public reads cannot use up the write
budget; without the `RATE_LIMITER` binding the routes answer 503. A body whose declared length is
over the 8 KB limit is refused before it is read, and a chunked body sent without a length stops
being read once it passes the limit (`readCapped`). There is no open write endpoint.

| Route                                     | Read (token)                              | Write (token)        |
| ----------------------------------------- | ----------------------------------------- | -------------------- |
| `/api/jobs/reviews`, `/reviews/<ad id>`   | owner only: all reviews, or one ad's row  | `PUT {status, note}` |

D1 holds one table, `records(kind, key, value, updated_at)` (`worker/migrations/0001_job_assistant.sql`;
`0002_remove_cv_records.sql` deletes retired `cv`, `draft`, `version` and `label` rows;
`0003_allow_preferences_kind.sql` widens the `kind` check constraint to allow `'preferences'`).

A secret token was chosen over Cloudflare Access because one person writes, Access would need a
Zero Trust application and policy for two routes, and the token works directly from the browser.
The owner pastes the token once per device under **Owner tools** (`?tab=about&owner`); the page
keeps it in `localStorage` and sends it only to the site's own `/api/jobs/` routes.

## Secrets

Every secret lives in the GitHub environment `anton-portfolio`; nothing is set from a laptop.

| Secret                                                            | Used by                                                                                            | Token permissions                                                                                                    |
| ----------------------------------------------------------------- | -------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `CLOUDFLARE_ACCOUNT_ID`                                           | `ops-setup-job-assistant.yml`, the scheduled run (`industry.py`)                                   | none; it is the account id (the repository variable `vars.CLOUDFLARE_ACCOUNT_ID` also works)                         |
| `CLOUDFLARE_API_TOKEN`                                            | `ops-setup-job-assistant.yml`; the scheduled run when there is no `CLOUDFLARE_AI_TOKEN`            | Account > D1 > Edit, Account > Workers Scripts > Edit and Account > Workers AI > Read and Edit, on this account only |
| `CLOUDFLARE_AI_TOKEN` (optional)                                  | `industry.py` in the scheduled run, through `data-subject.yml`, in place of `CLOUDFLARE_API_TOKEN` | Account > Workers AI > Read and Edit, nothing else                                                                   |
| `JOB_ASSIST_TOKEN`                                                | copied into the Worker by `ops-setup-job-assistant.yml`                                            | none; a long random value, also pasted on `?tab=about&owner`                                                         |
| `JSEARCH_API_KEY` (optional)                                      | `jsearch.py` in the scheduled run, through `data-subject.yml`                                      | a RapidAPI key subscribed to JSearch; without it the step stores nothing                                             |
| `BOLAGSVERKET_CLIENT_ID`, `BOLAGSVERKET_CLIENT_SECRET` (optional) | `companies.py` in the scheduled run                                                                | Bolagsverket's open API client; without them the bulk files alone are used                                           |

With a single Cloudflare token (chosen 2026-10-25), the scheduled run uses `CLOUDFLARE_API_TOKEN`
for Workers AI. That token also has D1 Edit and Workers Scripts Edit, which an unattended scheduled
run does not need. Adding a Workers-AI-only `CLOUDFLARE_AI_TOKEN` narrows the scheduled run to that
token without any code change.

The R2 secrets the other subjects use are in the same environment. The D1 database `job-assistant`
is bound in `wrangler.toml`; re-running `.github/workflows/ops-setup-job-assistant.yml` from `main`
applies any pending migrations in `worker/migrations/` and updates `JOB_ASSIST_TOKEN` in the Worker.
Without `JOB_ASSIST_TOKEN` the public board still runs and marks stay in `localStorage` on the device.

## Monitoring

The heartbeat checks successful ingestion, active publication and the JobStream cursor in the
verified release against eight hours. Identical releases retain their original publication time.
The reconciliation gate counts keyed collections including ads and links. A loss over 30% from
at least 100 rows blocks publication. Inspect source status and the export checks before retrying.
The ten scheduled job runs in the week ending 15 December 2026 at 20:39 UTC had nine gaps
over eight hours. The heartbeat also ran infrequently. The reason for the gaps is unknown.

### Saved jobs across releases

D1 keys reviews by user and displayed job ID. Platsbanken uses the ad ID. The client prefixes
external IDs with `links-`, including ATS and JSearch IDs. ATS derives its ID from the URL.
The preferred source can change when a higher-priority match appears or disappears. A title
edit can change grouping and a URL edit can change the ATS ID. Closing a job can remove it
from the view while its review remains stored.

The export supplies `review_aliases` for unambiguous strong matches such as a shared requisition
or application URL. The client can reuse a single saved key for reads and edits. It leaves
conflicting saves separate. Fuzzy matches and IDs missing from the current input remain unresolved.
Before changing identifiers, build a shadow history keyed by source and external ID with first-seen
dates. Compare merges and splits across releases, review conflicts, then trial dual reads per user.
Keep writes on the original key until statuses, notes and counts reconcile. Disable alias lookup
to roll back. No D1 rewrite is part of this change.

## Test plan

One test runs the pipeline end to end on synthetic answers
(`platform/tests/job_assistant/test_pipeline.py`):

- The JobStream store fetches incrementally, and an overlapping repeat adds nothing.
- Copies point at one id, and contact details are redacted before a row is stored.
- A late, older event never undoes a newer one, and a removal keeps the row.
- The cursor never moves back, and a failed window is read again.
- The daily sweep adds only missing ads, once a day.
- The feature catalogue counts each ad once, and a sole trader's number never keys an employer.
- A full name and its later first name are replaced, a tool and the employer's name are kept, and
  an unchanged ad sent again keeps its checked text.
- JobAd Links stores a day once, keeps Data/IT, and refuses a shrunk day or an id twice.

The board has one browser test (`frontend/tests/job-board.spec.ts`) and the query logic one unit
file (`frontend/tests/unit/job-assistant.test.ts`). The security tests stay:

- writes need the owner token (`worker/jobs.test.ts`);
- Vite denies private filesystem artifacts (`frontend/tests/job-profile-access.spec.ts`).

## People's names

`job_content.redact` replaces e-mail addresses, phone numbers and the names that a contact word
marks. It misses some names:

- a name written before its title ("<name>, Sektionschef");
- the union representatives that public employers list;
- a first name on its own ("kontakta <first name>").

`platform/silver/job_assistant/names.py` finds these with a Swedish NER model
(KBLab/bert-base-swedish-cased-ner, MIT licence, pinned revision) and writes `[namn utelämnat]`
in the stored text, before matching quotes it.

- A name is two to four capitalised words on one line, with a score of at least
  0.9. A later lone first name of such a name is replaced too. The model's one-word answers were
  mostly tools, such as Jenkins and Kafka, and are not used.
- The employer's own name is kept, and so are the two strings that recurred across three or more
  employers (`NOT_PEOPLE`).
- Run over the store on 2026-12-01, it replaced 3,194 names in 549 ads. Of 429
  distinct full names, two were not people.
- It runs in the scheduled subject. Each run
  checks up to 400 rows, newest first; a full pass of the store took 11.5 minutes on CPU.
- `export.py` leaves out the text, and the quoted detail, of an ad not yet
  checked. Its id goes to `texts-remaining.json` `withheld`, and the ad links to Platsbanken
  meanwhile.
- A checked row keeps `source_hash`, the hash of JobTech's own text. An
  unchanged ad sent again therefore keeps its checked text.

The archive rows under `raw/job_assistant/history/` are not checked. They are never shown as text
on the site.

## Technologies and employers

`platform/bronze/job_assistant/history.py` stores the year before the store. It reads JobTech's archives
(a finished year's file, or the current year's quarters) and keeps their Data/IT ads, as public
rows with contact details redacted, in `raw/job_assistant/history/<archive>.jsonl.gz`. An archive
is read again only when JobTech replaces it (its size and Last-Modified are in the manifest).
Archives have no removal date, so an archived ad is never counted as open.

The archives end at the last published quarter, and the store began on 2026-10-23 with the ads
still open then. Ads published in between and removed before 2026-10-23 are missing. JobStream
returns them without text, and no stored stream answer holds one. `features.json` names these
days in `window.gap` until the next quarterly archive covers them.

The archives' `description.text` leaves out an ad's bulleted lists, where requirements and tools
mostly stand, and JobSearch no longer serves closed ads. Of the 752 ads in both sources on
2026-12-01, the archive text named Python in 106 and the store's text in 173. Archive and store
texts are therefore never compared with each other. Each archive row is tagged with its features
and role once, when it is stored, and tagged again without a download when the vocabulary changes.

`platform/silver/job_assistant/features.py` runs after `export.py`. It writes two files over the last
365 days, with an ad in both sources counted once, as the store has it.

`job-assistant/features.json`:

- Every skill of the vocabulary (`platform/helpers/job_skills.py`, reading
  `platform/seeds/technology_patterns.csv`) that an ad names in its headline or text, with:
  - its share of the store's ads and its open ads, from the whole text;
  - the role families it marks (a log odds ratio against the other ads, z of at least 2);
  - a trend inside the archives: their first three full months in the window against their
    last three (`trend`). On 2026-12-01 that was December to February against July to September:
    Databricks went from 0.99 % to 1.41 % and Terraform from 1.83 % to 2.83 %, while Angular fell
    from 2.61 % to 1.98 %.
- The features of each ad on the board. The **Technology** filter (`?skill=Databricks`) and the
  technology buttons in an ad read this.

To expand the vocabulary without guessing, `platform/silver/job_assistant/skill_candidates.py`
reads JobTech Taxonomy's IT skill concepts and Stack Overflow's popular tags, counts terms in the
JobStream store that `platform/helpers/job_skills.py` does not yet match, and writes
`tmp/skills/candidates.tsv` for manual review (`platform/seeds/technology_patterns.csv` is never
edited automatically).

### Register, annual reports and industry notices

All free, without an account. `register.py` and `annual_reports.py` are paused during an
[open incident](../../platform/pipeline.md#open-incident-bolagsverket-bulk-files); the files already
stored stay in use:

- `register.py`: SNI 2025 industry codes, legal form and activity per employer from SCB's company
  register (Bolagsverket's weekly `scb_bulkfil.zip`), named from SCB's `sni-2025.xlsx`.
- `annual_reports.py`: net turnover, the year's result and average employees per financial year,
  read from the digitally filed annual reports in Bolagsverket's weekly bulk files (iXBRL, from
  2020). The enrichment run selects years from 2023 and limits each batch to four files,
  300 seconds and 0.5 GB, including failed transfers. Older years need an explicit `--from-year`.
- `varsel.py`: people concerned by notices of redundancy per SNI 2025 section and month, from
  Arbetsförmedlingen's monthly national series. It is the industry's figure, and the panel says
  so: varsel per employer is not open data.
- `companies.py` reads the same register facts and reports through Bolagsverket's API when the
  credentials `BOLAGSVERKET_CLIENT_ID` and `BOLAGSVERKET_CLIENT_SECRET` exist; its answers take
  precedence.

The employer panel shows the industry, Data/IT ads per year since 2021 (`history.py` counts the
archives per employer), the industry's varsel, and the annual reports' employees, turnover and
result per year, with the change in employees between the last two reports.

### Employer kind

Registered SNI codes from SCB do not separate IT consultancies and staffing firms (which hire people
to place at client companies) from direct product employers. To power the **Employer** filter and
tag public bodies, `platform/silver/job_assistant/industry.py` classifies each employer from its
organisation number and own ads; the first step that answers decides:

1. Public: the organisation number's group digit is 2.
2. Consultancy or staffing firm, by the employer's name ("Consulting", "Bemanning") or by its ads
   speaking of clients and assignments at least once per ad.
3. For the rest, gemma on Workers AI picks a consultancy or staffing firm or an industry from the
   employer's name and the sentences that describe the company. An answer counts only when gemma
   quotes words that are found in that text. A text is asked about once, at most 60 employers a
   run, inside the project's neuron cap.

The labels in `industry_labels.csv` are this project's reading of 147 employers, not a register:
the 60 with the most ads and 90 drawn at random. Three said too little to label. A class is
published only when at least 85 % of at least 20 labelled answers are right. On 2026-12-01 this
held for public (27 of 28) and for consultancy or staffing (56 of 60). The industries did not pass
(32 of 56 right), so they stay in `raw/job_assistant/industry.json` and are not shown.

The consultancy and staffing firms posted 1,391 of the 2,356 current ads. The board has an
**Employer** filter with two options. The second one is "not known as" a consultancy or staffing
firm, because the employers gemma has not yet been asked about count there too.

`job-assistant/employers.json`:

- Per legal entity, keyed by organisation number, combining its ads in both sources with SCB's
  register and Bolagsverket's annual reports (top technologies from the store's ads only):
  - the sector, from the number's group digit;
  - `intermediary` (whether `industry.py`'s gate classifies it as a consultancy or staffing firm);
  - ads per month over the months the window covers, open ads, roles, top technologies and
    municipalities;
  - the median days its removed ads stayed up, over at least three;
  - `sni` and `section` from `register.py` (SCB's SNI 2025 codes) and `years` from
    `annual_reports.py` (net turnover, result and average employees per financial year), with
    `companies.py` API results taking precedence when Bolagsverket API credentials exist.
- Top-level `varsel` (`varsel.py`) holds monthly national redundancy notices per SNI 2025 section,
  and `history` (`history.py`) counts Data/IT ads per employer and year since 2021.
- It feeds the "About the employer" panel under an ad.
- Sole traders are left out, and no workplace or address is published.

## Watch employers

The tab `#jobs?tab=upcoming` has two views, both filtered by the board's role and place and by a
period (`days`: 30, 90 or 365; 90 by default).

**Upcoming jobs** (`WatchJobs.tsx`) keeps two kinds of evidence apart:

- Open on career boards (verified): positions open on the latest day of an employer's own career
  board (`organisations.json` `positions`, from `career_positions` in
  `platform/gold/job_assistant/organisations.py`), with the source, the day first seen and the
  place. `platform/gold/job_assistant/places.py` (`matcher`) maps a position's own location text
  to a known ad municipality (longest whole-word match); a head office is never used, and a text
  that names no municipality (such as `"Remote"` or a country) is shown only for the whole country,
  as "Place not stated".
- Signals: when the model passed its gate, its chance, in percent, of a new Data/IT ad on
  Platsbanken within 60 days (`signals.json`, `platform/gold/job_assistant/signals.py`), labelled as
  a model result. A signal is placed and given a role by the employer's own earlier ads
  (`employers.json` municipalities and roles), not by its registered address.

A name opens the board filtered on the organisation number.

### New contract awards

The second view of the tab, **New contracts** (`AwardsFeed.tsx`), lists the TED awards in
`organisations.json` newest publication first, whatever the supplier's other events.

The place is where the contract is performed: `platform/gold/job_assistant/places.py` (`performed`)
maps each lot's eForms `RealizedLocation` (`ted_results.py`, schema 3) from Swedish NUTS 3 codes
(`SE110`–`SE332`) to JobTech counties (`Stockholms län`, etc.), or marks `national` (`anyw-cou` /
`SE`) or `eea` (`anyw-eea` / `anyw`); broader NUTS 1/2 codes and missing locations are `unknown`.
The buyer's and the supplier's addresses are never used. A contract performed anywhere in Sweden or
the EEA matches every place; one with `unknown` place is left out of a county until the reader asks
for it. The role is a
reading of the procurement's own text (`contract_roles` in `job_roles.py`), shown with the word
found and labelled as not a vacancy. Each shows
the procedure's title, the buyer, the supplier (its name opens it by organisation number, with or
without ads), the lots it won (with their titles where the eForms notice gives them), whether it
is a framework agreement, a signed contract or an award decision, the dates named for what they
are (published in TED, awarded, signed), the value of its own tenders only where the notice states
one, and the notice in TED. A notice read only from the search answer says that its lots and
winners are not verified.

Two kinds of evidence for a technology are kept apart, both read with the one vocabulary:

- In the procurement documents: the procedure's and lots' titles and descriptions from TED's
  search answer (`title-proc`, `description-proc`, `title-lot`, `description-lot`;
  `int_ted_notice_skills`), with the words found. On 2026-12-03, 144 of 2,548 notices named one;
  procurement texts mostly describe services, not tools.
- In the supplier's own ads: the technologies its Platsbanken ads named (`bridge_job_ad_skill`,
  `mart_organisation_skill`): store ads from their whole text, archive ads from `history.py`'s tags.

With a stack (`?stack=`), only awards matching it on either evidence are listed, and each says
whether the supplier has an open ad naming the stack now, per source (Platsbanken, other boards
from their headline, summary and competences, its career board from the position titles), or that
none was observed, or that its career board is not covered.

#### The next source, and how to tell it helps

Every award line keeps its original id (`publication_number`, `result_id`, `tender_id`), its
source link (`source_url`, the notice in TED) and when this pipeline first held it
(`first_observed`). A second source of awards or company news joins the same way:

- A Swedish notice database (the registered databases that publish notices below the EU
  thresholds, such as e-Avrop, Mercell/Tendsign or Kommers Annons): a bronze ingest under
  `platform/bronze/job_assistant/` that stores each answer with `rawstore.store` (URL, time,
  SHA-256), an optional `subjects.job_assistant` step with `ok_exit: [3]` in `pipeline.yml`, a
  staging model at the award line grain with a `source` column and the source's own ids, and a
  union into `int_ted_award_lines` keyed by the supplier's organisation number. A notice seen in
  both TED and the database is the same procurement when its procedure id matches; until that is
  verified both stay, each with its source.
- Companies' press releases: the same ingest and provenance, matched to an organisation by
  its number or a verified domain, as events beside the awards in `organisations.json`; a name
  match alone stays unresolved.

What to measure, per month, from `int_ted_award_lines`, `mart_organisation_skill` and `fact_job_ad`:

- unique relevant awards: notice and supplier pairs whose procurement documents or supplier ads
  name the stack;
- newly found employers: suppliers whose first event in the job search is an award, with no ad,
  Links ad or career board before it;
- lead time: days from an award's `first_observed` (for history, its publication in TED) to the
  supplier's first relevant ad after it.

A baseline on 2026-12-03, for the 365 days before: 3,661 award pairs to 1,413 suppliers; 2,121
suppliers known only from awards; 700 of the awards were followed by a Data/IT ad from the
supplier, after a median 27 days (quartiles 7 and 71), counted from the publication in TED.

- Model: a logistic regression per employer and origin day over its ads in the 30 and 90 days
  before, days since its last ad, its ads the year before, its TED awards in the 180 and 365 days
  before, whether it is a public body, and its JobAd Links ads (all boards, and those not on
  Platsbanken) first seen in the 90 days before. It reads the employer star below. At each origin
  only the employers known by then take part (an ad in the window before it, ads the year before,
  or an award the year before). Origins every 14 days inside the 365-day window and outside the
  gap between the archives and the store.
- Gate: trained on the earlier origins, tested on origins whose outcomes start after the
  training outcomes end. AUC at least 0.70 and not below ranking by recent ads alone, Brier
  below the base rate's, mean prediction within 5 points of the observed rate. A failed gate
  publishes the gate and no employers, and the tab says there is no forecast. On 2026-12-02:
  AUC 0.885 against 0.804, Brier 0.083 against 0.136, calibration +0.7 points. JobAd Links
  raised the AUC from 0.877 and is the largest weight; the TED features did not change it.
- Career boards (`ats.py`, `ats_adapters.py`, `ats_discover.py`): Teamtailor (RSS + custom domains),
  Greenhouse, Lever, Ashby (`?includeCompensation=true`), SmartRecruiters (closed by its `robots.txt`, see `ROBOTS_CHECKED`), Recruitee, Workable,
  Personio, Varbi, Workday CXS, Jobylon, Breezy HR, ReachMee and public schema.org `JobPosting`
  (`jsonld_career_page`) feeds. Postings strip HTML and redact contact PII (`job_content.redact`)
  before storing `description`, `department`, `employment_type`, `workplace_model`,
  `application_deadline` and `compensation`; `bridge_job_ad_skill` and `export.py` extract skills and
  facts from both title and redacted description while keeping `links.json` compact (`brief <= 280`
  chars).
  - **Prioritized full-organisation discovery (`ats_discover.py`):** maintains a stateful queue across
    all organisations in `dim_organisation`, ad stores and TED awards in
    `warehouse/raw/_state/ats_discover_state.json` (Priority 1: orgs with ads/observed URLs or seeds;
    Priority 2: TED award winners or high hiring signals; Priority 3: remaining orgs by size/revenue)
    with revisit windows (`30d` for `no_board`, `90d` for `found` unless a board returns `404`/`410`)
    and configurable batch size (`--max-orgs` / `ATS_DISCOVER_MAX_ORGS`, default 50 per enrichment run, larger through
    `run-subject.yml`'s `ats-max-orgs`, plus
    `--discover-only` for catch-up sweeps). Each organisation runs a three-step SSRF-validated,
    `robots.txt`-respecting detector: observed ad URLs → company domain & internal career pages
    (ATS embeds, RSS, JSON-LD `JobPosting`) → normalized slug probing fallback.
  - **High-scale conditional polling (`ats.py`):** stores `ETag` and `Last-Modified` per board in
    `warehouse/raw/_state/board_state.json`, sending `If-None-Match` / `If-Modified-Since` so
    `304 Not Modified` boards reuse cached positions without re-parsing. Default capacity is
    `--max-boards 3000` with tightened Tier 0 (`percent >= 70`, `horizons.7d >= 45`,
    `horizons.14d >= 55`, or `verified_reference`/`strong_inferred` contract matches).
  All Swedish ATS roles are kept in `dim_job` with `is_data_it: bool` (`links.py` supports
  `--all-ssyk` / `JOB_LINKS_SCOPE=all`, defaulting to Data/IT).
- TED (`ted.py`): contract award notices (`notice-type=can-standard`; corrections and contract
  modifications are not read) with a Swedish buyer under CPV 72000000 or 48000000 (the term
  matches every sub-code), per publication month since two years back. The search answer gives a
  notice's winners, lots, names and contracts as separate lists that are not paired: notice
  834667-2026 has nine winner identifiers over four lots, with the names repeated per lot.
- TED results (`ted_results.py`): each notice's eForms XML, from TED's daily packages
  (`https://ted.europa.eu/packages/daily/<year><issue>`, every notice of one Official Journal S
  issue, about 17 MB; the issue is the search answer's `ojs-number`), at most 12 packages a run,
  new notices first, then notices stored with an older projection. The notice's own page answered
  GitHub's runners with an empty 200 in run 47139994091 (0 of 400 read; the search API answered),
  so it is only asked for a notice a package lacks. A notice that fails is not stored and stays to
  do; `raw/ted/results_status.json` gives each failure's status, content type, bytes and XML root,
  and the coverage: wanted, current, new left, older projections left. Each notice is projected
  to its relations and stored as `raw/ted/results/<number>.json` with `source_url` (the package
  and the file in it) and `first_observed` (when this pipeline first held it), without any
  contact or address:
  lot result (`selec-w` a winner chosen, `clos-nw` or `open-nw` none) → winning tender (its value,
  BT-720, and lot) → tendering party (one or more organisations, the group lead marked) →
  settled contract (award decision BT-1451, signing BT-145, contract reference, framework
  indicator). On 834667-2026 this gives TEN-0001 → TPA-0007 → Accenture AB 5566080668, contract
  23.3-14463-2025-001, decided 2026-08-14, signed 2026-09-14, as the XML states.
- JSearch (`jsearch.py`, RapidAPI `/search-v2`): six role queries for Sweden, last week, the first
  ten each, once a day (about 180 of the free plan's 200 requests a month). Stores daily snapshots
  in `raw/job_jsearch/positions/<day>.jsonl.gz` (plus `jobs.json` for ATS board discovery) with
  unambiguous `organisation_number` ties, staged via `stg_jsearch_ads` and `int_jsearch_ads`.

### Employer star

Every employer fact is keyed by the legal organisation number (`organisation_number()` in
`platform/macros/employers.sql`: hyphen, SCB's 16 and SE…01 taken off, group digit and Luhn
checked; a person's number is never a key). Gold, tag `job_assistant`:

| Model                       | Grain                                 | Source                              |
| --------------------------- | ------------------------------------- | ----------------------------------- |
| `dim_organisation`          | organisation number                   | every fact below and SCB's register |
| `dim_date`                  | calendar day, to at least 60d ahead   | generated                           |
| `dim_location`              | country, municipality, region (+ unknown) | `int_job_ad`                    |
| `dim_job`                   | unique vacancy across all sources     | `vacancy_dedup.py` (`int_canonical_jobs`) |
| `fact_job_ad`               | ad per source (Platsbanken, Links, ATS, JSearch) | `int_job_ad`             |
| `bridge_job_ad_skill`       | ad and detected technology skill      | `int_job_ad` + `technology_patterns` |
| `fact_organisation_ads_yearly` | organisation number and year       | `history.py` counts from 2021       |
| `fact_ted_award`            | TED notice and winning organisation   | `ted_results.py`, else `ted.py`     |
| `fact_career_board_daily`   | career board and day                  | `ats.py`                            |
| `fact_job_lifecycle_event`  | canonical/source lifecycle event      | `int_job_assistant_ads`, ATS, Links, JSearch |
| `fact_source_run`           | Bronze source run log                 | `int_source_runs`                   |
| `fact_contract_job_match`   | TED award and canonical job (`-7..90d`) | non-causal explainable scoring    |
| `mart_source_performance`   | source and window (`7d`/`30d`/`all`)  | `fact_job_ad`, `int_source_runs`    |
| `mart_source_coverage_gap`  | region, SNI section or occupation     | `dim_job` vs official reference     |

`dim_organisation` carries the name and its source, the registered name, every alias, sector
from the group digit, legal form, SNI and section (`register.py`), the latest annual report's
turnover, result and employees (`annual_reports.py`), the kind that passed `industry.py`'s gate,
and counts of ads, open ads, career boards and awards. `mart_organisation_current` adds what is
open now per source and the day each was read; `signals.py` and `organisations.py` both read it. dbt tests: unique
keys, every fact's key in `dim_organisation`, every ad's day in `dim_date`, one
`mart_organisation_current` row per organisation, and the eForms awards reconciled with their
award lines (`platform/tests/job_assistant/assert_*.sql`).

A local build on 2026-12-03 from the R2 raw files (JobStream store, 364 JobAd Links snapshots,
80 career-board days, 3,016 TED notices with their eForms XML):

- 9,255 organisations, 9,198 with a name (ads 2,547, TED 2,121, register 4,530); 248 with both
  ads and TED awards, 3,033 with an annual report. The 57 without a name are known only from an
  annual report or the industry file.
- 45,034 JobAd Links ads, each once in `fact_job_ad` (`source = 'job_links'`): 6,103 take the linked JobStream ad's
  number, 36,118 a name tie, 2,813 stay unresolved; 66 of the 188 ads only other boards carry
  open the employer panel.
- TED: 14,802 award lines over 3,016 notices; 8,635 winning organisation and notice pairs, the
  same set the search answer gives, now with lots, 3,256 decision and 2,747 signing dates, and
  2,929 values put on one winner. 1,710 notices have several winners, 113 lines are consortium
  members, 1,253 winning lines name a foreign or unkeyed identifier, and 26 winning tenders name
  no organisation at all. 85 tenders sit in lots closed without a winner (4585-2025).
- Two builds from the same files give the same rows in every model above and the same
  `organisations.json` and `links.json`.

`job-assistant/organisations.json` (`platform/gold/job_assistant/organisations.py`) is the single
lookup read by the board, the employer panel and Watch employers:

- Top-level fields: `schema_version`, `generated_at`, `sources` (latest observed day per source:
  `ads`, `elsewhere`, `career_board`, `ted`), `ted_coverage` (`notices`, `eforms`), `method`,
  `unnamed` (count of organisations known only by number, omitted) and `organisations` (keyed by
  10-digit legal `organisation_number`).
- Per organisation entry: `name`, `name_source` (`ads`, `career_board`, `ted`, `register`),
  `legal_name` (SCB's registered `Namn`), `aliases`, `sector`, `intermediary`, `open` (`{ads,
  elsewhere, career_board}`, with `career_board` null when no board answered on the latest day),
  `last_ad`, `career_boards`, `awards` (up to 5 latest TED awards with `publication_number`,
  `published`, `decided`, `signed`, `buyer`, `buyer_number`, `lots`, `winners`, `framework`,
  `value`, `currency`, `source`, `title`, `kind` (`framework`/`signed`/`award`), `lot_titles`,
  `skills`, `url`, `first_observed`, `place` (`{scope, counties}`), `roles`), `skills` (`asked`: up
  to 12 technologies most named in its Platsbanken ads; `open`: per technology `[open_platsbanken,
  open_elsewhere, open_career_board]` from `mart_organisation_skill`), and `positions` (up to 20 open
  career-board Data/IT positions with `title`, `url`, `first_seen`, `role`, `location`,
  `municipality`, `county`).

### Keys, names and dates

| Thing                   | One row is                                            | Stable key                                                       |
| ----------------------- | ----------------------------------------------------- | ---------------------------------------------------------------- |
| Source ad (JobStream)   | one JobTech ad id, its latest content                 | `ad_id` (JobTech id); a content change is history                |
| Source ad (JobAd Links) | one Links ad over every snapshot day                  | `link_id` (JobTech Links id)                                     |
| Board ad                | a store ad, or a Links ad no store ad stands for      | the JobTech id, or `links-<link_id>`                             |
| Legal organisation      | a Swedish legal entity                                | `organisation_number` (ten digits, Luhn checked)                 |
| Career board            | one employer's board on one system                    | `board` (system and slug), per `day`                             |
| TED notice              | one contract award notice                             | `publication_number`; `procedure_id` groups a procedure          |
| Lot result              | one lot's outcome on a notice                         | `publication_number`, `result_id`                                |
| Award line              | a winning tender and one organisation in its party    | `publication_number`, `result_id`, `tender_id`, `tenderer_ref`   |
| Technology              | one entry of `platform/seeds/technology_patterns.csv` | the `skill` value, never renamed (also in `?skill=`)             |
| Role                    | one role family of `helpers/job_roles.py`             | the role key (`data_engineering`); `ROLE_NAMES` holds the labels |

- An ad's own employer name is shown on the ad as written. The organisation's **name** is
  `dim_organisation`'s, the same in the employer panel, Watch employers and `signals.json`: the
  name its own ads use most (ties: the latest ad's, then the first alphabetically), else its
  career board's, else the TED winner name, else SCB's registered name (`name_source` says
  which). The **registered name** is SCB's `Namn` as SCB writes it. **Aliases** are every name a
  source wrote for the number; a name ties a JobAd Links ad to a number only when the store's ads
  tie that name to exactly one number, else it stays unresolved.
- `?org=<organisation number>` filters the board on one legal entity, whatever name its ads use;
  the employer panel and Watch employers link with it. An older link with the name in `?q=` still
  searches the text.
- Kind (public, consultancy or staffing) comes from `industry.py`'s gate, sector from the
  number's group digit, legal form and industry (SNI) from SCB's register; they are kept apart,
  and size is not known.
- TED dates: `published_date` is the notice's publication in TED, the first day the award was
  public and the date the forecast counts an award from; `winner_decision_date` and
  `contract_signed_date` are the contracts' own dates. `awarded_value` is set only when every one
  of the organisation's winning tenders states a value in one currency and was tendered by the
  organisation alone; a consortium's tender, the notice total (`notice_value`, BT-161) and a
  framework maximum (BT-118, BT-709) are never put on one winner. A framework agreement's calls
  are not observed. Until a notice's XML is read, its rows come from the search answer
  (`result_source = 'search'`), with no lots, decision, signing or value.

### Robustness

- Secondary sources update independently of publication. A failed refresh records a warning.
  A verified older snapshot remains usable. Staging uses `raw_or_empty` for absent optional inputs.
- TED checks each month's notice count against `totalNoticeCount`. ATS needs paired board
  and position snapshots. Failed boards can carry prior positions for up to three days.
  A failed poll alone cannot establish closure.
- JobStream needs a usable cursor and store after bootstrap. A malformed required response
  stops the build. Name checks save every 100 ads. Export withholds unchecked texts.

## Market view

The tab `#jobs?tab=market` shows the market around the ads, from published files only. A card
whose file is missing, or whose figure falls under its volume limit, is left out.

| Card                                      | File                                                                             | Built by                                             |
| ----------------------------------------- | -------------------------------------------------------------------------------- | ---------------------------------------------------- |
| New ads this week against the week before | `jobs/market-weekly.json`                                                        | `mart_market_weekly`, `export_market.py`             |
| Median days from publication to removal   | `job-assistant/time-to-close.json`                                               | `mart_job_ad_time_to_close`, `export.py`             |
| Largest rise in a technology's share      | `jobs/skill-trends.json`                                                         | `mart_skill_trends_monthly`, `export_job_history.py` |
| New ads per week, month and year          | `jobs/market-weekly.json`, `jobs/market.json`, `jobs/ads-{week,month,year}.json` | `mart_job_ads_periods`                               |
| Technologies rising and falling           | `jobs/skill-trends.json`                                                         | as above                                             |
| Words and phrases rising and falling      | `jobs/rising-terms.json`                                                         | `platform/gold/jobs/rising_terms.py`                 |
| Employers that posted the most IT ads     | `jobs/employer-top.json`                                                         | `mart_job_employer_top`, `export_employer_top.py`    |

- Weeks are ISO weeks. A week, month or year that is not complete is marked and never
  compared; an absent period breaks the line.
- Time to close counts the Data/IT ads removed in the last 30 days, split into removed before
  the deadline and ran to the deadline. A median needs at least 20 ads. The yearly archives carry
  no removal date (`removed_date` was empty in all 88,054 Data/IT payloads of branch run
  43532360591), so there is no longer history. Long-running ads weigh more than in a full cohort.
- Technologies compare the latest complete month with the same month a year before, in
  percentage points, for rows with sufficient volume. The key figure also needs 100 ads of the
  role in both months: in run 43535161468 that was Kubernetes for software developers, 68 of 386
  ads in December 2025 against 61 of 528 a year before, +6.1 points.
- Words and phrases compare the latest 12 complete months with the 12 before by weighted
  log-odds (`platform/gold/jobs/log_odds.py`). Function words, numbers,
  ad boilerplate, employer and place names, and terms one employer wrote more than a third of are
  left out; at most 30 per side, with counts. No ad text is published.
- The employer list holds the 20 that posted the most IT ads, name and count only, legal entities only
  (sole traders, whose organisation number is a personal identity number, are left out). The
  list counts who posted the ad, often a staffing or consultancy firm, not who hires. While the
  latest year covers the same months as the latest 12, one list is shown.
- Publication refuses a drop of 30 % or more in these files at any size, counting nested items
  (`count_rows` in the delivery spec).
- Hand-review precision figures are not shown here.

The archive files are rebuilt by `refresh-job-analysis.yml`. Dispatched on another branch it
builds and exports without publishing and uploads the files as an artifact.

## What v1 leaves out

- Occupation fields other than Data/IT.
- More than one user, accounts or Cloudflare Access.
- Cover letters, automatic applications and any chance-of-hire figure.
- E-mail or push alerts.

## Status

- 2026-10-23: JobStream and JobSearch ingestion (`ads.py`), dbt bronze/silver/gold models, D1 owner
  reviews (`worker/jobs.ts`) and the `#jobs` board launched.
- 2026-12-01: CV matching replaced by reader-chosen technology stack (`My stack`), core technology
  shares (`features.json`), employer panel (`employers.json`, `industry.py`) and Swedish NER name
  redaction (`names.py`).
- 2026-12-03: Merged `#jobs` expansion (`korv9/job-links`, `#320`, `#321`): role profiles with
  Stockholm default scope, similar ads, calendar deadlines (`.ics`), SCB register (`register.py`),
  Bolagsverket bulk annual reports (`annual_reports.py`), industry varsel (`varsel.py`), Watch
  employers (`?tab=upcoming`, ATS boards + `ats_discover.py`, TED eForms awards via
  `ted_results.py`, hiring signals `signals.py`), unified `organisations.json`
  (`organisations.py`), and four-hour GitHub Actions refresh (`7 */4 * * *`, Airflow retired).
