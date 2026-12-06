/**
 * The board's data: the released files, the owner store's statuses, the reader's marks (this
 * device, with the owner store on top when it answers while preserving unsynced local edits), and
 * a retry.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  loadDelivered,
  loadPreferences,
  loadRecords,
  remainingText,
  savePreferences,
  TO_STORE,
  write,
  type Delivered,
  type Mine,
  type Records,
} from './data'
import {
  normalizePreferences,
  readLocalPreferences,
  writeLocalPreferences,
  type UserPreferences,
} from './preferences'
import {
  createSyncQueue,
  merge,
  readLocal,
  readPending,
  writeLocal,
} from './mine'

/** `owner` reloads the owner store's statuses, which only the token reads. */
export function useJobData(owner: boolean) {
  const [data, setData] = useState<Delivered | null>(null)
  const [records, setRecords] = useState<Records>({
    reviews: {},
    available: false,
  })
  const [mine, setMine] = useState<Record<string, Mine>>(readLocal)
  const [prefs, setPrefs] = useState<UserPreferences>(readLocalPreferences)
  const [prefsSynced, setPrefsSynced] = useState(false)
  // Set when the owner store refused a change that this device kept.
  const [unsynced, setUnsynced] = useState(false)
  const [failed, setFailed] = useState('')
  const [attempt, setAttempt] = useState(0)

  const ownerRef = useRef(owner)
  ownerRef.current = owner
  const recordsRef = useRef(records)
  recordsRef.current = records

  const queueRef = useRef<ReturnType<typeof createSyncQueue> | null>(null)
  if (!queueRef.current) {
    queueRef.current = createSyncQueue(
      async (id, value) => {
        const body = {
          status: value ? TO_STORE[value] : 'new',
          note: recordsRef.current.reviews[id]?.note ?? '',
        }
        await write(`reviews/${id}`, 'PUT', JSON.stringify(body))
        const nextReviews = { ...recordsRef.current.reviews, [id]: body }
        recordsRef.current = { ...recordsRef.current, reviews: nextReviews }
        setRecords((r) => ({
          ...r,
          reviews: { ...r.reviews, [id]: body },
        }))
      },
      ({ unsynced: u }) => setUnsynced(u),
    )
  }

  useEffect(() => {
    let live = true
    setFailed('')
    loadDelivered().then(
      (d) => live && setData(d),
      (e) => live && setFailed(String(e?.message ?? e)),
    )
    return () => {
      live = false
    }
  }, [attempt])

  useEffect(() => {
    let live = true
    loadRecords().then((r) => {
      if (!live) return
      recordsRef.current = r
      setRecords(r)
      if (!r.available) {
        if (!owner) queueRef.current?.resetFailures()
        return
      }
      // The owner store wins for synced items; unsynced local edits in pending are kept and flushed.
      const local = readLocal()
      const pending = readPending()
      const merged = merge(local, r.reviews, pending)
      for (const id of new Set([...Object.keys(local), ...Object.keys(merged)]))
        writeLocal(id, merged[id])
      setMine(merged)
      void queueRef.current?.flushAll()
    })
    return () => {
      live = false
    }
  }, [attempt, owner])

  useEffect(() => {
    let live = true
    if (!owner) {
      setPrefsSynced(false)
      return
    }
    loadPreferences().then(({ preferences, available }) => {
      if (!live || !available) return
      setPrefsSynced(true)
      if (preferences) {
        writeLocalPreferences(preferences)
        setPrefs(preferences)
      } else {
        // First sign-in with local preferences: push them up to the account store.
        const local = readLocalPreferences()
        if (local.stack.length || local.place || local.level || local.role) {
          void savePreferences(local).catch(() => setUnsynced(true))
        }
      }
    })
    return () => {
      live = false
    }
  }, [attempt, owner])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  /** Updates visitor preferences locally and syncs to /api/jobs/preferences when signed in. */
  const updatePrefs = useCallback((next: UserPreferences) => {
    const clean = normalizePreferences(next)
    writeLocalPreferences(clean)
    setPrefs(clean)
    if (ownerRef.current) {
      void savePreferences(clean).catch(() => setUnsynced(true))
    }
  }, [])

  /** Sets or clears a mark on this device, and in the owner store sequentially per ad ID. */
  function mark(id: string, value: Mine | undefined) {
    writeLocal(id, value)
    setMine((m) => {
      const next = { ...m }
      if (value) next[id] = value
      else delete next[id]
      return next
    })
    if (recordsRef.current.available) {
      void queueRef.current?.enqueue(id, value)
    } else if (ownerRef.current) {
      queueRef.current?.record(id, value)
    }
  }

  return {
    data,
    records,
    mine,
    mark,
    prefs,
    updatePrefs,
    prefsSynced,
    unsynced,
    failed,
    retry,
  }
}

/**
 * An ad's full text from texts-remaining.json, fetched only once
 * `load` is true (the ad was opened, not just shown first on a wide screen).
 */
export function useAdText(id: string, load: boolean) {
  const [state, setState] = useState<{
    id: string
    text?: string
    failed?: boolean
  }>({ id })
  useEffect(() => {
    if (!load) return
    let live = true
    remainingText(id).then(
      (text) => live && setState({ id, text, failed: !text }),
      () => live && setState({ id, failed: true }),
    )
    return () => {
      live = false
    }
  }, [id, load])
  const mine = state.id === id ? state : { id }
  return {
    text: mine.text,
    loading: load && !mine.text && !mine.failed,
    failed: Boolean(mine.failed),
  }
}
