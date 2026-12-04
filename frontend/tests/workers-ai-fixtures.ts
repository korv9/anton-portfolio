/**
 * Small Workers AI exports for the e2e tests, in the contract's format (docs/products/allegora/workers-ai.md):
 * 1024-dimensional vectors projected onto 4 PCA dimensions, int8 passage vectors, meta.json and
 * examples.json. Routes are mocked; nothing here is published.
 */
import type { Page, Route } from '@playwright/test'

const DIMS = 4
const ANSWER_MODEL = '@cf/google/gemma-4-26b-a4b-it'
const unit = (d: number) => {
  const v = new Array(1024).fill(0)
  v[d] = 1
  return v
}
const pca = {
  model: '@cf/baai/bge-m3',
  dims_in: 1024,
  dims: DIMS,
  mean: new Array(1024).fill(0),
  components: [0, 1, 2, 3].map(unit),
  scale: new Array(DIMS).fill(1 / 127),
}
/** An int8 row close to axis d. */
const row = (d: number, i: number) =>
  [0, 1, 2, 3].map((j) => (j === d ? 120 : j === (d + 1) % DIMS ? i : 0))

const lawItems = Array.from({ length: 10 }, (_, i) => ({
  id: `sfs-1982-80-${i + 1}`,
  title: `Lag (1982:80) om anställningsskydd ${i + 1} §`,
  url: 'https://data.riksdagen.se/dokument/sfs-1982-80',
  text: `Fixture paragraph ${i + 1}.`,
  law: '1982:80',
  fetched: '2026-10-14',
  vector: row(i < 5 ? 0 : 1, i),
}))

function corpus(corpus: string, items: { vector: number[] }[], extra = {}) {
  return {
    'pca.json': pca,
    'vectors.bin': Buffer.from(Int8Array.from(items.flatMap((i) => i.vector))),
    'meta.json': {
      corpus,
      model: '@cf/baai/bge-m3',
      created: '2026-10-14',
      n: items.length,
      dims: DIMS,
      recall_at_10: 0.95,
      items: items.map(({ vector: _, ...item }) => item),
      ...extra,
    },
  }
}

export const FILES: Record<string, Record<string, unknown>> = {
  sfs: {
    ...corpus('sfs', lawItems, {
      fetched: '2026-10-14',
      laws: [
        {
          sfs: '1982:80',
          title: 'Lag (1982:80) om anställningsskydd',
          url: 'https://data.riksdagen.se/dokument/sfs-1982-80',
        },
      ],
    }),
    // As the eval publishes them: the Swedish question, its English version, and the Worker's
    // checked answer. The answer cites with a colon, a variant the Worker's parser accepts.
    'examples.json': {
      model: ANSWER_MODEL,
      created: '2026-10-15T00:46:51Z',
      examples: [
        {
          question: 'Fixturefråga nära paragraf 1?',
          question_en: 'Fixture question near paragraph 1?',
          vector: unit(0),
          passages: lawItems.slice(0, 8).map((i) => i.id),
          status: 'verified',
          answer: {
            status: 'verified',
            answer: `Det gäller [[${lawItems[0].id}]]: "Fixture paragraph 1."`,
            quotes: [{ id: lawItems[0].id, quote: 'Fixture paragraph 1.' }],
            model: ANSWER_MODEL,
          },
        },
      ],
    },
  },
  // The English AI Act has passages but, like the real export, no examples.json.
  'ai-act-en': corpus('ai-act-en', lawItems),
}
export const LAW = lawItems

/** eval.json as the model comparison writes it, gpt-oss with a lower-bound cost. */
export const EVAL = {
  model: ANSWER_MODEL,
  setting: 'thinking off',
  questions: 20,
  verified_share: 0.75,
  recall_at_k: 0.85,
  k: 8,
  tokens_per_answer: 2672,
  compared: [
    {
      model: ANSWER_MODEL,
      setting: 'thinking off',
      questions: 20,
      verified_share: 0.75,
      recall_at_k: 0.85,
      k: 8,
      tokens_in: 2341,
      tokens_out: 331,
      neurons_per_answer: 30.2,
    },
    {
      model: '@cf/openai/gpt-oss-20b',
      setting: 'reasoning low',
      questions: 19,
      verified_share: 0.632,
      recall_at_k: 0.842,
      k: 8,
      tokens_in: 2328,
      tokens_out: 293,
      neurons_per_answer: 50.3,
      neurons_lower_bound: true,
    },
  ],
}

/**
 * Serve the fixture exports, on the site or on the R2 base the catalog may route them to;
 * `requested` records which files the page asked for.
 */
export async function serveExports(page: Page, requested: string[] = []) {
  await page.route(/\/workers-ai\/eval\.json$/, (route) =>
    route.fulfill({ json: EVAL }),
  )
  await page.route(/\/workers-ai\/[^/]+\/[^/]+$/, (route: Route) => {
    const [, corpus, file] =
      new URL(route.request().url()).pathname.match(
        /workers-ai\/([^/]+)\/([^/]+)$/,
      ) ?? []
    requested.push(`${corpus}/${file}`)
    const body = FILES[corpus]?.[file]
    if (body == null) return route.fulfill({ status: 404 })
    return Buffer.isBuffer(body)
      ? route.fulfill({ body, contentType: 'application/octet-stream' })
      : route.fulfill({ json: body })
  })
  return requested
}

export const vectorNear = unit

/** A /api/ask stream as worker/ask.ts writes it; a list without result stops mid-draft. */
export const sse = (events: [string, unknown][]) =>
  events
    .map(([name, data]) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`)
    .join('')

const HITS = LAW.slice(0, 8).map(({ id, title, url, text, law }, i) => ({
  id,
  title,
  url,
  text,
  law,
  kind: 'lag',
  score: 0.9 - i / 100,
}))
export const CHECKED = `Det gäller [[${LAW[0].id}]]"Fixture paragraph 1."`
export const VERIFIED: [string, unknown][] = [
  ['hits', { query: 'q', hits: HITS, fetched: '2026-10-14' }],
  ['delta', { text: 'Det gäller ' }],
  ['delta', { text: `[[${LAW[0].id}]]"Fixture paragraph 1."` }],
  [
    'result',
    {
      status: 'verified',
      answer: CHECKED,
      quotes: [{ id: LAW[0].id, quote: 'Fixture paragraph 1.' }],
      model: 'claude-sonnet-5-5',
    },
  ],
  [
    'fable',
    {
      allegory:
        'En räv och en hare arbetade i samma verkstad.\nSensmoral: regeln gäller alla.',
    },
  ],
  ['done', {}],
]
