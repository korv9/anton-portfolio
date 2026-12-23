# Medallion Data Contracts, Quality & Quarantine

Authoritative architecture for schema enforcement, write-time validation, quarantine, schema drift detection, and cross-layer reconciliation across the jobBricks data platform.

For orchestration and workflows, see [pipeline.md](pipeline.md). For immutable R2 release activation and rollback, see [r2-delivery-contract.md](r2-delivery-contract.md). For the public/private diagnostics boundary, see [ADR 0003](../adr/0003-public-private-diagnostics-boundary.md).

## End-to-End Validation Architecture

```mermaid
flowchart LR
    EXT["External Sources (JobTech, ATS, TED, SCB, Bolagsverket)"]
    RAW["Write-Time Gate (raw_contract.py + safe writes)"]
    Q["Quarantine Log (raw/_state/quarantine.jsonl)"]
    BRZ["Bronze Views (dbt enforced contracts + read_json_objects)"]
    SLV["Silver Tables & Views (dbt enforced contracts + Python schema checks)"]
    GLD["Gold Marts & Facts (100% dbt enforced contracts + reconciliation tests)"]
    DEL["Delivery Gate (dq_gate.py + JSON Schema + --check)"]
    R2["R2 Atomic Release (manifests/current.json)"]
    OBS["Data Platform (#platform?view=quality)"]

    EXT --> RAW
    RAW -->|"valid"| BRZ
    RAW -->|"rejected (preserve last good)"| Q
    BRZ --> SLV
    SLV --> GLD
    GLD --> DEL
    DEL -->|"pass"| R2
    GLD --> OBS
    Q -->|"aggregates only"| OBS
```

## Schema Ownership (Single Source of Truth)

| Boundary | Authoritative Owner | Enforcement Mechanism | Failure Behavior |
|---|---|---|---|
| **Raw → Disk** | `platform/helpers/validation/raw_contract.py` + `rawstore.py` | Nested structural contracts (`STRUCTURAL_CONTRACTS`), HTML 200 error-page rejection, DuckDB bronze reader check, shrink guards, strict persistent cache loading | Reject candidate, preserve last-known-good file, never advance checkpoint, append privacy-safe event to `raw/_state/quarantine.jsonl` |
| **Bronze** | `platform/bronze/job_assistant/schema.yml` | Native dbt `contract: {enforced: true}` on scalar/array views + `read_json_objects` (zero `read_json_auto`/`read_csv_auto`) | Fail dbt build before Silver executes |
| **Silver** | `platform/silver/job_assistant/schema.yml` + Python model schema checks | Native dbt `contract: {enforced: true}` on core SQL models + explicit column-order assertions on Python models (`int_canonical_jobs`, `int_job_ad_classifications`) | Fail dbt build; singular reconciliation tests catch orphans and fanout |
| **Gold** | `platform/gold/job_assistant/schema.yml` | 100% native dbt `contract: {enforced: true}` across all `dim_*`, `fact_*`, `mart_*` tables + uniqueness, FK, domain, and reconciliation tests | Fail dbt build; blocks export and release publication |
| **Shadow answers** | `silver/job_assistant/seniority_shadow.py` | One row per Platsbanken ad in `seniority_shadow.json`: level, score, reason codes, versions and text hash; no ad text or quote. Shrink guard and strict cache loading as above | Optional step: a failure keeps the last file. No model, export or page reads it |
| **Delivery → R2** | `platform/configs/delivery/job-assistant.json` + `platform/schemas/delivery/*.json` | `dq_gate.py` (dbt pass + freshness + >30% row-drop guard) + JSON Schema + exporter `--check` validators | Block release activation; keep previous R2 `manifests/current.json` active |

## Quarantine & Recovery

- **Storage:** Append-only JSONL at `warehouse/raw/_state/quarantine.jsonl` (`platform/helpers/validation/quarantine.py`), synced to R2 `_state/` alongside `quality_observations.jsonl` and `schema_baseline.json`.
- **Privacy boundary:** Records strictly allowlisted metadata (`quarantined_at`, `run_id`, `layer`, `source_id`, `relative_path`, `reason_code`, `severity`, byte counts, 16-char payload SHA-256 prefix, `kept_previous`). Never stores raw payloads, URLs, query strings, stack traces, or PII.
- **Public observability:** `intelligence.json` exposes only aggregate counts (`quarantine_summary.by_source`, `by_severity`, `by_category`, `last_24h`, `total_quarantined`).
- **Recovery runbook:**
  1. Inspect `#platform?view=quality` (`Medallion contracts, schema drift & quarantine`) and GitHub Actions run logs.
  2. Identify affected `source_id` and `reason_code` (`html_error_page`, `type_swap`, `schema_mismatch`, `shrink_guard`, `corrupt_existing_state`, etc.).
  3. Fix the upstream parser, contract, or source adapter and add a negative regression fixture in `platform/tests/`.
  4. Re-run the affected subject (`python -m orchestration.pipeline run --subject <subject>`) — last-known-good snapshots and checkpoints remain intact throughout.

## Schema Evolution & Drift Detection

- `intelligence.py` compares current DuckDB `bronze`/`silver`/`gold` schemas against `warehouse/raw/_state/schema_baseline.json` on every catalog build.
- **Additive changes** (`model_added`, `column_added`) are classified as `additive_drift` and advance the baseline automatically when `breaking_count == 0`.
- **Breaking changes** (`model_removed`, `column_removed`, `type_changed`) are classified as `breaking_drift`, trigger the `schema_breaking_changes` zero-integrity monitor, and **never** overwrite the baseline automatically.
- Test execution accounting (`contract_coverage.tests`) reconciles `manifest.json` against `run_results.json` so `skipped` and `not_evaluated` tests are never counted as `pass`.
