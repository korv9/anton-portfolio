# Early Career Discovery, Semantic Job Ranking & Explainable NLP (Sprint 3.14)

Can jobBricks identify realistic early-career opportunities among Swedish and English Data/IT advertisements that never explicitly say "junior" — while maintaining high precision, zero hard-barrier violations, and 100% verbatim quote traceability?

This document records the research methodology, external pretrained model audit, population profiling, leak-free evaluation benchmark (CPU + Modal L4 GPU), Learning-to-Rank vs. classification comparison, employer-history ablation, error analysis, and feature-flagged production architecture. All reproducible aggregate numbers live in [results-3.14.json](early-career-nlp/results-3.14.json).

---

## 1. Problem Formulation (Three Independent Dimensions)

Existing seniority filters (`junior` / `mid` / `senior` / `unspecified`) conflate role title with early-career accessibility. Sprint 3.14 separates three orthogonal dimensions without overwriting existing seniority:

1. **Role seniority:** `junior`, `mid`, `senior`, `unspecified` (preserved from existing rules).
2. **Opportunity type (8 classes):** `employment`, `graduate_program`, `trainee`, `internship`, `lia`, `thesis`, `student_job`, `other`. Student opportunities (`internship`, `lia`, `thesis`, `student_job`) are strictly excluded from regular-employment recommendations.
3. **Early-career accessibility (6 states):** `explicitly_accessible`, `likely_accessible`, `possibly_accessible`, `insufficient_evidence`, `likely_inaccessible`, `explicitly_inaccessible`. Absence of explicit seniority is treated as `insufficient_evidence` (never positive evidence).

Primary product persona (**Profile B — Early Career**): relevant completed education + 6–12 months of internship or practical experience. Profile A (Graduate, 0 yr) and Profile C (Junior professional, 1–3 yr) are supported via profile-parameterized barrier thresholds in `platform/helpers/early_career.py`.

---

## 2. Population Audit (Frozen Snapshot, `n = 4,686` Open Canonical Data/IT Jobs)

Measured from `warehouse/portfolio.duckdb` (`gold.dim_job` + `gold.fact_job_ad` + `silver.int_job_ad_classifications`):

- **Text completeness by source:**
  - Platsbanken (`2,741`): `2,737` (99.9%) full text (`>= 400` chars), `4` short.
  - Direct ATS (`1,754`): `1,515` (86.4%) full text, `4` short, `235` (13.4%) missing text.
  - JobAd Links (`159`): `159` (100%) brief-only.
  - JSearch (`32`): `32` (100%) brief-only.
- **Missing data vs. semantic gap:** `1,495 / 1,777` (**84.1%**) of `unspecified` ads and `901 / 902` (**99.9%**) of `mid` ads have full descriptions (`>= 400` chars). The discovery gap is overwhelmingly a semantic-understanding problem, not a missing-text problem.
- **Language:** `3,141` Swedish (67.0%), `1,305` English (27.8%), `235` too short (5.0%), `5` mixed (0.1%).
- **Existing seniority baseline:** `170` Junior (`3.6%`, `76` in Stockholm — only `3` Data Engineering, `0` Analytics Engineering, `0` BI, `1` ML Engineering, `1` Data Science), `902` Mid (`19.2%`), `1,777` Unspecified (`37.9%`), `1,782` Senior (`38.0%`), `55` Student (`1.2%`).

---

## 3. External Pretrained Model & Transfer-Learning Audit

| Model / Family | Origin | Task | Languages | License | Size | Applicability & Benchmarked Outcome |
|---|---|---|---|---|---|---|
| `MoritzLaurer/mDeBERTa-v3-base-mnli-xnli` | Microsoft / M. Laurer | Zero-shot NLI | 100+ (sv/en) | MIT | ~280M | Benchmarked on Modal L4 (4 explicit hypotheses): **NO-GO** (`P@10 = 10%`, `NDCG@10 = 0.1005`, `6` hard-barrier violations in top-10). Confuses generic welcoming corporate text with early-career accessibility. |
| `BAAI/bge-reranker-v2-m3` | BAAI (XLM-R) | Multilingual Cross-Encoder | 100+ (sv/en) | Apache 2.0 | ~568M | Benchmarked on Modal L4 (`full_text` vs `extracted_evidence`): **NO-GO** (`NDCG@10 = 0.1136` full, `0.1805` evidence; `0.3321` with hard-barrier guard). Evidence-focused input improves over full text, but zero-shot cross-encoder lacks Swedish seniority discrimination. |
| `KBLab/bert-base-swedish-cased` | National Library of Sweden | Swedish MLM | Swedish | Apache 2.0 | ~125M | Not fine-tuned in 3.14: Sprint 3.11–3.12 already showed fine-tuning small encoders on noisy labels underperforms structured evidence without human ground truth. |
| `intfloat/multilingual-e5-base` / `BAAI/bge-m3` | Microsoft / BAAI | Bi-encoder retrieval | Multilingual | MIT | 278M–568M | Bi-encoders struggle to separate identical-skill Junior vs Senior roles without extensive human hard-negative triplets; deferred pending human labels. |

---

## 4. Leak-Free Evaluation Methodology & Human Review Protocol

- **Primary evaluation population:** Real regular-employment Data/IT ads **missed** by the existing Junior filter (`current_level != 'junior'`, student opportunities excluded).
- **Employer-disjoint split:** `dev = 900` ads, frozen `test = 360` ads (`205` CC0 Platsbanken ads evaluated on both CPU and Modal L4 GPU), **0 shared employers** between dev and test.
- **Label provenance & circularity disclosure (strictly transparent):** Benchmark labels are `provisional_rubric_v1` (graded `0` inaccessible, `1` insufficient, `2` possibly accessible, `3` accessible) and are **explicitly NOT independent human ground truth**. Because the provisional rubric shares barrier and supportive-language concepts with `early_career.py`, the measured provisional `P@10` (`90%`) and `NDCG@10` (`0.9290`) must be treated as an upper-bound internal benchmark — NOT a substitute for blind human labels. This is why `VITE_ENABLE_EARLY_CAREER` remains **disabled by default** until the 150-ad human review batch is labelled.
- **Blind human annotation UI:** `platform/silver/job_assistant/early_career_review.py` exports a standalone offline HTML review tool (`tmp/sprint314_eval/human_review.html`, `150` high-value contradictory/uncertain/top-ranked ads, zero model predictions shown, `localStorage` persistence, JSON export) ready for independent human labelling before any production activation.

---

## 5. Model Comparison (Frozen CC0 Platsbanken Test Set, `n = 205`, `0` Shared Employers)

Evaluated on `grade >= 2` (`16` provisional positives, `95` explicit hard barriers; max possible `P@20 = 80%`, `P@50 = 32%`):

| Candidate | P@10 (95% CI) | P@20 | NDCG@10 | NDCG@20 | Selective Prec. | Recall | HB Violations (Promoted) | Decision |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Baseline A — Existing Junior filter | 0.0% | 0.0% | 0.0000 | 0.0000 | — | 0.0% | 0 | Baseline |
| Baseline B — Keywords + `years<=2` | 20.0% `[5.7–51.0]` | 25.0% | 0.2792 | 0.3503 | 38.5% (`5/13`) | 31.3% | 1 | **NO-GO** |
| Baseline C — Existing `graduate` flag | 0.0% `[0.0–27.8]` | 0.0% | 0.1443 | 0.1805 | 0.0% (`0/5`) | 0.0% | 1 | **NO-GO** |
| Baseline D — Semantic rules (`v1.1`) | 50.0% `[23.7–76.3]` | 45.0% | 0.3980 | 0.5406 | 42.9% (`6/14`) | 37.5% | 2 | **SHADOW ONLY** |
| Baseline F — Pointwise Calibrated LR | 90.0% `[59.6–98.2]` | 55.0% | 0.9058 | 0.8367 | 61.1% (`11/18`) | 68.8% | 1 | **SHADOW ONLY** |
| Exp 2 — Modal L4 `mDeBERTa` NLI | 10.0% `[1.8–40.4]` | 5.0% | 0.1005 | 0.1176 | 0.0% (`0/3`) | 0.0% | 2 | **NO-GO** |
| Exp 3a — Modal L4 `bge-reranker` (full) | 10.0% `[1.8–40.4]` | 5.0% | 0.1136 | 0.1381 | 0.0% | 0.0% | 0 | **NO-GO** |
| Exp 3b — Modal L4 `bge-reranker` (evid) | 0.0% `[0.0–27.8]` | 5.0% | 0.1805 | 0.2083 | 0.0% | 0.0% | 0 | **NO-GO** |
| Exp 4 — Pointwise GBDT | 70.0% `[39.7–89.2]` | 50.0% | 0.7738 | 0.7513 | 83.3% (`5/6`) | 31.3% | 0 | **SHADOW ONLY** |
| Exp 5 — Pairwise LTR (unguarded) | 80.0% `[49.0–94.3]` | 55.0% | 0.8841 | 0.8512 | 47.8% (`11/23`) | 68.8% | 3 | **NO-GO** |
| **Exp 6a — Hybrid Guard + Pairwise LTR** | **90.0%** `[59.6–98.2]` | **55.0%** | **0.9290** | **0.8658** | **73.3%** (`11/15`) | **68.8%** | **0** | **CONDITIONAL GO (Flagged)** |
| Exp 6b — Hybrid Guard + `bge-reranker` | 20.0% `[5.7–51.0]` | 10.0% | 0.3321 | 0.3565 | 0.0% (`0/1`) | 0.0% | 0 | **NO-GO** |
| Exp 12 — Hybrid LTR + PIT Employer History | 70.0% `[39.7–89.2]` | 50.0% | 0.8521 | 0.8237 | 70.0% (`7/10`) | 43.8% | 0 | **NO-GO** |

![Ranking Quality Comparison](early-career-nlp/ranking-comparison.png)

### Key Findings
- **Learning-to-Rank outperforms pointwise classification:** `Exp 6a` (Hard-Barrier Guard + Pairwise LTR) achieves the highest `NDCG@10` (`0.9290`), highest `NDCG@20` (`0.8658`), `90.0%` `P@10`, `73.3%` selective precision, `68.8%` recall, and **`0` hard-barrier violations** among promoted ads — beating Pointwise LR (`NDCG@10 = 0.9058`, `61.1%` selective precision, `1` violation) and Pointwise GBDT (`NDCG@10 = 0.7738`, `31.3%` recall).
- **Hard-barrier guard is non-negotiable:** Removing the guard (`Exp 5`) drops selective precision from `73.3%` to `47.8%` and introduces `3` hard-barrier violations. Across the full snapshot, **`976` ads** contained welcoming language alongside mandatory hard barriers.
- **Employer history ablation (`Exp 12`) is NO-GO:** Adding strictly point-in-time employer hiring history degraded `P@10` (`90% → 70%`), `NDCG@10` (`0.9290 → 0.8521`), and recall (`68.8% → 43.8%`), while adding noise on unfamiliar employers.
- **Modal L4 compute cost:** `47.43s` total GPU time on `jobbricks-early-career-bench` (205 CC0 Platsbanken ads, both `mDeBERTa` NLI + `bge-reranker-v2-m3`) = **`$0.0105` USD** (0.2% of the $5 budget). Production requires **zero GPU** and **$0/month** additional compute.

![Top Semantic Feature Contributions](early-career-nlp/feature-contributions.png)

---

## 6. Frozen-Snapshot Product Value (`v1.1`, `n = 4,686` Open Canonical Data/IT Jobs)

- **Current Junior filter:** `170` jobs (`76` in Stockholm).
- **Additional regular-employment junior-friendly opportunities (`v1.1`, zero hard barriers, verbatim quote):** **`+186`** (`+109%`):
  - From `unspecified`: **`122`**
  - From `mid`: **`63`**
  - From `senior`: **`1`** (explicit multi-level hiring `several_levels`)
  - Student / LIA / Thesis excluded: **`0`** promoted
  - Contradictions blocked: **`976`**
  - Domain breakdown: **`+3` Data Engineering** (`3 → 6`), **`+11` AI/ML** (`8` applied AI, `3` ML engineering), **`+7` Analytics/BI** (`6` data analysis, `1` BI), **`+50` Software**, **`+64` Stockholm** (`76 → 140`, `+84%`).
  - Source breakdown: `116` Platsbanken, `70` Direct ATS.
  - **Precision-adjusted estimate (provisional `73.3%`, CI `[48.1%, 89.1%]`):** ~`136` genuinely relevant additional jobs (`[89, 166]`), pending human verification.

![Additional Opportunities by Role Family](early-career-nlp/opportunities-by-occupation.png)

![Existing Seniority vs Accessibility](early-career-nlp/seniority-vs-accessibility.png)

---

## 7. Production Architecture, Feature Flag & Active-Learning Workflow

- **Extractor & Contracts:** `platform/helpers/early_career.py` (`MODEL_VERSION = "early-career-v1.1"`, `content_cache_key()`, verbatim `[start:end]` offset verification, PII redaction via `job_content.redact()`).
- **Delivery:** Optional compact `early_career` object (`assessment`, `signals`, `quote`, `model_version`) emitted in `features.json` (`platform/silver/job_assistant/features.py`) and `links.json` (`platform/gold/job_assistant/export.py`) ONLY for recommended non-junior regular-employment ads, validated by `platform/schemas/delivery/job-assistant-features.json` and `_fact_problems()`.
- **Frontend Feature Flag:** `EARLY_CAREER_ENABLED = import.meta.env.VITE_ENABLE_EARLY_CAREER === 'true'` (`frontend/src/jobs/query.ts`, **disabled by default in production**). When enabled, adds `Include junior-friendly roles` / `Visa även juniorvänliga jobb` beneath experience filters (`FilterRows.tsx`, `Filters.tsx`) and a compact flat-design evidence disclosure in `AdDetail.tsx`.
- **Observability:** `intelligence.json` (`classification_quality.early_career_discovery`) tracks operational counts (`sampled_open_it`, `recommended_additional`, `contradictions_detected`, `hard_barriers_blocked`, `abstentions`, explicitly tagged `operational_distribution_not_accuracy`).
- **Active-Learning Workflow:** Prioritize ads with `contradictions`, high-score disagreement, or borderline `possibly_accessible` scores into `early_career_review.py` for human labelling; freeze the human-labelled test set before activating `VITE_ENABLE_EARLY_CAREER=true`.

## 8. Reproducibility

```bash
# 1. Counterfactual & contract unit tests
PYTHONPATH=platform pytest platform/tests/job_assistant/test_early_career.py -v

# 2. CPU benchmark + LTR + Employer History ablation + frozen-snapshot impact
PYTHONPATH=platform python platform/silver/job_assistant/early_career_eval.py

# 3. Optional Modal L4 GPU NLI + Cross-Encoder benchmark (CC0 Platsbanken only, ~$0.01)
modal run infra/modal/early_career_bench.py

# 4. Generate blind 150-ad human annotation interface
python platform/silver/job_assistant/early_career_review.py
```
