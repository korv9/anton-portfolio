"""Data workflows stay read-only and guarded; the bootstrap and the release tool keep their
contracts. What each refresh runs is tested in test_pipeline_workflows.py."""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from data_workflows import REUSABLE, workflow  # noqa: E402

REFRESHERS = {"refresh-jobs.yml": "jobs",
              "refresh-job-analysis.yml": "jobs-analysis", "refresh-job-assistant.yml": "job-assistant"}
WORKFLOWS = [*REFRESHERS, "build-warehouse.yml"]
CREDENTIALS = ("R2_ACCOUNT_ID", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET")
SHA = "a" * 40




def steps(filename):
    return [step for job in workflow(filename)["jobs"].values() for step in job["steps"]]


def commands(filename, executable, action=None):
    found = []
    for index, step in enumerate(steps(filename)):
        script = step.get("run", "").replace("\\\n", " ")
        for line in script.splitlines():
            if line.lstrip().startswith("#"):
                continue
            match = re.search(re.escape(executable) + r"\s+([^\n]+)", line)
            if match:
                # Command substitutions may wrap the argv in $(...) or an assignment.
                argv = shlex.split(match[1].rstrip(")"))
                if action is None or argv[0] == action:
                    found.append((index, step, argv))
    return found


def option(argv, flag):
    assert flag in argv, f"Missing {flag}: {argv}"
    return argv[argv.index(flag) + 1]


def bash():
    candidate = shutil.which("bash")
    if os.name == "nt":
        git = shutil.which("git")
        if git:
            # git.exe sits in Git/cmd or, under Git Bash, Git/mingw64/bin; bash.exe is in Git/bin.
            found = [p / "bin/bash.exe" for p in Path(git).resolve().parents if (p / "bin/bash.exe").is_file()]
            candidate = str(found[0]) if found else candidate
    assert candidate and Path(candidate).is_file(), "Bash is needed to verify runner error handling"
    return candidate


def run_script(tmp_path, script, **overrides):
    """Run actual Bash control flow; Python/pip/npm boundaries use offline stubs."""
    tmp_path.mkdir(parents=True, exist_ok=True)
    (tmp_path / "frontend/public/data").mkdir(parents=True, exist_ok=True)
    (tmp_path / "frontend/public/data/catalog.json").write_text('{"files": []}')
    output = tmp_path / "output"
    output.write_text("")
    events = tmp_path / "events"
    events.write_text("")
    env = dict(os.environ, **{name: "fixture" for name in CREDENTIALS}, GITHUB_SHA=SHA,
               GITHUB_OUTPUT=str(output), RUNNER_TEMP=str(tmp_path), EVENT_LOG=str(events),
               PYTHON_EXECUTABLE=sys.executable, SUMMARY_EXIT="0", FAIL_GROUP="", CHECK_EXIT="0",
               FAIL_MATERIALIZE="0", BROKEN_RECEIPT="0", EXISTING_GROUP="", CURRENT_EXIT="0",
               EXISTING_SOURCE_GROUP="")
    env.update(overrides)
    script = re.sub(r"\$\{\{\s*github.sha\s*\}\}", SHA, script)
    script = re.sub(r"\$\{\{\s*[^}]+\}\}", "false", script)
    stub = r'''
python() {
  if [ "${1:-}" = -c ] || [ "${1:-}" = - ]; then
    "$PYTHON_EXECUTABLE" "$@"; return $?
  fi
  printf '%s\t' "$@" >> "$EVENT_LOG"; printf '\n' >> "$EVENT_LOG"
  case "$*" in
    *summarize_news.py*) return "$SUMMARY_EXIT" ;;
    *helpers.publish.release\ current*)
      if [ "$CURRENT_EXIT" != 0 ]; then return "$CURRENT_EXIT"; fi
      if [ -n "$EXISTING_SOURCE_GROUP" ] && [[ " $* " == *" --group $EXISTING_SOURCE_GROUP "* ]] && [[ " $* " == *" --manifest-key manifests/pipeline-smoke.json "* ]]; then
        printf '{"release":"%064d"}\n' 2
      elif [ -n "$EXISTING_GROUP" ] && [[ " $* " == *" --group $EXISTING_GROUP "* ]]; then
        printf '{"release":"%064d"}\n' 1
      else printf '{"release":null}\n'; fi ;;
    *helpers.publish.release*publish*)
      if [ -n "$FAIL_GROUP" ] && [[ " $* " == *" --group $FAIL_GROUP "* ]]; then return 1; fi
      if [ "$BROKEN_RECEIPT" = 1 ]; then printf 'invalid receipt\n'; return 0; fi
      printf '{"release":"%064d"}\n' 0 ;;
    *helpers.publish.release*materialize*) if [ "$FAIL_MATERIALIZE" = 1 ]; then return 1; fi ;;
    *validate*) return "$CHECK_EXIT" ;;
  esac
}
pip() { return 0; }
npm() { if [[ "$*" == *data:check* ]]; then return "$CHECK_EXIT"; fi; }
'''
    result = subprocess.run([bash(), "--noprofile", "--norc", "-e", "-o", "pipefail", "-c", stub + script],
                            cwd=tmp_path, env=env, capture_output=True, text=True, timeout=30)
    calls = [line.split("\t")[:-1] for line in events.read_text().splitlines()] if events.exists() else []
    return result, calls, output.read_text()


@pytest.mark.parametrize("filename", WORKFLOWS)
def test_refresh_permissions_and_git_are_read_only(filename):
    config = workflow(filename)
    for job in config["jobs"].values():
        permissions = job.get("permissions", config.get("permissions", {}))
        assert permissions.get("contents") == "read", filename
        for step in job["steps"]:
            script = step.get("run", "")
            assert not re.search(r"\bgit\s+(?:-\S+\s+)*(commit|push)\b", script), filename


@pytest.mark.parametrize("filename", ["refresh-jobs.yml"])
def test_callers_hold_the_lock_and_bound_the_called_jobs(filename):
    config = yaml.safe_load((ROOT / ".github/workflows" / filename).read_text(encoding="utf-8"))
    (job,) = config["jobs"].values()
    assert job["uses"] == REUSABLE and job["secrets"] == "inherit"
    # The caller's token bounds every called job: only the alert's issue write is added.
    assert job["permissions"] == {"contents": "read", "actions": "read", "issues": "write"}
    assert config["permissions"] == {"contents": "read"}
    assert config[True]["schedule"]
    reusable = yaml.safe_load((ROOT / REUSABLE).read_text(encoding="utf-8"))
    # A called workflow runs inside its caller's run; the same group here would wait on itself.
    assert "concurrency" not in reusable and list(reusable[True]) == ["workflow_call"]
    assert reusable["permissions"] == {"contents": "read"}
    assert "permissions" not in reusable["jobs"]["refresh"]


@pytest.mark.parametrize("filename", WORKFLOWS)
def test_credentials_reject_each_missing_or_whitespace_value(tmp_path, filename):
    # The guard is the first step of the shared setup, which every data workflow uses.
    assert any(step.get("uses") == "./.github/actions/data-setup" for step in steps(filename)), filename
    action = yaml.safe_load((ROOT / ".github/actions/data-setup/action.yml").read_text(encoding="utf-8"))
    guard = action["runs"]["steps"][0]["run"]
    assert all(name in guard for name in CREDENTIALS)
    for name in CREDENTIALS:
        for value in ("", " \n\t"):
            result, calls, outputs = run_script(tmp_path, guard, **{name: value})
            assert result.returncode != 0 or "ok=false" in outputs, f"{filename}: accepts {name}={value!r}"
            assert not calls, f"{filename}: reached ingestion/publication without {name}"
    # Harmless pasted line endings must not make a valid secret into a shell command.
    result, calls, outputs = run_script(tmp_path, guard, **{name: "fixture\n" for name in CREDENTIALS})
    assert result.returncode == 0 and "ok=false" not in outputs, filename


def test_weekly_retention_is_a_dry_run_unless_the_owner_opts_in(tmp_path):
    (step,) = [s for s in steps("build-warehouse.yml") if "helpers.publish.retention" in s.get("run", "")]
    assert "--apply" not in step["run"]
    assert step["env"]["APPLY"] == "${{ vars.RETENTION_APPLY == 'true' && '--apply' || '' }}"
    for apply in ("", "--apply"):
        summary = tmp_path / f"summary{apply}"
        result, calls, _ = run_script(tmp_path / f"run{apply}", step["run"], APPLY=apply,
                                      GITHUB_STEP_SUMMARY=str(summary))
        assert result.returncode == 0, result.stderr
        ((*_, last),) = [call for call in calls if "helpers.publish.retention" in call]
        assert (last == "--apply") == bool(apply)
        assert "### Release retention" in summary.read_text()


def test_publication_specs_have_disjoint_real_file_owners():
    from helpers.publish import release
    public = ROOT / "frontend/public/data"
    owners = {}
    for spec_path in sorted((ROOT / "platform/configs/delivery").glob("*.json")):
        group = spec_path.stem
        for path in release.selected(public, json.loads(spec_path.read_text())):
            assert path not in owners, f"{path} belongs to both {owners.get(path)} and {group}"
            owners[path] = group


