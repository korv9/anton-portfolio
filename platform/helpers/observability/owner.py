"""Optional, private projection. Never write into public delivery or expose raw errors."""
import os
import re
from pathlib import Path

import duckdb

from helpers.core.config import DATABASE, PLATFORM, PUBLIC, RAW
from helpers.core.io import dumps, read_json
from helpers.storage.ingest_run import utc_now
from helpers.storage.upload import client

BUCKET = "anton-portfolio-warehouse"


def small(path: Path) -> dict:
    if path.is_file() and path.stat().st_size <= 4_000_000:
        return read_json(path)
    return {}


def status(raw: Path) -> dict:
    checkpoints = small(raw / "_state/checkpoints.json")
    annual = small(raw / "job_assistant/annual_reports_status.json")
    seniority = small(raw / "job_assistant/seniority.json")
    return {
        "checkpoints": [
            [c["source_id"], c["checkpoint_type"], c["status"], c["updated_at"]]
            for c in sorted(checkpoints.values(), key=lambda c: c["updated_at"], reverse=True)[:50]
            if re.fullmatch(r"[a-z0-9_]{1,60}", c["source_id"])
            and c["checkpoint_type"] in ("etag", "last_modified", "cursor", "stream_date", "last_successful_run")
            and c["status"] in ("ok", "degraded", "failed")
        ],
        "cooldowns": [[f["category"], f["retry_after"]] for f in list(annual.get("failed_files", {}).values())[:20]
                      if f["category"] in ("schema_error", "rate_limited", "network_error", "time_budget_exceeded")],
        "neuron_cap": seniority.get("cap") if type(seniority.get("cap")) in (float, int) else None,
    }


def failed_keys(db, results: dict) -> list:
    """Recheck only approved unique-key failures. No dynamic SQL from dbt artifacts."""
    examples = []
    for model, table, column in (
        ("int_job_assistant_ads", "silver.int_job_assistant_ads", "ad_id"),
        ("int_canonical_jobs", "silver.int_canonical_jobs", "canonical_job_id"),
        ("fact_job_ad", "gold.fact_job_ad", "job_ad_sk"),
        ("dim_job", "gold.dim_job", "canonical_job_id"),
    ):
        if any(node.get("status") == "fail" and node["unique_id"].startswith("test.")
               and f".unique_{model}_{column}." in node["unique_id"] for node in results.get("results", [])):
            for key, count in db.execute(f"""
                select {column}, count(*) from {table}
                where regexp_full_match({column}, '[a-zA-Z0-9_-]{{1,80}}')
                group by 1 having count(*) > 1 order by 2 desc, 1 limit 5
            """).fetchall():
                examples.append([model, key, count])
    return examples


def records(db, raw: Path) -> dict:
    """Structured inputs and cached classifications, excluding text, quotes and URLs."""
    cache = small(raw / "job_assistant/seniority.json").get("ads", {})
    found = {}
    for ad, contacts, required, preferred in db.execute("""
        select a.ad_id, a.contact_redactions, len(a.must_have), len(a.nice_to_have)
        from silver.int_job_assistant_ads a join gold.fact_job_ad f on f.external_job_id = a.ad_id
          and f.source = 'platsbanken' and f.source_origin = 'store'
          and (f.removed_at is null or f.removed_at >= now() - interval 30 days)
        where regexp_full_match(a.ad_id, '[0-9]{1,32}')
        order by a.first_seen desc, a.ad_id limit 10000
    """).fetchall():
        entry = cache.get(ad, {})
        row = {"contacts_removed": contacts, "required": required, "preferred": preferred}
        if entry.get("level") in {"graduate", "junior", "mid", "senior", "unclear"}:
            row["level"] = entry["level"]
            if re.fullmatch(r"@cf/[a-z0-9./_-]{1,80}", str(entry.get("model"))):
                row["model"] = entry["model"]
        found[ad] = row
    for ad, event, stamp in db.execute("""
        select external_job_id, event_type, event_at from gold.fact_job_lifecycle_event
        where source = 'platsbanken' and event_type in ('discovered','updated','reopened','closed')
          and try_cast(event_at as timestamp) is not null
        qualify row_number() over (partition by external_job_id order by event_at desc) <= 5
        order by event_at desc limit 20000
    """).fetchall():
        if ad in found:
            found[ad].setdefault("events", []).append([event, stamp.isoformat()])
    return found


def main() -> None:
    if os.environ.get("PLATFORM_OWNER_DIAGNOSTICS") != "true":
        return
    subject = os.environ.get("SUBJECTS")
    if subject not in {"job_assistant", "job_enrichment"} or os.environ.get("R2_BUCKET") != BUCKET:
        raise ValueError("Private diagnostics require a job subject and the private warehouse bucket")
    s3, bucket = client()
    if bucket != BUCKET:
        raise ValueError("Refusing non-private bucket")
    stamp = {"schema": 1, "at": utc_now(), "run": os.environ["GITHUB_RUN_ID"]}

    def store(name: str, values: dict):
        body = dumps({**stamp, **values}, allow_nan=False).encode()
        if len(body) > 4_000_000:
            raise ValueError("Diagnostics size limit exceeded")
        s3.put_object(Bucket=BUCKET, Key=f"control/v1/{name}.json", Body=body,
                      ContentType="application/json", CacheControl="private, no-store")

    report = status(RAW)
    if subject == "job_assistant" and DATABASE.is_file():
        with duckdb.connect(str(DATABASE), read_only=True, config={"threads": 1, "memory_limit": "256MB"}) as db:
            report["examples"] = failed_keys(db, small(PLATFORM / "target/job_assistant/run_results.json"))
            if os.environ.get("PLATFORM_PUBLICATION_OK") == "true":
                ads = PUBLIC / "job-assistant/ads.json"
                if ads.stat().st_size <= 32_000_000:
                    store("records", {"generated_at": read_json(ads)["generated_at"], "rows": records(db, RAW)})
    store(subject, report)


if __name__ == "__main__":
    main()
