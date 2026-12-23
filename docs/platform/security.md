# Security checks

The site is static files behind a Cloudflare Worker (`worker/`), which serves `/api/auth/*`,
`/api/jobs/*`, and owner-only `/api/platform/diagnostics`. Production credentials belong in the GitHub
`anton-portfolio` environment and Cloudflare secrets. PR CI has no R2 credentials.
Data publication jobs accept only `main` and use the separate environment.

## The Worker

The Worker fails closed. `/api/jobs/*`, `/api/auth/*`, and `/api/platform/diagnostics` answer 503
when the `RATE_LIMITER` binding is missing, and refuse foreign `Origin` headers.

Multi-user authentication (`worker/auth.ts`) implements Google OAuth 2.0 Authorization Code Flow with PKCE (`S256`) using Web Crypto APIs only:
- `GET /api/auth/google/login` issues an HMAC-signed `__Host-oauth_state` cookie (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`, `Max-Age=600`).
- `GET /api/auth/google/callback` verifies state and exchanges the code with `code_verifier`, verifies Google's `id_token` RS256 signature against Google's JWKS (`https://www.googleapis.com/oauth2/v3/certs`), checks `iss`, `aud`, `exp` and `email_verified === true`, stores only the SHA-256 hash of the session token in D1 (`sessions`), and sets `__Host-session` (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/`).
- `POST /api/auth/logout` and `DELETE /api/auth/account` enforce same-origin (`Origin` / `Sec-Fetch-Site`); logout deletes the D1 session and account deletion cascades across `users`, `sessions`, `user_job_reviews`, `user_preferences`, and `user_cvs` while clearing `__Host-session`.
- `GET/PUT/DELETE /api/jobs/cv` requires an authenticated session, caps payloads at 32 KB, stores only the structured CV profile by default (`store_text: false`), and keeps PDF/text extraction strictly client-side.
- Reads and writes under `/api/jobs/*` (`worker/jobs.ts`) resolve either an authenticated D1 session or (backwards-compatibly) the `JOB_ASSIST_TOKEN` bearer token via `resolveActor()`, refusing foreign origins.
- OAuth credentials belong strictly in Cloudflare Worker secrets (`GOOGLE_CLIENT_SECRET`, optional `AUTH_COOKIE_SECRET`, optional `OWNER_GOOGLE_EMAIL`, optional `OWNER_USER_ID`, plus `GOOGLE_CLIENT_ID` as a Worker variable or secret) — never committed to Git. `worker/index.test.ts`, `worker/jobs.test.ts`, and `worker/auth.test.ts` test all routes.

## Local checks

```sh
npm audit --audit-level=moderate
npm run test:security
python -m pytest platform/tests/architecture/test_security.py -q
gitleaks git --redact --no-banner --config .github/gitleaks.toml --gitleaks-ignore-path .github/gitleaksignore .
```

`test:security` builds the site and applies the built `_headers` policy to browser
responses. It checks startup, navigation, the CV dialog and blocking of injected
inline and external scripts. It does not prove that Cloudflare serves those headers.
Styles allow inline declarations because the charts and React components use them.
Scripts allow only the site's origin. Framing allows the same origin for the CV PDF;
external sites cannot embed the page.

The Security workflow runs on pushes, pull requests and weekly. It audits npm and
each Python lock, checks the upstream version of the CPU PyTorch wheel, and scans
Git history with a checksum-verified Gitleaks binary. A failed run on `main` opens or
comments on an issue, and a successful one closes it. `.github/gitleaks.toml` extends the default rules
and allowlists the generated files under `frontend/public/data/` and one reviewed commit, so a real
credential committed into that folder would not be reported. `.github/gitleaksignore` contains reviewed
historical false positives for public identifiers, indicator keys and job titles. Each exception
names an exact commit, file, rule and line. Review new findings individually. A real credential
must be revoked, not added to the baseline.

## Updating Python locks

The locks target Python 3.12 on Linux, matching GitHub Actions. Direct Python
dependencies are declared in `pyproject.toml` (`dependencies` and
`[project.optional-dependencies]` for `dev`, `ml`, and `security`). The `ml`
extra pins one CPU PyTorch wheel by URL and SHA-256; check its version and hash
against the official PyTorch CPU index before changing it.

Regenerate after changing `pyproject.toml` or when addressing an advisory:

```sh
uv pip compile pyproject.toml --upgrade --python-version 3.12 --python-platform linux --generate-hashes --no-emit-index-url -o platform/requirements-ci.lock
uv pip compile pyproject.toml --extra ml --upgrade --python-version 3.12 --python-platform linux --generate-hashes --no-emit-index-url -o platform/requirements-ml.lock
uv pip compile pyproject.toml --extra dev -c platform/requirements-ci.lock --upgrade --python-version 3.12 --python-platform linux --generate-hashes --no-emit-index-url -o platform/requirements-dev.lock
uv pip compile pyproject.toml --extra security --upgrade --python-version 3.12 --python-platform linux --generate-hashes --no-emit-index-url -o platform/requirements-security.lock
```

Install the security tools with
`pip install --require-hashes -r platform/requirements-security.lock`, then run
`pip-audit --require-hashes --disable-pip -r <lock>` for each lock. The workflow
audits the upstream PyTorch version separately because pip-audit skips wheel URLs.
Run the tests before accepting dependency updates. Dependabot checks npm and Actions
weekly, including the `data-setup` action. It leaves Python out because it cannot regenerate hash
locks, so pip-audit in the Security workflow reports vulnerable pins and the locks are regenerated
by hand.

## Credentials during local work

- Search with `rg` or `git grep`, which skip ignored files. Do not use a recursive `grep` or `cat` that can reach `.env`.
- Ask whether a variable is set, never what it holds: `python -c "import os; print('NAME' in os.environ)"`.
- A failed request can quote its URL and headers. Log it through `helpers/workers_ai.safe`; `test_security.py` checks that with synthetic values.
- Send a compute service such as Modal the allowlisted rows it needs, never `.env`, the repository or a whole directory. Only text whose licence allows it may leave the pipeline, with contact details and names removed first.
- These rules reduce the chance of a new exposure. They do not resolve an earlier one: a credential that has been printed counts as exposed until its owner has replaced it.

## Hosting settings and verification after publication

GitHub settings verified and updated on 15 October 2026:

- The `anton-portfolio` environment accepts only the `main` branch. Required
  reviewers are not enabled on this environment because scheduled data refreshes
  also use it.
- `main` requires both CI jobs, Dependency audit and Secret scan from GitHub
  Actions, an up-to-date branch and resolved review conversations. The protections
  also apply to administrators; force pushes and branch deletion are disabled.
- No R2 access or secret key was present in repository secrets. R2 credentials
  were present in the separate environment. Their bucket permissions have not
  been checked in Cloudflare.

Whether Cloudflare's Always Use HTTPS is on has not been verified. `_headers` sets HSTS for one year; it does not force an HTTP
request to redirect.

Cloudflare JavaScript Detections inject an inline script
(`/cdn-cgi/challenge-platform/scripts/jsd/main`) into every page. Its hash changes per request,
so the CSP cannot allow it; the browser blocks it and logs a console error. Turning the feature
off (Cloudflare dashboard, Security, Bots) removes the error.

After the changes have been published, verify both entry points:

```sh
python scripts/check_security_headers.py https://antonernstsson.com/
python scripts/check_security_headers.py https://anton-portfolio.anton-ernstson.workers.dev/
```

The verifier checks the HTTP redirect, HTTPS certificate validation and enforced
security headers. A blocked or failed request is a failure, not a verified result.
