# Documentation

One document per topic. Each one describes the system as it is; Git history keeps what was
removed. Documents are in English or Swedish, whichever they were written in (marked sv).

The repository overview is in the [root README](../README.md). Folder guides:
[platform](../platform/README.md), [frontend](../frontend/README.md),
[configs](../platform/configs/README.md), [scripts](../scripts/README.md), [infra](../infra/README.md).

## Products (`products/`)

| Document | Covers |
|---|---|
| [jobs/job-assistant.md](products/jobs/job-assistant.md) | The job search: ingestion, technologies, employers, names, delivery |
| [jobs/job-market.md](products/jobs/job-market.md) | Every JobTech ad since 2020: archives and the daily stream |
| [allegora/allegora-gcp.md](products/allegora/allegora-gcp.md) | Allegora (`#fraga-lagen`): search over every law in force on Google Cloud, answers in the Worker (sv) |
| [allegora/workers-ai.md](products/allegora/workers-ai.md) | The law corpora on Workers AI (sv) |
| [ai-act/ai-act.md](products/ai-act/ai-act.md) | EU AI Act data behind Allegora's AI Act corpus |

## Platform (`platform/`)

| Document | Covers |
|---|---|
| [pipeline.md](platform/pipeline.md) | `platform/orchestration/pipeline.py`, the subject registry, schedules, workflows, secrets |
| [storage-and-serving.md](platform/storage-and-serving.md) | Where data is stored and how the site resolves a data path |
| [r2-delivery-contract.md](platform/r2-delivery-contract.md) | Versioned R2 releases: groups, specs, activation, rollback, retention (sv) |
| [delivery-validation.md](platform/delivery-validation.md) | Content checks on the job deliveries before release (sv) |
| [development.md](platform/development.md) | Verification levels, logs and the workspace lifecycle |
| [deploy.md](platform/deploy.md) | Cloudflare hosting, previews, one-time setup, secrets, limits |
| [security.md](platform/security.md) | Security checks, locks and headers |
| [package.md](platform/package.md) | The platform as an installable Python package |
| [idea-lineage.md](platform/idea-lineage.md) | The idea journal, the `ideas:*` commands and the Stop hook |

## Site (`site/`)

| Document | Covers |
|---|---|
| [site-structure.md](site/site-structure.md) | Pages, navigation and routing |
| [design-system.md](site/design-system.md) | The visual direction, tokens, chart forms and the site-wide checks |

## Agents (`agents/`)

The coding agents' working files; their rules are in the root [CLAUDE.md](../CLAUDE.md).

| Document | Covers |
|---|---|
| [agents/PROJECTS.md](agents/PROJECTS.md) | What each project is for, its status and next step (the owner's) |
| [agents/CONTINUITY.md](agents/CONTINUITY.md) | Where the last session stopped, under about 30 lines |

## History

| Document | Covers |
|---|---|
| [decisions/DECISIONS.md](decisions/DECISIONS.md) | Decisions in force, generated from the Idea Lineage journal |
| [decisions/DATA_DECISIONS.md](decisions/DATA_DECISIONS.md) | The data decisions among them |
| [idea-lineage/](idea-lineage/README.md) | The same history per project, generated |

## Checking a document

```sh
python .claude/skills/de-ai-writing/scripts/check_ai_signs.py docs/<folder>/<file>.md
```
