# EU AI Act data pipeline

This pipeline fetches and parses Regulation (EU) 2024/1689 (the EU AI Act) from Cellar to
supply the English and Swedish corpora (`ai-act-sv`, `ai-act-en`) behind Allegora
(`#fraga-lagen`, [workers-ai.md](../allegora/workers-ai.md)). It provides verbatim legal text and
source links, not legal advice.

```
npm run ai-act            # pipeline.py run ai_act: ingest and dbt build
npm run ai-act:ingest     # pipeline.py run ai_act --only ingest
npm run ai-act:build      # pipeline.py run ai_act --only dbt
```

## Official source and ingestion

`platform/bronze/eu_ai_act/ingest_cellar.py` (invoked by `run.py`) fetches the Act and its
related acts from the Publications Office of the EU (**Cellar**, the repository behind EUR-Lex;
`platform/helpers/legal/cellar.py`):

- SPARQL queries (`publications.europa.eu/webapi/rdf/sparql`) for the proposal the Act adopts
  (`cellar/origin@<sha12>.json`) and related acts (`cellar/related@<sha12>.json`).
- Content negotiation (`publications.europa.eu/resource/celex/<CELEX>` with
  `Accept: application/xhtml+xml` and `Accept-Language`) for the Official Journal text
  (`32024R1689`, English and Swedish), consolidated versions (`02024R1689-<date>`, English and
  Swedish) and amending acts (English).

EUR-Lex pages (`eur-lex.europa.eu`) are linked as source URLs for readers and are not scraped,
since EUR-Lex answers automated requests with a browser challenge. No secondary legal source is
used. Files are written to `warehouse/raw/eu_ai_act/` via `platform/helpers/storage/rawstore.py`,
recording URL, request headers, fetch time, SHA-256 and size in `_manifest.jsonl`:

```
warehouse/raw/eu_ai_act/
  acts/<CELEX>.<en|sv>.xhtml       fetched XHTML per act and language
  cellar/origin@<sha12>.json       versioned SPARQL answer on legislative origin
  cellar/related@<sha12>.json      versioned SPARQL answer on related acts
  cellar/fetched.json              last run attempt status per CELEX and language
  _manifest.jsonl                  fetch provenance log
```

## Parser (`platform/helpers/legal/parse.py`)

Both Official Journal and consolidated EU acts mark structure with ELI ids (`cpt_III` for a
chapter, `cpt_III.sct_2` for a section, `art_6` for an article, `rct_12` for a recital,
`anx_III` for an annex, each with a `.tit_1` title). The parser follows those ids in document
order and keeps text verbatim apart from white space: one line per block, list markers joined
to their item, footnote calls omitted and powers written as `10^25`. Tests:
`platform/tests/legal/test_parse.py`.

## Data model and Allegora corpora

| Layer | Model / script | Role |
|---|---|---|
| bronze | `stg_ai_act_texts`, `stg_ai_act_related`, `stg_ai_act_fetches` | Fetched XHTML files, Cellar answers and fetch provenance |
| silver | `int_ai_act_documents`, `int_ai_act_provisions` | Document family with current consolidated version validity; parsed verbatim articles, recitals and annexes |
| gold (Allegora) | `platform/gold/allegora/export_law_corpora.py` | Splits current articles and annexes by paragraph and point (`art_5-1-a`, `anx_III-1-a`) and reads Official Journal recitals (`rct_<n>`) from `32024R1689.<lang>.xhtml` for `ai-act-sv` and `ai-act-en` |

`pipeline.yml` runs `ai_act` on demand before `sfs` (`needs: [ai_act]`), because `sfs`'s export
step (`export_law_corpora.py chunks`) also writes the AI Act chunks. No LLM summaries are used in
the pipeline; Allegora answers questions in the browser and Worker from the verbatim passages
and verifies every quote word for word (`platform/tests/eu_ai_act/test_law_corpora.py`).

## Limitations

- Provides the legal text verbatim as a search corpus, not legal advice; recitals, annexes,
  delegated or implementing acts, standards and national law all matter for legal application.
- `platform/helpers/legal/` works for any CELEX act that shares ELI structure, though only
  Regulation (EU) 2024/1689 is ingested here.
