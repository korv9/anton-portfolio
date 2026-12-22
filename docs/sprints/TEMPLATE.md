# Sprint [ID] — [Title]

| Field | Value |
|---|---|
| Project | `<project>` |
| Status | `PLANNED \| INVESTIGATING \| IN_PROGRESS \| IMPLEMENTED \| VERIFIED \| DEPLOYED \| PRODUCTION_VERIFIED \| BLOCKED \| SUPERSEDED` |
| Delivery target | `local \| pr_merged \| production_verified` |
| Confidence | `VERIFIED \| PARTIALLY_VERIFIED \| RECONSTRUCTED` |
| Started | `YYYY-MM-DD` (or `UNKNOWN`) |
| Completed | `YYYY-MM-DD` (or `—`) |
| Starting commit | `<sha>` |
| Delivery commit / PRs | `<sha>` / `#<pr>` |
| Production release | `<release-id>` (or `N/A`) |

> Omit sections that do not apply. Keep this record concise and evidence-backed; link to architecture docs instead of duplicating them.

## Objective

One to three sentences stating what this sprint delivers and why it matters.

## Baseline

| Metric | Value | Population / Filter | Timestamp | Environment | Source |
|---|---:|---|---|---|---|
| Example | — | — | — | `production \| local` | — |

## Investigation & Technical Decisions

- Key root causes found (with file/line or run-ID evidence).
- Trade-offs and architectural decisions (link to `docs/adr/` if lasting).

## Implementation

- Concise summary of concrete changes and affected modules.

## Verification & Measured Results

| Metric / Gate | Before | After | Environment | Evidence |
|---|---:|---:|---|---|
| Example | — | — | `local \| ci \| production` | — |

**Production runs**

| Changed path | Workflow run | GitHub conclusion | Ingestion / publication / freshness result |
|---|---|---|---|
| Example | `<run-id>` | `success` | — |

**Independent review:** findings, how each was resolved, and who or what reviewed.

## Acceptance Criteria

- [ ] Criterion 1
- [ ] Criterion 2
- [ ] Data contracts, negative fixtures, and quarantine/privacy boundaries verified *(when touching ingestion, models, or exports)*

## Known Limitations & Next Steps

- Remaining blockers, technical debt, or follow-up sprint candidates.
