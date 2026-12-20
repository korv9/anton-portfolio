# ADR 0002 — Canonical Job Identity & Cross-Source Deduplication

- **Status:** Accepted
- **Context:** Job advertisements arrive from multiple overlapping sources (Platsbanken/JobStream, JobAd Links, direct ATS feeds, JSearch). Counting raw rows inflates open job counts and creates duplicate cards in the UI.
- **Decision:** Separate individual source references (`gold.fact_job_ad`) from canonical vacancies (`gold.dim_job`, keyed by `canonical_job_id`). Deduplicate conservatively (`platform/helpers/vacancy_dedup.py`), never collapsing distinct titles within the same source solely because of a reused application URL.
- **Consequences:** Accurate cross-source exclusivity and overlap metrics; small, explainable differences between canonical jobs and raw source rows are tracked explicitly in `intelligence.json` (`reconciliation`).
- **Evidence:** `platform/helpers/vacancy_dedup.py`, `platform/gold/job_assistant/dim_job.sql`, PR `#378`.
