# Occupational Taxonomy & Semantic Role Classification

jobBricks classifies Swedish and English Data/IT advertisements into a two-level occupational hierarchy while preserving backward compatibility with existing frontend role filters (`ROLE_KEYS` and `PROFILES`).

## Why Title-Only Regex Was Not Enough

Auditing the live warehouse (`n = 8,559` open non-duplicate Data/IT ads) and the owner's first 48 human calibration labels exposed three structural defects in title-only first-match regex classification (`platform/helpers/job_roles.py`):

1. **Unclassified catch-alls:** `24.0%` (`2,052 / 8,559`) of delivery ads (`facts()`, title-only gate) and `18.9%` (`1,616 / 8,559`) of Silver ads had `role = NULL` (`other_it`). In `calibration_50`, `other_it` (`14/50`) and `it_support` (`8/50`) accounted for `44%` of sampled ads while Data/BI/AI roles were nearly absent.
2. **Support vs engineering ambiguity on shared technologies:** Bare keyword matching cannot separate *"support users working with Power BI"* from *"develop Power BI semantic models and DAX"*, or *"AI-powered customer service"* from *"train and deploy ML models"*, or *"maintain SQL Server backups (DBA)"* from *"build ETL/ELT data pipelines"*.
3. **Coarse external taxonomies & source gaps:** Official 4-digit SSYK 2012 groups Data Engineers, AI Engineers, and Software Developers under `2512`/`2511`; JobTech `occupation` is present only on Platsbanken (`2,744/2,744`) and `NULL` on ATS (`2,473`), JobAd Links (`3,288`), and JSearch (`54`).

## Hierarchical Taxonomy (`platform/helpers/occupation_nlp.py`)

| Level 1 (`role_family`) | Level 2 (`primary_role`) | Backward-compatible `legacy_role` |
|---|---|---|
| `data_analytics` | `data_engineering`, `analytics_engineering`, `bi`, `data_analysis`, `data_science` | 1:1 match |
| `ai_ml` | `ml_engineering`, `applied_ai` | 1:1 match |
| `software_engineering` | `software`, `python_backend`, `fullstack`, `frontend`, `embedded`, `architecture` | 1:1 match |
| `cloud_devops` | `devops_cloud` | `devops_cloud` |
| `security` | `security` | `security` |
| `qa_testing` | `qa_test` | `qa_test` |
| `it_operations_support` | `it_support`, `it_infrastructure` | `it_support` |
| `it_management_design` | `it_management`, `ux_design`, `enterprise_applications` | `it_management` / `frontend` (`ux_design`) |
| `unknown` | `unknown` (explicit abstention) | `None` |

### Four Evidence Channels

1. **Normalized title patterns** separating `it_infrastructure` (`Drifttekniker`, `Nätverkstekniker`, `Systemtekniker`, `DBA`), `ux_design`, and `enterprise_applications` (`Dynamics 365`, `Power Platform`, `SAP`, `M365`) from `devops_cloud`, `frontend`, and `other`.
2. **Clause-level action-object responsibility extraction** pairing action classes (`build/develop`, `support/operate`, `analyze/report`, `manage/consult`) with domain objects, plus explicit guards for AI-as-tool-user customer service and DBA maintenance.
3. **Skill-cluster coherence** (suppressed when `support_vs_build_ratio >= 0.70` so support ads listing tech names do not leak into engineering).
4. **Weak JobTech occupation prior** (`weight = 0.65`, tie-breaker only) + **explicit abstention** for non-IT industrial engineering titles (`Projektingenjör till RRC Rail`, etc.).

## Employer-Disjoint Benchmark (`n = 1,310`, `0` Employer Overlap)

Evaluated on `1,031` train (`324` employers) and `279` unseen-employer test (`109` employers) CC0 Platsbanken ads, including **title-removed body-only ablations** and a Modal L4 GPU study with `intfloat/multilingual-e5-base` (`34.5s`, `$0.00766`):

| Model | Accuracy | Macro-F1 | Weighted-F1 | IT Support → Dev Leaks | Notes |
|---|---:|---:|---:|---:|---|
| A. Legacy title rules (`job_roles.py`) | 71.0% | 0.663 | 0.735 | 0 | 87.8% coverage |
| B. JobTech SSYK prior only | 28.3% | 0.160 | 0.378 | 0 | 31.9% coverage |
| C2. `occupation_nlp.py` (Body-Only, no title) | 71.3% | 0.699 | 0.748 | 0 | Beats legacy title rules without titles |
| D2. TF-IDF + LogReg (Body-Only) | 79.6% | 0.695 | 0.795 | 1 | 100% coverage |
| F6. `multilingual-e5-base` Linear Probe (Body-Only) | 79.6% | 0.711 | 0.800 | 0 | Strongest body-only Macro-F1 |
| D. TF-IDF + LogReg (Full) | 84.2% | 0.741 | 0.839 | 1 | CPU baseline |
| F5. `multilingual-e5-base` Linear Probe (Full) | 86.4% | 0.799 | 0.867 | 0 | **+5.8 pp Macro-F1 vs TF-IDF** |
| E. Hybrid `occupation_nlp` + TF-IDF fallback | 91.4% | 0.898 | 0.923 | 0 | 97.9% coverage (shares title rules on consensus subset) |

Unsupervised `KMeans (k=8)` clustering on `multilingual-e5-base` embeddings confirms that descriptions carry richer occupational structure than short titles (`title_only` purity `58.8%` / NMI `0.168` → `body_only` purity `64.5%` / NMI `0.275` → `title_plus_body` purity `70.3%` / NMI `0.311`).

## Operational Monitoring & Filter Contract

- `frontend/src/jobs/query.ts` enforces that `junior_friendly` executes strictly inside the `level` facet and can never bypass explicit `role` filters (verified by unit test in `frontend/tests/unit/job-assistant.test.ts`).
- `platform/helpers/observability/intelligence.py` reports aggregate `occupational_health` (`unknown_occupation_pct`, `it_support_share_pct`, `cross_source_role_conflicts`) inside `classification_quality`.
- Full aggregate results and figures live in [early-career-nlp/results-3.14.2.json](early-career-nlp/results-3.14.2.json) and `docs/platform/early-career-nlp/figures/3.14.2-*.png`.
