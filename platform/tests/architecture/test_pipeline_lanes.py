"""The weekly build's parallel ingest lanes (platform/orchestration/pipeline_lanes.py): no two lanes write the
same raw source, a lane stores what it fetched whatever happened, and a lane that failed or
left no outcome blocks publication of its affected subjects."""
import argparse
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "platform"))
sys.path.insert(0, str(ROOT / "platform/orchestration"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ingest_status  # noqa: E402
import pipeline_lanes  # noqa: E402
from data_workflows import workflow  # noqa: E402

SUBJECTS = yaml.safe_load((ROOT / "platform/orchestration/pipeline.yml").read_text(encoding="utf-8"))["subjects"]


def load_cli():
    spec = importlib.util.spec_from_file_location("orchestration_cli", ROOT / "platform/orchestration/pipeline.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_no_raw_source_is_written_from_two_lanes():
    owner = {}
    for name, subject in SUBJECTS.items():
        if subject.get("manual"):
            continue
        for path in subject.get("raw", []):
            source = path.split("/")[0]
            lane = subject.get("lane", f"build:{name}")
            assert owner.setdefault(source, lane) == lane, \
                f"{source} is written from lanes {owner[source]} and {lane}"


def test_every_weekly_subject_that_fetches_has_a_lane():
    for name, subject in SUBJECTS.items():
        fetches = any("ingest" in step for step in subject["steps"])
        if fetches and not subject.get("manual"):
            assert subject.get("lane"), f"{name} ingests in the build job; give it a lane"


def test_a_lane_without_an_outcome_or_with_an_error_fails_its_subjects(tmp_path):
    subjects = {"a": {"lane": "x"}, "b": {"lane": "x"}, "c": {"lane": "y"}, "d": {}}
    (tmp_path / "ingest-x.json").write_text(json.dumps({"a": None, "b": "exit 1: fetch.py"}))
    outcome = pipeline_lanes.read_results(tmp_path, subjects)
    assert outcome["a"] is None
    assert "exit 1: fetch.py" in outcome["b"]
    assert "left no ingest result" in outcome["c"], "a cancelled lane must not count as ingested"
    assert "d" not in outcome


def test_a_failed_ingest_or_mismatch_blocks_publication_and_dependants(tmp_path, monkeypatch, capsys):
    cli = load_cli()
    ran = []

    def run_subject(name, subject, phases, run):
        ran.append((name, sorted(phases)))
        if name == "d" and "ingest" in phases:
            raise RuntimeError("exit 1: python d.py")

    monkeypatch.setattr(cli, "run_subject", run_subject)
    config = {"subjects": {
        "a": {"lane": "x", "steps": [{"ingest": "python a.py"}]},
        "b": {"lane": "x", "steps": [{"ingest": "python b.py"}]},
        "c": {"needs": ["b", "d"], "steps": [{"dbt": {"select": ["c"]}}]},
        "d": {"steps": [{"ingest": "python d.py"}, {"dbt": {"select": ["d"]}}]},
        "e": {"lane": "y", "steps": [{"ingest": "python e.py"}]},
        "f": {"needs": ["e"], "steps": [{"dbt": {"select": ["f"]}}]},
    }, "groups": {}}
    (tmp_path / "ingest-x.json").write_text(json.dumps({"a": None, "b": "timeout"}))
    (tmp_path / "ingest-y.json").write_text(json.dumps({"e": f"{cli.MISMATCH}: e/x.json"}))
    args = argparse.Namespace(all=False, subjects=["a", "b", "d", "c", "e", "f"], only="ingest,dbt",
                              full_refresh=False, dry_run=True, ml="missing", results=None,
                              ingest_results=str(tmp_path))
    assert cli.command_run(args, config) == 1
    assert ran == [("a", ["dbt"]), ("d", ["ingest"])]
    failed = capsys.readouterr().out.split("Failed:")[1]
    assert "b: ingest in lane x: timeout" in failed and "d: exit 1: python d.py" in failed
    assert "e: ingest in lane y" in failed and "f: needs e" in failed and "c: needs b, d" in failed


def test_a_required_source_that_fails_fails_the_run(monkeypatch):
    cli = load_cli()
    monkeypatch.setattr(cli, "run_subject", lambda name, s, phases, run: (_ for _ in ()).throw(
        RuntimeError("HTML page")) if "ingest" in phases else None)
    config = {"subjects": {"a": {"steps": [{"ingest": "python a.py"}]}}, "groups": {}}
    args = argparse.Namespace(all=False, subjects=["a"], only="ingest,dbt", full_refresh=False,
                              dry_run=True, ml="missing", results=None, ingest_results=None)
    assert cli.command_run(args, config) == 1


def test_a_lane_writes_its_outcome(tmp_path, monkeypatch):
    cli = load_cli()
    monkeypatch.setattr(cli, "run_subject", lambda *a: None)
    config = {"subjects": {"a": {"steps": [{"dbt": {"select": ["a"]}}]}}, "groups": {}}
    out = tmp_path / "lanes/ingest-x.json"
    args = argparse.Namespace(all=False, subjects=["a"], only="dbt", full_refresh=False,
                              dry_run=True, ml="missing", results=str(out), ingest_results=None)
    assert cli.command_run(args, config) == 0
    assert json.loads(out.read_text()) == {"a": None}


def test_a_lane_stores_what_it_fetched_even_after_a_timeout():
    jobs = workflow("build-warehouse.yml")["jobs"]
    lane = jobs["ingest"]
    assert lane["strategy"]["fail-fast"] is False
    assert lane["timeout-minutes"] == "${{ matrix.job_timeout }}"
    names = [step.get("name", "") for step in lane["steps"]]
    fetch = lane["steps"][names.index("Fetch the lane's subjects")]
    store = lane["steps"][names.index("Store what the lane fetched, whatever the outcome")]
    assert fetch["timeout-minutes"] == "${{ matrix.timeout }}" and "--results" in fetch["run"]
    assert store["if"] == "${{ always() && steps.setup.outcome == 'success' }}"
    assert "pipeline.py push $SUBJECTS" in store["run"]
    assert store["id"] == "store"
    assert "steps.store.outcome == 'success'" in lane["steps"][names.index("Hand the outcome to the build")]["if"]
    build = jobs["build"]
    assert build["needs"] == "ingest" and "!cancelled()" in build["if"]
    assert any("--ingest-results tmp/lanes" in step.get("run", "") for step in build["steps"])
    for entry in pipeline_lanes.matrix(SUBJECTS):
        assert entry["job_timeout"] - entry["timeout"] >= 15, entry


def test_the_plan_job_prints_the_matrix_without_the_portfolio_package():
    """The plan job installs only PyYAML; -I keeps src/ and PYTHONPATH off the path, as there."""
    script = Path(pipeline_lanes.__file__)
    found = subprocess.run([sys.executable, "-I", str(script)], capture_output=True, text=True, check=True)
    assert json.loads(found.stdout) == pipeline_lanes.matrix(SUBJECTS)


class FakeS3:
    """A bucket whose stored file changes between the read and the first conditional write."""

    class exceptions:
        class NoSuchKey(Exception):
            pass

    def __init__(self):
        self.body, self.etag, self.puts = b'{"subjects": {"other": {"n": 1}}}', '"1"', 0

    def get_object(self, Bucket, Key):
        return {"Body": type("B", (), {"read": lambda _: self.body})(), "ETag": self.etag}

    def put_object(self, Bucket, Key, Body, IfMatch=None, **_):
        from botocore.exceptions import ClientError
        self.puts += 1
        if self.puts == 1:  # another lane wrote first
            self.body, self.etag = b'{"subjects": {"other": {"n": 1}, "lane2": {"n": 2}}}', '"2"'
        if IfMatch != self.etag:
            raise ClientError({"Error": {"Code": "PreconditionFailed"}}, "PutObject")
        self.body = Body


def test_parallel_lanes_do_not_lose_each_others_status(monkeypatch):
    monkeypatch.setattr(ingest_status.time, "sleep", lambda _: None)
    s3 = FakeS3()
    ingest_status.write_merged(s3, "bucket", "mine", {"n": 3})
    assert set(json.loads(s3.body)["subjects"]) == {"other", "lane2", "mine"}
    assert s3.puts == 2


def test_github_360m_ceiling_deadline_propagation_and_enrichment_budget(monkeypatch):
    """Regression: lane matrices never exceed GitHub's 360m runner ceiling, job_enrichment exceeds the
    legacy 45m cap, and pipeline.run_subject propagates remaining step budgets respecting the 20m reserve."""
    cli = load_cli()
    # 1. Lane matrix clamps to <=360m job_timeout with >=20m reserve even when subjects sum > 360m
    huge = {
        "a": {"lane": "big", "ingest_timeout": 250},
        "b": {"lane": "big", "ingest_timeout": 250},
    }
    entry = pipeline_lanes.matrix(huge)[0]
    assert entry["job_timeout"] <= 360 and entry["job_timeout"] - entry["timeout"] >= 20

    # 2. Live pipeline.yml configuration: job_enrichment > 45m, and all real lanes stay <= 360m
    assert SUBJECTS["job_enrichment"]["ingest_timeout"] >= 240
    for lane_entry in pipeline_lanes.matrix(SUBJECTS):
        assert lane_entry["job_timeout"] <= 360
        assert lane_entry["job_timeout"] - lane_entry["timeout"] >= 20

    # 3. Workflows keep 360m max job timeout & shared data-refresh writer lock with queue: max
    for wf_name in ("refresh-job-assistant.yml", "refresh-job-enrichment.yml", "run-subject.yml"):
        wf = workflow(wf_name)
        assert wf["concurrency"]["group"] == "data-refresh"
        assert wf["concurrency"]["cancel-in-progress"] is False
        assert wf["concurrency"]["queue"] == "max"
    assert workflow("run-subject.yml")[True]["workflow_dispatch"]["inputs"]["timeout-minutes"]["default"] == 360

    # 4. Deadline propagation respects PORTFOLIO_JOB_TIMEOUT_MINUTES minus 20m reserve
    seen_timeouts: list[float] = []

    class _Rec:
        dry_run = True
        secrets: set[str] = set()
        step_outcomes: dict = {}
        warnings: dict = {}
        last_outcome = "success"

        def __call__(self, argv, cwd=None, ok_exit=(), hide=(), timeout=None):
            seen_timeouts.append(timeout)

    monkeypatch.setenv("PORTFOLIO_JOB_TIMEOUT_MINUTES", "60")  # usable = 40m = 2400s
    cli.run_subject("s", {"ingest_timeout": 240, "steps": [{"ingest": "python a.py", "timeout_seconds": 3600}]}, {"ingest"}, _Rec())
    assert 2390 <= seen_timeouts[0] <= 2400
