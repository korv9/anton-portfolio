/**
 * The reader's marks (saved, applied, closed), one localStorage key per ad, so they survive
 * sessions on this device for anyone. With the owner token and a working owner store, the store's
 * statuses are read on load and win — except for local changes still pending sync — and each
 * change is written sequentially per ad ID (docs/products/jobs/job-assistant.md).
 */
import { FROM_STORE, MINE, type Mine, type Review } from './model.ts'

const PREFIX = 'job-assistant-status:'
const PENDING_KEY = 'job-assistant-pending'

let memoryPending: Record<string, Mine | null> = {}

function savePending(map: Record<string, Mine | null>) {
  memoryPending = { ...map }
  try {
    if (Object.keys(map).length)
      localStorage.setItem(PENDING_KEY, JSON.stringify(map))
    else localStorage.removeItem(PENDING_KEY)
  } catch {
    /* storage blocked: memoryPending holds it for this page */
  }
}

/** Pending local mark changes not yet confirmed by the owner store (`null` means cleared). */
export function readPending(): Record<string, Mine | null> {
  try {
    const raw = localStorage.getItem(PENDING_KEY)
    if (!raw) return {}
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed))
      return {}
    const out: Record<string, Mine | null> = {}
    for (const [k, v] of Object.entries(parsed)) {
      if (v === null || MINE.includes(v as Mine)) out[k] = v as Mine | null
    }
    memoryPending = out
    return out
  } catch {
    return { ...memoryPending }
  }
}

export function setPending(id: string, mark: Mine | undefined) {
  const next = readPending()
  next[id] = mark ?? null
  savePending(next)
}

export function clearPending(id: string) {
  const next = readPending()
  if (!(id in next)) return
  delete next[id]
  savePending(next)
}

/** Every mark kept on this device; empty where storage is blocked. */
export function readLocal(): Record<string, Mine> {
  const out: Record<string, Mine> = {}
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i)
      if (!key?.startsWith(PREFIX)) continue
      const v = localStorage.getItem(key) as Mine
      if (MINE.includes(v)) out[key.slice(PREFIX.length)] = v
    }
  } catch {
    /* storage blocked: marks last for this page only */
  }
  return out
}

/** Keeps one mark on this device, or removes it. */
export function writeLocal(id: string, mark: Mine | undefined) {
  try {
    if (mark) localStorage.setItem(PREFIX + id, mark)
    else localStorage.removeItem(PREFIX + id)
  } catch {
    /* storage blocked */
  }
}

/**
 * The device's marks with the owner store's on top: an ad the store has wins, except for local
 * changes still pending sync (`pending`) so unsynced edits survive reloads and retries.
 */
export function merge(
  local: Record<string, Mine>,
  stored: Record<string, Review>,
  pending: Record<string, Mine | null> = {},
): Record<string, Mine> {
  const out = { ...local }
  for (const [id, r] of Object.entries(stored)) {
    const mark = FROM_STORE[r.status]
    if (mark) out[id] = mark
    else delete out[id]
  }
  for (const [id, mark] of Object.entries(pending)) {
    if (mark) out[id] = mark
    else delete out[id]
  }
  return out
}

export type SyncStore = {
  read: () => Record<string, Mine | null>
  set: (id: string, mark: Mine | undefined) => void
  clear: (id: string) => void
}

export const pendingStore: SyncStore = {
  read: readPending,
  set: setPending,
  clear: clearPending,
}

/**
 * Serializes writes per ad ID and retains unsynced edits until confirmed by the owner store.
 * Rapid changes to the same ad coalesce after the active write finishes so older requests never
 * overwrite newer edits.
 */
export function createSyncQueue(
  put: (id: string, mark: Mine | undefined) => Promise<void>,
  onChange: (state: { unsynced: boolean }) => void,
  store: SyncStore = pendingStore,
) {
  const inFlight = new Set<string>()
  const failed = new Set<string>()

  const notify = () => {
    onChange({ unsynced: failed.size > 0 })
  }

  async function flushOne(id: string): Promise<void> {
    if (inFlight.has(id)) return
    inFlight.add(id)
    try {
      while (true) {
        const pending = store.read()
        if (!(id in pending)) break
        const desired = pending[id] ?? undefined
        try {
          await put(id, desired)
        } catch {
          failed.add(id)
          return
        }
        failed.delete(id)
        if ((store.read()[id] ?? undefined) === desired) {
          store.clear(id)
          break
        }
      }
    } finally {
      inFlight.delete(id)
      notify()
    }
  }

  return {
    enqueue(id: string, mark: Mine | undefined) {
      store.set(id, mark)
      return flushOne(id)
    },
    record(id: string, mark: Mine | undefined) {
      store.set(id, mark)
    },
    flushAll() {
      const ids = Object.keys(store.read())
      return Promise.all(ids.map((id) => flushOne(id)))
    },
    resetFailures() {
      failed.clear()
      notify()
    },
  }
}
