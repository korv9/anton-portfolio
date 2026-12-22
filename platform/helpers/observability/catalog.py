"""Build a public, read-only snapshot of one job dbt invocation. No raw metadata dumps."""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import time
from collections import Counter
from datetime import date, datetime
from pathlib import Path

import duckdb

from helpers.core.config import DATABASE, PLATFORM
from helpers.observability import evidence, intelligence
from helpers.observability.runs import LOG_IDS, stamp
from helpers.storage.warehouse_store import git_commit

PROFILE_ROWS = 5_000
FULL_PROFILE_TABLES = frozenset({"dim_job", "dim_organisation", "fact_ted_award", "fact_source_run"})
BRONZE_ROWS = 250  # JSON views may materialize large nested values even with a small projection.
SAMPLE_ROWS = 40
LAYERS = ("bronze", "silver", "gold")

# A schema change never grants access to values. Project only reviewed model/field pairs.
JOB = "canonical_job_id canonical_source current_status data_it source_count published_at application_deadline closed_at"
AD = "ad_id published application_deadline removed_at"
PROJECT = {
    "int_canonical_jobs": JOB,
    "dim_job": "canonical_job_id canonical_source current_status is_data_it source_count published_date application_deadline_at closed_at",
    "stg_job_assistant_ads": AD, "int_job_assistant_ads": AD,
    "fact_job_ad": "canonical_job_id source match_rule first_seen_at last_seen_date is_open is_data_it",
    "dim_date": "date_day year month iso_weekday",
    "fact_source_run": "date_day records_fetched records_new records_updated records_closed",
    "fact_job_lifecycle_event": "canonical_job_id event_type event_at",
    "mart_source_performance": "source window_label unique_canonical_jobs exclusive_jobs",
    "fact_career_board_daily": "date_day position_count is_truncated",
}
SOURCES = {"platsbanken", "ats", "job_links", "jsearch"}
CATEGORIES = {
    "source": SOURCES, "canonical_source": SOURCES,
    "current_status": {"open", "closed", "removed", "expired"},
    "match_rule": {"canonical", "application_url", "platsbanken_id", "ats_requisition_id", "employer_title_location"},
    "event_type": {"discovered", "updated", "missing_in_feed", "merged", "closed", "reopened"},
    "window_label": {"all", "7d", "30d"},
}
DATES = {"published_date", "last_seen_date", "application_deadline_at", "day", "date_day", "published", "published_at", "first_seen_at", "last_seen_at", "event_at",
         "application_deadline", "closed_at", "removed_at"}

# Reviewed handoffs in gold/job_assistant/export.py, outside dbt's dependency graph.
DELIVERY = {
    "ads": ("ads", ["fact_job_ad", "dim_job"]),
    "links": ("ads", ["fact_job_ad", "dim_job", "dim_location", "dim_organisation"]),
    "time-to-close": ("rows", ["mart_job_ad_time_to_close"]),
    "source-intelligence": ("sources", ["mart_source_performance", "mart_source_coverage_gap"]),
    "status": ("runs", ["fact_source_run"]),
}


def quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def save(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def completed(result: dict) -> str | None:
    return next((t["completed_at"] for t in result["timing"] if t["name"] == "execute"), None)


def null_projections(sql):
    """Point to explicit NULL expressions, never expose model SQL or infer column lineage."""
    pattern = re.compile(r"^\s*cast\(null as [a-z]+\) as ([a-z_]+),?\s*$", re.I)
    return {match[1]: number for number, line in enumerate(sql.splitlines(), 1)
            if (match := pattern.match(line))}


def metadata(db, manifest: dict, run: dict) -> dict:
    meta = run["metadata"]
    dataset = meta["invocation_id"]
    if not dataset or dataset != manifest["metadata"]["invocation_id"] or run["args"]["which"] != "build":
        raise ValueError("A matching dbt build and manifest are required")
    nodes = manifest["nodes"]
    results = {r["unique_id"]: r for r in run["results"]}
    models = {k: nodes[k] for k, r in results.items() if k.startswith("model.") and r["status"] == "success"
              and nodes[k]["schema"] in LAYERS and "job_assistant" in nodes[k]["tags"]}
    names = {k: n["alias"] for k, n in models.items()}
    if not names or len(set(names.values())) != len(names) or not all(
            re.fullmatch(r"[a-z][a-z0-9_]*", n) for n in names.values()):
        raise ValueError("Expected unambiguous job model names")
    tests, passed = [], set()
    for k, result in results.items():
        if not k.startswith("test."):
            continue
        node = nodes[k]
        deps = [names[d] for d in node["depends_on"]["nodes"] if d in models]
        table = names.get(node.get("attached_node"), next(iter(deps), ""))
        column = node.get("column_name")
        if result["status"] == "pass" and not node["config"].get("where"):
            passed.add((table, column, (node.get("test_metadata") or {}).get("name")))
        tests.append(dict(name=node["name"], table=table, dependencies=deps, column=column,
                          status=result["status"], severity=node["config"]["severity"].lower(),
                          failures=result["failures"], at=completed(result), description=node["description"]))

    physical = {}
    for schema, name, field, kind, nullable in db.execute("""
        select table_schema, table_name, column_name, data_type, is_nullable
        from information_schema.columns where table_catalog = current_database()
        order by ordinal_position
    """).fetchall():
        physical.setdefault((schema, name), []).append((field, kind, nullable))

    def sources(key):
        if key in manifest["sources"]:
            return {manifest["sources"][key]["source_name"]}
        return {source for parent in nodes[key]["depends_on"].get("nodes", []) for source in sources(parent)}

    tables = []
    for k, node in models.items():
        schema, name = node["schema"], names[k]
        columns = []
        explicit_nulls = null_projections(node.get("raw_code", "")) if schema == "bronze" else {}
        for field, kind, nullable in physical[schema, name]:
            key = all((name, field, rule) in passed for rule in ("unique", "not_null"))
            columns.append(dict(name=field, type=kind, nullable=nullable == "YES", key=key, null_line=explicit_nulls.get(field),
                                description=node["columns"].get(field, {}).get("description", "")))
        tables.append(dict(name=name, layer=schema, schema=schema, materialization=node["config"]["materialized"],
                           path="platform/" + node["original_file_path"].replace("\\", "/"),
                           rows=None, columns=columns, description=node["description"], updated_at=completed(results[k]),
                           upstream=[names[d] for d in node["depends_on"]["nodes"] if d in names],
                           sources=sorted(sources(k))))
    tables.sort(key=lambda t: (LAYERS.index(t["layer"]), t["name"]))
    by_name = {t["name"]: t for t in tables}
    for filename, (collection, parents) in DELIVERY.items():
        if not all(name in by_name for name in parents):
            continue
        path = PLATFORM / f"schemas/delivery/job-assistant-{filename}.json"
        row = json.loads(path.read_text(encoding="utf-8"))["properties"][collection]["items"]
        columns = []
        for field, col in row["properties"].items():
            kind = col.get("type")
            columns.append(dict(name=field, type=" | ".join(kind) if isinstance(kind, list) else kind or "JSON",
                                nullable="null" in kind if kind else None, key=False, description=col.get("description", "")))
        tables.append(dict(name=filename + ".json", schema=collection, layer="published", materialization="contract",
                           path=path.relative_to(PLATFORM.parent).as_posix(), rows=None, columns=columns,
                           description="", updated_at=None, upstream=parents,
                           sources=sorted({s for p in parents for s in by_name[p]["sources"]})))
    return dict(version=1, dataset=dataset, commit=git_commit(), generated_at=meta["generated_at"], release=None,
                tables=tables, tests=tests, coverage=None)


def permitted(field: str, value):
    """Reject unexpected values, including strings in normally numeric fields."""
    if value is None:
        return None
    if field in CATEGORIES:
        if isinstance(value, str) and value in CATEGORIES[field]:
            return value
    elif field in DATES:
        return (value if isinstance(value, date) else datetime.fromisoformat(str(value))).isoformat()
    elif field in {"canonical_job_id", "ad_id"}:
        if re.fullmatch(r"(?:[0-9]{1,9}|ats-[0-9a-f]{16}|(?:links|jsearch)-[a-zA-Z0-9_-]{1,65})", str(value)):
            return str(value)
    elif isinstance(value, (int, float)) and math.isfinite(value):
        return value
    raise ValueError("Unexpected sample value")


def profile_limit(table: dict) -> int:
    if table["name"] in FULL_PROFILE_TABLES and table["materialization"] == "table":
        return 50_000
    if table["layer"] == "bronze" or (table["materialization"] == "view" and table["name"] not in PROJECT):
        return BRONZE_ROWS
    return PROFILE_ROWS


def profile(db, table: dict, dataset: str) -> dict:
    relation = f'{quote(table["schema"])}.{quote(table["name"])}'
    fields = [c["name"] for c in table["columns"]]
    allowed = [f for f in PROJECT.get(table["name"], "").split() if f in fields]
    # One shared, bounded prefix per relation. No arbitrary text values reach the response.
    expressions = ["count(*)"]
    metrics = []
    for col in table["columns"]:
        field, kind = col["name"], col["type"]
        q = quote(field)
        calculations = {"nulls": f"count(*) - count({q})", "distinct": f"count(distinct {q})"}
        if kind == "VARCHAR":
            calculations.update(empty=f"count(*) filter (where {q} = '')",
                                avg_length=f"avg(length({q}))", max_length=f"max(length({q}))")
        if field in allowed:
            if field in DATES:
                stamp = f"try_cast({q} as timestamp)"
                calculations.update(min=f"min({stamp})", max=f"max({stamp})",
                                    frequencies=f"histogram(date_trunc('month', {stamp}))")
            elif kind in {"BIGINT", "INTEGER", "SMALLINT", "DOUBLE"}:
                calculations.update(min=f"min({q})", max=f"max({q})", avg=f"avg({q})", median=f"median({q})",
                                    frequencies=f"histogram({q})")
            if field in CATEGORIES or kind == "BOOLEAN":
                calculations["frequencies"] = f"histogram({q})"
        expressions.extend(calculations.values())
        metrics.extend((field, key) for key in calculations)
    order = " order by (current_status = 'open') desc, canonical_job_id" if "current_status" in allowed else ""
    limit = profile_limit(table)
    prefix = f"select * from {relation} limit {limit}"
    values = db.execute(f"select {','.join(expressions)} from ({prefix})").fetchone()
    profiles = {f: {} for f in fields}
    for (field, metric), value in zip(metrics, values[1:], strict=True):
        if metric == "frequencies":
            counts = {k: v for k, v in (value or {}).items()
                      if isinstance(k, (date, bool, int, float)) or k in CATEGORIES.get(field, ())}
            value = [dict(value=k.strftime("%Y-%m") if isinstance(k, date) else str(k), count=n)
                     for k, n in Counter(counts).most_common(10)]
        if isinstance(value, datetime):
            value = value.isoformat()
        if value is not None:
            profiles[field][metric] = value
    sample = []
    if allowed:
        result = db.execute(f"select {','.join(map(quote, allowed))} from ({prefix}){order} limit {SAMPLE_ROWS}")
        for row in result.fetchall():
            try:
                sample.append({field: permitted(field, val) for field, val in zip(allowed, row, strict=True)})
            except ValueError:
                continue
    return dict(dataset=dataset, profiles=profiles, profile_rows=values[0], sample=sample,
                method="open_first" if order else "prefix")


def coverage(db) -> dict:
    """Only active references to open Data/IT jobs count. Multiple boards of one source count once."""
    jobs = """select canonical_job_id, nullif(organisation_number, '') as org from gold.dim_job
              where current_status = 'open' and is_data_it"""
    total, employers = db.execute(f"select count(distinct canonical_job_id), count(distinct org) from ({jobs})").fetchone()
    rows = db.execute(f"""
        with supported as (
            select distinct source, canonical_job_id, org
            from gold.fact_job_ad join ({jobs}) using (canonical_job_id)
            where is_open and source_origin = 'store' and not is_duplicate and source is not null
        ), counted as (
            select *, count(*) over (partition by canonical_job_id) as n from supported
        )
        select source, count(*), count(*) filter (where n = 1), count(distinct org)
        from counted group by source order by source
    """).fetchall()
    sources = [dict(name=name, jobs=n, exclusive=only, overlap=n-only, employers=orgs)
               for name, n, only, orgs in rows if name in SOURCES]
    boards = db.execute("""
        select count(distinct board), count(distinct board) filter (where status = 'ok'),
               count(distinct board) filter (where status = 'failed'),
               count(distinct board) filter (where status = 'ok' and position_count = 0),
               count(distinct board) filter (where status = 'ok' and position_count > 0)
        from gold.fact_career_board_daily where date_day = (select max(date_day) from gold.fact_career_board_daily)
    """).fetchone()
    ats = dict(zip(("monitored", "verified", "failed", "empty", "active"), boards, strict=True)) if boards[0] else {}
    return dict(open_jobs=total, employers=employers, sources=sources, ats=ats)


def source_log(db):
    """Last observation per approved feed plus its last successful collection."""
    rows = db.execute("""
        select source, outcome, started_at, finished_at,
               max(finished_at) filter (where outcome = 'succeeded') over (partition by source),
               max(finished_at) filter (where outcome in ('succeeded', 'partial_success')) over (partition by source),
               records_fetched, records_new, records_updated, records_closed
        from gold.fact_source_run where finished_at is not null
        qualify row_number() over (partition by source order by finished_at desc, run_id desc) = 1
    """).fetchall()
    result = {}
    labels = {"succeeded": "success", "failed": "failed", "degraded": "degraded",
              "partial_success": "partial", "skipped_cached": "cached",
              "skipped_disabled": "skipped_disabled"}
    for key, outcome, start, end, success, collection, fetched, new, updated, closed in rows:
        if key not in LOG_IDS:
            continue
        metrics = {}
        if outcome in {"succeeded", "partial_success"}:
            if key == "jobtech_links":
                metrics["days_fetched"] = fetched
            else:
                metrics["records_fetched"] = fetched
            if key == "jobtech_jobstream":
                metrics.update(records_new=new, records_updated=updated, records_closed=closed)
        result[LOG_IDS[key]] = dict(status=labels.get(outcome, "unknown"),
                                    started_at=stamp(start.isoformat()) if start else None,
                                    completed_at=stamp(end.isoformat()),
                                    last_success_at=stamp(success.isoformat()) if success else None,
                                    last_collection_at=stamp(collection.isoformat()) if collection else None,
                                    metrics=metrics)
    return result


def generate(db, target: Path, out: Path, release: str | None = None, seconds: float = 30) -> dict:
    """Write to an isolated staging folder. The caller controls the hard process timeout and upload."""
    deadline = time.monotonic() + seconds
    manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
    run = json.loads((target / "run_results.json").read_text(encoding="utf-8"))
    catalog = metadata(db, manifest, run)
    if release and not re.fullmatch("[0-9a-f]{64}", release):
        raise ValueError("Invalid release ID")
    catalog["release"] = release
    details = out / "details"
    details.mkdir(parents=True, exist_ok=True)
    catalog["null_rates"] = {}
    try:
        catalog["coverage"] = coverage(db)
        evidence.generate(db, out, catalog["dataset"])
        intelligence.generate(db, out, catalog["dataset"], manifest=manifest, run_results=run)
        catalog["source_log"] = source_log(db)
        first_seen = db.execute("select max(first_seen_at) from gold.dim_job").fetchone()[0]
        catalog["last_ad_seen"] = first_seen.isoformat() if first_seen else None
    except (duckdb.Error, ValueError, OSError) as exc:
        print(f"Coverage or evidence incomplete ({type(exc).__name__})")
    # Prioritise the canonical models when only part of the profiling budget remains.
    catalog["profile_incomplete"] = False
    for table in sorted(catalog["tables"], key=lambda t: t["name"] not in PROJECT):
        if time.monotonic() >= deadline:
            catalog["profile_incomplete"] = True
            break
        if table["layer"] == "published":
            continue
        name = table["name"]
        try:
            relation = f'{quote(table["schema"])}.{quote(name)}'
            if table["materialization"] == "table":
                table["rows"] = db.execute(f"select count(*) from {relation}").fetchone()[0]
            detail = profile(db, table, catalog["dataset"])
            n = detail["profile_rows"]
            if table["rows"] is None:
                limit = profile_limit(table)
                if n < limit:
                    table["rows"] = n
                elif name in PROJECT:
                    table["rows"] = db.execute(f"select count(*) from {relation}").fetchone()[0]
            detail["profile_method"] = (
                "full" if (table["rows"] is not None and n >= table["rows"]) else "bounded_prefix"
            )
            save(details / f"{name}.json", detail)
            table["sample_rows"] = len(detail["sample"])
            if n:
                catalog["null_rates"][name] = {k: round(v["nulls"] / n, 5) for k, v in detail["profiles"].items()}
        except (duckdb.Error, ValueError, OSError) as exc:
            print(f"Profile unavailable for {name} ({type(exc).__name__})")
    save(out / "catalog.json", catalog)
    return catalog


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--target", type=Path, default=PLATFORM / "target/job_assistant")
    parser.add_argument("--release")
    args = parser.parse_args()
    database, target, out = args.db.resolve(), args.target.resolve(), args.out.resolve()
    # dbt views reference ../warehouse relative to the project directory.
    os.chdir(PLATFORM)
    with duckdb.connect(str(database), read_only=True, config={"threads": 2, "memory_limit": "512MB"}) as conn:
        snapshot = generate(conn, target, out, args.release)
        print(f"Catalog {snapshot['dataset']}: {len(snapshot['tables'])} datasets, {len(snapshot['tests'])} tests")
