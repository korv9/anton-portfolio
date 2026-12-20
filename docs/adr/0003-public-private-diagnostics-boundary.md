# ADR 0003 — Public vs Private Data Platform Diagnostics Boundary

- **Status:** Accepted
- **Context:** The Data Platform (`#platform`) exposes catalog metadata, lineage, source health, and discovery funnels publicly on the portfolio site, while raw ingestion payloads and error tracebacks may contain third-party URLs, contact PII, or credentials.
- **Decision:** Enforce a strict allowlist boundary on public artifacts (`intelligence.json`, `evidence.json`, `platform-catalog.json`, `platform-runs.json`): only aggregate counts, bare hostnames, safe identifiers, and enum tokens are permitted; never raw URLs (`http://`/`https://`), free text, raw exception messages, PII, or secrets. Automated architecture tests block violations.
- **Consequences:** Safe public observability for technical recruiters with zero data-leakage risk; richer owner-only diagnostics remain gated behind Cloudflare Worker authentication.
- **Evidence:** `platform/helpers/observability/intelligence.py`, `platform/tests/architecture/test_platform_intelligence.py`, `docs/platform/security.md`.
