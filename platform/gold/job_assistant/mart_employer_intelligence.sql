-- Gold mart: one row per verified Swedish legal entity combining historical recruitment
-- activity, junior/graduate hiring evidence, multi-year financial & workforce development,
-- multi-dimensional classification, and double-count-safe TED public contract summaries.
-- Every upstream fact CTE is pre-aggregated to organisation_number to guarantee zero join fanout.
{{ config(materialized='table') }}

with ref_date as (
    select coalesce(max(published_date), current_date) as as_of_date
    from {{ ref('fact_job_ad') }}
    where not is_duplicate and is_data_it and published_date <= current_date + interval 1 day
),
ad_base as (
    select
        f.organisation_number,
        f.job_ad_sk,
        f.published_date,
        f.is_open,
        l.municipality,
        l.region,
        c.role_family,
        c.experience_level,
        coalesce(c.is_graduate, false) as is_graduate,
        coalesce(c.is_internship, false) as is_internship,
        coalesce(c.is_junior_role, false) as is_junior_role
    from {{ ref('fact_job_ad') }} as f
    left join {{ ref('dim_location') }} as l using (location_sk)
    left join {{ ref('int_job_ad_classifications') }} as c using (job_ad_sk)
    where f.organisation_number is not null
      and not f.is_duplicate
      and f.is_data_it
      and not (f.source = 'job_links' and coalesce(f.is_on_platsbanken, false))
),
ad_agg as (
    select
        a.organisation_number,
        count(*)::bigint as ads_historical_total,
        count(*) filter (where a.published_date >= r.as_of_date - interval 7 day)::bigint as ads_7d,
        count(*) filter (where a.published_date >= r.as_of_date - interval 30 day)::bigint as ads_30d,
        count(*) filter (where a.published_date >= r.as_of_date - interval 90 day)::bigint as ads_90d,
        count(*) filter (where a.published_date >= r.as_of_date - interval 365 day)::bigint as ads_12m,
        count(distinct strftime(a.published_date, '%Y-%m'))
            filter (where a.published_date >= r.as_of_date - interval 365 day)::integer as active_months_12m,
        min(a.published_date) as first_ad_date,
        max(a.published_date) as last_ad_date,
        count(distinct a.municipality) filter (where a.municipality is not null)::integer as municipality_count,
        -- Junior / Graduate / Internship intelligence (distinct from missing seniority)
        count(*) filter (where a.is_open and a.is_junior_role)::bigint as open_junior_count,
        count(*) filter (where a.is_junior_role and a.published_date >= r.as_of_date - interval 365 day)::bigint as junior_ads_12m,
        count(*) filter (where a.is_junior_role)::bigint as junior_ads_total,
        count(*) filter (where a.is_graduate and a.published_date >= r.as_of_date - interval 365 day)::bigint as graduate_ads_12m,
        count(*) filter (where a.is_internship and a.published_date >= r.as_of_date - interval 365 day)::bigint as internship_ads_12m,
        max(a.published_date) filter (where a.is_junior_role) as last_junior_ad_date
    from ad_base as a
    cross join ref_date as r
    group by 1
),
primary_place as (
    select
        organisation_number,
        municipality as primary_municipality,
        region as primary_region
    from (
        select
            organisation_number,
            municipality,
            region,
            count(*) as cnt
        from ad_base
        where municipality is not null
        group by 1, 2, 3
    )
    qualify row_number() over (partition by organisation_number order by cnt desc, municipality asc) = 1
),
role_counts as (
    select
        organisation_number,
        role_family,
        count(*)::bigint as cnt,
        count(*) filter (where is_junior_role)::bigint as junior_cnt
    from ad_base
    where role_family is not null
    group by 1, 2
),
top_roles as (
    select
        organisation_number,
        cast(to_json(list({'role': role_family, 'count': cnt} order by cnt desc, role_family asc)[1:5]) as varchar) as top_roles_json
    from role_counts
    group by 1
),
top_junior_roles as (
    select
        organisation_number,
        cast(to_json(list({'role': role_family, 'count': junior_cnt} order by junior_cnt desc, role_family asc)[1:3]) as varchar) as top_junior_roles_json
    from role_counts
    where junior_cnt > 0
    group by 1
),
capability_counts as (
    select organisation_number, 'software_engineering' as capability, count(*)::bigint as ads
    from ad_base
    where role_family in ('software', 'fullstack', 'frontend', 'python_backend', 'embedded')
    group by 1
    having count(*) >= 2
    union all
    select organisation_number, 'cloud_devops' as capability, count(*)::bigint as ads
    from ad_base
    where role_family = 'devops_cloud'
    group by 1
    having count(*) >= 2
    union all
    select organisation_number, 'ai_ml' as capability, count(*)::bigint as ads
    from ad_base
    where role_family in ('applied_ai', 'ml_engineering', 'data_science')
    group by 1
    having count(*) >= 2
    union all
    select organisation_number, 'cybersecurity' as capability, count(*)::bigint as ads
    from ad_base
    where role_family = 'security'
    group by 1
    having count(*) >= 2
    union all
    select organisation_number, 'data_bi' as capability, count(*)::bigint as ads
    from ad_base
    where role_family in ('data_engineering', 'analytics_engineering', 'data_analysis', 'bi')
    group by 1
    having count(*) >= 2
    union all
    select organisation_number, 'recurring_junior' as capability, count(*)::bigint as ads
    from ad_base
    where is_junior_role
    group by 1
    having count(*) >= 2
),
observed_capabilities as (
    select
        organisation_number,
        cast(to_json(list({'capability': capability, 'ads': ads} order by ads desc, capability asc)) as varchar) as observed_capabilities_json
    from capability_counts
    group by 1
),
fin_latest as (
    select
        organisation_number,
        fiscal_year as latest_report_year,
        revenue as latest_revenue,
        profit as latest_profit,
        employees as latest_employees,
        profit_margin,
        revenue_per_employee,
        is_comparable_yoy,
        revenue_yoy_pct,
        employees_yoy_delta,
        employees_yoy_pct,
        count(*) over (partition by organisation_number)::integer as financial_years_count
    from {{ ref('mart_employer_financial_yearly') }}
    qualify row_number() over (partition by organisation_number order by year_end desc) = 1
),
ted_agg as (
    select
        t.organisation_number,
        count(*)::bigint as ted_award_count,
        count(*) filter (where t.published_date >= r.as_of_date - interval 365 day)::bigint as ted_awards_12m,
        count(*) filter (where coalesce(t.winners_on_notice, 1) = 1 and not coalesce(t.is_framework_agreement, false))::bigint as ted_direct_single_winner_count,
        count(*) filter (where coalesce(t.winners_on_notice, 1) > 1 or coalesce(t.is_framework_agreement, false))::bigint as ted_framework_or_multi_winner_count,
        count(distinct t.buyer_name) filter (where t.buyer_name is not null)::integer as ted_distinct_buyers,
        -- Strict double-count & currency guard: ONLY sum single-winner, non-framework SEK awards
        sum(t.awarded_value) filter (
            where coalesce(t.winners_on_notice, 1) = 1
              and not coalesce(t.is_framework_agreement, false)
              and t.awarded_value is not null
              and t.awarded_value > 0
              and upper(coalesce(t.awarded_value_currency, '')) = 'SEK'
        ) as ted_single_winner_sek_total,
        max(t.published_date) as last_award_date
    from {{ ref('fact_ted_award') }} as t
    cross join ref_date as r
    where t.organisation_number is not null
    group by 1
),
assembled as (
    select
        d.organisation_sk,
        d.organisation_number,
        d.name,
        d.legal_name,
        d.domain,
        coalesce(d.sector, 'unknown') as sector,
        d.legal_form,
        case
            when coalesce(d.sector, '') = 'public' then 'public_sector'
            when coalesce(d.sni_code, '') like '78%'
                 or regexp_matches(lower(coalesce(d.name, '') || ' ' || coalesce(d.legal_name, '')), '\b(bemanning|rekrytering|staffing|recruiting|recruitment|headhunting|academic work|poolia|experis|bravura|manpower|randstad|adecco)\b')
                then 'staffing_recruitment'
            when coalesce(d.sni_code, '') like '6220%'
                 or coalesce(d.sni_code, '') like '7020%'
                 or coalesce(d.sni_code, '') like '7112%'
                 or coalesce(d.kind, '') = 'consultancy'
                 or coalesce(d.is_intermediary, false)
                then 'consulting'
            when d.sni_code is not null then 'product_or_direct'
            else 'unknown'
        end as business_model,
        case
            when coalesce(d.sector, '') = 'public' then 'scb_sector'
            when coalesce(d.sni_code, '') like '78%' then 'scb_sni_2025'
            when regexp_matches(lower(coalesce(d.name, '') || ' ' || coalesce(d.legal_name, '')), '\b(bemanning|rekrytering|staffing|recruiting|recruitment|headhunting|academic work|poolia|experis|bravura|manpower|randstad|adecco)\b')
                then 'name_rule'
            when coalesce(d.sni_code, '') like '6220%'
                 or coalesce(d.sni_code, '') like '7020%'
                 or coalesce(d.sni_code, '') like '7112%'
                then 'scb_sni_2025'
            when coalesce(d.kind, '') = 'consultancy' or coalesce(d.is_intermediary, false) then 'industry_model'
            when d.sni_code is not null then 'scb_sni_2025'
            else 'unknown'
        end as business_model_source,
        case
            when coalesce(d.sector, '') = 'public' and coalesce(d.sni_code, '') like '85%' then 'Education & Research'
            when coalesce(d.sector, '') = 'public' and coalesce(d.sni_code, '') like '86%' then 'Healthcare'
            when coalesce(d.sector, '') = 'public' then 'Public Administration'
            when coalesce(d.sni_code, '') like '62%' or coalesce(d.sni_code, '') like '63%' or coalesce(d.sni_code, '') like '582%' then 'Technology'
            when coalesce(d.sni_code, '') like '61%' then 'Telecommunications'
            when coalesce(d.sni_code, '') like '64%' or coalesce(d.sni_code, '') like '65%' or coalesce(d.sni_code, '') like '66%' then 'Finance & Fintech'
            when coalesce(d.sni_code, '') like '86%' or coalesce(d.sni_code, '') like '87%' or coalesce(d.sni_code, '') like '21%' then 'Healthcare & Life Science'
            when coalesce(d.sni_code, '') like '35%' or coalesce(d.sni_code, '') like '36%' or coalesce(d.sni_code, '') like '38%' then 'Energy & Utilities'
            when coalesce(d.sni_code, '') like '8422%' or coalesce(d.sni_code, '') like '2530%' or coalesce(d.sni_code, '') like '2540%' or coalesce(d.sni_code, '') like '3030%' then 'Defence & Aerospace'
            when coalesce(d.sni_code, '') like '45%' or coalesce(d.sni_code, '') like '46%' or coalesce(d.sni_code, '') like '47%' then 'Retail & E-commerce'
            when coalesce(d.sni_code, '') like '49%' or coalesce(d.sni_code, '') like '50%' or coalesce(d.sni_code, '') like '51%' or coalesce(d.sni_code, '') like '52%' or coalesce(d.sni_code, '') like '53%' then 'Transport & Logistics'
            when coalesce(d.sni_code, '') like '41%' or coalesce(d.sni_code, '') like '42%' or coalesce(d.sni_code, '') like '43%' or coalesce(d.sni_code, '') like '68%' or coalesce(d.section_code, '') = 'M' then 'Construction & Real Estate'
            when coalesce(d.sni_code, '') like '85%' or coalesce(d.sni_code, '') like '72%' then 'Education & Research'
            when coalesce(d.section_code, '') = 'C' then 'Manufacturing'
            when coalesce(d.section_code, '') = 'N' then 'Professional Services'
            when coalesce(d.section_code, '') = 'O' then 'Admin & Support Services'
            when d.section_text is not null then 'Other'
            else 'Unknown'
        end as industry_group,
        d.sni_code,
        d.sni_text,
        coalesce(pp.primary_municipality, d.hq_city) as primary_municipality,
        pp.primary_region,
        coalesce(aa.municipality_count, 0) as municipality_count,
        -- Current open counts from mart_organisation_current (deduplicated per source)
        (coalesce(m.open_ad_count, 0) + coalesce(m.career_board_open_count, 0) + coalesce(m.open_elsewhere_count, 0))::bigint as open_total,
        coalesce(m.open_ad_count, 0)::bigint as open_platsbanken,
        coalesce(m.career_board_open_count, 0)::bigint as open_career_board,
        coalesce(m.open_elsewhere_count, 0)::bigint as open_elsewhere,
        coalesce(aa.ads_7d, 0)::bigint as ads_7d,
        coalesce(aa.ads_30d, 0)::bigint as ads_30d,
        coalesce(aa.ads_90d, 0)::bigint as ads_90d,
        coalesce(aa.ads_12m, 0)::bigint as ads_12m,
        coalesce(aa.ads_historical_total, 0)::bigint as ads_historical_total,
        coalesce(aa.active_months_12m, 0)::integer as active_months_12m,
        coalesce(aa.first_ad_date, m.first_ad_date) as first_ad_date,
        coalesce(aa.last_ad_date, m.last_ad_date) as last_ad_date,
        case
            when (coalesce(m.open_ad_count, 0) + coalesce(m.career_board_open_count, 0) + coalesce(m.open_elsewhere_count, 0)) > 0 then 'hiring_now'
            when coalesce(aa.ads_historical_total, 0) > 0 then 'historically_active'
            when coalesce(ta.ted_award_count, 0) > 0 then 'contracts_only'
            else 'inactive'
        end as hiring_status,
        coalesce(aa.open_junior_count, 0)::bigint as open_junior_count,
        coalesce(aa.junior_ads_12m, 0)::bigint as junior_ads_12m,
        coalesce(aa.junior_ads_total, 0)::bigint as junior_ads_total,
        coalesce(aa.graduate_ads_12m, 0)::bigint as graduate_ads_12m,
        coalesce(aa.internship_ads_12m, 0)::bigint as internship_ads_12m,
        aa.last_junior_ad_date,
        case
            when coalesce(aa.ads_12m, 0) >= 3
                then round(cast(coalesce(aa.junior_ads_12m, 0) as double) / cast(aa.ads_12m as double), 4)
        end as junior_share_12m,
        tr.top_roles_json,
        tjr.top_junior_roles_json,
        oc.observed_capabilities_json,
        fl.latest_report_year,
        coalesce(fl.financial_years_count, 0)::integer as financial_years_count,
        fl.latest_revenue,
        fl.latest_profit,
        fl.latest_employees,
        fl.profit_margin,
        fl.revenue_per_employee,
        coalesce(fl.is_comparable_yoy, false) as is_comparable_yoy,
        fl.revenue_yoy_pct,
        fl.employees_yoy_delta,
        fl.employees_yoy_pct,
        case
            when fl.latest_employees is null or fl.latest_employees <= 0 then 'unknown'
            when fl.latest_employees < 10 then 'micro_1_9'
            when fl.latest_employees < 50 then 'small_10_49'
            when fl.latest_employees < 250 then 'medium_50_249'
            else 'large_250_plus'
        end as workforce_size_band,
        coalesce(fl.is_comparable_yoy and fl.employees_yoy_delta >= 3 and fl.employees_yoy_pct >= 0.05, false) as is_workforce_growing,
        coalesce(fl.is_comparable_yoy and fl.revenue_yoy_pct >= 0.10, false) as is_revenue_growing,
        coalesce(ta.ted_award_count, 0)::bigint as ted_award_count,
        coalesce(ta.ted_awards_12m, 0)::bigint as ted_awards_12m,
        coalesce(ta.ted_direct_single_winner_count, 0)::bigint as ted_direct_single_winner_count,
        coalesce(ta.ted_framework_or_multi_winner_count, 0)::bigint as ted_framework_or_multi_winner_count,
        coalesce(ta.ted_distinct_buyers, 0)::integer as ted_distinct_buyers,
        ta.ted_single_winner_sek_total,
        ta.last_award_date,
        cast('{{ run_started_at }}' as timestamptz) as built_at
    from {{ ref('dim_organisation') }} as d
    left join {{ ref('mart_organisation_current') }} as m using (organisation_sk)
    left join ad_agg as aa on aa.organisation_number = d.organisation_number
    left join primary_place as pp on pp.organisation_number = d.organisation_number
    left join top_roles as tr on tr.organisation_number = d.organisation_number
    left join top_junior_roles as tjr on tjr.organisation_number = d.organisation_number
    left join observed_capabilities as oc on oc.organisation_number = d.organisation_number
    left join fin_latest as fl on fl.organisation_number = d.organisation_number
    left join ted_agg as ta on ta.organisation_number = d.organisation_number
    where not d.is_unknown
      and d.organisation_number is not null
)
select
    cast(organisation_sk as varchar) as organisation_sk,
    cast(organisation_number as varchar) as organisation_number,
    cast(name as varchar) as name,
    cast(legal_name as varchar) as legal_name,
    cast(domain as varchar) as domain,
    cast(sector as varchar) as sector,
    cast(legal_form as varchar) as legal_form,
    cast(business_model as varchar) as business_model,
    cast(business_model_source as varchar) as business_model_source,
    cast(industry_group as varchar) as industry_group,
    cast(sni_code as varchar) as sni_code,
    cast(sni_text as varchar) as sni_text,
    cast(primary_municipality as varchar) as primary_municipality,
    cast(primary_region as varchar) as primary_region,
    cast(municipality_count as integer) as municipality_count,
    cast(open_total as bigint) as open_total,
    cast(open_platsbanken as bigint) as open_platsbanken,
    cast(open_career_board as bigint) as open_career_board,
    cast(open_elsewhere as bigint) as open_elsewhere,
    cast(ads_7d as bigint) as ads_7d,
    cast(ads_30d as bigint) as ads_30d,
    cast(ads_90d as bigint) as ads_90d,
    cast(ads_12m as bigint) as ads_12m,
    cast(ads_historical_total as bigint) as ads_historical_total,
    cast(active_months_12m as integer) as active_months_12m,
    cast(first_ad_date as date) as first_ad_date,
    cast(last_ad_date as date) as last_ad_date,
    cast(hiring_status as varchar) as hiring_status,
    cast(open_junior_count as bigint) as open_junior_count,
    cast(junior_ads_12m as bigint) as junior_ads_12m,
    cast(junior_ads_total as bigint) as junior_ads_total,
    cast(graduate_ads_12m as bigint) as graduate_ads_12m,
    cast(internship_ads_12m as bigint) as internship_ads_12m,
    cast(last_junior_ad_date as date) as last_junior_ad_date,
    cast(junior_share_12m as double) as junior_share_12m,
    cast(top_roles_json as varchar) as top_roles_json,
    cast(top_junior_roles_json as varchar) as top_junior_roles_json,
    cast(observed_capabilities_json as varchar) as observed_capabilities_json,
    cast(latest_report_year as integer) as latest_report_year,
    cast(financial_years_count as integer) as financial_years_count,
    cast(latest_revenue as double) as latest_revenue,
    cast(latest_profit as double) as latest_profit,
    cast(latest_employees as double) as latest_employees,
    cast(profit_margin as double) as profit_margin,
    cast(revenue_per_employee as double) as revenue_per_employee,
    cast(is_comparable_yoy as boolean) as is_comparable_yoy,
    cast(revenue_yoy_pct as double) as revenue_yoy_pct,
    cast(employees_yoy_delta as double) as employees_yoy_delta,
    cast(employees_yoy_pct as double) as employees_yoy_pct,
    cast(workforce_size_band as varchar) as workforce_size_band,
    cast(is_workforce_growing as boolean) as is_workforce_growing,
    cast(is_revenue_growing as boolean) as is_revenue_growing,
    cast(ted_award_count as bigint) as ted_award_count,
    cast(ted_awards_12m as bigint) as ted_awards_12m,
    cast(ted_direct_single_winner_count as bigint) as ted_direct_single_winner_count,
    cast(ted_framework_or_multi_winner_count as bigint) as ted_framework_or_multi_winner_count,
    cast(ted_distinct_buyers as integer) as ted_distinct_buyers,
    cast(ted_single_winner_sek_total as double) as ted_single_winner_sek_total,
    cast(last_award_date as date) as last_award_date,
    cast(built_at as timestamptz) as built_at
from assembled
