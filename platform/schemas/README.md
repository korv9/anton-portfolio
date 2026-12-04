# schemas

Where each contract of the platform is written down. One definition per contract; nothing is
checked twice from two copies.

| Contract | Where | Checked by |
|---|---|---|
| A delivered file (`jobs/market.json`, ...) | `delivery/*.json`, JSON Schema, named per file in its group spec (`../configs/delivery/*.json`) | `helpers/publish/release.py` before upload |
| A raw file | the bronze source that reads it: `external_location` in `../bronze/<subject>/sources.yml` | `helpers/validation/raw_contract.py`, before the raw store replaces a file |
| A warehouse table | the model's `schema.yml` beside its SQL (dbt contracts and tests) | `dbt build` |
| The job search's own files | `--check` in `gold/job_assistant/export.py`, `silver/job_assistant/features.py`, `gold/job_assistant/signals.py` and `gold/job_assistant/organisations.py` | the group's `checks` |

dbt keeps a model's properties next to the model, so table contracts stay there rather than here.
