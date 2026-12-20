# Sprint Index

Chronological index of documented engineering sprints across portfolio projects.
For process rules, see [METHODOLOGY.md](METHODOLOGY.md); for the record format, see [TEMPLATE.md](TEMPLATE.md); for proposed upcoming work, see [ROADMAP.md](ROADMAP.md).

## jobBricks

| Sprint | Title | Status | Delivery Target | Confidence | Merged / PRs | Summary |
|---|---|---|---|---|---|---|
| [1.6–2.5](jobbricks/1.6-2.5-reliability-cleanup-coverage.md) | Production Reliability, Clean Code & Market Coverage | `DEPLOYED` | `production_verified` | `PARTIALLY_VERIFIED` | `2026-12-17` / `#374` (`c091fdde`) | Bundled PR covering Incidents A–E, repo cleanup, expanded Swedish geography, Pinpoint/BambooHR/JSON-LD adapters, and Coverage view. |
| [2.7](jobbricks/2.7-orchestration-observability.md) | Pipeline Orchestration, Workflow Architecture & Observability | `PRODUCTION_VERIFIED` | `production_verified` | `VERIFIED` | `2026-12-17` / `#375` (`610b399a`), `#376` (`0f53249c`) | Manifest restoration in `read_raw`, 3-step `data-subject.yml`, Tavily query rotation/pacing, same-day ATS polling, `BOLAGSVERKET_ENABLED=false`. |
| [2.8](jobbricks/2.8-execution-time-limits.md) | Execution Time Limits & Annual Reports Backlog | `PRODUCTION_VERIFIED` | `production_verified` | `PARTIALLY_VERIFIED` | `2026-12-18` / `#377` (`51d7e341`) | Raised runner capacity to 360m, `job_enrichment` timeout 45→240m, fixed 445-archive iXBRL transfer stall (`TRANSFER_SECONDS` 150→900s). |
| [2.9–2.9.1](jobbricks/2.9-source-intelligence-verification.md) | Source Intelligence, Employer Coverage & Production Verification | `PRODUCTION_VERIFIED` | `production_verified` | `VERIFIED` | `2026-12-18` / `#378` (`f9aaca39`) | Added `intelligence.json` (278 KB), fixed same-source `application_url` dedup bug, 6-tab Coverage UI, Record lifecycle inspector. |
| [3.0–3.1](jobbricks/3.0-employer-discovery-ats-recovery.md) | Autonomous Employer Discovery, ATS Recovery & Source Health | `PRODUCTION_VERIFIED` | `production_verified` | `VERIFIED` | `2026-12-20` / `#379` (`74622686`), `#380` (`92af6c0d`) | Live `with_domain` `761→1,835`, `with_ats_board` `595→609`, `29,188` ATS positions, Tavily funnel (`305` candidates / `108` excl. IT), separated Source Health, Overview→Map fix, 500-employer pilot (`94` boards, `157` net-new IT jobs at 0 Tavily). |
| [3.2](jobbricks/3.2-scheduled-discovery-completeness.md) | Scheduled Employer Discovery, Source Completeness & Continuous Coverage Growth | `PRODUCTION_VERIFIED` | `production_verified` | `VERIFIED` | `2026-12-20` / `#385` (`691e26b1`), `#386` (`2ef037c0`) | Rotating 150-org discovery (`56` found / `78` polled same-day), live IT jobs `5,240→5,350` (`+110`), ATS boards `917→1,000`, Teamtailor RSS pagination (`+2,019` across 19 boards), Job Growth persistence (`unexplained_diff=0`), `SAFE_ID` & `annual_reports` fixes. |
| [3.3](jobbricks/3.3-ats-reliability-career-pages.md) | ATS Reliability, Custom Career Pages, Source Completeness & Coverage Validation | `PRODUCTION_VERIFIED` | `production_verified` | `VERIFIED` | `2026-12-20` / `#389` (`0123d29f`), `#390` (`4c9989dc`) | Workday cluster pacing/interleaving, Varbi SEO parser (`15/15` live recovery, `128` jobs), 16-label error taxonomy, 7-token `completeness_evidence`, JSON-LD/RSS/sitemap extraction, reconciled attribution (`delta=0`), live IT jobs `5,350→5,389` (`+39`, `unexplained_diff=0`). |

*(Note: Pre-sprint foundational PRs `#371` Warehouse Refactor `95→77` tables and `#372` Audit Bug Fixes `#3–#14` are documented in Git history on `2026-12-17`.)*
