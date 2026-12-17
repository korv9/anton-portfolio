/** Fixed private objects produced by helpers/observability/owner.py. No caller-supplied paths. */
import { resolveActor, type AuthEnv } from './auth.ts'
import { reply } from './jobs.ts'

export type PrivateBucket = {
  get(key: string): Promise<{ size: number; json(): Promise<unknown> } | null>
}

type Artifact = {
  schema: number
  run: string
  at: string
  generated_at?: string
  rows?: Record<string, Record<string, unknown>>
  checkpoints?: string[][]
  cooldowns?: string[][]
  examples?: [string, string, number][]
  neuron_cap?: number
}

// Keep only the expected scalar cells. Never relay arbitrary fields, even from this private source.
function cells(value: unknown, width: number, limit: number) {
  if (!Array.isArray(value)) return []
  return value
    .slice(0, limit)
    .filter(
      (row) =>
        Array.isArray(row) &&
        row.length === width &&
        row.every(
          (v) =>
            Number.isSafeInteger(v) ||
            (typeof v === 'string' && /^[\w+:.-]{1,90}$/.test(v)),
        ),
    )
}

async function read(bucket: PrivateBucket, name: string) {
  const obj = await bucket.get(`control/v1/${name}.json`)
  if (!obj) return null
  if (!(obj.size > 0 && obj.size <= 4_000_000)) throw new Error('Size')
  const data = (await obj.json()) as Artifact
  if (
    data.schema !== 1 ||
    typeof data.run !== 'string' ||
    !/^\d+$/.test(data.run) ||
    typeof data.at !== 'string' ||
    !Number.isFinite(Date.parse(data.at))
  )
    throw new Error('Schema')
  return data
}

export async function diagnostics(
  request: Request,
  env: AuthEnv & { PLATFORM_DIAGNOSTICS?: PrivateBucket },
) {
  if (request.method !== 'GET') return reply({ error: 'GET only' }, 405)
  const site = request.headers.get('Sec-Fetch-Site')
  if (site && site !== 'same-origin') return reply({ error: 'forbidden' }, 403)
  const query = new URL(request.url).searchParams
  const id = query.get('id')
  if (query.size && (query.size !== 1 || !id || !/^\d{1,32}$/.test(id)))
    return reply({ error: 'unsupported request' }, 400)
  try {
    const actor = await resolveActor(request, env)
    if (actor?.kind !== 'session')
      return reply({ error: 'session required' }, 401)
    const owner = env.OWNER_USER_ID?.trim()
    if (
      !owner ||
      !/^google:[A-Za-z0-9_-]+$/.test(owner) ||
      actor.userId !== owner
    )
      return reply({ error: 'forbidden' }, 403)
    const bucket = env.PLATFORM_DIAGNOSTICS
    if (!bucket) return reply({ error: 'unavailable' }, 503)
    if (id) {
      const data = await read(bucket, 'records')
      const row = data?.rows?.[id]
      if (!data || !row) return reply({ error: 'no record' }, 404)
      if (
        typeof data.generated_at !== 'string' ||
        !Number.isFinite(Date.parse(data.generated_at))
      )
        return reply({ error: 'unavailable' }, 503)
      return reply({
        generated_at: data.generated_at,
        run: data.run,
        contacts_removed: Number.isSafeInteger(row.contacts_removed)
          ? row.contacts_removed
          : null,
        required: Number.isSafeInteger(row.required) ? row.required : null,
        preferred: Number.isSafeInteger(row.preferred) ? row.preferred : null,
        level:
          typeof row.level === 'string' &&
          /^(graduate|junior|mid|senior|unclear)$/.test(row.level)
            ? row.level
            : null,
        model:
          typeof row.model === 'string' &&
          /^@cf\/[a-z0-9./_-]{1,80}$/.test(row.model)
            ? row.model
            : null,
        events: cells(row.events, 2, 5),
      })
    }
    const reports = []
    for (const subject of ['job_assistant', 'job_enrichment']) {
      const data = await read(bucket, subject)
      if (data)
        reports.push({
          subject,
          run: data.run,
          at: data.at,
          checkpoints: cells(data.checkpoints, 4, 50),
          cooldowns: cells(data.cooldowns, 2, 20),
          examples: cells(data.examples, 3, 20),
          neuron_cap: Number.isFinite(data.neuron_cap) ? data.neuron_cap : null,
        })
    }
    return reply({ reports })
  } catch {
    return reply({ error: 'unavailable' }, 503)
  }
}
