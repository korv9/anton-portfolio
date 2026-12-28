/** Field-weighted BM25F lexical search, lightweight query understanding and verified match evidence.
 *
 * Maintains parity with `platform/helpers/semantic_retrieval.py` (`tokenize`, stopwords, negative
 * constraints and BM25F field weighting) so offline benchmarks match frontend execution.
 */
import type { Row } from './model.ts'
import { roleKeyOf } from './roles.ts'

const STOPWORDS = new Set([
  'och',
  'att',
  'med',
  'till',
  'för',
  'som',
  'inom',
  'ett',
  'den',
  'det',
  'har',
  'kan',
  'ska',
  'vill',
  'söker',
  'hos',
  'vår',
  'vårt',
  'våra',
  'dig',
  'din',
  'dina',
  'från',
  'även',
  'eller',
  'samt',
  'genom',
  'över',
  'under',
  'efter',
  'före',
  'bara',
  'jag',
  'the',
  'and',
  'for',
  'with',
  'you',
  'our',
  'are',
  'that',
  'this',
  'from',
  'will',
  'have',
  'your',
  'about',
  'into',
  'role',
  'work',
  'team',
  'working',
  'want',
  'looking',
])

const SINGLE_CHAR_TECH = new Set(['r', 'c'])

const NEG_SUPPORT_RE =
  /\b(?:(?:inte|ej|undvik\w*)\s+(?:användar|it[- ]?)?support|not\s+(?:user\s+|it\s+)?support|avoid\s+(?:it\s+)?support|no\s+helpdesk)\b/i

const TOKEN_RE = /[a-zåäö0-9+#.-]+/gi

/** Tokenise Swedish/English technical queries while preserving C#, C++, .NET, R, C and Node.js. */
export function tokenizeQuery(text: string): string[] {
  const matches = (text || '').toLowerCase().match(TOKEN_RE) ?? []
  const out: string[] = []
  for (const raw of matches) {
    const t = raw === '.net' ? '.net' : raw.replace(/^[.-]+|[.-]+$/g, '')
    if ((t.length >= 2 || SINGLE_CHAR_TECH.has(t)) && !STOPWORDS.has(t))
      out.push(t)
  }
  return out
}

export type ParsedQuery = {
  tokens: string[]
  excludeSupport: boolean
  isNaturalLanguage: boolean
}

export function parseNaturalQuery(raw: string): ParsedQuery {
  const excludeSupport = NEG_SUPPORT_RE.test(raw || '')
  const cleaned = (raw || '').replace(NEG_SUPPORT_RE, ' ')
  const tokens = tokenizeQuery(cleaned)
  const rawWords = (raw || '').trim().split(/\s+/).filter(Boolean)
  const isNaturalLanguage = rawWords.length >= 4 || excludeSupport
  return { tokens, excludeSupport, isNaturalLanguage }
}

type DocEntry = {
  tf: Map<string, number>
  len: number
}

const docCache = new WeakMap<Row, DocEntry>()

function docEntryOf(r: Row): DocEntry {
  const cached = docCache.get(r)
  if (cached) return cached
  const tf = new Map<string, number>()
  const add = (text: string, weight: number) => {
    for (const t of tokenizeQuery(text)) {
      tf.set(t, (tf.get(t) ?? 0) + weight)
    }
  }
  add(r.ad.headline, 2.5)
  add((r.features ?? []).join(' '), 1.8)
  add(r.ad.occupation ?? '', 1.5)
  add(r.ad.employer ?? '', 1.0)
  let len = 0
  for (const v of tf.values()) len += v
  const entry = { tf, len: len || 1 }
  docCache.set(r, entry)
  return entry
}

/** Score and rank candidate rows using exact field-weighted BM25F (k1=1.5, b=0.75). */
export function rankByBM25F(
  rows: Row[],
  rawQuery: string,
): { row: Row; score: number }[] {
  const parsed = parseNaturalQuery(rawQuery)
  if (!parsed.tokens.length) {
    return rows
      .filter((r) => !parsed.excludeSupport || roleKeyOf(r) !== 'it_support')
      .map((row) => ({ row, score: 1 }))
  }

  const eligible = parsed.excludeSupport
    ? rows.filter((r) => roleKeyOf(r) !== 'it_support')
    : rows
  const n = eligible.length
  if (!n) return []

  const entries = eligible.map(docEntryOf)
  const avgLen = entries.reduce((s, e) => s + e.len, 0) / n || 1
  const qSet = Array.from(new Set(parsed.tokens))

  const idf = new Map<string, number>()
  for (const t of qSet) {
    let df = 0
    for (const e of entries) if (e.tf.has(t)) df++
    idf.set(t, Math.log(1 + (n - df + 0.5) / (df + 0.5)))
  }

  const k1 = 1.5
  const b = 0.75
  const scored: { row: Row; score: number }[] = []
  for (let i = 0; i < n; i++) {
    const e = entries[i]
    const denomBase = k1 * (1 - b + b * (e.len / avgLen))
    let s = 0
    for (const t of qSet) {
      const f = e.tf.get(t) ?? 0
      if (f > 0) {
        s += (idf.get(t) ?? 0) * ((f * (k1 + 1)) / (f + denomBase))
      }
    }
    if (s > 0) scored.push({ row: eligible[i], score: s })
  }

  scored.sort(
    (a, bItem) =>
      bItem.score - a.score ||
      (bItem.row.ad.published ?? '').localeCompare(a.row.ad.published ?? '') ||
      a.row.ad.id.localeCompare(bItem.row.ad.id),
  )
  return scored
}

export type MatchEvidence = {
  matchingSkills: string[]
  matchingHeadlineTerms: string[]
}

/** Return strictly verified matching skills and headline tokens (zero fabricated percentages). */
export function matchExplanation(rawQuery: string, r: Row): MatchEvidence {
  const qSet = new Set(parseNaturalQuery(rawQuery).tokens)
  const matchingSkills = (r.features ?? []).filter((f) => {
    const toks = tokenizeQuery(f)
    return toks.length > 0 && toks.some((t) => qSet.has(t))
  })
  const matchingHeadlineTerms = Array.from(
    new Set(tokenizeQuery(r.ad.headline).filter((t) => qSet.has(t))),
  )
  return { matchingSkills, matchingHeadlineTerms }
}
