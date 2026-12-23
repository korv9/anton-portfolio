# ADR 0005 — Seniority: Rules First, No Trained Classifier

- **Status:** Accepted (2026-12-23)
- **Context:** 32.4% of the open jobs have no experience level. Sprint 3.11 tested TF-IDF, frozen embeddings, zero-shot NLI, SetFit, fine-tuning, LoRA and the existing Gemma step on 300 reviewed ads from that group.
- **Decision:** Do not add a trained or zero-shot classifier. Extend the deterministic rules where a blind audit shows at least 90% correct, review the existing junior rule first (4 of 15 right in a small sample), pass the career-page level through to the site, and keep Gemma for Platsbanken only until it reaches 90% per level on a new sample. No GPU, model weights or ML runtime enter the production pipeline.
- **Alternatives Considered:** Fine-tuned e5-small (50–55% correct at Gemma's coverage), TF-IDF (58–61%), and extending Gemma to employers' own ads now (77%, junior 16 of 24, senior 54 of 75). The trained models learned from noisy rule labels, so this rejects them with the labels available today.
- **Consequences:** Most of the unspecified jobs stay unspecified, about 1,572 of 1,766. The benchmark, its tests and its configuration stay in the repository so that a new model can be judged the same way on new labels.
- **Evidence:** [docs/platform/seniority-nlp.md](../platform/seniority-nlp.md), [Sprint 3.11](../sprints/jobbricks/3.11-seniority-nlp-benchmark.md).
