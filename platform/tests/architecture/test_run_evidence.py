"""Short check summaries keep the exit status and name the failure (.claude/skills/execution-efficiency)."""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = Path(__file__).parent / "fixtures"
# Lines of the real run: GitHub concluded success, and two optional stages had failed.
LOG, META = FIXTURES / "run-50940130183.txt", FIXTURES / "run-50940130183.json"

spec = importlib.util.spec_from_file_location("run_summary", ROOT / "scripts/run_summary.py")
run_summary = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_summary)


def verify(tmp_path, failing=""):
    """The real verify.mjs over a stand-in npm, so no check of this checkout runs."""
    (tmp_path / "scripts").mkdir()
    shutil.copy(ROOT / "scripts/verify.mjs", tmp_path / "scripts")
    (tmp_path / "scripts/preflight.py").write_text("")
    npm = tmp_path / "npm.cjs"
    npm.write_text("""
const failing = process.argv[3] === process.env.FAILING
for (let i = 1; i <= 200; i++) {
  const bad = failing && i === 3
  console.log(`${bad ? 'not ok' : 'ok'} ${i} - case ${i}\\n  ---\\n  ...`)
  if (bad) console.error("  location: 'broken.test.ts:4:1'")
}
process.exit(failing ? 7 : 0)
""")
    env = {**os.environ, "npm_execpath": str(npm), "PYTHON": sys.executable, "FAILING": failing}
    return subprocess.run(["node", "scripts/verify.mjs", "quick"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, encoding="utf-8")


def test_a_passing_suite_is_short_and_exits_zero(tmp_path):
    done = verify(tmp_path)
    assert done.returncode == 0, done.stderr
    assert done.stdout.count(": PASS (") == 4 and done.stderr == ""
    logs = list((tmp_path / "tmp/checks").glob("*/*.log"))
    assert len(logs) == 4
    assert len(done.stdout.encode()) < sum(p.stat().st_size for p in logs) / 5


def test_a_failing_suite_keeps_its_exit_code_and_names_the_first_failing_test(tmp_path):
    done = verify(tmp_path, failing="test:unit")
    assert done.returncode == 7
    assert "test:unit: FAIL exit 7" in done.stdout and "test-unit.log" in done.stdout
    assert "knip" not in done.stdout  # checks stop at the first failure
    assert done.stderr.startswith("not ok 3 - case 3") and "broken.test.ts:4:1" in done.stderr


def test_a_successful_github_run_with_failed_stages_is_partial():
    done = subprocess.run([sys.executable, "scripts/run_summary.py", "--meta", str(META), "--log", str(LOG)],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 3, done.stderr
    text = done.stdout
    assert text.startswith("PARTIAL: Refresh job enrichment")
    assert "GitHub conclusion: success" in text and "2 did not" in text
    assert "job_enrichment/register.py: failed" in text and "SCB" in text
    assert "job_enrichment/annual_reports.py: failed" in text and "iXBRL" in text
    assert text.count("AttributeError: 'str' object has no attribute 'get' at "
                      "platform/bronze/job_assistant/register.py:39") == 2
    assert "varsel.py" not in text  # a stage that succeeded is only counted
    assert "publish and verify the group in R2" in text  # this run published nothing


def test_other_outcomes_stay_distinct(tmp_path):
    meta = json.loads(META.read_text(encoding="utf-8"))
    clean = tmp_path / "clean.txt"
    clean.write_text("".join(line + "\n" for line in LOG.read_text(encoding="utf-8").splitlines()
                             if '"status": "success"' in line), encoding="utf-8")
    assert run_summary.summarise(meta, clean)[0] == 0
    code, text = run_summary.summarise(meta, None)
    assert code == 2 and text.startswith("UNKNOWN")  # a missing log is not a pass
    for status in ("queued", "in_progress"):
        code, text = run_summary.summarise({**meta, "status": status, "conclusion": ""}, None)
        assert code == 4 and status in text
    for conclusion in ("cancelled", "timed_out", "failure"):
        other = copy.deepcopy(meta) | {"conclusion": conclusion}
        other["jobs"][0]["conclusion"] = conclusion
        code, text = run_summary.summarise(other, LOG)
        assert code == 1 and text.startswith(conclusion.upper()) and f"refresh / refresh: {conclusion}" in text
    hidden = tmp_path / "hidden.txt"
    hidden.write_text("refresh / alert\tStep\t2026-12-22T01:00:00.0Z ##[error]Process completed with exit code 1.\n",
                      encoding="utf-8")
    code, text = run_summary.summarise(meta, hidden)
    assert code == 3 and "Errors inside successful jobs: 1" in text


def test_an_interrupted_download_leaves_no_log_behind(monkeypatch, tmp_path):
    def cut(argv, cwd, stdout):
        stdout.write(b"half a log")
        return subprocess.CompletedProcess(argv, 1)
    monkeypatch.setattr(run_summary, "LOGS", tmp_path)
    monkeypatch.setattr(run_summary.subprocess, "run", cut)
    assert run_summary.download("1", 1) is None
    assert list(tmp_path.iterdir()) == []


def test_a_disabled_stage_is_named_and_neither_a_pass_nor_a_failure():
    event = {"subject": "job_enrichment", "step": "register.py", "status": "skipped_disabled",
             "duration_seconds": 0.0, "reason": "upstream_incident"}
    total, bad, off = run_summary.failed_stages([("job", "pipeline_step " + json.dumps(event))])
    assert (total, bad, off) == (0, [], ["register.py (upstream_incident)"])
