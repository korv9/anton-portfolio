/**
 * Vector search in the browser for the Workers AI demos (docs/products/allegora/workers-ai.md): a bge-m3 vector is
 * projected with the corpus's PCA, compared with every int8 passage vector, and, on the debate
 * map, placed among its nearest neighbours. No imports, so the unit tests run it in Node.
 */

export type Pca = {
  model: string
  dims_in: number
  dims: number
  mean: number[]
  /** dims rows of dims_in values. */
  components: number[][]
  /** int8 = round(clamp(v / scale, -127, 127)) per dimension. */
  scale: number[]
}

/** Centre, project and L2-normalise a full vector, as the corpus vectors were. */
export function project(vector: ArrayLike<number>, pca: Pca): Float32Array {
  const out = new Float32Array(pca.dims)
  const centred = Float32Array.from(pca.mean, (m, j) => vector[j] - m)
  for (let d = 0; d < pca.dims; d++) {
    const row = pca.components[d]
    let sum = 0
    for (let j = 0; j < centred.length; j++) sum += centred[j] * row[j]
    out[d] = sum
  }
  const norm = Math.hypot(...out) || 1
  for (let d = 0; d < out.length; d++) out[d] /= norm
  return out
}

type Hit = { index: number; score: number }

/** Brute-force cosine k nearest neighbours against row-major int8 vectors. */
export function knn(
  query: Float32Array,
  vectors: Int8Array,
  scale: number[],
  k: number,
): Hit[] {
  const dims = query.length
  const weights = Float32Array.from(query, (q, d) => q * scale[d])
  const hits: Hit[] = []
  for (let i = 0, n = vectors.length / dims; i < n; i++) {
    let score = 0
    for (let d = 0, at = i * dims; d < dims; d++)
      score += weights[d] * vectors[at + d]
    if (hits.length === k && score <= hits[k - 1].score) continue
    let at = hits.length === k ? k - 1 : hits.length
    while (at > 0 && hits[at - 1].score < score) {
      hits[at] = hits[at - 1]
      at--
    }
    hits[at] = { index: i, score }
  }
  return hits
}
