import assert from 'node:assert/strict'
import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import test from 'node:test'
import type { Row } from '../../src/jobs/model.ts'
import { tokenizeQuery, rankByBM25F } from '../../src/jobs/bm25f.ts'
import {
  EXPECTED_EMBEDDING_DIM,
  EXPECTED_MODEL_ID,
  EXPECTED_SCHEMA_VERSION,
  hybridRankRows,
  parseAndValidateSemanticArtifact,
  reciprocalRankFusion,
  scoreDenseInt8,
} from '../../src/jobs/semantic.ts'

function makeRow(
  id: string,
  headline: string,
  features: string[] = [],
  occupation = 'Data Engineer',
  role = 'data_engineer',
): Row {
  return {
    ad: {
      id,
      headline,
      employer: 'Test AB',
      occupation,
      published: '2026-12-20',
      role,
    },
    features,
  } as unknown as Row
}

function makeInt8Artifact(ids: string[], unitVectors: Float32Array[]) {
  const n = ids.length
  const dim = EXPECTED_EMBEDDING_DIM
  const buf = new ArrayBuffer(n * dim + n * 4)
  const qView = new Int8Array(buf, 0, n * dim)
  const sView = new Float32Array(buf, n * dim, n)
  for (let i = 0; i < n; i++) {
    const v = unitVectors[i]
    let maxAbs = 0
    for (let j = 0; j < dim; j++) {
      const a = Math.abs(v[j])
      if (a > maxAbs) maxAbs = a
    }
    const scale = maxAbs < 1e-8 ? 1.0 : maxAbs
    sView[i] = scale
    for (let j = 0; j < dim; j++) {
      qView[i * dim + j] = Math.max(
        -127,
        Math.min(127, Math.round((v[j] / scale) * 127)),
      )
    }
  }
  const checksum = crypto
    .createHash('sha256')
    .update(Buffer.from(buf))
    .digest('hex')
  const manifest = {
    release_id: 'test-rel-1',
    catalog_version: 'test-cat-1',
    schema_version: EXPECTED_SCHEMA_VERSION,
    model_id: EXPECTED_MODEL_ID,
    model_revision: '614241f622f53c4eeff9890bdc4f31cfecc418b3',
    preprocessing_version: 'e5-passage-v1',
    embedding_dimensions: dim,
    quantization: 'int8',
    document_count: n,
    generated_at: '2026-12-28T00:00:00Z',
    checksum,
    vectors_file: 'search-vectors-int8.bin',
    ids_file: 'search-ids.json',
  }
  return { manifest, ids, buf }
}

function basisVector(index: number): Float32Array {
  const v = new Float32Array(EXPECTED_EMBEDDING_DIM)
  v[index] = 1.0
  return v
}

test('BM25F preserves short & punctuated tokens (C#, C++, .NET, R, C, Node.js, Next.js)', () => {
  const tokens = tokenizeQuery(
    'C# C++ .NET R C Node.js Next.js Power BI PySpark',
  )
  for (const expected of [
    'c#',
    'c++',
    '.net',
    'r',
    'c',
    'node.js',
    'next.js',
    'power',
    'bi',
    'pyspark',
  ]) {
    assert.ok(
      tokens.includes(expected),
      `Missing token ${expected} in ${JSON.stringify(tokens)}`,
    )
  }
})

test('BM25F shared fixture ranks expected top documents across Swedish & tech queries', () => {
  const fixturePath = path.resolve(
    'platform/tests/fixtures/bm25f_parity_fixture.json',
  )
  const fix = JSON.parse(fs.readFileSync(fixturePath, 'utf8')) as {
    documents: {
      id: string
      headline: string
      features: string[]
      occupation: string
      employer: string
      published: string
      role_key: string
    }[]
  }
  const rows = fix.documents.map((d) =>
    makeRow(d.id, d.headline, d.features, d.occupation, d.role_key),
  )
  assert.equal(rankByBM25F(rows, 'C# .NET Azure DevOps')[0]?.row.ad.id, 'doc-2')
  assert.equal(rankByBM25F(rows, 'Power BI R SQL')[0]?.row.ad.id, 'doc-4')
  assert.equal(rankByBM25F(rows, 'Node.js Next.js')[0]?.row.ad.id, 'doc-5')
  const noSupport = rankByBM25F(rows, 'Python inte IT support')
  assert.ok(noSupport.every((x) => x.row.ad.id !== 'doc-6'))
})

test('parseAndValidateSemanticArtifact accepts valid artifact and rejects corruption/mismatch', async () => {
  const { manifest, ids, buf } = makeInt8Artifact(
    ['a', 'b'],
    [basisVector(0), basisVector(1)],
  )
  const ok = await parseAndValidateSemanticArtifact(manifest, ids, buf)
  assert.equal(ok.ok, true)

  // Wrong dimension rejected
  const badDim = await parseAndValidateSemanticArtifact(
    { ...manifest, embedding_dimensions: 768 },
    ids,
    buf,
  )
  assert.equal(badDim.ok, false)

  // Corrupted binary checksum rejected
  const corruptBuf = buf.slice(0)
  new Uint8Array(corruptBuf)[0] ^= 0xff
  const badSha = await parseAndValidateSemanticArtifact(
    manifest,
    ids,
    corruptBuf,
  )
  assert.equal(badSha.ok, false)
})

test('hybridRankRows fuses BM25F + dense vectors via RRF, preserves lexical-only jobs and ignores stale IDs', async () => {
  const rows = [
    makeRow('job-dense-hit', 'Integration developer building ETL workflows', [
      'API',
      'SQL',
    ]),
    makeRow('job-lex-only', 'Automatiserad systemutvecklare', ['Python']),
    makeRow('job-other', 'Frontend Designer', ['CSS']),
  ]
  // Index has job-dense-hit + a stale removed job-expired, but NOT job-lex-only (simulating ATS lexical-only)
  const { manifest, ids, buf } = makeInt8Artifact(
    ['job-dense-hit', 'job-other', 'job-expired'],
    [basisVector(0), basisVector(1), basisVector(0)],
  )
  const parsed = await parseAndValidateSemanticArtifact(manifest, ids, buf)
  assert.equal(parsed.ok, true)
  if (!parsed.ok) return

  const qVec = basisVector(0)
  const dense = scoreDenseInt8(
    qVec,
    parsed.index,
    new Set(rows.map((r) => r.ad.id)),
  )
  assert.equal(dense[0]?.id, 'job-dense-hit')
  assert.ok(dense.every((x) => x.id !== 'job-expired'))

  const { rows: fused, diagnostics } = hybridRankRows(
    rows,
    'automatisera systemutvecklare',
    qVec,
    parsed.index,
  )
  assert.equal(diagnostics.mode, 'hybrid_rrf')
  assert.equal(diagnostics.staleIndexIdsIgnored, 1)
  assert.ok(fused.some((r) => r.ad.id === 'job-dense-hit'))
  assert.ok(fused.some((r) => r.ad.id === 'job-lex-only'))
  assert.ok(fused.every((r) => r.ad.id !== 'job-expired'))

  // Fallback when index is missing
  const fb = hybridRankRows(rows, 'systemutvecklare', qVec, null)
  assert.equal(fb.diagnostics.mode, 'lexical_fallback')
  assert.equal(fb.rows[0]?.ad.id, 'job-lex-only')
})

test('reciprocalRankFusion combines rankings deterministically', () => {
  const fused = reciprocalRankFusion(
    [
      [
        { id: 'a', score: 10 },
        { id: 'b', score: 5 },
      ],
      [
        { id: 'b', score: 0.9 },
        { id: 'c', score: 0.8 },
      ],
    ],
    [1.0, 1.0],
    60,
  )
  assert.equal(fused[0]?.id, 'b')
})
