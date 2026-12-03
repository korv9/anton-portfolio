-- A table: the 365 daily snapshots are parsed once, not again by every model and test that reads it
-- (as views they ran the refresh out of memory).
{{ config(materialized='table') }}
-- Each JobAd Links ad tied to the JobStream store (stg_job_assistant_ads), so an ad is counted
-- once across both sources:
--   platsbanken          one of its links is a Platsbanken ad the store holds (exact)
--   platsbanken_not_in_store  it links a Platsbanken ad the store does not hold: Arbetsförmedlingen
--                       files it under another field than Data/IT (Links classifies by its own model)
--   probable             no Platsbanken link; the same employer and headline key as a store ad,
--                        in the same municipality (or one side without one), published within
--                        30 days of it
--   links_only           none of these: an ad only the other boards carry
-- A store ad that duplicates another (duplicate_of) is replaced by the ad it duplicates.
with links as (
    select
        link_id, platsbanken_id, municipality, published,
        {{ job_match_key('employer') }} as employer_key,
        {{ job_match_key('headline') }} as headline_key
    from {{ ref('int_job_links_ads') }}
),
stream as (
    select
        coalesce(duplicate_of, ad_id) as ad_id,
        municipality,
        published,
        {{ job_match_key('employer') }} as employer_key,
        {{ job_match_key('headline') }} as headline_key
    from {{ ref('stg_job_assistant_ads') }}
),
fuzzy as (
    select links.link_id, min(stream.ad_id) as ad_id
    from links
    join stream
      on links.platsbanken_id is null
     and links.employer_key = stream.employer_key
     and links.headline_key = stream.headline_key
     and (links.municipality is null or stream.municipality is null
          or lower(links.municipality) = lower(stream.municipality))
     and abs(date_diff('day', links.published, stream.published)) <= 30
    group by links.link_id
)
select
    links.link_id,
    links.platsbanken_id,
    coalesce(exact.ad_id, fuzzy.ad_id) as jobstream_ad_id,
    case
        when exact.ad_id is not null then 'platsbanken'
        when links.platsbanken_id is not null then 'platsbanken_not_in_store'
        when fuzzy.ad_id is not null then 'probable'
        else 'links_only'
    end as match
from links
left join (select distinct ad_id from stream) as exact on exact.ad_id = links.platsbanken_id
left join fuzzy using (link_id)
