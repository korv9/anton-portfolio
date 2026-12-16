"""Export the whole job market since 2020 to the site.

    python platform/gold/market/export_market.py

Writes frontend/public/data/jobs/market.json and frontend/public/data/jobs/market-weekly.json
from the five gold market models (dbt tag:market):
  - gold.dim_occupation
  - gold.fact_market_ad_monthly
  - gold.fact_market_ad_daily
  - gold.fact_market_condition_monthly
  - gold.mart_source_file
"""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone

from helpers.core import db, io
from helpers.core.config import DATABASE, PUBLIC

OUT = PUBLIC / "jobs/market.json"
WEEKLY = PUBLIC / "jobs/market-weekly.json"


def rows(connection, sql: str) -> list[tuple]:
    return connection.execute(sql).fetchall()


def weekly(connection) -> dict:
    """The weekly file: one row per ISO week and field, oldest first.

    A week is complete only when all seven days are present in fact_market_ad_daily.
    Unknown-field rows stay in the 'all' total and are omitted as a separate field row.
    """
    keys = ("week_start", "iso_week", "field_id", "ads", "vacancies", "days_covered", "complete")
    found = [dict(zip(keys, r)) for r in rows(connection, """
        with days as (
            select
                date_trunc('week', date_day)::date as week_start,
                count(distinct date_day)::bigint as days_covered
            from gold.fact_market_ad_daily
            group by 1
        ),
        per_field as (
            select
                date_trunc('week', d.date_day)::date as week_start,
                d.occupation_field_id as field_id,
                sum(d.ad_count)::bigint as ads,
                sum(d.vacancy_count)::bigint as vacancies
            from gold.fact_market_ad_daily as d
            where d.occupation_field_id <> 'unknown'
            group by 1, 2
            union all
            select
                date_trunc('week', d.date_day)::date as week_start,
                'all' as field_id,
                sum(d.ad_count)::bigint as ads,
                sum(d.vacancy_count)::bigint as vacancies
            from gold.fact_market_ad_daily as d
            group by 1
        )
        select
            strftime(w.week_start, '%Y-%m-%d'),
            strftime(w.week_start, '%G-W%V'),
            p.field_id,
            p.ads,
            p.vacancies,
            w.days_covered,
            w.days_covered = 7
        from per_field as p
        join days as w using (week_start)
        order by w.week_start, p.field_id""")]
    complete = [r["week_start"] for r in found if r["complete"] and r["field_id"] == "all"]
    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "gold.fact_market_ad_daily (JobTech JobStream)",
        "latest_complete_week": complete[-1] if complete else None,
        "method": ("New ads per ISO week, Monday to Sunday, summed from the days JobTech's stream "
                   "has read whole, per occupation field and for the whole market (field_id all). "
                   "A week is complete only when all seven days are read; an incomplete week is "
                   "shown as such and never compared with another. Preliminary until the "
                   "quarter's archive is published. An ad is not a hire."),
        "rows": found,
    }


def main() -> None:
    connection = db.warehouse(DATABASE)
    latest_year, last_month = rows(connection, """
        with last_complete as (
            select max(month_start_date) as m
            from gold.fact_market_ad_monthly
            where is_ytd_comparable
        )
        select year(m)::integer, month(m)::integer from last_complete""")[0]
    years = [y for (y,) in rows(connection, """
        select distinct year(month_start_date)::integer
        from gold.fact_market_ad_monthly
        order by 1""")]

    fields = [{"id": f, "name": n, "groups": g} for f, n, g in rows(connection, """
        select occupation_id, occupation_name, occupation_group_count
        from gold.dim_occupation
        where level = 'field'
        order by occupation_name""")]

    monthly: dict[str, list] = defaultdict(list)
    for month, field, ads, vacancies in rows(connection, f"""
            select strftime(month_start_date, '%Y-%m'), occupation_field_id,
                   sum(ad_count)::bigint, sum(vacancy_count)::bigint
            from gold.fact_market_ad_monthly
            where occupation_field_id <> 'unknown'
              and month_start_date <= make_date({latest_year}, {last_month}, 1)
            group by 1, 2
            union all
            select strftime(month_start_date, '%Y-%m'), 'all',
                   sum(ad_count)::bigint, sum(vacancy_count)::bigint
            from gold.fact_market_ad_monthly
            where month_start_date <= make_date({latest_year}, {last_month}, 1)
            group by 1
            order by 1, 2"""):
        monthly[field].append([month, ads, vacancies])

    occupations: dict[str, dict] = {}
    for year, group, ssyk, name, field, ads, ads_ytd in rows(connection, """
            select
                year(f.month_start_date)::integer as year,
                f.occupation_group_id,
                g.ssyk,
                g.occupation_name,
                g.parent_occupation_id,
                sum(f.ad_count)::bigint as ads,
                coalesce(sum(f.ad_count) filter (where f.is_ytd_comparable), 0)::bigint as ads_ytd
            from gold.fact_market_ad_monthly as f
            join gold.dim_occupation as g
              on g.occupation_id = f.occupation_group_id and g.level = 'group'
            group by 1, 2, 3, 4, 5
            order by f.occupation_group_id, year"""):
        o = occupations.setdefault(group, {"id": group, "ssyk": ssyk, "name": name,
                                           "field": field, "ads": {}, "ytd": {}})
        o["ads"][year] = ads
        o["ytd"][year] = ads_ytd

    regions: dict[str, dict] = {}
    for year, region, field, ads, ads_ytd in rows(connection, """
            select
                year(month_start_date)::integer as year,
                region,
                occupation_field_id as field_id,
                sum(ad_count)::bigint as ads,
                coalesce(sum(ad_count) filter (where is_ytd_comparable), 0)::bigint as ads_ytd
            from gold.fact_market_ad_monthly
            group by 1, 2, 3
            union all
            select
                year(month_start_date)::integer as year,
                region,
                'all' as field_id,
                sum(ad_count)::bigint as ads,
                coalesce(sum(ad_count) filter (where is_ytd_comparable), 0)::bigint as ads_ytd
            from gold.fact_market_ad_monthly
            group by 1, 2
            order by region, year, field_id"""):
        r = regions.setdefault(region, {"region": region, "ads": {}, "ytd": {}})
        r["ads"].setdefault(field, {})[year] = ads
        r["ytd"].setdefault(field, {})[year] = ads_ytd

    conditions: dict = defaultdict(lambda: defaultdict(lambda: {
        "employment": defaultdict(int), "hours": defaultdict(int), "experience": defaultdict(int)}))
    for year, field, employment, hours, experience, ads in rows(connection, """
            select
                year(month_start_date)::integer as year,
                occupation_field_id as field_id,
                employment_type,
                working_hours,
                is_experience_required,
                sum(ad_count)::bigint as ads
            from gold.fact_market_condition_monthly
            group by 1, 2, 3, 4, 5
            union all
            select
                year(month_start_date)::integer as year,
                'all' as field_id,
                employment_type,
                working_hours,
                is_experience_required,
                sum(ad_count)::bigint as ads
            from gold.fact_market_condition_monthly
            group by 1, 3, 4, 5
            order by 1, 2, 3, 4, 5"""):
        c = conditions[year][field]
        c["employment"][employment] += ads
        c["hours"][hours] += ads
        c["experience"]["yes" if experience else "no" if experience is False else "unknown"] += ads

    daily: dict[str, list] = defaultdict(list)
    for day, field, ads, vacancies in rows(connection, """
            select strftime(date_day, '%Y-%m-%d'), occupation_field_id, ad_count, vacancy_count
            from gold.fact_market_ad_daily
            where occupation_field_id <> 'unknown'
            union all
            select strftime(date_day, '%Y-%m-%d'), 'all',
                   sum(ad_count)::bigint, sum(vacancy_count)::bigint
            from gold.fact_market_ad_daily
            group by date_day
            order by 1, 2"""):
        daily[field].append([day, ads, vacancies])

    preliminary = [m for (m,) in rows(connection, f"""
        select distinct strftime(month_start_date, '%Y-%m')
        from gold.fact_market_ad_monthly
        where is_preliminary
          and month_start_date <= make_date({latest_year}, {last_month}, 1)
        order by 1""")]

    archives = [{"archive": a, "source_url": u, "sha256": s, "ads": n}
                for a, u, s, n in rows(connection, """
                    select archive, url, sha256, ad_count
                    from gold.mart_source_file
                    where record_kind = 'market_archive'
                    order by archive""")]

    io.write_json(OUT, {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "years": years,
        "latest_year": latest_year,
        "ytd_months": last_month,
        "last_month": monthly["all"][-1][0],
        "fields": fields,
        "monthly": monthly,
        "occupations": sorted(occupations.values(), key=lambda o: o["name"]),
        "regions": sorted(regions.values(), key=lambda r: r["region"]),
        "conditions": conditions,
        "archives": archives,
        "daily": daily,
        "preliminary": preliminary,
        "method": ("Every ad in Arbetsförmedlingen's historical archives (JobTech) from 2020, "
                   "counted by the month it was published, its occupation group (SSYK 4) and "
                   "field, and its workplace county. Each archive counts only its own year or "
                   "quarter. After the latest archive, ads are counted daily from JobTech's "
                   "stream, from its first run on; those days and months are preliminary until "
                   "the quarter's archive is published. An ad is not a hire; an ad without a "
                   "number of vacancies counts as one. The latest year is partial, so changes "
                   "compare the same complete months."),
    }, newline=False)
    week = weekly(connection)
    io.write_json(WEEKLY, week, newline=False)
    total = sum(n for _, n, _ in monthly["all"])
    print(f"market: {total:,} ads {years[0]}-{monthly['all'][-1][0]}, {len(fields)} fields, "
          f"{len(occupations)} occupation groups, {len(regions)} counties; "
          f"{len(week['rows'])} week rows, latest complete week {week['latest_complete_week']}")


if __name__ == "__main__":
    main()
