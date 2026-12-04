---
name: project-memory
description: How a session starts, how project status is updated and how it hands over. Use at the start of any substantial task in this repository, when the owner changes a project's status, scope or design rule, and when finishing or handing over work.
---

# Project memory

Three files, one owner each. Facts live in one place; the others link to it.

| File | Owner | Holds | Changed by |
|---|---|---|---|
| `docs/agents/PROJECTS.md` | Anton | what each project (`Job search`, `Allegora`) is, its status and next step | the agent, only when Anton asks in the conversation |
| `docs/agents/CONTINUITY.md` | the agent | where work stands now (`Now` and `Open`), under about 30 lines | the agent, at a handover; lines are replaced, not appended |
| `docs/site/design-system.md` | Anton | the design rules in force | the agent, only when Anton asks to change a design rule |

## Start of a session

1. Read `docs/agents/PROJECTS.md` for the project the task concerns (`Job search` or `Allegora`),
   then `docs/agents/CONTINUITY.md`.
2. Verify the lines you rely on against the code (`git status`, the files named) before
   building on them. If `docs/agents/PROJECTS.md` and the code disagree, say so in the answer;
   do not edit the line without Anton's request.

## During work

A change to `docs/agents/PROJECTS.md` happens only on Anton's request in the conversation
("uppdatera projektläget", a new status or next step for `Job search` or `Allegora`). Show the
changed lines in the answer.

A change to `docs/site/design-system.md` happens only when Anton changes a design rule in the
conversation. Routine fixes, confirmations and explanations need no project-memory update.

## Handover

Before stopping: replace the `Now` and `Open` lines of `docs/agents/CONTINUITY.md` with the
current state, dated, with a provenance tag (`[CODE]`, `[TOOL]`, `[USER]`, `[USER-PENDING]`).
Delete lines about finished work and keep the file under about 30 lines; do not append history.

## What is recorded, and what is not

Recorded in `docs/agents/CONTINUITY.md`: the current state (`Now`) and active pending items or
blockers (`Open`) for `Job search`, `Allegora` and the platform. Never: prompts, user messages,
transcripts, hidden reasoning, secrets or private profiles.
