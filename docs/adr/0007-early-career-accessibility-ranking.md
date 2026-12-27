# ADR 0007: Early-Career Accessibility Ranking via Hybrid Evidence Guards & Pairwise LTR

- **Status:** `Accepted`
- **Date:** `2026-12-27`

## Context

Conventional seniority filters (`experience_level == 'junior'`) match only `170 / 4,686` (3.6%) open canonical Data/IT jobs in jobBricks, while `1,777` jobs are `unspecified` (84.1% with full descriptions) and `902` are `mid` (99.9% with full descriptions). Sprint 3.12's unguarded prompt-based junior-friendly check achieved only `6/12` precision because generic welcoming language often co-occurs with mandatory 3–5+ year or senior-leadership requirements (`976` contradictory ads in the frozen snapshot).

## Decision

1. Separate **role seniority**, **opportunity type** (8 classes, isolating student/LIA/internship/thesis), and **early-career accessibility** (6 states) in `platform/helpers/early_career.py` without overwriting existing seniority.
2. Adopt a **two-stage CPU hybrid architecture**: Stage 1 enforces deterministic hard-barrier guards (blocking `years_required >= 3`, `2–5` year Mid ranges, senior titles/leadership, architecture ownership, providing mentorship, day-one independence, and student types) plus verified verbatim quote provenance; Stage 2 scores/ranks surviving candidates with structured semantic evidence (Pairwise LTR validated at `90.0%` P@10, `0.9290` NDCG@10, `0` hard-barrier violations on the frozen CC0 test set).
3. Keep the frontend filter (`Include junior-friendly roles` / `Visa även juniorvänliga jobb`) and `AdDetail` evidence block strictly behind `VITE_ENABLE_EARLY_CAREER` (**disabled by default in production**) until human annotations confirm precision on the exported 150-ad blind review set.

## Alternatives Considered

- **Zero-shot Multilingual NLI (`mDeBERTa-v3-base-mnli-xnli`, Modal L4):** Rejected (`NO-GO`: `P@10 = 10%`, `NDCG@10 = 0.1005`, `6` hard-barrier violations in top-10).
- **Multilingual Cross-Encoder (`BAAI/bge-reranker-v2-m3`, Modal L4):** Rejected (`NO-GO`: `NDCG@10 = 0.1136` full text, `0.1805` evidence, `0.3321` with guard).
- **Point-in-time Employer History features:** Rejected (`NO-GO`: degraded `P@10` from `90%` to `70%` and `NDCG@10` from `0.9290` to `0.8521`).

## Consequences

- Zero GPU dependency and `$0/month` extra production inference cost; 100% verbatim quote traceability and PII redaction.
- Production activation remains gated on completing the 150-ad blind human review (`tmp/sprint314_eval/human_review.html`).

## Evidence

- [docs/platform/early-career-nlp.md](../platform/early-career-nlp.md)
- [docs/platform/early-career-nlp/results-3.14.json](../platform/early-career-nlp/results-3.14.json)
- [docs/sprints/jobbricks/3.14-early-career-discovery.md](../sprints/jobbricks/3.14-early-career-discovery.md)
