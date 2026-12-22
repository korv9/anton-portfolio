"""Publish public catalog projections only after verifying the corresponding job build."""
import json
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from helpers.publish import release

INDEX = "status/platform-catalog.json"
JSON = "application/json"


def snapshot(catalog):
    outcomes = {}
    for test in catalog.get("tests", []):
        if test.get("table"):
            counts = outcomes.setdefault(test["table"], {})
            status = test["status"]
            counts[status] = counts.get(status, 0) + 1
    return {"test_counts": outcomes, "dataset": catalog["dataset"], "release": catalog["release"],
            "at": catalog["generated_at"], "coverage": catalog["coverage"],
            "rows": {t["name"]: t["rows"] for t in catalog["tables"]}}


def publish(s3, bucket, root, pointer, previous, etag, invocation):
    catalog = release.strict_json((root / "catalog.json").read_bytes())
    dataset = catalog["dataset"]
    if (catalog["version"] != 1 or catalog["release"] != pointer["release"] or dataset != invocation
            or not re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", dataset)):
        raise ValueError("Invalid catalog identity")
    files = []
    for table in catalog["tables"]:
        name = table["name"]
        if not re.fullmatch(r"[a-zA-Z0-9_.-]+", name):
            raise ValueError("Invalid model name")
        path = root / "details" / (name + ".json")
        if not path.exists():
            continue
        detail = release.strict_json(path.read_bytes())
        if detail["dataset"] != dataset:
            raise ValueError("Mismatched table detail")
        files.append(path)
    for extra_name in ("evidence.json", "intelligence.json"):
        extra = root / extra_name
        if extra.exists():
            if release.strict_json(extra.read_bytes())["dataset"] != dataset:
                raise ValueError(f"Mismatched {extra_name}")
            files.append(extra)
    if len(files) > 150 or sum(p.stat().st_size for p in files) > 12_000_000:
        raise ValueError("Catalog budget exceeded")
    catalog["history"] = []
    if previous:
        old = release.strict_json(previous)
        if old["dataset"] == dataset:
            return
        if old["generated_at"] > catalog["generated_at"]:
            raise ValueError("Refusing older catalog")
        types = {t["name"]: {c["name"]: c["type"] for c in t["columns"]} for t in old["tables"]}
        prior = snapshot(old)
        prior["changes"] = []
        for t in catalog["tables"]:
            for c in t["columns"]:
                before = types.get(t["name"], {}).get(c["name"])
                if before and before != c["type"]:
                    prior["changes"].append([t["name"], c["name"], before, c["type"]])
        prior["null_rates"] = old.get("null_rates", {})
        catalog["history"] = [prior, *old["history"][:9]]
    data = release.encoded(catalog)
    if len(data) > 2_000_000:
        raise ValueError("Catalog index too large")

    def upload(path):
        key = f"status/platform/{dataset}/{path.relative_to(root).as_posix()}"
        release.immutable(s3, bucket, key, path.read_bytes(), JSON)

    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(upload, files))
    current, _ = release.read(s3, bucket, release.CURRENT)
    if json.loads(current)["groups"]["job-assistant"] != pointer:
        raise ValueError("Job release changed during profiling")
    condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
    s3.put_object(Bucket=bucket, Key=INDEX, Body=data, ContentType=JSON,
                  CacheControl=release.SHORT, **condition)


def main():
    s3, bucket = release.client()
    current, _ = release.read(s3, bucket, release.CURRENT)
    pointer = json.loads(current)["groups"]["job-assistant"]
    group = release.group_manifest(s3, bucket, pointer)
    target = Path("platform/target/job_assistant/run_results.json")
    invocation = json.loads(target.read_bytes())["metadata"]["invocation_id"]
    if not invocation or invocation != group["dq"]["subjects"]["job_assistant"]["invocation_id"]:
        raise ValueError("Current release does not match local dbt invocation")
    previous, etag = release.read(s3, bucket, INDEX)
    with tempfile.TemporaryDirectory() as folder:
        subprocess.run([sys.executable, "-m", "helpers.observability.catalog", folder,
                        "--release", pointer["release"]], check=True, timeout=100)
        publish(s3, bucket, Path(folder), pointer, previous, etag, invocation)
    # Persist prospective job_growth & statistical quality snapshots written during intelligence generation to R2 raw/_state/.
    from helpers.core.config import RAW
    for state_name in (
        "job_growth_snapshots.jsonl",
        "quality_observations.jsonl",
        "schema_baseline.json",
        "quarantine.jsonl",
    ):
        snap = RAW / "_state" / state_name
        if snap.is_file():
            subprocess.run(
                [sys.executable, "-m", "helpers.storage.warehouse_store", "push", "--only", "raw", "--path", f"_state/{state_name}"],
                check=False,
                timeout=45,
            )


if __name__ == "__main__":
    main()
