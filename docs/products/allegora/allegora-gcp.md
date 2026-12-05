# Allegora on Google Cloud

Allegora (`#fraga-lagen`) searches all Swedish laws and ordinances currently in force, not just the
40 selected statutes in `platform/configs/workers_ai/sfs_selection.yaml`. Search runs on Google
Cloud in project `allegora-513419`, region `europe-west4`. Answer generation, quote verification,
and fable generation run in the Cloudflare Worker using Claude Sonnet 5.5 with thinking disabled
(`worker/claude.ts`).

## Request flow

1. The browser sends the question to `POST /api/ask` (`worker/allegora.ts`), passing the previous two
   verified turns' questions as `history` on follow-ups, never their answers. No corpus is
   downloaded to the browser.
2. The Worker deducts one question from the daily quota and sends the search query to the Cloud Run
   service `allegora-search` with the `X-Allegora-Key` header. On follow-ups, the search query
   combines the previous and current questions. The key is stored as Cloudflare secret
   `ALLEGORA_SEARCH_KEY` and in Secret Manager as `allegora-search-key`. The service URL is set in
   `wrangler.toml`.
3. The service embeds the query with Vertex AI (`text-multilingual-embedding-002`, 256 dimensions,
   `RETRIEVAL_QUERY`) and scores it against every passage using exact cosine similarity. It returns
   whole sections (`retrieval.py`, see Search below).
4. The Worker responds with a stream of server-sent events in this order:

| Event | Contents |
| --- | --- |
| `hits` | the search query, the eight sections, and `fetched`, the date the legal text was retrieved |
| `delta` | draft answer text as Claude writes it, in chunks of at least 48 characters |
| `result` | `verified` with answer, quotes, and tokens, or `unverified`, or `no_answer` |
| `fable` | the fable written from the verified answer, emitted only after `verified` |
| `error` | an error after streaming began; `timeout` when Claude did not finish in time |
| `done` | stream end |

The page shows the draft marked as unverified. Each quote gets its check mark only once `result` is
`verified`. If `result` is `unverified`, the draft is removed and the owl's fable is shown. The
fable is written solely from the verified answer, never from the draft or raw sections, and is
displayed below the answer. Quote verification (`checkQuotes` and `canonical` in `worker/quotes.ts`)
is identical to `/api/answer`.

If no section reaches a cosine similarity of at least `0.74`, `result` becomes `no_answer` without
calling Claude. On 2026-11-07, the twelve legal questions scored `0.805–0.884` while six off-topic
questions scored `0.636–0.684`.

Pre-stream errors return JSON: `400` for an invalid question, `429` with `reason` when the quota is
exhausted, and `503` when the Worker lacks configuration or the search service does not respond.

Each visitor gets 10 questions per UTC day and the site 200 total. The Worker tracks quotas in
Workers KV (`QUOTA`, `worker/quota.ts`) using a hashed IP address. Questions, threads, and answers
are never logged; Worker logs contain only token counts and milliseconds.

`/api/answer` with `corpus: "sfs-all"` remains available and returns a single non-streamed response.

## Index

`platform/gold/allegora/sfs_index.py` runs as the Cloud Run job `allegora-index`. It reads raw texts
from `gs://allegora-513419-batch/raw/sfs` (the same files as `warehouse/raw/sfs` in R2) and keeps
documents whose title classifies them as a law (`lag`) or ordinance (`förordning`), using the same
rule as `int_sfs_documents.sql`. Documents with an `Upphävd:` repeal date before retrieval are
excluded. Each document is split with `platform/helpers/chunking.py`; documents without numbered
sections are packed into chunks of at most 1,500 characters.

Outputs in `gs://allegora-513419-batch/index/`:

| File | Contents |
| --- | --- |
| `passages.jsonl` | `{id, title, url, text, law, kind, fetched}` in vector order |
| `vectors.f16` | `n × 256` float16 vectors normalised to unit length |
| `index.json` | model, dimensions, passage and document counts by kind, fetch date |

The raw texts from 2026-10-15 produced 105,303 passages (60,019 from laws, 45,284 from ordinances)
and roughly 49 million characters. At 256 dimensions, the vectors occupy 54 MB.

## Operations

Everything runs via `platform/gold/allegora/deploy.sh` from the repository root:

| Step | What it does | When |
| --- | --- | --- |
| `setup` | APIs, `allegora-search` service account, IAM roles, search key | project owner, once |
| `raw` | sync `warehouse/raw/sfs` to the GCS bucket | after a new SFS fetch |
| `build` | build container image with Cloud Build, tagged with commit SHA | on code change |
| `index` | run indexing job: chunking and embedding | after `raw` or model change |
| `serve` | deploy search service with `max-instances=1`, scale to zero | after `index` |

The service loads the index on startup, so a new index becomes visible only after `serve` or a cold
restart. The first question after an idle period takes a few seconds.

Service accounts and roles:

- `allegora-batch` runs the indexing job (Vertex AI User + Storage Object Admin on the bucket).
- `allegora-search` runs the search service (Vertex AI User + Storage Object Viewer + Secret
  Accessor for the search key).

No static key files exist; both services obtain tokens from the GCP metadata server. Costs are index
embedding (49 million characters), one query embedding per question, and Cloud Run compute while
active. The project has a budget alert configured.

## Search ranking

The index stores one passage per section, or per paragraph within a long section. The service ranks
all passages and walks from the top, keeping the first passage from each section until it has eight
sections from at most four laws. Each selected section is returned in full with all paragraphs in
order; sections over 4,800 characters retain the paragraphs closest to the query.

A benchmark script evaluated ranking variants locally on the ten Swedish evaluation questions plus a
landlord question (`warehouse/features/workers_ai/eval/sfs-all-search.json`). A question counts as
found when the expected section appears in the top eight.

| Variant | Recall@8 (section) | Ordinance share | Laws (median) | Laws (max) |
| --- | --- | --- | --- | --- |
| Vector, eight passages (previous) | 7/11 | 6.2% | 4 | 8 |
| Vector, one per section | 7/11 | 6.2% | 4 | 8 |
| Vector, one per section, max four laws (chosen) | 7/11 | 4.2% | 4 | 4 |
| Same as chosen, ordinances -0.02 | 7/11 | 0% | 3.5 | 4 |
| FTS5 + vector (RRF), one per section, four laws | 7/11 | 3.1% | 4 | 4 |

The chosen variant keeps recall intact while capping results at four laws. FTS5 swapped one hit for
another and added 2.2 s of startup indexing time, so it was dropped. Down-weighting ordinances did
not improve recall and risked hiding ordinances that answer a question, so it was also dropped.

## Before and after latency, 2026-11-07

Before: `platform/gold/allegora/eval_live.ts --label baseline` against Cloud Run (`/api/answer`).
After: `platform/gold/allegora/eval_stream.ts --label after` against the new ranking locally
(`/api/ask`). Both ran the ten Swedish evaluation questions and two reference questions through the
Worker code from Sweden on a warm service.

| Metric | Before | After |
| --- | --- | --- |
| First content (hits) | 8.0 s (all at once) | 0.33 s median, 0.46 s max |
| First answer text | 8.0 s | 1.35 s median, 1.67 s max |
| Verified answer | 8.1 s median (6.8–8.8 s) | 3.9 s median (2.8–5.0 s) |
| Fable complete | same as answer | 8.7 s median |
| Recall@8 (section) | 7/11 | 7/11 |
| Laws among the eight | 1–8 | 1–4 |
| Off-topic question | Claude called | `no_answer` without calling Claude |

Before streaming, search took 191 ms median, the answer 3.3 s, and the fable 4.6 s sequentially.

- The landlord question previously returned only the first paragraph of Jordabalken 12 kap. 26 §;
  returning the full section included the one-month notice rule for non-urgent work.
- Follow-up chains (`sfs-all-after-chains.jsonl`) resolved probationary employment (LAS 6 §),
  landlord notice rules, and carried-over vacation days (Semesterlagen 18 §).
- Claude tokens: 23 calls with 33,017 input / 7,883 output before; 59,769 input / 12,582 output
  after including follow-up chains.
- Cold starts are hidden without keeping a warm instance: lazy line parsing (`retrieval.Lines`) cut
  local startup load from 1.1 s to 0.5 s and RAM from 424 MB to 170 MB, and the page warms Cloud Run
  on open (`POST /api/warm` -> `GET /health`) while the visitor types.

CPU time measured by `platform/gold/allegora/cpu_ask.ts` over 400 mocked `/api/ask` requests (eight
2,000-character sections) averaged 5.0 ms at 150 Claude chunks and 7.2 ms at 400 chunks (upper
bound including stream reading; first unoptimised V8 call took 47 ms).

## In production, 2026-11-17

`platform/gold/allegora/eval_stream.ts --label prod-2026-11-17 --live --limit 8` sent the first
eight evaluation questions to `https://antonernstsson.com/api/ask` through the live Worker and Cloud
Run from Sweden (`warehouse/features/workers_ai/eval/sfs-all-prod-2026-11-17.jsonl`). Medians cover
the seven warm questions after the first (six answered).

| Metric | Local, 2026-11-07 | Production, 2026-11-17 |
| --- | --- | --- |
| First content (hits) | 0.33 s median | 0.37 s median (0.30–0.43 s) |
| First answer text | 1.35 s median | 1.52 s median (1.40–1.72 s) |
| Verified answer | 3.9 s median | 4.3 s median (3.1–5.0 s) |
| Fable complete | 8.7 s median | 9.1 s median (8.0–10.6 s) |

- The first question hit a cold search service: hits arrived at 6.0 s, verified answer at 10.1 s.
- Outcomes: seven `verified`, one `no_answer`; the expected section appeared in the top eight on
  five of eight questions.
