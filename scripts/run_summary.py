"""Summarise one finished GitHub Actions run, including failures its conclusion hides.

A data run concludes `success` when an optional ingest step fails (pipeline.py), and a
`continue-on-error` step does the same. This reads the run's log for both.

Usage: python scripts/run_summary.py RUN_ID
       python scripts/run_summary.py --meta run.json --log run.log   (saved input, no network)
Exit:  0 succeeded, 1 failed/cancelled/timed out, 2 could not tell, 3 partial, 4 not finished
"""
from __future__ import annotations

import argparse
import ast
from datetime import datetime
import json
import os
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
LOGS = ROOT / "tmp" / "checks"
FIELDS = "attempt,conclusion,createdAt,event,headSha,jobs,status,updatedAt,url,workflowName"
OK_STAGE = {"success", "cached"}
OK_JOB = {"success", "skipped", "neutral"}
ANSI = re.compile(r"(\x1b|\^\[)\[[0-9;]*m")  # gh may write the escape character as "^["
STAMP = re.compile(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ?")
# A named failing test, compiler error or advisory says more than the exception text around it:
# pytest, tsc, node --test (two reporters), Playwright, dbt, pip-audit.
NAMED = re.compile(r"^(FAILED|ERROR) \S+::|error TS\d+:|^\s*✖ (?!failing tests)|^\s*not ok \d+|^\s*1\) \["
                   r"|\d+ of \d+ (FAIL|ERROR) |(Compilation|Database|Runtime) Error in |^\S+ +\S+ +(CVE|PYSEC|GHSA)-")
RAISED = re.compile(r"^\s*(E\s+)?([\w.]+(Error|Exception|Expired)|SystemExit)\b")
FRAME = re.compile(r'File ".*?((?:platform|scripts)/[^"]+)", line (\d+)')
SCRIPT = re.compile(r"^\s*\$ python (platform/\S+\.py)")
LIMIT = 300


def read_log(path: Path) -> list[tuple[str, str]]:
    """(job, message) per line, without the script and environment GitHub echoes before each step."""
    rows, echoed = [], False
    for line in path.read_text(encoding="utf-8", errors="replace").split("\n"):
        parts = line.rstrip("\r").split("\t", 2)
        if len(parts) == 3:
            message = STAMP.sub("", parts[2])
            echoed = echoed or message.startswith("##[group]Run ")
            if not echoed:
                rows.append((parts[0], ANSI.sub("", message)))
            elif message.startswith("##[endgroup]"):
                echoed = False
    return rows


def first_error(lines: list[str]) -> str:
    for pattern in (NAMED, RAISED):
        for i, line in enumerate(lines):
            if pattern.search(line):
                frames = [m for text in lines[:i] if (m := FRAME.search(text))] if pattern is RAISED else []
                where = f" at {frames[-1][1]}:{frames[-1][2]}" if frames else ""
                return line.strip()[:LIMIT] + where
    marks = [i for i, line in enumerate(lines) if line.startswith("##[error]")]
    if not marks:
        return "no error line found; read the log"
    # "Process completed with exit code 1" explains nothing, so keep what was printed before it.
    before = [line.strip() for line in lines[:marks[0]] if line.strip() and not line.startswith("##[")]
    return " / ".join([*before[-3:], lines[marks[0]]])[:LIMIT * 2]


def purpose(lines: list[str]) -> str:
    """What the stage's script is for: the first sentence of its docstring in this checkout."""
    found = next((m[1] for line in reversed(lines) if (m := SCRIPT.match(line))), None)
    if not found or not (ROOT / found).is_file():
        return ""
    text = " ".join((ast.get_docstring(ast.parse((ROOT / found).read_text(encoding="utf-8"))) or "").split())
    return re.split(r"(?<=\.) ", text)[0][:LIMIT]


def failed_stages(rows: list[tuple[str, str]]) -> tuple[int, list[str], list[str]]:
    """Every pipeline_step event (pipeline_quality.report_step) that did not succeed, and every disabled one."""
    total, bad, off, since = 0, [], [], 0
    for i, (_, message) in enumerate(rows):
        if not message.startswith("pipeline_step {"):
            continue
        event = json.loads(message.removeprefix("pipeline_step "))
        if event["status"] == "skipped_disabled":
            off.append(f"{event['step']} ({event.get('reason') or 'no reason given'})")
            since = i + 1
            continue
        total += 1
        if event["status"] not in OK_STAGE:
            name = f"{event['subject']}/{event['step']}" if event.get("subject") else event["step"]
            lines = [m for _, m in rows[since:i]]
            bad.append(f"{name}: {event['status']} ({event['duration_seconds']}s): {first_error(lines)}")
            if about := purpose(lines):
                bad[-1] += f"\n    affects: {about}"
        since = i + 1
    return total, bad, off


def summarise(meta: dict, log: Path | None) -> tuple[int, str]:
    minutes = (datetime.fromisoformat(meta["updatedAt"]) - datetime.fromisoformat(meta["createdAt"])).total_seconds() / 60
    title = f"{meta['workflowName']} ({meta['event']}, {meta['headSha'][:8]}, attempt {meta['attempt']})"
    if meta["status"] != "completed":
        return 4, f"NOT FINISHED: {title}\nGitHub status: {meta['status']}\nRun: {meta['url']}"
    conclusion = meta["conclusion"]
    out = [f"GitHub conclusion: {conclusion} ({minutes:.1f} min including queue)"]
    rows = read_log(log) if log else []
    for job in meta["jobs"]:
        steps = [f"{s['name']} [{s['conclusion']}]" for s in job["steps"] if s["conclusion"] not in OK_JOB]
        lines = [message for name, message in rows if name == job["name"]]
        if job["conclusion"] not in OK_JOB:
            out.append(f"Job {job['name']}: {job['conclusion']}; {', '.join(steps) or 'no failed step recorded'}")
            if log:
                out.append(f"  first error: {first_error(lines)}")
    total, stages, off = failed_stages(rows)
    hidden = [f"{job['name']}: {message}" for job in meta["jobs"] if job["conclusion"] == "success"
              for name, message in rows if name == job["name"] and message.startswith("##[error]")]
    if total:
        out.append(f"Pipeline stages: {total - len(stages)} succeeded, {len(stages)} did not")
        out += [f"  {stage}" for stage in stages]
    if off:
        out.append(f"Disabled stages, not run: {', '.join(off)}")
    if hidden:
        out.append(f"Errors inside successful jobs: {len(hidden)}")
        out += [f"  {line[:LIMIT]}" for line in hidden[:5]]
    skipped = [s["name"] for job in meta["jobs"] for s in job["steps"]
               if s["conclusion"] == "skipped" and not s["name"].startswith("Post ")]
    skipped += [f"job {job['name']}" for job in meta["jobs"] if job["conclusion"] == "skipped"]
    if skipped:
        out.append(f"Skipped: {', '.join(skipped)}")
    if conclusion not in OK_JOB:
        code, outcome = 1, conclusion.upper()
    elif not log:
        code, outcome = 2, "UNKNOWN"
        out.append("The log is unavailable, so failures inside the run were not checked")
    elif stages or hidden:
        code, outcome = 3, "PARTIAL"
    else:
        code, outcome = 0, conclusion.upper()
    return code, "\n".join([f"{outcome}: {title}", *out, f"Run: {meta['url']}", f"Log: {log or 'unavailable'}"])


def download(run_id: str, attempt: int) -> Path | None:
    path = LOGS / f"gh-{run_id}-{attempt}.log"
    if path.is_file():
        return path
    LOGS.mkdir(parents=True, exist_ok=True)
    # An interrupted download must not pass for a complete log.
    part = path.with_suffix(f".{os.getpid()}.part")
    with part.open("wb") as target:
        done = subprocess.run(["gh", "run", "view", run_id, "--attempt", str(attempt), "--log"],
                              cwd=ROOT, stdout=target)
    if done.returncode or not part.stat().st_size:
        part.unlink()
        return None
    part.replace(path)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run_id", nargs="?")
    parser.add_argument("--meta", type=Path, help="saved output of gh run view --json")
    parser.add_argument("--log", type=Path, help="saved output of gh run view --log")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    if args.meta:
        meta, log = json.loads(args.meta.read_text(encoding="utf-8")), args.log
    elif args.run_id and args.run_id.isdigit():
        view = subprocess.run(["gh", "run", "view", args.run_id, "--json", FIELDS],
                              cwd=ROOT, stdout=subprocess.PIPE, encoding="utf-8")
        if view.returncode:
            return 2
        meta = json.loads(view.stdout)
        log = download(args.run_id, meta["attempt"]) if meta["status"] == "completed" else None
    else:
        parser.error("give a numeric run ID, or --meta with --log")
    code, text = summarise(meta, log)
    print(text)
    return code


if __name__ == "__main__":
    raise SystemExit(main())
