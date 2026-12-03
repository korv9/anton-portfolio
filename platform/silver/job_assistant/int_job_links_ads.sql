-- A table: the 365 daily snapshots are parsed once, not again by every model and test that reads it
-- (as views they ran the refresh out of memory).
{{ config(materialized='table') }}
-- One row per JobAd Links ad over every stored snapshot day, with its latest content. A day's
-- snapshot holds every current ad, so an ad is removed on the first snapshot day after the last
-- one it appears in; snapshots_missed counts the days between its first and last appearance it
-- was absent from (zero unless a board dropped and restored it).
with snapshots as (
    select * from {{ ref('stg_job_links_snapshots') }}
),
days as (
    select distinct snapshot_date from snapshots
),
spans as (
    select
        link_id,
        min(snapshot_date) as first_snapshot,
        max(snapshot_date) as last_snapshot,
        count(*) as snapshots_seen,
        count(distinct content_hash) as content_versions
    from snapshots
    group by link_id
),
latest as (
    select * exclude (snapshot_date)
    from snapshots
    qualify row_number() over (partition by link_id order by snapshot_date desc) = 1
)
select
    latest.*,
    spans.first_snapshot,
    spans.last_snapshot,
    spans.snapshots_seen,
    spans.content_versions,
    (select count(*) from days
     where days.snapshot_date between spans.first_snapshot and spans.last_snapshot)
        - spans.snapshots_seen as snapshots_missed,
    (select min(days.snapshot_date) from days where days.snapshot_date > spans.last_snapshot) as removed_on,
    spans.last_snapshot = (select max(snapshot_date) from days) as is_current
from spans
join latest using (link_id)
