-- Silver: one row per TED award notice and technology its procurement documents name: the procedure's
-- and the lots' titles and descriptions (stg_ted_awards notice_title, notice_text), read with the job
-- search's one vocabulary (seed technology_patterns, the patterns helpers/job_skills.py reads).
-- matched is the text the pattern found, so each hit can be checked against the notice.
{{ config(materialized='table') }}
with notices as (
    select publication_number, any_value(lower(concat_ws(' ', notice_title, notice_text))) as text
    from {{ ref('stg_ted_awards') }}
    group by 1
)
select
    n.publication_number,
    s.skill,
    regexp_extract(n.text, s.pattern) as matched
from notices as n
cross join {{ ref('technology_patterns') }} as s
where regexp_matches(n.text, s.pattern)
