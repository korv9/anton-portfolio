/**
 * Allegora's streamed answer (docs/products/allegora/allegora-gcp.md): POST /api/ask {question, history?} searches
 * every law in force (Allegora's search service on Cloud Run) and answers as server-sent events,
 * in this order:
 *
 *   hits    {query, hits, fetched} the paragraphs found and the date their law text is from
 *   delta   {text}               the answer as Claude writes it: a draft, not yet checked
 *   result  {status, ...}        verified {answer, quotes, model, usage}, unverified or no_answer
 *   fable   {allegory, usage}    after a verified answer only, told from the checked answer
 *   error   {reason}             a failure after the stream began; "timeout" past LIMIT_MS (claude.ts)
 *   done    {}
 *
 * Failures before the stream (input 400, allowance 429, configuration or search 503) answer JSON
 * like /api/answer. When no paragraph scores MIN_SCORE the result is no_answer and Claude is not
 * called. history is the thread's last two turns, of which only the questions are read: the search
 * query is the previous question and this one together, and the prompt shows the questions as
 * context, never an earlier answer, which the browser could have rewritten; quotes come only from
 * this turn's passages, and the check is the one /api/answer uses (quotes.ts). Visitor text is
 * never logged: the log lines hold token counts and milliseconds.
 */
import { claude, claudeStream, LIMIT_MS } from './claude.ts'
import { readJson, reply } from './jobs.ts'
import { take } from './quota.ts'
import {
  ALLEGORY_SYSTEM,
  canonical,
  checkQuotes,
  SYSTEM,
  told,
  type Passage,
} from './quotes.ts'
import type { Env } from './index.ts'

export type Hit = Passage & {
  title: string
  url: string
  law: string
  kind?: string
  score: number
}

const K = 8
const MAX_TEXT = 500
const TURNS = 2
const DRAFT = 48
/**
 * The best cosine a question must reach. On 2026-11-07 the twelve law questions reached 0.805 to
 * 0.884 and six questions about something else 0.636 to 0.684
 * (warehouse/features/workers_ai/eval/sfs-all-search.json); this sits between them.
 */
export const MIN_SCORE = 0.74

/** How long the search may take, a cold start of the service included, before it counts as failed. */
export const SEARCH_MS = { limit: 25_000 }

/**
 * The eight paragraphs nearest the question among all laws in force, and the newest date the
 * index's law text was fetched (index.json), or null when the service fails or is too slow.
 */
export async function search(
  env: Env,
  question: string,
): Promise<{ hits: Hit[]; fetched: string | null } | null> {
  if (!env.ALLEGORA_SEARCH_URL || !env.ALLEGORA_SEARCH_KEY) return null
  try {
    const response = await fetch(`${env.ALLEGORA_SEARCH_URL}/search`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Allegora-Key': env.ALLEGORA_SEARCH_KEY,
      },
      body: JSON.stringify({ question, k: K }),
      signal: AbortSignal.timeout(SEARCH_MS.limit),
    })
    if (!response.ok) return null
    const { hits, index } = (await response.json()) as {
      hits: Hit[]
      index?: { fetched?: unknown }
    }
    const fetched = index?.fetched
    return {
      hits: hits.map(({ id, title, url, text, law, kind, score }) => ({
        id,
        title,
        url,
        text,
        law,
        kind,
        score,
      })),
      fetched:
        typeof fetched === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(fetched)
          ? fetched
          : null,
    }
  } catch {
    return null
  }
}

/** Wakes the search service, which scales to zero, so its start is over before the question comes. */
export async function warm(_request: Request, env: Env): Promise<Response> {
  if (env.ALLEGORA_SEARCH_URL)
    await fetch(`${env.ALLEGORA_SEARCH_URL}/health`).catch(() => null)
  return new Response(null, { status: 204 })
}

const text = (value: unknown, max: number) =>
  typeof value === 'string' && value.trim() && value.length <= max
    ? value.trim()
    : null

/**
 * The questions of the last TURNS turns that are well formed; anything else in history is ignored.
 * Only questions: an earlier answer comes back from the browser unchecked, so it never reaches the
 * prompt, where it could pass as text the model may build on.
 */
function thread(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  return value
    .slice(-TURNS)
    .map((t) => text(t?.question, MAX_TEXT))
    .filter((q): q is string => q != null)
}

const prompt = (passages: Passage[], question: string, earlier: string[]) =>
  [
    passages.map((p) => `[[${p.id}]]\n${p.text}`).join('\n\n'),
    ...(earlier.length
      ? [
          'Earlier questions in this conversation, to understand the question only:',
          ...earlier.map((q) => `Earlier question: ${q}`),
        ]
      : []),
    `Question: ${question}`,
  ].join('\n\n')

/** The search query: the previous question cut to fit, so this one is always whole. */
export function followUp(previous: string | undefined, question: string) {
  const room = MAX_TEXT - question.length - 1
  return previous && room > 0
    ? `${previous.slice(0, room)} ${question}`
    : question
}

export async function ask(request: Request, env: Env): Promise<Response> {
  const input = await readJson(request, 16_000)
  const question = text(input?.question, MAX_TEXT)
  if (!question)
    return reply({ error: `question: 1 to ${MAX_TEXT} characters` }, 400)
  if (!env.QUOTA || !env.ANTHROPIC_API_KEY)
    return reply({ error: 'Allegora is not configured' }, 503)
  const ip = request.headers.get('CF-Connecting-IP') ?? 'anonymous'
  const taken = await take(env.QUOTA, ip)
  if (!taken.ok)
    return reply({ reason: taken.reason }, taken.reason === 'error' ? 503 : 429)
  const earlier = thread(input?.history)
  const query = followUp(earlier.at(-1), question)
  const found = await search(env, query)
  if (found === null) return reply({ reason: 'error' }, 503)
  const { hits, fetched } = found

  const { readable, writable } = new TransformStream<Uint8Array>()
  const writer = writable.getWriter()
  const encoder = new TextEncoder()
  const send = (event: string, data: unknown) =>
    writer.write(
      encoder.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`),
    )
  const key = env.ANTHROPIC_API_KEY
  const run = async () => {
    await send('hits', { query, hits, fetched })
    if (!hits.length || hits[0].score < MIN_SCORE) {
      await send('result', { status: 'no_answer', reason: 'threshold' })
      return
    }
    const passages = hits.map(({ id, text }) => ({ id, text }))
    const started = Date.now()
    const stream = claudeStream(
      key,
      SYSTEM,
      prompt(passages, question, earlier),
      2048,
    )
    // The draft goes out in pieces of DRAFT characters or more: fewer events, less CPU.
    let written = ''
    let shown = 0
    let next = await stream.next()
    while (!next.done) {
      written += next.value
      if (written.length - shown >= DRAFT) {
        await send('delta', { text: written.slice(shown) })
        shown = written.length
      }
      next = await stream.next()
    }
    if (written.length > shown)
      await send('delta', { text: written.slice(shown) })
    const { model, usage } = next.value
    console.log(
      JSON.stringify({
        allegora: 'answer',
        ms: Date.now() - started,
        ...usage,
      }),
    )
    const answer = written.trim()
    const quotes = checkQuotes(answer, passages)
    if (/^NO_ANSWER\W*$/.test(answer) || !quotes.length) {
      await send('result', { status: 'no_answer', usage })
      return
    }
    if (!quotes.every((q) => q.verbatim)) {
      await send('result', { status: 'unverified', usage })
      return
    }
    const checked = canonical(answer)
    await send('result', {
      status: 'verified',
      answer: checked,
      quotes: quotes.map(({ id, quote }) => ({ id, quote })),
      model,
      usage,
    })
    const fabled = Date.now()
    try {
      const fable = await claude(
        key,
        ALLEGORY_SYSTEM,
        `Question: ${question}\n\nChecked answer: ${told(checked)}`,
        600,
        LIMIT_MS.fable,
      )
      console.log(
        JSON.stringify({
          allegora: 'fable',
          ms: Date.now() - fabled,
          ...fable.usage,
        }),
      )
      const allegory =
        fable.text && !fable.text.includes('[[') ? fable.text : null
      await send('fable', { allegory, usage: fable.usage })
    } catch {
      await send('fable', { allegory: null })
    }
  }
  run()
    .catch((error) =>
      send('error', {
        reason: error?.message === 'timeout' ? 'timeout' : 'error',
      }),
    )
    .finally(() => send('done', {}).then(() => writer.close()))
    .catch(() => {})
  return new Response(readable, {
    headers: {
      'Content-Type': 'text/event-stream; charset=utf-8',
      'Cache-Control': 'no-store',
    },
  })
}
