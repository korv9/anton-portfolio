---
name: execution-efficiency
description: Shared rules for running long commands, waiting for CI, reading logs, reusing evidence and delegating without filling the context. Load before running a verification level, watching or diagnosing a GitHub Actions run, or giving work to a subagent, in TASK and SPRINT mode. Not needed for a question answered by reading a few files.
---

# Execution efficiency

Run it once, let the terminal wait, read the summary, and open the log only for a question the summary leaves open.

These rules change how work is run and reported, never which checks are required. The checks are in `docs/platform/development.md`, delivery permission is in `AGENTS.md`, and sprint reporting is in section 8 of `docs/sprints/METHODOLOGY.md`.

## Run and wait

| Work | Command | What comes back |
|---|---|---|
| A verification level | `npm run verify:quick` (or `full`, `delivery`) | One line per step, and an excerpt from the first named failure |
| Any other long command | `<command> > tmp/checks/<name>.log 2>&1; echo "exit $?"` | The exit code; then read the last lines |
| A pull request's checks | `gh pr checks <pr> --watch --interval 60 > tmp/checks/pr-<pr>.log 2>&1; echo "exit $?"` | The exit code; the last lines of the log hold the result |
| A workflow run | `gh run watch <run-id> --interval 60 --exit-status > tmp/checks/gh-<run-id>-watch.log 2>&1` | Nothing; then run the summary below |
| A finished run | `python scripts/run_summary.py <run-id>` | Outcome, failed stages, first error, full log path |

- Start each long command once, in the background if the tool allows it. If the tool yields a session or task ID, resume that session. Do not start the command again or poll in a loop.
- The commands above are for Bash. In PowerShell, use `*> <log>` and read `$LASTEXITCODE` on the next line.
- Do not pipe a check into `tail`, `head` or `grep`: the pipe returns their exit code. Redirect to the log, keep the exit code, then read the log.
- Send an update when a result, failure, blocker or decision changes what happens next. "Still running" is not an update.
- After a restart, recover before rerunning: `git log -1`, `gh pr status`, `gh run list --commit <full-sha>`, and the newest files in `tmp/checks/`.

## Report the outcome

- Success: command or workflow, outcome, duration, log path or run link.
- Failure: also the failed stage or test, the first actionable error and the full log path.
- Name the state as it is: queued, in progress, skipped, cancelled, timed out, partial, failed or succeeded. Skipped and pending are not passes.
- `run_summary.py` exits 0 succeeded, 1 failed, cancelled or timed out, 2 could not tell, 3 partial, 4 not finished.

A green data workflow is not proof that its sources were collected. Optional ingest steps can fail while GitHub concludes `success`, so run `run_summary.py` on every data run and report both results. It covers what happened inside that run; whether production is fresh now is a separate check (the `Data heartbeat` workflow or the live artifact).

| Workflow | What a success shows |
|---|---|
| `refresh-job-enrichment.yml` | Optional sources were attempted and stored. It publishes nothing |
| `refresh-job-assistant.yml` | The warehouse was built, tested and published from whatever inputs were stored |
| `data-heartbeat.yml` | Ingestion, stages and releases were within their limits at that time |

Record which run exercised each changed path. A change to `register.py` is proven by an enrichment run on a commit that contains it, not by a publication.

## Match checks to the change

- While developing, run the tests of the affected behaviour. Run the level required by `docs/platform/development.md` once, when the change is ready to deliver.
- Reuse an earlier result only if code, configuration, dependencies, relevant data and environment all still match. Cite its commit and log or run ID. Never reuse a run as evidence of current production health.

## Keep context small

- Search first, then read the relevant lines. Prefer `git diff --stat` before a diff, and SQL aggregates before rows.
- Do not reread a file or repeat a query whose inputs have not changed.
- Open a full log only when the summary leaves a specific question, and search it for that question.

## Delegate

- Use subagents only when the user or the repository's process calls for them. Give each one a separate question, its inputs and a limit on the answer.
- Ask for confirmed findings with `file:line` and the check that supports each one.
- Give a reviewer the diff, the acceptance criteria and the evidence paths, not the history of the session.
