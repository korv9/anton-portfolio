# configs

Settings read by the pipeline and the Workers AI tools. Each YAML file starts
with a comment that names its reader.

| Folder | What it holds | Read by |
|---|---|---|
| `delivery/` | One spec per delivery group (`allegora`, `home`, `job-assistant`, `jobs`, `jobs-analysis`): which files a release holds, and which JSON Schema in `../schemas/delivery/` each file must pass | `platform/helpers/publish/release.py`, the `groups` in `platform/orchestration/pipeline.yml` ([R2 delivery contract](../../docs/platform/r2-delivery-contract.md)) |
| `workers_ai/` | The laws behind Allegora, and the eval questions for the answer endpoint | `platform/bronze/sfs/ingest.py`, `platform/gold/allegora/eval_answer.ts` ([Workers AI](../../docs/products/allegora/workers-ai.md)) |
