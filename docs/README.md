# Documentation

One document per topic. Each one describes the system as it is; Git history keeps what was
removed. All documentation is written in English.

The repository overview is in the [root README](../README.md). Folder guides:
[platform](../platform/README.md), [frontend](../frontend/README.md),
[configs](../platform/configs/README.md), [scripts](../scripts/README.md), [infra](../infra/README.md).

## Products (`products/`)

| Document | Covers |
|---|---|
| [jobs/job-assistant.md](products/jobs/job-assistant.md) | jobBricks: ingestion, technologies, employers, contracts, accounts, CV matching, delivery |

## Platform (`platform/`)

| Document | Covers |
|---|---|
| [pipeline.md](platform/pipeline.md) | `platform/orchestration/pipeline.py`, the subject registry, schedules, workflows, secrets |
| [data-quality.md](platform/data-quality.md) | Medallion data contracts, write-time validation, quarantine, schema drift & reconciliation |
| [storage-and-serving.md](platform/storage-and-serving.md) | Where data is stored and how the site resolves a data path |
| [r2-delivery-contract.md](platform/r2-delivery-contract.md) | Versioned R2 releases: groups, specs, activation, rollback, retention |
| [delivery-validation.md](platform/delivery-validation.md) | Content checks on the job deliveries before release |
| [seniority-nlp.md](platform/seniority-nlp.md) | Benchmark: which model can read the level of a job ad, and why none was deployed |
| [early-career-nlp.md](platform/early-career-nlp.md) | Sprint 3.14 research: early-career accessibility, LTR vs classification, Modal GPU benchmarks & architecture |
| [occupational-taxonomy.md](platform/occupational-taxonomy.md) | Sprint 3.14.2 occupational hierarchy, responsibility-aware disambiguation, and Modal E5 embedding benchmarks |
| [development.md](platform/development.md) | Verification levels, logs and the workspace lifecycle |
| [deploy.md](platform/deploy.md) | Cloudflare hosting, previews, one-time setup, secrets, limits |
| [security.md](platform/security.md) | Security checks, locks and headers |
| [package.md](platform/package.md) | The platform as an installable Python package |

## Site (`site/`)

| Document | Covers |
|---|---|
| [site-structure.md](site/site-structure.md) | Pages, navigation and routing |
| [design-system.md](site/design-system.md) | jobBricks Design System v4: Warm Espresso tokens, brick anatomy and site-wide checks |

## Agents, Sprints & Decisions (`agents/`, `sprints/`, `adr/`)

Canonical coding-agent instructions live in [AGENTS.md](../AGENTS.md) (`CLAUDE.md` and `GEMINI.md` import it).

| Document | Covers |
|---|---|
| [agents/PROJECTS.md](agents/PROJECTS.md) | What each project is for, its status and next step (owner-managed) |
| [agents/CONTINUITY.md](agents/CONTINUITY.md) | Active multi-project handover, under ~35 lines |
| [sprints/README.md](sprints/README.md) | Chronological sprint index, [METHODOLOGY.md](sprints/METHODOLOGY.md), [TEMPLATE.md](sprints/TEMPLATE.md), and [ROADMAP.md](sprints/ROADMAP.md) |
| [adr/README.md](adr/README.md) | Lightweight Architecture Decision Records (ADRs) |

## Checking documentation

```sh
python scripts/check_docs_workflow.py
python .claude/skills/de-ai-writing/scripts/check_ai_signs.py docs/<folder>/<file>.md
```
