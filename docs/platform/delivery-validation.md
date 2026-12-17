# Semantic validation before data delivery

`platform/helpers/validation/refresh_delivery.py` validates the contents of the `jobs` group
(`jobs/market.json`) before `release.py` publishes it. Job search files are checked by `--check` in
`platform/gold/job_assistant/export.py`, `platform/silver/job_assistant/features.py`,
`platform/gold/job_assistant/signals.py`, and `platform/gold/job_assistant/organisations.py`.
Publication rules are documented in [r2-delivery-contract.md](r2-delivery-contract.md).

## Invocation and output

`--root` is the directory that contains `jobs/`, not the repository root:

```sh
python platform/helpers/validation/refresh_delivery.py --group jobs --root frontend/public/data
python platform/helpers/validation/refresh_delivery.py --group jobs --root frontend/public/data --stream-state warehouse/raw/jobtech/stream/state.json
```

The command runs in the group's publish step in `platform/orchestration/pipeline.yml` and as
`checks` in `platform/configs/delivery/jobs.json`, so `release.py` runs it before uploading. It
writes no datasets, fills no gaps, and makes no API or R2 calls.

Exit code `0` and JSON status `validated` mean all checks passed. Data or file errors return exit
code `1` and JSON status `failed` with a short `error`.

## Jobs

The checks follow `export_market.py`:

- Every numeric JSON value must be finite. `NaN` and `Infinity` are rejected.
- `monthly` and `daily` have rows `[date, ads, vacancies]`. Dates must be valid calendar dates,
  unique, and strictly increasing within each field series. Months must be completed; days must fall
  before today's date in Stockholm.
- Ad and vacancy counts must be non-negative integers. Booleans, floats, and negative values are
  also rejected in `occupations`, `regions`, `conditions`, and `archives`.
- `last_month` is the final `monthly.all` month. Its year and month number must match `latest_year`
  and `ytd_months`. `years` must be the sorted unique year list from `monthly.all`. Yearly counters
  must not reference other years.
- Field values must not exceed the corresponding `all` value when both are present. This applies to
  monthly and daily counters, regional annual/YTD counters, and `conditions` per year, category, and
  label. YTD must not exceed the corresponding full-year counter.
- Field, occupation, and region identifiers must be unique. Preliminary months must appear in the
  exported total monthly series.

Fields are not summed to a forced total. The check does not require rows for every month or day and
does not fabricate zero rows. `ytd_months` means the calendar month number of the latest complete
month per `fact_market_ad_monthly` (`is_ytd_comparable`), not the count of observed monthly rows. Without `--stream-state`,
this is a content check of a dated delivery; it does not claim that today's stream has been fetched.

## Stream coverage

The check relies on ingestion's own state: `complete_from` and `fetched_until` are written to state
only after successful fetch windows. No separate `verified` marker is needed.

`complete_from` must be a valid calendar date no later than yesterday in `Europe/Stockholm`.
`fetched_until` must include both date and time, fall between today's local midnight and now, and
never lie in the future. Offset-free timestamps are interpreted as Stockholm local time, matching
`ingest_stream.py`; timestamps with an offset are converted to the same time zone. The latest
complete day is the `fetched_until` date minus one day. If the file also includes
`last_complete_day`, it must match the derived day. Exported daily rows must not fall after the end
of coverage.

A latest observed ad from two days ago is accepted when the watermark covers yesterday, so zero ads
is not treated as proof of an outage. A stale, missing, invalid, or future watermark is rejected when
`--stream-state` is supplied. This verifies the structure and freshness of the supplied watermark,
not raw file hashes, external completeness, or whether the state corresponds to the exact exported
bytes.
