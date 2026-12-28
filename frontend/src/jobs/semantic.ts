/** Real dense semantic retrieval, Int8 artifact validation, query encoding & Reciprocal Rank Fusion.
 *
 * Strictly gated behind `SEMANTIC_SEARCH_ENABLED` (`VITE_ENABLE_SEMANTIC_SEARCH === 'true'`,
 * disabled by default). Zero heavyweight model code is loaded during ordinary navigation.
 */
import type { Row } from './model.ts'
import { parseNaturalQuery, rankByBM25F } from './bm25f.ts'
import { roleKeyOf } from './roles.ts'

export const EXPECTED_MODEL_ID = 'intfloat/multilingual-e5-small'
export const EXPECTED_EMBEDDING_DIM = 384
export const EXPECTED_SCHEMA_VERSION = '1.0.0'
export const BROWSER_ONNX_MODEL_ID = 'Xenova/multilingual-e5-small'

export type SearchArtifactManifest = {
  release_id: string
  catalog_version: string
  schema_version: string
  model_id: string
  model_revision: string
  preprocessing_version: string
  embedding_dimensions: number
  quantization: string
  document_count: number
  generated_at: string
  checksum: string
  ids_checksum?: string
  vectors_file: string
  ids_file: string
  vectors_bytes?: number
  ids_bytes?: number
}

export type SemanticIndex = {
  manifest: SearchArtifactManifest
  ids: string[]
  idToRow: Map<string, number>
  vectors: Int8Array
  scales: Float32Array
  dim: number
}

export type QueryEncodeResult =
  | {
      ok: true
      vector: Float32Array
      encodeMs: number
      loadMs: number
      provider: 'transformers_wasm' | 'local_encoder'
      modelId: string
    }
  | {
      ok: false
      reason: string
      encodeMs: number
    }

export type HybridDiagnostics = {
  mode: 'hybrid_rrf' | 'lexical_fallback' | 'dense_only'
  modelId: string
  modelRevision: string
  provider: string
  queryEncodeMs: number
  similarityMs: number
  rrfMs: number
  lexicalCandidateCount: number
  denseCandidateCount: number
  fusedCandidateCount: number
  lexicalOnlyPreserved: number
  staleIndexIdsIgnored: number
  fallbackReason: string | null
  topLexicalIds: string[]
  topDenseIds: string[]
  topFusedIds: string[]
}

async function sha256Hex(buf: ArrayBuffer): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', buf)
  return Array.from(new Uint8Array(digest))
    .map((b) => b.toString(16).padStart(2, '0'))
    .join('')
}

/** Validate and unpack a compact Int8 binary search artifact (`search-index-manifest.json` + `.bin` + `ids`). */
export async function parseAndValidateSemanticArtifact(
  manifest: unknown,
  idsRaw: unknown,
  vectorsBuf: ArrayBuffer,
  options?: { expectedModelId?: string; expectedRevision?: string },
): Promise<{ ok: true; index: SemanticIndex } | { ok: false; error: string }> {
  if (!manifest || typeof manifest !== 'object') {
    return { ok: false, error: 'Manifest is not a JSON object' }
  }
  const m = manifest as Partial<SearchArtifactManifest>
  const expectedModel = options?.expectedModelId ?? EXPECTED_MODEL_ID
  if (m.schema_version !== EXPECTED_SCHEMA_VERSION) {
    return {
      ok: false,
      error: `Unsupported schema_version: ${String(m.schema_version)}`,
    }
  }
  if (m.model_id !== expectedModel) {
    return {
      ok: false,
      error: `Model mismatch: ${String(m.model_id)} !== ${expectedModel}`,
    }
  }
  if (
    options?.expectedRevision &&
    m.model_revision !== options.expectedRevision
  ) {
    return {
      ok: false,
      error: `Revision mismatch: ${String(m.model_revision)} !== ${options.expectedRevision}`,
    }
  }
  if (m.embedding_dimensions !== EXPECTED_EMBEDDING_DIM) {
    return {
      ok: false,
      error: `Dimension mismatch: ${String(m.embedding_dimensions)}`,
    }
  }
  if (m.quantization !== 'int8') {
    return {
      ok: false,
      error: `Unsupported quantization: ${String(m.quantization)}`,
    }
  }
  if (!Array.isArray(idsRaw) || !idsRaw.every((x) => typeof x === 'string')) {
    return { ok: false, error: 'search-ids.json is not a string array' }
  }
  const ids = idsRaw as string[]
  const nDocs = Number(m.document_count ?? -1)
  if (ids.length !== nDocs) {
    return {
      ok: false,
      error: `ID count ${ids.length} !== document_count ${nDocs}`,
    }
  }
  const dim = EXPECTED_EMBEDDING_DIM
  const vecBytes = nDocs * dim
  const expectedBytes = vecBytes + nDocs * 4
  if (vectorsBuf.byteLength !== expectedBytes) {
    return {
      ok: false,
      error: `Binary payload size ${vectorsBuf.byteLength} !== expected ${expectedBytes}`,
    }
  }
  if (m.checksum && typeof crypto !== 'undefined' && crypto.subtle) {
    const actualSha = await sha256Hex(vectorsBuf)
    if (actualSha !== m.checksum) {
      return { ok: false, error: 'Vectors binary SHA-256 checksum mismatch' }
    }
  }

  const vectors = new Int8Array(vectorsBuf, 0, vecBytes)
  const scales = new Float32Array(vectorsBuf, vecBytes, nDocs)
  for (let i = 0; i < nDocs; i++) {
    if (!Number.isFinite(scales[i]) || scales[i] <= 0) {
      return { ok: false, error: `Invalid scale at row ${i}` }
    }
  }

  const idToRow = new Map<string, number>()
  for (let i = 0; i < ids.length; i++) {
    if (idToRow.has(ids[i])) {
      return {
        ok: false,
        error: `Duplicate canonical ID in artifact: ${ids[i]}`,
      }
    }
    idToRow.set(ids[i], i)
  }

  return {
    ok: true,
    index: {
      manifest: m as SearchArtifactManifest,
      ids,
      idToRow,
      vectors,
      scales,
      dim,
    },
  }
}

let cachedIndexPromise: Promise<SemanticIndex | null> | null = null

/** Fetch and validate the local/delivered semantic search index lazily on demand. */
export async function loadSemanticIndex(
  baseUrl = 'data/job-assistant',
): Promise<SemanticIndex | null> {
  if (cachedIndexPromise) return cachedIndexPromise
  cachedIndexPromise = (async () => {
    try {
      const cleanBase = baseUrl.replace(/\/+$/, '')
      const mRes = await fetch(`${cleanBase}/search-index-manifest.json`, {
        cache: 'no-cache',
      })
      if (!mRes.ok) return null
      const manifest = (await mRes.json()) as SearchArtifactManifest
      const [idsRes, binRes] = await Promise.all([
        fetch(`${cleanBase}/${manifest.ids_file || 'search-ids.json'}`, {
          cache: 'no-cache',
        }),
        fetch(
          `${cleanBase}/${manifest.vectors_file || 'search-vectors-int8.bin'}`,
          {
            cache: 'no-cache',
          },
        ),
      ])
      if (!idsRes.ok || !binRes.ok) return null
      const [ids, buf] = await Promise.all([
        idsRes.json(),
        binRes.arrayBuffer(),
      ])
      const parsed = await parseAndValidateSemanticArtifact(manifest, ids, buf)
      return parsed.ok ? parsed.index : null
    } catch {
      return null
    }
  })()
  return cachedIndexPromise
}

/** Exact cosine similarity between an L2-normalized float32 query vector and Int8 document vectors. */
export function scoreDenseInt8(
  queryVec: Float32Array,
  index: SemanticIndex,
  allowedIds?: Set<string>,
): { id: string; score: number }[] {
  const { dim, vectors, scales, ids } = index
  if (queryVec.length !== dim) return []
  const out: { id: string; score: number }[] = []
  const n = ids.length
  const inv127 = 1 / 127
  for (let row = 0; row < n; row++) {
    const id = ids[row]
    if (allowedIds && !allowedIds.has(id)) continue
    const offset = row * dim
    let dot = 0
    let normSq = 0
    const scale = scales[row]
    for (let j = 0; j < dim; j++) {
      const val = vectors[offset + j] * inv127 * scale
      dot += queryVec[j] * val
      normSq += val * val
    }
    const norm = Math.sqrt(normSq)
    const sim = norm > 1e-8 ? dot / norm : 0
    if (Number.isFinite(sim)) {
      out.push({ id, score: sim })
    }
  }
  out.sort((a, b) => b.score - a.score || a.id.localeCompare(b.id))
  return out
}

/** Weighted Reciprocal Rank Fusion aligned with `platform/helpers/semantic_retrieval.py`. */
export function reciprocalRankFusion(
  rankings: { id: string; score: number }[][],
  weights?: number[],
  k = 60,
): { id: string; score: number }[] {
  const wList = weights ?? rankings.map(() => 1.0)
  const fused = new Map<string, number>()
  for (let r = 0; r < rankings.length; r++) {
    const list = rankings[r]
    const w = wList[r] ?? 1.0
    for (let rank = 0; rank < list.length; rank++) {
      const item = list[rank]
      if (item.score <= 0) continue
      fused.set(item.id, (fused.get(item.id) ?? 0) + w / (k + rank + 1))
    }
  }
  return Array.from(fused.entries())
    .map(([id, score]) => ({ id, score }))
    .sort((a, b) => b.score - a.score || a.id.localeCompare(b.id))
}

function isLocalhostUrl(urlStr: string): boolean {
  try {
    const u = new URL(urlStr)
    return u.hostname === '127.0.0.1' || u.hostname === 'localhost'
  } catch {
    return false
  }
}

type FeatureExtractor = (
  text: string,
  opts: { pooling: string; normalize: boolean },
) => Promise<{ data: Float32Array }>

let browserPipelinePromise: Promise<FeatureExtractor> | null = null
let browserPipelineLoadMs = 0

const DEFAULT_TRANSFORMERS_CDN =
  'https://cdn.jsdelivr.net/npm/@huggingface/transformers@3.8.1'

async function getBrowserEncoder(): Promise<{
  fn: FeatureExtractor
  loadMs: number
}> {
  if (!browserPipelinePromise) {
    const t0 = performance.now()
    browserPipelinePromise = (async () => {
      const modUrl =
        (typeof import.meta !== 'undefined'
          ? (import.meta.env?.VITE_TRANSFORMERS_MODULE_URL as
              string | undefined)
          : undefined) || DEFAULT_TRANSFORMERS_CDN
      // Dynamic runtime ESM import keeps Cloudflare Workers static assets well under the 25 MiB limit
      // and adds 0 bytes to ordinary jobBricks navigation when semantic search is disabled.
      const mod = (await import(/* @vite-ignore */ modUrl)) as {
        pipeline: (
          task: string,
          model: string,
          opts?: { dtype?: string },
        ) => Promise<FeatureExtractor>
        env: { allowLocalModels: boolean }
      }
      mod.env.allowLocalModels = false
      const extractor = await mod.pipeline(
        'feature-extraction',
        BROWSER_ONNX_MODEL_ID,
        {
          dtype: 'q8',
        },
      )
      browserPipelineLoadMs = performance.now() - t0
      return extractor
    })()
  }
  const fn = await browserPipelinePromise
  return { fn, loadMs: browserPipelineLoadMs }
}

/** Generate a real 384-dim L2-normalized E5-small query embedding (zero mocking/regex fallback). */
export async function encodeQueryVector(
  rawQuery: string,
  options?: {
    signal?: AbortSignal
    timeoutMs?: number
    localEncoderUrl?: string
  },
): Promise<QueryEncodeResult> {
  const trimmed = (rawQuery || '').trim()
  if (!trimmed) return { ok: false, reason: 'empty_query', encodeMs: 0 }
  const t0 = performance.now()
  const timeoutMs = options?.timeoutMs ?? 15000

  // 1. Optional strictly-localhost encoder (never sends user queries to external hosts)
  const localUrl =
    options?.localEncoderUrl ??
    (typeof import.meta !== 'undefined'
      ? (import.meta.env?.VITE_QUERY_ENCODER_URL as string | undefined)
      : undefined)

  if (localUrl && isLocalhostUrl(localUrl)) {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), timeoutMs)
    const onAbort = () => controller.abort()
    options?.signal?.addEventListener('abort', onAbort, { once: true })
    try {
      const res = await fetch(localUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query: trimmed }),
        signal: controller.signal,
      })
      if (!res.ok) {
        return {
          ok: false,
          reason: `local_encoder_http_${res.status}`,
          encodeMs: performance.now() - t0,
        }
      }
      const data = (await res.json()) as {
        vector?: number[]
        model_id?: string
      }
      if (
        !Array.isArray(data.vector) ||
        data.vector.length !== EXPECTED_EMBEDDING_DIM
      ) {
        return {
          ok: false,
          reason: 'local_encoder_invalid_dim',
          encodeMs: performance.now() - t0,
        }
      }
      const vec = new Float32Array(data.vector)
      return {
        ok: true,
        vector: vec,
        encodeMs: performance.now() - t0,
        loadMs: 0,
        provider: 'local_encoder',
        modelId: data.model_id ?? EXPECTED_MODEL_ID,
      }
    } catch (err) {
      return {
        ok: false,
        reason: err instanceof Error ? err.message : 'local_encoder_error',
        encodeMs: performance.now() - t0,
      }
    } finally {
      clearTimeout(timer)
      options?.signal?.removeEventListener('abort', onAbort)
    }
  }

  // 2. Privacy-preserving browser ONNX Runtime Web WASM (`@huggingface/transformers`)
  try {
    if (options?.signal?.aborted) {
      return { ok: false, reason: 'aborted', encodeMs: performance.now() - t0 }
    }
    const work = (async () => {
      const { fn, loadMs } = await getBrowserEncoder()
      const tEnc = performance.now()
      const output = await fn(`query: ${trimmed}`, {
        pooling: 'mean',
        normalize: true,
      })
      const vec = new Float32Array(output.data)
      if (vec.length !== EXPECTED_EMBEDDING_DIM) {
        throw new Error(`Unexpected query vector dim ${vec.length}`)
      }
      return { vec, loadMs, encodeMs: performance.now() - tEnc }
    })()

    const result = await Promise.race([
      work,
      new Promise<never>((_, reject) =>
        setTimeout(
          () => reject(new Error('browser_encoder_timeout')),
          timeoutMs,
        ),
      ),
    ])

    if (options?.signal?.aborted) {
      return { ok: false, reason: 'aborted', encodeMs: performance.now() - t0 }
    }
    return {
      ok: true,
      vector: result.vec,
      encodeMs: result.encodeMs,
      loadMs: result.loadMs,
      provider: 'transformers_wasm',
      modelId: BROWSER_ONNX_MODEL_ID,
    }
  } catch (err) {
    return {
      ok: false,
      reason: err instanceof Error ? err.message : 'browser_encoder_failed',
      encodeMs: performance.now() - t0,
    }
  }
}

/** Combine BM25F lexical ranking with dense Int8 similarity via Reciprocal Rank Fusion. */
export function hybridRankRows(
  pool: Row[],
  rawQuery: string,
  queryVec: Float32Array | null,
  index: SemanticIndex | null,
  options?: {
    mode?: 'hybrid_rrf' | 'dense_only' | 'lexical_only'
    weights?: [number, number]
    denseTopK?: number
    queryEncodeMs?: number
    provider?: string
    fallbackReason?: string | null
  },
): { rows: Row[]; diagnostics: HybridDiagnostics } {
  const parsed = parseNaturalQuery(rawQuery)
  const eligible = parsed.excludeSupport
    ? pool.filter((r) => roleKeyOf(r) !== 'it_support')
    : pool
  const byId = new Map<string, Row>()
  for (const r of eligible) byId.set(r.ad.id, r)

  const lexScored = rankByBM25F(eligible, rawQuery).map((x) => ({
    id: x.row.ad.id,
    score: x.score,
  }))

  const mode = options?.mode ?? 'hybrid_rrf'
  if (mode === 'lexical_only' || !queryVec || !index) {
    const outRows = lexScored.map((x) => byId.get(x.id)!).filter(Boolean)
    return {
      rows: outRows,
      diagnostics: {
        mode: 'lexical_fallback',
        modelId: index?.manifest.model_id ?? 'none',
        modelRevision: index?.manifest.model_revision ?? 'none',
        provider: options?.provider ?? 'bm25f_only',
        queryEncodeMs: options?.queryEncodeMs ?? 0,
        similarityMs: 0,
        rrfMs: 0,
        lexicalCandidateCount: lexScored.length,
        denseCandidateCount: 0,
        fusedCandidateCount: outRows.length,
        lexicalOnlyPreserved: outRows.length,
        staleIndexIdsIgnored: 0,
        fallbackReason:
          options?.fallbackReason ??
          (index ? 'no_query_vector' : 'missing_index'),
        topLexicalIds: lexScored.slice(0, 10).map((x) => x.id),
        topDenseIds: [],
        topFusedIds: outRows.slice(0, 10).map((r) => r.ad.id),
      },
    }
  }

  const allowedIds = new Set(byId.keys())
  const staleIndexIdsIgnored = index.ids.filter(
    (id) => !allowedIds.has(id),
  ).length

  const tSim = performance.now()
  const denseAll = scoreDenseInt8(queryVec, index, allowedIds)
  const similarityMs = performance.now() - tSim
  const denseTopK = options?.denseTopK ?? 100
  const denseTop = denseAll.slice(0, denseTopK).filter((x) => x.score > 0)

  if (mode === 'dense_only') {
    const outRows = denseTop.map((x) => byId.get(x.id)!).filter(Boolean)
    return {
      rows: outRows,
      diagnostics: {
        mode: 'dense_only',
        modelId: index.manifest.model_id,
        modelRevision: index.manifest.model_revision,
        provider: options?.provider ?? 'unknown',
        queryEncodeMs: options?.queryEncodeMs ?? 0,
        similarityMs,
        rrfMs: 0,
        lexicalCandidateCount: lexScored.length,
        denseCandidateCount: denseTop.length,
        fusedCandidateCount: outRows.length,
        lexicalOnlyPreserved: 0,
        staleIndexIdsIgnored,
        fallbackReason: null,
        topLexicalIds: lexScored.slice(0, 10).map((x) => x.id),
        topDenseIds: denseTop.slice(0, 10).map((x) => x.id),
        topFusedIds: outRows.slice(0, 10).map((r) => r.ad.id),
      },
    }
  }

  const tRrf = performance.now()
  const fused = reciprocalRankFusion(
    [lexScored, denseTop],
    options?.weights ?? [1.0, 1.0],
    60,
  )
  const rrfMs = performance.now() - tRrf

  const outRows = fused.map((x) => byId.get(x.id)!).filter(Boolean)
  const lexicalOnlyPreserved = outRows.filter(
    (r) => !index.idToRow.has(r.ad.id),
  ).length

  return {
    rows: outRows,
    diagnostics: {
      mode: 'hybrid_rrf',
      modelId: index.manifest.model_id,
      modelRevision: index.manifest.model_revision,
      provider: options?.provider ?? 'unknown',
      queryEncodeMs: options?.queryEncodeMs ?? 0,
      similarityMs,
      rrfMs,
      lexicalCandidateCount: lexScored.length,
      denseCandidateCount: denseTop.length,
      fusedCandidateCount: outRows.length,
      lexicalOnlyPreserved,
      staleIndexIdsIgnored,
      fallbackReason: null,
      topLexicalIds: lexScored.slice(0, 10).map((x) => x.id),
      topDenseIds: denseTop.slice(0, 10).map((x) => x.id),
      topFusedIds: outRows.slice(0, 10).map((r) => r.ad.id),
    },
  }
}
