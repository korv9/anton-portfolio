# Versioned Data Delivery from R2

How `platform/helpers/publish/release.py` publishes a delivery group as an immutable version in R2.
Workflows publish releases under this contract, and the site reads all of its data from them: a
production build reads the active manifest (`PRODUCTION_MANIFEST` in `frontend/src/dataSource.ts`).
No dataset lives in Git. Which subjects belong to which group and when they run are documented in
[pipeline.md](pipeline.md). How the site resolves its files is documented in
[storage-and-serving.md](storage-and-serving.md). Semantic content checks for `jobs` are documented
in [delivery-validation.md](delivery-validation.md).

## CLI and group ownership

`platform/helpers/publish/release.py` publishes approved exports from an explicit staging root, such
as `frontend/public/data` or `warehouse/delivery/public`. All paths in specs and manifests are
relative to the data root, for example `jobs/market.json` and `job-assistant/ads.json`.

```sh
python -m helpers.publish.release materialize --root warehouse/delivery/public --spec platform/configs/delivery/jobs.json --catalog frontend/public/data/catalog.json
python -m helpers.publish.release publish --group jobs --root warehouse/delivery/public --spec platform/configs/delivery/jobs.json
```

The exporter writes its new outputs to the staging root before `publish`. Materialisation is needed
when a group also includes files previously offloaded to R2. Existing local exports are never
overwritten by standard materialisation. The command reads back missing files, checks hash and size,
and writes only verified bytes. An interruption can leave a partially populated staging root without
affecting any active manifest.

For restoring before a fresh ingestion run, `materialize --prefer-active` replaces existing local
files with the group's active hash-verified bytes. Materialisation after a fresh export should use
the default mode, which preserves newly written local files. If a file does not yet have an active
R2 version, `--prefer-active` also keeps an existing local export.

`publish --code-sha` accepts a Git SHA. Without the flag, `warehouse_store.git_commit()` is used.
Output is JSON on stdout and errors return exit code `1`. The upload client reads the same R2
environment variables as `upload.py`.

Groups are replaced as whole units. `job-assistant` owns the job search files, `jobs` owns the
market files (`jobs/market.json`, `jobs/market-weekly.json`), `jobs-analysis` owns the archive
analysis. Each group's selection lives in `platform/configs/delivery/`.

Two groups must never own the same logical path. `files`, `include`, and `exclude` define file
ownership, including indexes, shard files, all Parquet parts, and downloadable files. Having a file
in the catalog does not permit publishing it without the group's explicit selection.

## Spec version 2

```json
{
  "schema_version": 2,
  "files": ["jobs/market.json", "jobs/market-weekly.json"],
  "schemas": {"jobs/market.json": "platform/schemas/delivery/market.json"}
}
```

`files` requires every listed file to exist. `include` and `exclude` are fnmatch patterns:
`job-assistant/*` also matches subdirectories; `*` covers the entire staging root. Every `include`
must match at least one known file. Selection covers both local files and cataloged offloaded paths.
A missing selected file stops publication. `exclude` is applied last. Control files (`catalog.json`,
`delivery.json`, and `offloaded.json`) must never be published as datasets.

`optional_files` allows a file that has never existed to be absent. A file that exists locally, in
the catalog, or in the group's previously active delivery must not be dropped accidentally; missing
previously published files must be materialised.

`schemas` maps a JSON path to a local JSON Schema. `checks` is a list of argv lists where `{root}`
is replaced with the staging root's absolute path. Checks run without a shell before upload. Local
check script paths and schema paths stay local; the manifest never contains local file paths or
commands.

All JSON files are parsed with `NaN` and `Infinity` disallowed. Parquet is read with PyArrow. After
checks complete, the publisher verifies that the frozen export bytes did not change on disk.

`references` maps a file to other paths that must belong to the same group. Document indexes with
`path`, `index_path`, or `shard_path` are checked automatically. Relative index paths are resolved
against the nearest product root so coupled files always move together.

`dependencies` maps other group names to full 64-hex release IDs. Both the new group's dependencies
and existing groups' dependencies are validated against the full candidate snapshot. An update that
would break an existing consumer is blocked. Subjects with tight cross-product dependencies should
share a group or be published and activated together as a pinned bundle. `coverage` accepts date
strings only for `generated_at`, `latest_complete_day`, `last_month`, `period_start`, and
`period_end`.

## Objects and activation order

```text
releases/<group>/<release>/files/<logical-path>
releases/<group>/<release>/indexes/<exact-payload-sha256>.json
releases/<group>/<release>/manifest.json
manifests/current.json
```

The release ID is the SHA-256 of the exact file hashes, dependency versions, and check contract. A
group manifest contains `schema_version`, `group`, `release`, `published_at`, `code_sha`,
`coverage`, `dependencies`, `files`, `indexes`, `dq`, and `reconcile`. Each file entry has `key`,
`sha256`, and `bytes`. The group manifest is read by the publisher, not by the browser.

`dq` and `reconcile` are written by `platform/helpers/validation/dq_gate.py` after `prepare` and
before the first upload. `dq` summarises `platform/target/<target>/run_results.json` for every
subject in `pipeline.yml` with the same `group` and a dbt step: status `pass`, `warn`, `error`, or
`not_run`, test counts, `failing`, and `warnings`. A failed, errored or skipped node blocks publication.
Missing results for a required non-manual build also block publication, even when all files are
absent. Manual-only groups can report `not_run`. Only the last dbt step leaves its result file.
For job-assistant, the gate checks the JobStream cursor in `status.json` before upload.
Missing, invalid, future or stale cursors block the switch. A concurrent pointer update must
pass the conditional write against the observed version. Re-read the active group after a conflict.

`reconcile.rows` records row counts for JSON arrays, `rows`/`data`/`items` arrays, Parquet files,
and any dict-keyed or small files configured under `count_rows` in the delivery spec (such as
`job-assistant/{ads,links,employers,organisations,texts-remaining,time-to-close}.json`,
`jobs/employer-top.json`, and `jobs/rising-terms.json`). `checks` compares against source table
counts when an exporter writes them beside a published path; any mismatch stops publication.
Otherwise status is `counts_only`.

`reconcile.rows` is also compared against the active release. A file with at least 100 rows (or any
file explicitly listed in `count_rows`) may drop by at most 30% per release, and a removed file
counts as zero rows. A larger drop blocks publication before upload unless `PORTFOLIO_ALLOW_ROW_DROP`
lists the file's logical path (comma-separated). Allowed drops are recorded in `reconcile.drops`.

`pipeline.py run --only publish` requires the same completeness as a normal run: if any non-manual
subject is missing, the group is skipped and the run fails. `data-heartbeat.yml` compares each
group's `published_at` in `manifests/current.json` against the subject's `fresh_within`. Identical
bytes preserve the publication timestamp, so a group whose data has not changed within the threshold
is flagged as stale.

`dq` and `reconcile` are excluded from the release ID: identical bytes yield the same release ID,
and an already uploaded manifest retains its original `dq` and `reconcile`.

```json
"dq": {"status": "warn", "scope": "dbt build of each subject in the group",
       "subjects": {"market": {"status": "warn", "generated_at": "2026-10-22T06:00:00Z",
         "invocation_id": "…", "tests": {"pass": 41, "warn": 1, "error": 0, "skip": 0},
         "failing": [], "warnings": ["test.portfolio.…"]}}},
"reconcile": {"status": "counts_only", "rows": {"jobs/market.json": 1}, "checks": {}}
```

The publisher freezes and validates the group, uploads files with conditional create, reads back
every payload, and verifies hash and size. It then repeats the same verification for file indexes
and the group manifest. Unchanged objects are reused only after actual readback; metadata hashes
alone are not trusted.

The active manifest has `schema_version: 2`, `snapshot`, `activated_at`, `groups`, and `routes`. A
group pointer has `key`, `sha256`, `bytes`, `release`, `published_at`, and `dependencies`. A route
has `first`, `last`, `group`, and `index`, where `index` points to a hash-verified JSON file holding
at most 100 file entries. `first` and `last` are inclusive lexicographical bounds over logical
paths, so the browser fetches only the index shard covering the requested paths.

Activation reads the current snapshot, merges replaced groups, and checks ownership and
dependencies. The final write is a conditional PUT of `manifests/current.json`: `If-None-Match: *`
on the first write, otherwise `If-Match` with the previous ETag. R2's
[S3 API](https://developers.cloudflare.com/r2/api/s3/api/) supports both preconditions.

On a `PreconditionFailed` conflict, `activate()` performs a bounded retry (up to 3 attempts),
re-reading `manifests/current.json` and re-validating expected pointers, ownership, and dependencies
on every attempt. A concurrent change to the same group during upload is rejected. Independent
groups updated before the activation read are preserved. Workflows queue writers with
`cancel-in-progress: false`.

Upload or verification errors before the final PUT leave the previously active delivery untouched.
If a response is lost after the final PUT, re-read the current snapshot before retrying and never
overwrite the top manifest unconditionally. Failed attempts may leave unactivated version objects;
automatic deletion is handled separately by retention.

## Bootstrap and rollback

Use `publish --stage-only` for each group: it returns a verified group pointer without writing an
active manifest. Collect the release IDs and run `activate --release GROUP=RELEASE` once, repeating
the flag for every group. The command re-verifies files and indexes and activates the whole
candidate with one PUT. The same command can update multiple cross-product groups atomically.

`rollback --group GROUP --release RELEASE` selects a previously verified release. All payloads and
indexes are read back and verified again. Ownership, dependencies, and conditional activation apply
to rollbacks as well. A missing or damaged historical object aborts the rollback, while independent
groups remain intact. Per group, the active release and the two previous approved releases are
retained as rollback targets.

## Schema transition and frontend

The catalog generator uses version 2 with exact SHA-256 and exact byte size for new files, including
CRLF and Parquet. Previously offloaded version 1 entries retain their version and are marked
`sha256-crlf-normalized`. Materialisation verifies their historical CRLF-normalised hash, restores
the original bytes, and lets the next publish record a new exact hash. This is read compatibility
only; new publications never normalise payloads.

`python -m helpers.publish.catalog --root STAGING` supports an alternate export root.

The resolver in `frontend/src/dataSource.ts` reads `manifests/current.json` in production
(`PRODUCTION_MANIFEST` in `dataSource.ts`; overridden by `VITE_R2_MANIFEST_URL`). Locally and in CI
it reads the copy written by `npm run data:restore`. `VITE_DELIVERY_MODE=local` explicitly selects
local `data/` files for development and reproducible offline fixtures.

In live mode, errors fail loudly even on localhost and never fall back to stale local numbers. The
browser pins the top snapshot and its versioned URLs for the lifetime of the page. JSON, indexes,
and downloads via `resolveDataUrl` share the same pin. `fetchData` throws an error with HTTP status
and delivery date; a missing path or hash mismatch in an index also fails. `objectStorageUrl`
remains available for separate operational status files.

`refreshDelivery()` revalidates the top manifest and reloads the page when the snapshot changes,
including when a background tab becomes visible again. A full reload clears component promise caches
and prevents mixed versions. A refresh error keeps the previous snapshot and emits `delivery-error`;
`deliveryState()` exposes the active date, group publication dates, and `lastRefreshError`.

## Cache, browser access, and operational dependencies

Versioned objects, indexes, and group manifests are served with
`Cache-Control: public, max-age=31536000, immutable`. The active manifest uses
`no-cache, max-age=0, must-revalidate`, and the browser requests it with `cache: no-cache`.
Cloudflare cache rules must respect these headers. The frontend's `_headers` file does not control
the R2 domain.

The production data domain is `https://data.antonernstsson.com/`, set via the repository variable
`R2_PUBLIC_BASE`. A custom domain is what
[Cloudflare R2 recommends for production](https://developers.cloudflare.com/r2/buckets/public-buckets/).
GET and Range preflight requests are verified against the site's origin.

Verify CORS against the real production, preview, and localhost origins.
`infra/cloudflare/r2-cors.json` permits `GET`/`HEAD`, `Range`, and exposes `ETag`, `Content-Length`,
and `Content-Range`. Authenticated S3 readbacks do not prove CORS, CDN caching, or public browser
access.

Only approved public exports may be selected. The publisher rejects path traversal, symlinks leaving
the staging root, private/raw/model prefixes, and file formats outside JSON, CSV, Parquet, SVG, PNG,
and WebP. The manifest stores only public logical paths, object identities, dates, and code SHA; no
credentials, local source paths, or model/raw artifacts are included.

A scoped operational smoke test can pass `--manifest-key manifests/smoke-NAME.json` to all CLI
commands using a separate group such as `smoke-r2-delivery` and a small fixture under an isolated
staging root. Test first publish, unchanged publish, second version, and rollback against that
separate manifest key without touching `manifests/current.json`.

## Retention

`platform/helpers/publish/retention.py` runs last in `build-warehouse.yml` under the same writer
lock. For every group in `manifests/current.json`, it keeps the active release, any release
referenced by another `manifests/*.json` (smoke and bootstrap), and the two most recent remaining
approved releases ordered by `manifest.json` write time (rollback targets). Older approved releases
are deleted. A release prefix without `manifest.json` is an aborted upload and is deleted once all
of its objects are older than seven days. Without `--apply`, only the plan is printed.

In `build-warehouse.yml`, the step defaults to a dry run whose plan is written to the job summary.
Setting the repository variable `RETENTION_APPLY` to `true` (Settings -> Secrets and variables ->
Actions -> Variables) passes `--apply`. Removing the variable returns to dry-run mode.

The command aborts before deleting anything if `current.json` is missing or unreadable, or if the
active release is absent from the bucket listing. Groups not in the active manifest and keys with
unknown layout are left untouched. Manifests are deleted before files so an interrupted deletion
leaves an unapproved prefix and never a broken rollback target.

## Tests

- `frontend/tests/live-delivery.spec.ts`: optional verification against live R2 hashes
  ([frontend/tests/README.md](../../frontend/tests/README.md)).
