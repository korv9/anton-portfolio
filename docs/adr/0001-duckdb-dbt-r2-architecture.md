# ADR 0001 — DuckDB + dbt Core + Cloudflare R2 Versioned Delivery

- **Status:** Accepted
- **Context:** jobBricks needs a reproducible Bronze/Silver/Gold warehouse, automated data quality contracts, and low-latency static/Worker delivery at near-zero operating cost on GitHub Actions + Cloudflare.
- **Decision:** Run dbt Core on local DuckDB (`warehouse/portfolio.duckdb`) inside GitHub Actions, store raw snapshots and `_state/` in Cloudflare R2 (`rawstore.py`), and publish immutable versioned JSON/Parquet releases behind `manifests/current.json` (last-known-good pointer).
- **Consequences:** Zero always-on database cost; single-writer lock (`concurrency: data-refresh`) required between `job_assistant` and `job_enrichment`; raw-only `job_enrichment` runners must preserve `_state/` metadata without requiring DuckDB.
- **Evidence:** `platform/orchestration/pipeline.yml`, `docs/platform/pipeline.md`, `docs/platform/r2-delivery-contract.md`.
