"""Run a subject from source to R2 release, as platform/orchestration/pipeline.yml defines it.

    python platform/orchestration/pipeline.py list
    python platform/orchestration/pipeline.py run job_assistant
    python platform/orchestration/pipeline.py run market jobs_analysis --only ingest,dbt
    python platform/orchestration/pipeline.py run market --only dbt:1      # only the first dbt step
    python platform/orchestration/pipeline.py run --all --dry-run
    python platform/orchestration/pipeline.py pull market           # the subject's raw and feature files from R2
    python platform/orchestration/pipeline.py push market
    python platform/orchestration/pipeline.py push market --only raw
    python platform/orchestration/pipeline.py lanes                 # the build's parallel ingest jobs (JSON)

The same command runs locally and in GitHub Actions. Publishing changes the active release in R2
(the site reads it at once, docs/platform/storage-and-serving.md), so it runs
only in Actions or when asked for with --only publish. One failed subject does not stop the
others; the exit code is non-zero if any failed.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shlex
import subprocess
import time
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

from orchestration import ingest_status  # noqa: E402
from helpers.core.config import DATABASE  # noqa: E402
from helpers.storage import ingest_run, rawstore  # noqa: E402

from orchestration import pipeline_lanes  # noqa: E402
from orchestration import pipeline_quality  # noqa: E402

PLATFORM = Path(__file__).resolve().parents[1]
ROOT = PLATFORM.parent
FEATURES = Path(os.environ.get("PORTFOLIO_FEATURES", ROOT / "warehouse/features"))
PHASES = ("ingest", "dbt", "export", "publish")
CREDENTIALS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
STORE = "python -m helpers.storage.warehouse_store"


def registry() -> dict:
    return yaml.safe_load((PLATFORM / "orchestration" / "pipeline.yml").read_text(encoding="utf-8"))


def flat(items) -> list:
    """YAML aliases (*data_check) nest a list inside a list."""
    return [x for item in items for x in (flat(item) if isinstance(item, list) else [item])]


def expand(command: str) -> list[str]:
    command = re.sub(r"\$\{(\w+)(?::-([^}]*))?\}",
                     lambda m: os.environ.get(m[1]) or m[2] or "", command)
    if "{sha}" in command:
        sha = os.environ.get("GITHUB_SHA") or subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        command = command.replace("{sha}", sha)
    argv = shlex.split(command)
    return [sys.executable, *argv[1:]] if argv[0] == "python" else argv


def dbt_argv(spec: dict, target: str) -> list[str]:
    # buildable: a test runs only when all of its models are selected or upstream of the selection,
    # so another subject's tests against a shared dimension stay with that subject.
    argv = [sys.executable, "-m", "dbt.cli.main", "build", "--profiles-dir", ".",
            "--indirect-selection", "buildable", "--select", *spec["select"]]
    if spec.get("exclude"):
        argv += ["--exclude", *spec["exclude"]]
    return argv + ["--target-path", f"target/{target}"]


def freshness_argv(spec: dict, target: str) -> list[str]:
    """dbt source freshness for the sources upstream of a dbt step; dbt skips those without a
    freshness config. It runs before the build, so the build's run_results.json stands."""
    select = [s if s.startswith("+") else f"+{s}" for s in spec["select"]]
    return [sys.executable, "-m", "dbt.cli.main", "source", "freshness", "--profiles-dir", ".",
            "--select", *select, "--target-path", f"target/{target}"]


def missing_files(argv: list[str], cwd: Path) -> list[str]:
    """Scripts, delivery specs, dbt paths and `-m` modules a command names that do not exist."""
    paths = [a.removeprefix("path:") for a in argv[1:]
             if a.endswith(".py") or a.startswith(("platform/configs/", "path:"))]
    missing = [p for p in paths if not (cwd / p).exists()]
    if argv[1:2] == ["-m"] and len(argv) > 2 and not module_exists(argv[2], cwd):
        missing.append(f"-m {argv[2]}")
    return missing


def module_exists(name: str, cwd: Path) -> bool:
    """`python -m name` run in cwd finds name there or in the installed packages."""
    local = cwd / name.replace(".", "/")
    if local.with_suffix(".py").is_file() or (local / "__main__.py").is_file():
        return True
    try:
        return importlib.util.find_spec(name) is not None
    except ModuleNotFoundError:
        return False


def built(target: str) -> Path:
    """Written when a subject's ingest and dbt steps have all come through; removed when they
    start. A later invocation (--only export) reads it, so a build that stopped after its first
    dbt step cannot be exported on the strength of that step's passing tests."""
    return PLATFORM / "target" / target / "built"


def mark_built(target: str, state: str = "built") -> None:
    built(target).parent.mkdir(parents=True, exist_ok=True)
    built(target).write_text(state, encoding="utf-8")


def tests_passed(target: str) -> bool:
    path = PLATFORM / "target" / target / "run_results.json"
    if not path.is_file() or not built(target).is_file():
        return False
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    return bool(results) and not any(r["status"] in ("fail", "error", "skipped") for r in results)


class Runner:
    def __init__(self, dry_run: bool, secrets=()):
        self.dry_run = dry_run
        self.secrets = set(secrets)
        self.missing: list[str] = []
        self.warnings: dict[str, list[str]] = {}
        self.step_outcomes: dict[str, list[dict]] = {}
        self.last_outcome: str = "success"

    def __call__(self, argv: list[str], cwd: Path = ROOT, ok_exit=(), hide=(), timeout=None) -> None:
        shown = " ".join("python" if a == sys.executable else a for a in argv)
        print(f"  $ {shown}" + ("" if cwd == ROOT else "   (in platform/)"), flush=True)
        if self.dry_run:
            self.missing += missing_files(argv, cwd)
            return
        env = {k: v for k, v in os.environ.items() if k not in hide}
        env["DBT_SEND_ANONYMOUS_USAGE_STATS"] = "false"
        # Steps write under this checkout even when the portfolio package is installed from another.
        env.setdefault("PORTFOLIO_ROOT", str(ROOT))
        if timeout is not None and timeout > 0:
            env["PORTFOLIO_STEP_TIMEOUT_SECONDS"] = str(int(timeout))
        # DuckDB creates the database file, not its folder; a fresh runner whose first step
        # is dbt has no warehouse/ yet.
        Path(env.get("PORTFOLIO_DB", DATABASE)).parent.mkdir(parents=True, exist_ok=True)
        began = time.monotonic()
        outcome = "failed"
        in_gha = os.environ.get("GITHUB_ACTIONS") == "true"
        if in_gha:
            print(f"::group::{pipeline_quality.step_name(argv)}", flush=True)
        try:
            if timeout is not None and timeout <= 0:
                raise subprocess.TimeoutExpired(argv, 0)
            code = subprocess.run(argv, cwd=cwd, env=env, timeout=timeout).returncode
            if code and code not in ok_exit:
                outcome = "degraded" if code == 3 else "failed"
                raise RuntimeError(f"exit {code}: {shown}")
            outcome = "warning" if code else "success"
        except subprocess.TimeoutExpired as error:
            outcome = "skipped_budget" if error.timeout == 0 else "time_budget_exceeded"
            raise RuntimeError(f"time_budget_exceeded ({outcome}, {error.timeout:.0f}s): {shown}") from error
        except OSError as error:
            raise RuntimeError(f"could not start {shown}: {type(error).__name__}") from error
        finally:
            if in_gha:
                print("::endgroup::", flush=True)
            self.last_outcome = outcome
            elapsed = time.monotonic() - began
            pipeline_quality.report_step(argv, outcome, elapsed, timeout_seconds=timeout)


def record_pausable(run: Runner, name: str, step: dict, outcome: str, started: str) -> None:
    """Log every outcome of a step that can be paused, so a pause ends as visibly as it began."""
    pause = step.get("pause")
    if not pause or run.dry_run:
        return
    logged = {"success": pause["exit_0"], "degraded": "degraded", "skipped_disabled": "skipped_disabled"}.get(outcome, "failed")
    skipped = outcome == "skipped_disabled"
    ingest_run.record_source_run(source_id=pause["source_id"], outcome=logged, started_at=started,
                                 error_code=outcome if logged == "failed" else None,
                                 cache_reason=pause["reason"] if skipped else None)
    if skipped:
        pipeline_quality.report_step(expand(step["ingest"]), outcome, 0.0, reason=pause["reason"])
        run.step_outcomes.setdefault(name, []).append(
            {"step": step["ingest"], "status": outcome, "optional": bool(step.get("optional"))})


def run_subject(name: str, subject: dict, phases: set[str], run: Runner) -> None:
    target = subject.get("target", name)
    dbt_steps = sum("dbt" in step for step in subject["steps"])
    seen: dict[str, int] = {}
    subject_budget = 60 * subject.get("ingest_timeout", pipeline_lanes.DEFAULT_TIMEOUT)
    job_budget_env = os.environ.get("PORTFOLIO_JOB_TIMEOUT_MINUTES")
    if job_budget_env and job_budget_env.strip().isdigit():
        # Reserve 20 minutes of the GitHub job for R2 store, validation, publish and diagnostics.
        job_usable = max(60, 60 * (int(job_budget_env.strip()) - pipeline_lanes.RESERVE_MINUTES))
        subject_budget = min(subject_budget, job_usable)
    deadline = time.monotonic() + subject_budget
    # Ingest, dbt and export need no bucket credentials, even when the parent writes status.
    scoped = run.secrets.union(CREDENTIALS)
    exporting = False
    for step in subject["steps"]:
        phase = next(p for p in PHASES if p in step)
        hide = tuple(sorted(scoped - set(step.get("secrets", ()))))
        seen[phase] = seen.get(phase, 0) + 1
        if phase not in phases and f"{phase}:{seen[phase]}" not in phases:
            continue
        if step.get("when_env") and not os.environ.get(step["when_env"]) and not run.dry_run:
            print(f"  skipped ({step['when_env']} is not set): {step[phase]}")
            record_pausable(run, name, step, "skipped_disabled", ingest_run.utc_now())
            continue
        if phase == "dbt":
            if step["dbt"].get("freshness"):
                # Warn-only: a stale or unreadable source is reported and never stops the build.
                run(freshness_argv(step["dbt"], target), cwd=PLATFORM, ok_exit=(1, 2), hide=hide)
            began = time.time()
            try:
                run(dbt_argv(step["dbt"], target), cwd=PLATFORM, hide=hide)
            finally:  # passed or failed, the step's test results join the DQ history
                if not run.dry_run:
                    pipeline_quality.record_dq(FEATURES, name, PLATFORM / "target" / target,
                                               seen[phase], began)
            if not run.dry_run and "dbt" in phases and seen[phase] == dbt_steps:
                mark_built(target)
        else:
            if phase == "export" and not exporting and not run.dry_run:
                if dbt_steps and not tests_passed(target):
                    raise RuntimeError(f"no passing dbt build in platform/target/{target}; not exporting")
                mark_built(target, "exporting")  # invalidate an earlier export before writing any files
                exporting = True
            timeout = step.get("timeout_seconds")
            if phase == "ingest":
                remaining = deadline - time.monotonic() - step.get("reserve_seconds", 0)
                timeout = min(timeout or remaining, remaining)
                if step.get("optional") and remaining < 30:
                    timeout = 0  # leave enough time to close files and record the outcome
            step_started = ingest_run.utc_now()
            try:
                run(expand(step[phase]), hide=hide, timeout=timeout)
                record_pausable(run, name, step, "success", step_started)
                if phase == "ingest" and hasattr(run, "step_outcomes"):
                    run.step_outcomes.setdefault(name, []).append({
                        "step": step[phase],
                        "status": getattr(run, "last_outcome", "success"),
                        "optional": bool(step.get("optional")),
                    })
            except RuntimeError as error:
                record_pausable(run, name, step, getattr(run, "last_outcome", "failed"), step_started)
                if phase == "ingest" and hasattr(run, "step_outcomes"):
                    run.step_outcomes.setdefault(name, []).append({
                        "step": step[phase],
                        "status": getattr(run, "last_outcome", "failed"),
                        "optional": bool(step.get("optional")),
                    })
                if phase != "ingest" or not step.get("optional"):
                    raise
                print(f"::warning::{name}: optional ingest failed; continuing: {error}", flush=True)
                run.warnings.setdefault(name, []).append(str(error))
    if exporting and "export" in phases:
        mark_built(target, "exported")


def publish(config: dict, names: list[str], failed: dict, run: Runner) -> None:
    """Only complete groups with a passing build and all exports can move the release pointer."""
    subjects = config["subjects"]
    for group in dict.fromkeys(subjects[n]["group"] for n in names if "group" in subjects[n]):
        absent = [n for n, s in subjects.items() if s.get("group") == group
                  and (n in failed or (n not in names and not s.get("manual")))]
        if not run.dry_run:
            for n in names:
                s = subjects[n]
                if s.get("group") != group or n in absent:
                    continue
                target = s.get("target", n)
                marker = built(target)
                if not marker.is_file() or marker.read_text(encoding="utf-8") != "exported" or (
                        any("dbt" in step for step in s["steps"]) and not tests_passed(target)):
                    absent.append(n)
        print(f"\n== publish {group}", flush=True)
        if absent:
            print(f"  skipped: {', '.join(absent)} did not succeed in this run")
            failed[f"publish {group}"] = f"{', '.join(absent)} missing a successful build and export"
            continue
        if not run.dry_run and not all(os.environ.get(k, "").strip() for k in CREDENTIALS):
            failed[f"publish {group}"] = "R2 credentials are not set"
            continue
        os.environ["PORTFOLIO_SUBJECT"] = group
        try:
            for command in flat(config["groups"][group]["publish"]):
                run(expand(command), hide=run.secrets)
        except RuntimeError as error:
            failed[f"publish {group}"] = str(error)


MISMATCH = "raw files differ from their fetch log"


def command_run(args, config: dict) -> int:
    subjects = config["subjects"]
    names = [n for n, s in subjects.items() if not s.get("manual")] if args.all else args.subjects
    phases = set(args.only.split(",")) if args.only else set(PHASES)
    if unknown := [n for n in names if n not in subjects] + sorted(
            p for p in phases if p.split(":")[0] not in PHASES):
        raise SystemExit(f"Unknown: {', '.join(unknown)}")
    if not names:
        raise SystemExit("Name a subject or pass --all (python platform/orchestration/pipeline.py list)")
    if args.full_refresh:
        os.environ["PORTFOLIO_FULL_REFRESH"] = "1"
    # Publishing is opt-in outside Actions: a local run never moves an active release by accident.
    if not args.only and not args.dry_run and os.environ.get("GITHUB_ACTIONS") != "true":
        phases.discard("publish")
    secrets = {key for subject in subjects.values() for step in subject["steps"] for key in step.get("secrets", ())}
    run, failed = Runner(args.dry_run, secrets), {}
    # Subjects a lane job already ingested (pipeline_lanes.py): their outcome, not a second ingest.
    laned = pipeline_lanes.read_results(Path(args.ingest_results), subjects) if args.ingest_results else {}
    for name in names:
        print(f"\n== {name}", flush=True)
        if not run.dry_run and any(p.split(":")[0] in ("ingest", "dbt") for p in phases):
            # Also invalidate a previous invocation if this subject is blocked before it starts.
            built(subjects[name].get("target", name)).unlink(missing_ok=True)
        if blocked := [n for n in subjects[name].get("needs", []) if n in failed]:
            failed[name] = f"needs {', '.join(blocked)}"
            continue
        if laned.get(name):
            failed[name] = laned[name]
            continue
        own = {p for p in phases if p.split(":")[0] != "ingest"} if name in laned else phases
        fetch = {p for p in own if p.split(":")[0] == "ingest"}
        now = datetime.now(timezone.utc)
        started = now.isoformat(timespec="seconds")
        # Each fetch-log line names the subject that wrote it (rawstore.lineage).
        os.environ["PORTFOLIO_SUBJECT"] = name
        if fetch:
            try:
                run_subject(name, subjects[name], fetch, run)
            except RuntimeError as error:
                failed[name] = str(error)
        if fetch and not run.dry_run and (
                bad := rawstore.mismatched(subjects[name].get("raw", []), since=now.timestamp() - 1)):
            failed.setdefault(name, f"{MISMATCH}: {', '.join(bad[:3])}")
        # Record ingestion independently. A later dbt/export failure must not change its outcome.
        if "ingest" in own and not run.dry_run and any("ingest" in s for s in subjects[name]["steps"]):
            try:
                try:
                    ingest_status.record(
                        name,
                        subjects[name],
                        started,
                        failed.get(name),
                        run.warnings.get(name, []),
                        step_outcomes=run.step_outcomes.get(name),
                    )
                except TypeError:
                    ingest_status.record(name, subjects[name], started, failed.get(name), run.warnings.get(name, []))
            except Exception as error:  # noqa: BLE001 - the status page must not fail a subject
                print(f"::warning::ingestion status of {name} not recorded: {error}", flush=True)
        if name not in failed and own - fetch:
            try:
                run_subject(name, subjects[name], own - fetch, run)
            except RuntimeError as error:
                failed[name] = str(error)
    if os.environ.get("GITHUB_RUN_ID") and not run.dry_run and ("ingest" in phases or args.ingest_results):
        counts = {n: pipeline_quality.sensor(n, subjects[n].get("raw", [])) for n in names
                  if subjects[n].get("raw")}
        table = pipeline_quality.report(counts)
        print("\nSensor: this run's fetches per subject (fetch logs)\n" + table, flush=True)
        pipeline_quality.write_summary("### Sensor: this run's fetches\n\n" + table)
    if args.results:
        pipeline_lanes.write_results(Path(args.results), names, failed)
    if "publish" in phases:
        # A need is built for its tables, not republished: only the named subjects' groups publish,
        # with every subject of this run in those groups (their exports changed the group's files).
        groups = {subjects[n].get("group") for n in args.named} if args.named and not args.all else None
        publish(config, [n for n in names if groups is None or subjects[n].get("group") in groups],
                failed, run)
    for path in dict.fromkeys(run.missing):
        failed[path] = "file not found"
    print("\n" + ("Failed:" if failed else "Completed with optional failures." if run.warnings else "All succeeded."))
    for name, reason in failed.items():
        print(f"  {name}: {reason}")
    return 1 if failed else 0


def command_store(args, config: dict) -> int:
    """Pull or push the raw and feature files of the named subjects (everything with --all)."""
    run, subjects = Runner(args.dry_run), config["subjects"]
    if args.all:
        if args.action == "pull":
            run(expand(f"{STORE} pull --only raw"))
            run(expand(f"{STORE} pull --only features"))
        else:
            run(expand(f"{STORE} push"))
            run(expand(f"{STORE} status"))
        return 0
    chosen = [subjects[n] for n in args.subjects]
    # Each subject's DQ history (pipeline_quality.py) is stored with its feature files.
    history = [f"{pipeline_quality.DQ}/{n}" for n in args.subjects
               if args.action == "push" and any("dbt" in step for step in subjects[n]["steps"])]
    for tree in ("raw", "features"):
        paths = list(dict.fromkeys(p for s in chosen for p in s.get(tree, [])))
        if tree == "features":
            paths.extend(history)
        elif args.action == "pull":
            for subject in chosen:
                paths.extend(p for p in subject.get("read_raw", []) if p.split("/")[0] not in paths)
        if not paths or args.only not in (None, tree):
            continue
        prune = args.action == "push" and tree == "raw" and all(s.get("prune") for s in chosen)
        run(expand(f"{STORE} {args.action} --only {tree}") + (["--prune"] if prune else [])
            + [x for p in paths for x in ("--path", p)])
    return 0


def write_modes(subject: dict) -> str:
    """The declared write mode per layer: raw=mirror warehouse=overwrite raw=merge(path) ..."""
    return " ".join(f"{layer}=" + (mode if isinstance(mode, str) else f"merge({','.join(mode['merge'])})")
                    for layer, mode in subject["write"].items())


def command_list(config: dict) -> int:
    print(f"{'subject':<19}{'group':<15}{'schedule':<14}{'sla':<6}{'phases':<26}write")
    for name, subject in config["subjects"].items():
        phases = " ".join(dict.fromkeys(next(p for p in PHASES if p in step) for step in subject["steps"]))
        needs = f"   needs {', '.join(subject['needs'])}" if subject.get("needs") else ""
        print(f"{name:<19}{subject.get('group', '-'):<15}{subject['schedule']:<14}"
              f"{subject['sla']['fresh_within']:<6}{phases:<26}{write_modes(subject)}{needs}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("lanes")
    for name in ("run", "pull", "push"):
        sub = commands.add_parser(name)
        sub.add_argument("subjects", nargs="*")
        sub.add_argument("--all", action="store_true",
                         help="Every subject that is not marked manual")
        sub.add_argument("--dry-run", action="store_true",
                         help="Print every command and check that the files it names exist")
        sub.add_argument("--with-needs", action="store_true",
                         help="Add every subject the named ones need (also PORTFOLIO_WITH_NEEDS=1)")
        sub.set_defaults(action=name)
    for name in ("pull", "push"):
        commands.choices[name].add_argument("--only", choices=["raw", "features"])
    run = commands.choices["run"]
    run.add_argument("--only", help="Comma-separated phases: " + ", ".join(PHASES))
    run.add_argument("--full-refresh", action="store_true",
                     help="Refetch history as well as current data (PORTFOLIO_FULL_REFRESH=1)")
    run.add_argument("--results", help="Write {subject: null | error} here (a lane job's outcome)")
    run.add_argument("--ingest-results", help="Folder of lane outcomes: lane subjects skip their ingest")
    args = parser.parse_args()
    config = registry()
    # run-subject.yml: a subject built alone also builds what it needs (pipeline_lanes.with_needs).
    args.named = list(getattr(args, "subjects", None) or [])
    if args.named and (args.with_needs or os.environ.get("PORTFOLIO_WITH_NEEDS") == "1"):
        args.subjects = pipeline_lanes.with_needs(config["subjects"], args.subjects)
        print("Subjects with their needs: " + " ".join(args.subjects), flush=True)
    if args.command == "list":
        return command_list(config)
    if args.command == "lanes":
        print(json.dumps(pipeline_lanes.matrix(config["subjects"])))
        return 0
    return command_run(args, config) if args.command == "run" else command_store(args, config)


if __name__ == "__main__":
    sys.exit(main())
