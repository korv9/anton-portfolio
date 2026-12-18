"""Published job references and bounded lifecycle lineage. Never copy free text, URLs, scores or model payloads."""
import json
from pathlib import Path

import duckdb


def generate(db, out: Path, dataset: str) -> None:
    limit = 12_000
    rows = db.execute("""
        select r.canonical_job_id, r.source, r.external_job_id, r.match_rule,
               r.first_seen_date::varchar,
               r.last_seen_date::varchar
        from gold.fact_job_ad r
        join gold.dim_job j using (canonical_job_id)
        where ((j.is_data_it and j.current_status = 'open')
               or j.canonical_job_id in (select external_job_id from gold.fact_job_ad
                   where source = 'platsbanken' and source_origin = 'store'
                     and (removed_at is null or removed_at >= now() - interval 30 days)))
          and r.source_origin = 'store' and not r.is_duplicate
          and r.source in ('platsbanken', 'job_links', 'ats', 'jsearch')
          and r.match_rule in ('canonical', 'platsbanken_id', 'ats_requisition_id',
                               'application_url', 'employer_title_location')
          and regexp_full_match(r.canonical_job_id, '[a-zA-Z0-9_-]{1,80}')
          and regexp_full_match(r.external_job_id, '[a-zA-Z0-9_-]{1,80}')
        order by (j.current_status = 'open') desc, j.first_seen_at desc, 1, 2, 3
        limit ?
    """, [limit + 1]).fetchall()
    kept = rows[:limit]
    cid_set = {r[0] for r in kept}
    meta: dict[str, list] = {}
    events: dict[str, list] = {}
    if cid_set:
        try:
            for cid, csrc, cstat, is_it, scnt in db.execute("""
                select canonical_job_id, canonical_source, current_status, is_data_it, source_count
                from gold.dim_job
                where canonical_source in ('platsbanken', 'job_links', 'ats', 'jsearch')
                  and current_status in ('open', 'closed', 'expired', 'removed')
                  and regexp_full_match(canonical_job_id, '[a-zA-Z0-9_-]{1,80}')
            """).fetchall():
                if cid in cid_set:
                    meta[cid] = [csrc, cstat, bool(is_it), int(scnt or 1)]
        except duckdb.Error:
            pass
        try:
            for cid, etype, edate, src in db.execute("""
                select canonical_job_id, event_type, event_date::varchar, source
                from gold.fact_job_lifecycle_event
                where event_type in ('discovered', 'updated', 'missing_in_feed', 'merged', 'closed', 'reopened')
                  and source in ('platsbanken', 'job_links', 'ats', 'jsearch')
                  and regexp_full_match(canonical_job_id, '[a-zA-Z0-9_-]{1,80}')
                order by event_date asc, event_type asc
            """).fetchall():
                if cid in cid_set:
                    bucket = events.setdefault(cid, [])
                    if len(bucket) < 6:
                        bucket.append([etype, edate, src])
        except duckdb.Error:
            pass
    payload = {
        "schema": 1,
        "dataset": dataset,
        "truncated": len(rows) > limit,
        "rows": kept,
    }
    if meta:
        payload["meta"] = meta
    if events:
        payload["events"] = events
    (out / "evidence.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
