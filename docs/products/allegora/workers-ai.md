# Workers AI

Allegora (`#fraga-lagen`) uses Cloudflare Workers AI for quote-verified answers over a selection of
Swedish statutes (SFS) and the EU AI Act (`ai-act-sv`, `ai-act-en`). Outside Allegora, job search
(`platform/silver/job_assistant/industry.py`) also uses Gemma on Workers AI during scheduled runs
to classify employers.

## Rule

Only open, published data is sent to Workers AI. Visitor text is never logged or stored.

Keys live in Cloudflare and GitHub secrets. For one-off local runs, an ignored `.env` file is
allowed and is never committed.

## Account limits

The account runs on Workers Free:

- 10,000 neurons per day shared across all calls; calls above the limit fail.
- 10 ms CPU per request (model wait time does not count).
- No Vectorize.

## Principle

The Worker does only two things: embed text and generate answers. All vector search for the browser
corpora runs client-side against compressed vectors built offline.

## The Worker

`worker/index.ts` handles four POST routes: `/api/embed` and `/api/answer` via Workers AI (or Claude
when `ANTHROPIC_API_KEY` is set), plus `/api/ask` and `/api/warm` (`worker/allegora.ts`) for Allegora's
streamed whole-SFS search via Cloud Run and Claude ([allegora-gcp.md](allegora-gcp.md)).

- `/api/embed` accepts up to 500 characters and returns an embedding from `@cf/baai/bge-m3`.
- `/api/answer` accepts a question, a corpus (`sfs`, `ai-act-sv`, `ai-act-en`, or `sfs-all`), and up
  to 8 passages of at most 5,000 characters each. Every passage is first checked against the corpus
  verification hash list so only published text reaches the model. Answers are capped at 2,048
  tokens and returned only if every quote appears verbatim in its cited passage.
- `/api/ask` streams Allegora's answer and fable over the full SFS from Claude as server-sent
  events.
- `/api/warm` forwards `GET /health` to the Cloud Run service to wake it before the first question.

Verification proves that the passages are published text (hashes match) and that each quote appears
verbatim in them. It does not prove that the answer is legally complete or that prose outside quotes
is accurate. "Verified" carries this exact meaning throughout this document.

Quotes use the syntax `[[id]]"quote"`. Since 2026-10-22, the Worker also accepts the reversed order
`"quote" [[id]]` when the ID has no trailing quote of its own, rewriting it to `[[id]]"quote"`
before verbatim verification. This applies to all corpora; the evaluation below ran before that
change, so question 7 was rejected there.

The `RATE_LIMITER` binding permits 20 requests per minute per visitor. If the binding is missing,
the Worker returns `503`; requests from another `Origin` receive `403`. When the daily quota is
exhausted, the Worker returns `503` with `reason: quota`, and the page falls back to precomputed
examples.

## Model choice

`/api/answer` uses `@cf/google/gemma-4-26b-a4b-it` with thinking disabled
(`chat_template_kwargs: { enable_thinking: false }`). Candidate models were evaluated on the 20
questions in `platform/configs/workers_ai/eval_questions.yaml` through the exact browser path
(bge-m3 embedding, client-side search, Worker verification) on 2026-10-15 (UTC).

| Model | Setting | Questions | Verified | Input tokens | Output tokens | Neurons / answer |
| --- | --- | --- | --- | --- | --- | --- |
| gemma-4-26b-a4b-it | thinking off | 20 | 15 (75%) | 2,341 | 331 | 30.2 |
| gpt-oss-20b | `reasoning_effort: low` | 19 | 12 (63%) | 2,328 | 293 | at least 50.3 |
| gpt-oss-20b | default (medium) | 16 | 7 (44%) | 2,337 | 1,268 | at least 77.1 |

Tokens and neurons are averages per answer derived from token usage and Cloudflare model pricing.
Cloudflare halted calls at 00:15 UTC on 2026-10-15 with error 4006 (daily 10,000-neuron cap
reached) even though logged usage showed only 2,793 neurons, indicating `gpt-oss` reasoning tokens
were billed outside `usage` (roughly 4× the logged estimate). Gemma's logged cost matched billing on
the prior day (2,725 neurons without throttling).

Even if the remaining unanswered questions had verified, `gpt-oss` would have reached at most 13/20
at low effort and 11/20 at default effort, hitting the 2,048-token cap on four answers. Earlier runs
also showed that enabling thinking exhausted the token budget on reasoning (0/20 verified at 700
tokens, 3/19 at 2,048 tokens at 72 neurons/answer), and omitting a quote-format example from the
system prompt dropped verification to 4/20.

## Recall after compression

Embeddings from `bge-m3` have 1,024 dimensions and are compressed with PCA and `int8`. Recall@10
measures how many of the ten nearest full-vector neighbours are recovered after compression.

| Corpus | Passages | Recall@10, 256 dim | Recall@10, 384 dim | Delivered |
| --- | --- | --- | --- | --- |
| sfs | 9,970 | 0.940 | 0.977 | 256 |
| ai-act-sv | 1,413 | 0.961 | 0.987 | 256 |
| ai-act-en | 1,413 | 0.969 | 0.987 | 256 |

## Evaluation results

Search retrieved an expected passage in the top 8 for 17 of 20 questions and in the top 10 for 18.
The three misses in the top 8 were questions 6 (public access to official documents), 8 (intestate
inheritance), and 16 (emotion-recognition AI); Gemma still produced verified answers on all three
from other retrieved passages.

| No. | Corpus | Topic | Gemma | gpt-oss low | gpt-oss medium |
| --- | --- | --- | --- | --- | --- |
| 1 | sfs | Notice period after five years | yes | yes | yes |
| 2 | sfs | Number of vacation days | yes | yes | yes |
| 3 | sfs | Right to withdraw online purchase | yes | yes | no |
| 4 | sfs | Penalty for theft | yes | yes | yes |
| 5 | sfs | Cohabitants separating | no | yes | yes |
| 6 | sfs | Reading public agency records | yes | no | no |
| 7 | sfs | Terminating a rental lease | no | no | no |
| 8 | sfs | Intestate inheritance | yes | yes | yes |
| 9 | sfs | Agency case handling time | no | no | no |
| 10 | sfs | Statute of limitations on debt | yes | yes | no |
| 11 | ai-act-sv | Prohibited AI | yes | no | no |
| 12 | ai-act-sv | Definition of an AI system | yes | yes | no |
| 13 | ai-act-sv | Chatbot disclosure | yes | yes | yes |
| 14 | ai-act-sv | Deepfake labelling | yes | yes | yes |
| 15 | ai-act-sv | Real-time facial recognition | no | no | no |
| 16 | ai-act-sv | Emotion-recognition AI | yes | no | no |
| 17 | ai-act-sv | Fines for prohibited AI | yes | yes | - |
| 18 | ai-act-sv | Application date of the regulation | yes | yes | - |
| 19 | ai-act-sv | Staff AI literacy | no | no | - |
| 20 | ai-act-sv | High-risk AI systems | yes | - | - |

`yes` means verified, `no` means rejected by the Worker, and `-` means not run before quota
exhaustion. No answer returned `NO_ANSWER`. Gemma's five rejections were formatting or quote-text
mismatches:

- Question 5: wrote `[[id]"` with one closing bracket missing.
- Question 7: placed the quote before `[[id]]`.
- Question 9: truncated a quote with `...`.
- Questions 15 and 19: omitted quotes on some citations and paraphrased one quote.

Per-question evaluation logs with raw model output are stored in
`warehouse/features/workers_ai/eval/`.

The precomputed page examples are three verified Gemma answers per corpus (`sfs` and `ai-act-sv`),
taken directly from the evaluation logs. Question vectors were embedded locally with `bge-m3` and
included only when the local vector retrieved the exact same eight passages as Workers AI (6 of 7).
`ai-act-en` has no precomputed examples and prompts visitors to ask in their own words.

Because the example on when the AI Act applies cited recital 179 instead of article 113,
`frontend/src/allegora/AskTheLaw.tsx` filters out examples whose quotes come solely from recitals
(`rct_`).

The page opens on the first example using only `examples.json`. The corpus (`pca.json`,
`vectors.bin`, and `sfs/meta.json` from R2, roughly 12 MB total) is fetched lazily when the visitor
focuses the input, picks another example, or opens sources. Measured on the dev server on
2026-10-25, this reduced initial load of `#fraga-lagen` from 14.1 MB to 2.3 MB.

## Neurons per step

Calls are logged in a local neuron ledger (`warehouse/features/workers_ai/workers_ai_ledger.jsonl`).

| Step | Day (UTC) | Scope | Neurons |
| --- | --- | --- | --- |
| `law` | 2026-10-14 | Embedding `sfs`, `ai-act-sv`, and `ai-act-en` | 1,618.8 |
| `law-eval` | 2026-10-14 | Evaluation questions, Gemma and gpt-oss | 2,792.8 |
| `law-eval` | 2026-10-15 | Evaluation questions, Gemma and gpt-oss | 2,792.9 |

Test calls from the Worker and pages added 13.2 neurons. Outside Allegora,
`platform/silver/job_assistant/industry.py` also calls `@cf/google/gemma-4-26b-a4b-it` via the
Workers AI REST API with its own cap of 1,500 neurons per UTC day.

## Full Swedish Code of Statutes (SFS)

Beyond the 40 selected laws in `platform/configs/workers_ai/sfs_selection.yaml`, the full SFS is
ingested without Workers AI embeddings. Allegora searches all laws and ordinances in force via
Google Cloud ([allegora-gcp.md](allegora-gcp.md)), while the EU AI Act is still searched in the
browser and answered via `/api/answer`.

`python platform/bronze/sfs/ingest.py --all` fetches Riksdagen's document list (`doktyp=sfs`) into
`raw/sfs/catalogue.json`. Because the API returns at most 50 pages of 200 hits per query, the list
is fetched newest-first and then oldest-first. Each text is downloaded to `raw/sfs/texts/` with a
one-second delay; subsequent runs fetch only missing texts or those whose `systemdatum` is on or
after the last fetch date. In the pipeline, this step runs when `SFS_ALL` is set. Raw texts live in
R2 (`warehouse/raw/sfs/`: 11,564 files, 203,251,795 bytes), not in Git.

The initial full fetch on 2026-10-15 took 3 hours 23 minutes:

| Kind | Documents | Fetched | Repealed | Sections |
| --- | ---: | ---: | ---: | ---: |
| law (`lag`) | 3,038 | 3,038 | 1,264 | 94,903 |
| ordinance (`förordning`) | 6,732 | 6,732 | 3,509 | 99,558 |
| other | 1,797 | 1,791 | 1,124 | 10,736 |
| Total | 11,567 | 11,561 | 5,897 | 205,197 |

Six historical documents returned HTTP 404 (`sfs-1895-bih. 52 s. 1` format). Raw texts total 215 MB.

- `int_sfs_documents` has one row per catalogued document, preserving repeal dates (`Upphävd:`),
  latest amendment (`Ändrad:`), length, SHA-256, and parse status. Document kind (`lag`,
  `förordning`, `other`) is derived from the title's opening word, with constitutional laws and the
  Riksdag Act classified as laws.
- `int_sfs_corpus_paragraphs` splits every text using `platform/helpers/chunking.py` with IDs
  formatted as `<dok_id>-<anchor>` (for example `sfs-1962-700-K3P1`). Documents without numbered
  sections are stored as `whole_text` packed into chunks of at most 1,500 characters
  (`chunking.pack`), excluding headers and transitional provisions.

8,960 documents yielded numbered sections. Of the 2,601 documents without numbered sections, 2,195
produced `whole_text` chunks (4,590 chunks after splitting 463 long texts), 133 OCR-scanned XML
documents were excluded due to poor OCR quality, and 273 had no body after the header.
`assert_sfs_catalogue_fetched` warns on the six missing texts and fails above twelve;
`assert_sfs_whole_text_only_without_paragraphs` verifies no document has both kinds and no XML
leaks into the corpus.

| `kind` | Passages | p50 | p95 | Max | Over 1,500 |
| --- | ---: | ---: | ---: | ---: | ---: |
| paragraph | 205,197 | 296 | 981 | 9,398 | 1,177 |
| whole_text | 4,590 | 1,146 | 1,489 | 1,500 | 0 |

## Local development

The R2 bucket CORS configuration (`infra/cloudflare/r2-cors.json`) allows only
`http://localhost:5173` and `http://127.0.0.1:5173` locally. On any other port the browser cannot
load R2 files such as `sfs/meta.json` and `vectors.bin`. E2E tests serve their own fixtures and are
unaffected.

## Live runs without wrangler dev

`platform/gold/allegora/eval_answer.ts` runs the Worker code directly with `env.AI.run` routed to
the Workers AI REST API so evaluations can run against live models without `wrangler dev`.
