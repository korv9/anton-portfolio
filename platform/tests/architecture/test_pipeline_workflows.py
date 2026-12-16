"""The workflows call platform/orchestration/pipeline.py, and its pipeline.yml keeps the order, the
restore guards and the validation that each publication depends on."""
import importlib.util
import json
import re
import shlex
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from data_workflows import workflow  # noqa: E402

PIPELINE = yaml.safe_load((ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8"))
SUBJECTS, GROUPS = PIPELINE["subjects"], PIPELINE["groups"]
PHASES = ("ingest", "dbt", "export")
# Workflow, the subjects it runs, and the delivery group it publishes.
REFRESHERS = {"refresh-job-assistant.yml": (["job_assistant"], "job-assistant"),
              "refresh-job-enrichment.yml": (["job_enrichment"], None)}
DATA_WORKFLOWS = [*REFRESHERS, "build-warehouse.yml", "run-subject.yml"]




def steps(filename):
    return [step for job in workflow(filename)["jobs"].values() for step in job["steps"]]


def cli(filename, command):
    """(step index, step, argv after the command) for each `pipeline.py <command>` line."""
    found = []
    for index, step in enumerate(steps(filename)):
        for line in step.get("run", "").splitlines():
            match = re.search(r"platform/orchestration/pipeline\.py\s+" + command + r"\b(.*)", line)
            if match:
                found.append((index, step, shlex.split(match[1])))
    return found


def flat(items):
    return [x for item in items for x in (flat(item) if isinstance(item, list) else [item])]


def commands(subject):
    """A subject's steps as (phase, command or dbt spec)."""
    return [(phase, step[phase]) for step in SUBJECTS[subject]["steps"] for phase in PHASES if phase in step]


def position(items, text):
    return next(i for i, item in enumerate(items) if text in str(item))


def load_cli():
    spec = importlib.util.spec_from_file_location("orchestration_cli", ROOT / "platform/orchestration/pipeline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("filename", DATA_WORKFLOWS)
def test_data_workflows_share_the_writer_lock_and_the_setup(filename):
    config = workflow(filename)
    # queue: max keeps every waiting run; the default cancels all but the newest pending one.
    assert config["concurrency"] == {"group": "data-refresh", "cancel-in-progress": False, "queue": "max"}
    uses = [step.get("uses", "") for step in steps(filename)]
    assert next(i for i, use in enumerate(uses) if use.startswith("actions/checkout@")) < uses.index("./.github/actions/data-setup"), filename
    for script in (step.get("run", "") for step in steps(filename)):
        # Sequences, selectors and raw paths live in the registry, not in YAML.
        assert not re.search(r"dbt build|warehouse_store\.py|--path |upload\.py|npm run", script), filename


@pytest.mark.parametrize("filename", DATA_WORKFLOWS)
def test_a_failed_data_job_opens_an_issue_from_a_job_of_its_own(filename):
    jobs = workflow(filename)["jobs"]
    alert = jobs.pop("alert")
    # The weekly build's lanes and plan feed its build job, which the alert follows.
    data = "build" if filename == "build-warehouse.yml" else next(iter(jobs))
    assert filename == "build-warehouse.yml" or len(jobs) == 1, filename
    assert alert["needs"] == data and f"needs.{data}.result" in alert["if"] and "!cancelled()" in alert["if"]
    assert alert["permissions"] == {"contents": "read", "actions": "read", "issues": "write"}
    assert "environment" not in alert, "the alert needs no data secrets"
    assert alert["steps"][-1] == {"uses": "./.github/actions/failure-issue",
                                  "with": {"result": f"${{{{ needs.{data}.result }}}}"}}


def test_pipeline_schedules_match_the_workflow_crons():
    """pipeline.yml's schedule documents the cron of the workflow that runs the subject."""
    crons = {name: [entry["cron"] for entry in workflow(name)[True].get("schedule", [])]
             for name in DATA_WORKFLOWS}
    runner = {subject: name for name, (subjects, _) in REFRESHERS.items() for subject in subjects}
    used = {name: set() for name in crons}
    for subject, config in SUBJECTS.items():
        if config.get("manual"):
            assert config["schedule"] in ("manual", "every push"), subject
            continue
        # A subject on a clock runs in its refresh workflow; the others by hand (run-subject.yml)
        # or in a full rebuild (build-warehouse.yml, which has no schedule).
        if config["schedule"] == "on demand":
            assert subject not in runner, f"{subject} has a refresh workflow, so it has its cron"
            continue
        name = runner[subject]
        assert config["schedule"] in crons[name], f"{subject}: {config['schedule']} is not a cron of {name}"
        used[name].add(config["schedule"])
    for name, schedule in crons.items():
        assert set(schedule) == used[name], f"{name} runs on a cron no subject documents"


@pytest.mark.parametrize("filename", REFRESHERS)
def test_refresh_runs_its_subjects_and_publishes_their_group(filename):
    subjects, group = REFRESHERS[filename]
    ran = [arg for _, _, argv in cli(filename, "run") for arg in argv if not arg.startswith("-")]
    assert set(subjects) <= set(ran), filename
    assert {SUBJECTS[name].get("group") for name in subjects} == {group}
    if not group:
        assert all("ingest" in s for name in subjects for s in SUBJECTS[name]["steps"])
        publish = next(step for _, step, argv in cli(filename, "run") if "publish" in argv)
        assert publish["if"] == "inputs.subjects != 'job_enrichment'"
        return
    publications = [shlex.split(c) for c in flat(GROUPS[group]["publish"]) if "helpers.publish.release publish" in c]
    assert len(publications) == 1
    argv = publications[0]
    assert argv[argv.index("--group") + 1] == group
    assert argv[argv.index("--code-sha") + 1] == "{sha}", "the published commit must be explicit"
    assert json.loads((ROOT / argv[argv.index("--spec") + 1]).read_text())["schema_version"] == 2


def test_no_group_or_subject_uses_the_unversioned_uploader():
    assert "helpers.storage.upload" not in (ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8")


def test_raw_pushes_wait_for_a_successful_restore():
    for filename in ("refresh-job-assistant.yml", "build-warehouse.yml"):
        setup = next(step for step in steps(filename) if step.get("uses") == "./.github/actions/data-setup")
        assert setup["id"] == "setup" and setup["with"]["pull"], f"{filename}: restore needs an outcome id"
        pushes = cli(filename, "push")
        assert pushes, filename
        for _, step, argv in pushes:
            # A push with no condition runs only when every earlier step, the restore included, succeeded.
            assert "if" not in step or "steps.setup.outcome == 'success'" in step["if"], \
                f"{filename}: raw push can overwrite a failed restore"


def test_export_needs_the_whole_build_not_only_a_passing_first_dbt_step(tmp_path, monkeypatch):
    module = load_cli()
    monkeypatch.setattr(module, "PLATFORM", tmp_path)
    target = tmp_path / "target/subject"
    target.mkdir(parents=True)
    (target / "run_results.json").write_text(json.dumps({"results": [{"status": "pass"}]}))
    assert not module.tests_passed("subject")
    module.mark_built("subject")
    assert module.tests_passed("subject")
    (target / "run_results.json").write_text(json.dumps({"results": [{"status": "pass"}, {"status": "fail"}]}))
    assert not module.tests_passed("subject")


def test_daily_jobs_do_not_depend_on_the_heavy_manual_report():
    daily = str(commands("market"))
    manual = str(commands("jobs_analysis"))
    assert "run_history_pipeline.py" not in daily
    assert "run_history_pipeline.py" in manual
    assert SUBJECTS["jobs_analysis"]["manual"] is True
    assert any("configs/delivery/jobs-analysis.json" in c and "materialize" in c
               for c in flat(GROUPS["jobs-analysis"]["publish"]))


def dbt_tags() -> set[str]:
    text = (ROOT / "platform/dbt_project.yml").read_text(encoding="utf-8")
    return {t.strip() for group in re.findall(r"\+tags: \[([^\]]+)\]", text) for t in group.split(",")}


def test_the_weekly_run_builds_every_dbt_subject_before_the_warehouse_is_stored():
    filename = "build-warehouse.yml"
    build = next(i for i, _, argv in cli(filename, "run") if "--all" in argv and "dbt" in argv[argv.index("--only") + 1])
    store = next(i for i, step, argv in cli(filename, "push") if "--all" in argv and "if" not in step)
    publish = next(i for i, _, argv in cli(filename, "run") if "publish" in argv[argv.index("--only") + 1])
    retention = next(i for i, s in enumerate(steps(filename)) if "helpers.publish.retention" in s.get("run", ""))
    assert build < store < publish < retention
    setup = workflow(filename)["jobs"]["build"]["steps"][1]["with"]
    assert setup["pull"] == "--all"
    lane = workflow("build-warehouse.yml")["jobs"]["ingest"]
    setup_lane = next(s["with"] for s in lane["steps"] if s.get("id") == "setup")
    assert "job_assistant" in setup_lane["ml"]
    weekly = {name: s for name, s in SUBJECTS.items() if not s.get("manual")}
    selected = {sel.lstrip("+") for s in weekly.values() for step in s["steps"] if "dbt" in step
                for sel in step["dbt"]["select"]}
    # Manual subjects (built on demand from stored counts) are not part of the weekly run.
    manual = {sel.lstrip("+").removeprefix("tag:") for s in SUBJECTS.values() if s.get("manual")
              for step in s["steps"] if "dbt" in step for sel in step["dbt"]["select"]}
    # jobs is built manually by jobs_analysis (run_history_pipeline.py).
    for tag in sorted(dbt_tags() - {"jobs"} - manual):
        assert f"tag:{tag}" in selected, f"tag:{tag} is not built by `pipeline.py run --all`"


def test_source_freshness_runs_before_the_build_and_never_fails_it():
    module = load_cli()
    calls = []

    class Recorder:
        dry_run = True
        secrets = {"AI_TOKEN"}

        def __call__(self, argv, cwd=None, ok_exit=(), hide=(), timeout=None):
            calls.append((argv, tuple(ok_exit)))

    step = {"select": ["tag:x", "+y"], "freshness": True}
    module.run_subject("s", {"steps": [{"dbt": step}]}, {"dbt"}, Recorder())
    (fresh, fresh_ok), (build, _) = calls
    assert fresh[3:5] == ["source", "freshness"] and fresh_ok == (1, 2)
    assert fresh[fresh.index("--select") + 1:][:2] == ["+tag:x", "+y"] and "build" in build


def test_step_secrets_reach_only_their_step():
    module = load_cli()
    calls = []

    class Recorder:
        dry_run = True
        secrets = {"AI_TOKEN"}

        def __call__(self, argv, cwd=None, ok_exit=(), hide=(), timeout=None):
            calls.append((argv[-1], hide))

    steps = [{"ingest": "python a.py", "secrets": ["AI_TOKEN"]}, {"ingest": "python b.py"}]
    module.run_subject("s", {"steps": steps}, {"ingest"}, Recorder())
    assert [(file, set(hidden)) for file, hidden in calls] == [
        ("a.py", set(module.CREDENTIALS)), ("b.py", {*module.CREDENTIALS, "AI_TOKEN"})]
    jsearch = next(st for st in SUBJECTS["job_enrichment"]["steps"] if "jsearch.py" in st.get("ingest", ""))
    assert jsearch["secrets"] == ["JSEARCH_API_KEY"] and jsearch["optional"] is True


def test_dry_run_names_a_module_that_does_not_exist():
    cli = load_cli()
    assert cli.missing_files([sys.executable, "-m", "helpers.publish.release", "--help"], ROOT) == []
    assert cli.missing_files([sys.executable, "-m", "helpers.publish.relase"], ROOT) == ["-m helpers.publish.relase"]


def test_the_active_releases_are_restored_before_any_subject_runs():
    """A group published from a run keeps its other subjects' files only if the root held them:
    data-setup restores the active releases, and only a fetch-only lane turns that off."""
    action = yaml.safe_load((ROOT / ".github/actions/data-setup/action.yml").read_text(encoding="utf-8"))
    assert any("helpers/publish/restore.py" in s.get("run", "") for s in action["runs"]["steps"])
    for filename in DATA_WORKFLOWS + ["data-subject.yml"]:
        for step in steps(filename):
            if step.get("uses") == "./.github/actions/data-setup" and step.get("with", {}).get("releases") == "false":
                assert filename == "build-warehouse.yml", f"{filename} turns the restore off"


def test_build_warehouse_runs_only_by_hand():
    assert "schedule" not in workflow("build-warehouse.yml")[True]
    assert "schedule" not in workflow("run-subject.yml")[True]
