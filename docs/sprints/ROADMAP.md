# Portfolio Engineering Roadmap

Proposed future engineering priorities across portfolio projects. All entries below are **`PROPOSED`** opportunities unless explicitly marked **`APPROVED`** by the repository owner. New production evidence may reprioritize or supersede any item.

## jobBricks

| Priority | Proposed Opportunity | Problem & Evidence | Expected Value | Dependencies & Main Risks | Status |
|---|---|---|---|---|---|
| **P1** | **Production Verification of Sprint 3.0–3.1 Rollout** | PR `#380` (`92af6c0d`) merged autonomous discovery, Varbi valid-empty recovery, Teamtailor corroboration, and Source Health; live enrichment + second-run persistence + live UI check needed. | Confirms continuous production discovery, live `source_health`, and Overview → Map fix. | Authorized workflow runs (`refresh-job-enrichment`, `refresh-job-assistant`, `data-heartbeat`). | `PROPOSED` |
| **P1** | **Controlled Expansion to 1,000 Employers** | Sprint 3.1 500-employer pilot yielded `38.3` marginal Data/IT jobs per 100 employers in Cohort B (`201–500`) at `0` Tavily cost (`157` total net-new IT jobs across 500 orgs). | High marginal job coverage at zero paid API cost. | Respect per-host rate limits, robots.txt, and bounded CI runtime (`<= 600s` discovery step). | `PROPOSED` |
| **P2** | **Unsupported Nordic Career Pages (ReachMee & Employer-Hosted Listings)** | 500-employer pilot found `14` ReachMee orgs (mostly Swedish public authorities) and `242` career pages without a supported ATS. | Unlocks Swedish public-sector and mid-market vacancies not on Platsbanken. | ReachMee requires per-tenant `validator` tokens or authorized API; never bypass access controls. | `PROPOSED` |
| **P2** | **ATS Completeness & Teamtailor 100-Item RSS Ceiling** | `16` live Teamtailor boards sit at exactly `100` positions (RSS ceiling), flagged `likely_truncated_100`. | Recovers truncated vacancies at Sweden's largest tech/consulting employers. | Permitted pagination/HTML listing check without excessive request volume. | `PROPOSED` |
| **P3** | **Geographic & Employer Resolution Quality** | Pre-deploy baseline showed `372` open Data/IT jobs missing municipality and `549` missing verified org.nr (`149` suspected FN dedup clusters). | Improves map accuracy, employer dossiers, and deduplication precision. | Careful regression testing to prevent false-positive merges. | `PROPOSED` |
| **P3** | **Bolagsverket Company API Activation** | `companies.py` is intentionally disabled (`BOLAGSVERKET_ENABLED=false`) pending valid API credentials; public iXBRL bulk backlog (`400` archives remaining) continues independently. | Adds founding date, insolvency flags, and HQ city for companies missing API data. | Blocked on owner obtaining valid Bolagsverket API credentials. | `BLOCKED` |
| **P3** | **Personalization, Accounts & Predictive Hiring Evaluation** | D1 migration `0004` and OAuth/Owner Diagnostics secrets remain pending in Cloudflare; `signals.py` walk-forward gate passes (`AUC 0.887`). | Enables multi-user saved searches, CV matching persistence, and owner diagnostics. | Owner Cloudflare D1/OAuth secret configuration. | `BLOCKED` |

## Other Portfolio Projects

No other projects have approved sprints at this time. When starting work on a new project (e.g. `allegora`), add a dedicated section here and create `docs/sprints/<project>/` only when the first sprint is planned or started.
