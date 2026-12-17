-- One row per TED contract award notice and named winner from the search answer (ted.py): Swedish
-- buyers, IT CPV codes. published_date is the notice's publication in TED, not the award decision.
-- winner_raw is the identifier as TED gives it; silver turns it into an organisation number.
with notices as (
    select
        json ->> 'publication-number' as publication_number,
        cast(left(json ->> 'publication-date', 10) as date) as published_date,
        list_distinct(coalesce(from_json(json -> 'winner-identifier', '["VARCHAR"]'), [])) as winners,
        coalesce(from_json(json -> 'buyer-identifier', '["VARCHAR"]'), []) as buyers,
        json -> 'buyer-name' as buyer_names,
        json -> 'winner-name' as winner_names,
        coalesce(from_json(json -> 'classification-cpv', '["VARCHAR"]'), []) as cpv_codes,
        try_cast(json ->> 'result-value-notice' as double) as notice_value,
        json ->> 'result-value-cur-notice' as currency,
        json ->> 'ojs-number' as ojs_number,
        -- What the contract is for, in Swedish where given, else English (ted.py asks for both).
        coalesce(json -> 'title-proc' ->> 'swe', json -> 'title-proc' ->> 'eng') as notice_title,
        concat_ws(' ',
            coalesce(json -> 'description-proc' ->> 'swe', json -> 'description-proc' ->> 'eng'),
            array_to_string(coalesce(from_json(coalesce(json -> 'title-lot' -> 'swe', json -> 'title-lot' -> 'eng'),
                                               '["VARCHAR"]'), []), ' '),
            array_to_string(coalesce(from_json(coalesce(json -> 'description-lot' -> 'swe',
                                                        json -> 'description-lot' -> 'eng'), '["VARCHAR"]'), []), ' ')
        ) as notice_text,
        {{ raw_source_file('filename') }} as source_file
    from {{ raw_or_empty('ted', 'awards', 'ted/awards/*.json') }}
)
select
    publication_number,
    published_date,
    w.winner_raw,
    len(winners) as winners_on_notice,
    -- A name only when the notice has one winner: TED does not pair names with identifiers.
    case when len(winners) = 1 then coalesce(winner_names -> 'swe' ->> 0, winner_names -> 'eng' ->> 0) end
        as winner_name,
    buyers[1] as buyer_raw,
    coalesce(buyer_names -> 'swe' ->> 0, buyer_names -> 'eng' ->> 0) as buyer_name,
    list_distinct(cpv_codes) as cpv_codes,
    notice_value,
    currency,
    ojs_number,
    notices.notice_title,
    notices.notice_text,
    notices.source_file,
    rf.fetched_at as ingested_at
from notices
cross join unnest(notices.winners) as w(winner_raw)
left join {{ ref('stg_raw_file') }} as rf on rf.source_file = notices.source_file
