# Hosting: Cloudflare

The site is static files (`npm run build` → `dist/`) served by Cloudflare Workers static
assets at `https://antonernstsson.com`, plus a small Worker script (`worker/index.ts`) for the
job search's API. Requests to
`/api/*` run the script first (`run_worker_first` in `wrangler.toml`); every other request is
served from the files. With `not_found_handling = "none"`, a miss also reaches the script, which
answers a page address with `index.html` and a missing file (anything under `/data/` or with an
extension) with 404 (`asset()` in `worker/index.ts`).
The site's data is not part of those files: it is read from the versioned releases in the R2
bucket `anton-portfolio` on the same Cloudflare account ([storage-and-serving.md](storage-and-serving.md)).

Cloudflare builds the site itself from this repository (Workers Builds): pushes to `main`
deploy code and static assets. Data workflows publish validated R2 releases and update
`manifests/current.json`; they do not create data commits or deploy the site.

## Branches: main and a preview per pull request

`main` is production. New work never lands there directly:

1. Work happens on a feature branch, with a pull request into `main`; CI must be green.
2. Cloudflare attempts a branch preview (`npx wrangler preview`, using the
   `[previews]` block in `wrangler.toml`). Check its actual build result before relying
   on a preview. Its origin also needs the bucket's CORS permission.
3. A maintainer looks at the preview and merges. No approving review is required: the `main` ruleset
   (`infra/github/main.tf`) sets zero approvals and enforces the four required checks and
   resolved review threads. Merged, it is live.
4. Data refreshes validate, upload and activate their own R2 groups. The site reads the approved
   version without a code commit or deployment.

## After a deploy: smoke test and rollback

Workers Builds deploys outside GitHub Actions, so no workflow runs after it. Open the site and
check `#start` and `#jobbricks` by hand.

To roll the Worker and its static assets back (needs `npx wrangler login` or a token with Workers
Scripts Edit):

```sh
npx wrangler versions list            # find the last good version id
npx wrangler rollback <version-id> --message "why"
```

This takes effect at once. It does not touch R2 data or the D1 database, and the next push to
`main` deploys again, so revert the bad commit on `main` too.

## In the repository

| File | Purpose |
|---|---|
| `wrangler.toml` | Worker name, `dist/` as its static assets, the script for `/api/*`, the rate-limit, OAuth vars and D1 bindings |
| `worker/index.ts` | The routes: `/api/auth/*` (`auth.ts`), `/api/jobs/*` (`jobs.ts`) and the app shell for page addresses; tests beside each file, run by `npm run test:unit` |
| `.node-version` | Node 22 for Cloudflare's build image |
| `frontend/public/_headers` | Security headers; long cache for hashed assets, short for data. It does not apply to responses the Worker script makes: `/api/*` sets its own `Cache-Control: no-store`, `X-Content-Type-Options` and `Referrer-Policy` |
| `infra/cloudflare/r2-cors.json` | Origins allowed to read the bucket: the domain, `www`, `workers.dev`, the branch preview, local dev |
| `frontend/index.html` | Canonical URL `https://antonernstsson.com/` |
| `infra/` | Terraform for the R2 buckets, CORS, the Worker's custom domains, the `main` ruleset and environments ([infra/README.md](../../infra/README.md)) |

The site uses relative paths (`base: './'` and hash routing), so it works at the domain root,
on `workers.dev` and in previews without configuration.

## Setup, once

Terraform in `infra/` now owns part of this setup; its bootstrap checklist is in
[infra/README.md](../../infra/README.md). Once it is applied, CORS and the Worker's custom domains
change through Terraform, not the dashboard.

1. **Domain.** Cloudflare → Domain Registration → register `antonernstsson.com`. Its DNS is
   then on Cloudflare, which the custom domains below need.
2. **Workers.** Workers & Pages → Create → Import a repository → `korv9/anton-portfolio`, once
   for production:
   - project name `anton-portfolio` (must match `name` in `wrangler.toml`)
   - build command `npm run build`
   - deploy command `npx wrangler deploy`
   - preview command: the default, `npx wrangler preview`
   - path `/`, API token: create new

   The build publishes to `https://anton-portfolio.anton-ernstson.workers.dev`, which is
   also allowed in `r2-cors.json`. Check under Settings → Build that the production branch is
   `main`.

   Under Settings → Build, turn on builds for non-production branches, so every pull request
   gets its preview link.

   Web Analytics (optional, cookieless): Cloudflare → Analytics & Logs → Web Analytics → Add a
   site → `antonernstsson.com`, and choose the manual JavaScript snippet, not automatic setup.
   Copy the token from the snippet into a build variable `VITE_CF_BEACON_TOKEN` (the Worker →
   Settings → Build → Variables and secrets) and rebuild. Without it the site loads no beacon.
   `_headers` already allows the beacon's script and reporting host.
3. **Domain on the site.** The Worker → Settings → Domains & Routes → Add → Custom domain:
   `antonernstsson.com`, and `www.antonernstsson.com`. To send `www` to the bare domain, add a
   redirect rule: Rules → Redirect Rules → hostname equals `www.antonernstsson.com` → dynamic
   redirect to `concat("https://antonernstsson.com", http.request.uri.path)`, status 301,
   preserve query.
4. **Domain on the data.** R2 → `anton-portfolio` → Settings → Custom Domains →
   `data.antonernstsson.com`. Then:
   - apply the CORS policy: R2 → the bucket → Settings → CORS policy → paste
     `infra/cloudflare/r2-cors.json` (with Terraform applied, `infra/cloudflare` does this);
   - set the repository variable `R2_PUBLIC_BASE` to `https://data.antonernstsson.com/`
     (Settings → Secrets and variables → Actions → Variables);
   - the site build reads `https://data.antonernstsson.com/manifests/current.json`
     (`PRODUCTION_MANIFEST` in `frontend/src/dataSource.ts`).
5. **Scheduled refresh.** `refresh-job-assistant.yml` runs every four hours at :07 (`7 */4 * * *`)
   and publishes the validated `job-assistant` R2 group. `refresh-job-enrichment.yml` runs every six
   hours at :37 (`37 */6 * * *`) to update raw enrichment inputs (ATS, JobAd Links, TED, SCB,
   Bolagsverket, JSearch, cached classifications). Both run in the
   `anton-portfolio` environment, whose secrets hold the R2 credentials, and can also be run by
   hand from the Actions tab. Every other subject (`market`, `jobs_analysis`) runs by hand with *Run subjects*
   (`run-subject.yml`); *Build, store and publish the warehouse* is the full rebuild, by hand only.
6. **Refresh secrets.** Settings → Environments → `anton-portfolio` → Secrets:
   `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET` (an R2 API token
   with read and write on the bucket). Without them the refreshes stop at their first step.
7. **Google OAuth & D1 migrations (`jobBricks` accounts).**
   - Apply D1 migrations (including `0004_multi_user_accounts.sql`) with:
     ```sh
     npx wrangler d1 migrations apply job-assistant --remote
     ```
   - In Google Cloud Console → APIs & Services → Credentials, create a Web Application OAuth 2.0 Client with authorized redirect URI `https://antonernstsson.com/api/auth/google/callback`.
   - Set Cloudflare Worker secrets/vars (never commit values to `wrangler.toml`):
     - `GOOGLE_CLIENT_ID` (Worker variable or secret)
     - `GOOGLE_CLIENT_SECRET` (Worker secret)
     - `OWNER_GOOGLE_EMAIL` (optional Worker secret; auto-migrates legacy `records` rows to the owner's Google account idempotently on login)
     - `AUTH_COOKIE_SECRET` (optional Worker secret for signing `__Host-oauth_state`; defaults to a domain-separated derivation of `GOOGLE_CLIENT_SECRET`)
     - `OWNER_USER_ID` (optional Worker secret, e.g. `google:<sub>`, if legacy `JOB_ASSIST_TOKEN` Bearer requests should read/write the multi-user tables directly)
8. **The warehouse in R2.** Actions → *Build, store and publish the warehouse* → Run workflow. It
   fetches every source, builds the DuckDB warehouse with dbt and stores it in the bucket with all
   its raw files (`platform/helpers/storage/warehouse_store.py`): `warehouse/portfolio.duckdb.gz`,
   `warehouse/manifest.json`, `warehouse/raw/` and `warehouse/features/`. Fetch it anywhere with
   `python -m helpers.storage.warehouse_store pull`.

   What lives where:

   | What | Where | Kept by |
   |---|---|---|
   | Approved data files | R2, `releases/<group>/<id>/files/` | `release.py`, with exact-byte readback and activation last |
   | Static assets and code | Git and Cloudflare Workers | code deployments |
   | Raw source files, derived files, the DuckDB warehouse | R2, `warehouse/` | *Build, store and publish the warehouse* |

## Limits

Free plan: 20,000 files and 25 MiB per file in a Worker's static assets; requests for static assets
are free and unlimited. Requests that run the script (`/api/*` and addresses that match no file)
count against the Free plan's 100,000 requests a day and 10 ms CPU each. The `[[ratelimits]]`
binding (`RATE_LIMITER`, 20 requests a minute per IP and location) is configured in `wrangler.toml`.

`r2-cors.json` allows local dev only on port 5173 (`localhost` and `127.0.0.1`). On another port
the browser cannot read the files the site loads from R2.

Check the config locally with `npx wrangler deploy --dry-run` after `npm run build`.
