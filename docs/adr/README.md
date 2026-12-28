# Architecture Decision Records (ADRs)

Lightweight records for architectural decisions with lasting consequences across the repository. Small or reversible choices belong in the relevant sprint document (`docs/sprints/`), not here.

## Index

| ADR | Title | Status |
|---|---|---|
| [0001](0001-duckdb-dbt-r2-architecture.md) | DuckDB + dbt Core + Cloudflare R2 Versioned Delivery | `Accepted` |
| [0002](0002-canonical-job-identity-and-dedup.md) | Canonical Job Identity & Cross-Source Deduplication | `Accepted` |
| [0003](0003-public-private-diagnostics-boundary.md) | Public vs Private Data Platform Diagnostics Boundary | `Accepted` |
| [0004](0004-medallion-data-contracts-and-quarantine.md) | Medallion Data Contracts, Safe-Write Validation & Quarantine | `Accepted` |
| [0005](0005-seniority-rules-before-models.md) | Seniority: Rules First, No Trained Classifier | `Accepted` |
| [0006](0006-seniority-evidence-in-shadow.md) | Seniority: Weigh Evidence, in Shadow First | `Accepted` |
| [0007](0007-early-career-accessibility-ranking.md) | Early-Career Accessibility Ranking via Hybrid Evidence Guards & Pairwise LTR | `Accepted` |

## Compact ADR Format

Each ADR contains: **Status**, **Context**, **Decision**, **Alternatives Considered** *(only if actually documented/evaluated)*, **Consequences**, and **Evidence**.
