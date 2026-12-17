"""Published job references only. Never copy free text, URLs, scores or model payloads."""
import json
from pathlib import Path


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
    payload = {"schema": 1, "dataset": dataset, "truncated": len(rows) > limit, "rows": rows[:limit]}
    (out / "evidence.json").write_text(json.dumps(payload, separators=(",", ":")), encoding="utf-8")
