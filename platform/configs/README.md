# configs

Delivery group specifications (JSON) read by the release publisher and pipeline.

| Folder | What it holds | Read by |
|---|---|---|
| `delivery/` | One spec per delivery group (`job-assistant`, `jobs`, `jobs-analysis`): which files a release holds, and which JSON Schema in `../schemas/delivery/` each file must pass | `platform/helpers/publish/release.py`, the `groups` in `platform/orchestration/pipeline.yml` ([R2 delivery contract](../../docs/platform/r2-delivery-contract.md)) |
