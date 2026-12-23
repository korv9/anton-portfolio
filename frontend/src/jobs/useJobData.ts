/**
 * The board's data: the released files, the owner store's statuses, the reader's marks (this
 * device, with the owner store on top when it answers while preserving unsynced local edits), and
 * a retry.
 */
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  deleteReview,
  loadDelivered,
  loadPreferences,
  loadRecords,
  remainingText,
  savePreferences,
  syncReviews,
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

/** `signedIn` reloads account records from D1 (via Google session cookie or legacy owner token). */
export function useJobData(signedIn: boolean) {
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

  const ownerRef = useRef(signedIn)
  ownerRef.current = signedIn
  const recordsRef = useRef(records)
  recordsRef.current = records

  const queueRef = useRef<ReturnType<typeof createSyncQueue> | null>(null)
  if (!queueRef.current) {
    queueRef.current = createSyncQueue(
      async (id, value) => {
        if (!value) {
          await deleteReview(id)
          const nextReviews = { ...recordsRef.current.reviews }
          delete nextReviews[id]
          recordsRef.current = { ...recordsRef.current, reviews: nextReviews }
          setRecords((r) => {
            const copy = { ...r.reviews }
            delete copy[id]
            return { ...r, reviews: copy }
          })
          return
        }
        const body = {
          status: TO_STORE[value],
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
    loadRecords(signedIn).then(async (r) => {
      if (!live) return
      recordsRef.current = r
      setRecords(r)
      if (!r.available) {
        if (!signedIn) queueRef.current?.resetFailures()
        return
      }
      // On sign-in, batch-sync any local-only marks in localStorage that aren't in D1 yet.
      const local = readLocal()
      const pending = readPending()
      const toUpload = Object.entries(local)
        .filter(([id]) => !(id in r.reviews))
        .slice(0, 200)
        .map(([job_id, markVal]) => ({
          job_id,
          status: TO_STORE[markVal],
          note: '',
        }))
      let authoritativeReviews = r.reviews
      if (toUpload.length > 0) {
        try {
          const synced = await syncReviews(toUpload)
          if (!live) return
          if (synced?.reviews) {
            authoritativeReviews = synced.reviews
            const nextRec = { ...r, reviews: authoritativeReviews }
            recordsRef.current = nextRec
            setRecords(nextRec)
          }
        } catch {
          setUnsynced(true)
        }
      }
      const merged = merge(local, authoritativeReviews, pending)
      for (const id of new Set([...Object.keys(local), ...Object.keys(merged)]))
        writeLocal(id, merged[id])
      setMine(merged)
      void queueRef.current?.flushAll()
    })
    return () => {
      live = false
    }
  }, [attempt, signedIn])

  useEffect(() => {
    let live = true
    if (!signedIn) {
      setPrefsSynced(false)
      return
    }
    loadPreferences(signedIn).then(({ preferences, available }) => {
      if (!live || !available) return
      setPrefsSynced(true)
      if (preferences) {
        // The account does not store what this device did with Quick Setup.
        const next = { ...preferences, setup: readLocalPreferences().setup }
        writeLocalPreferences(next)
        setPrefs(next)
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
  }, [attempt, signedIn])

  const retry = useCallback(() => setAttempt((n) => n + 1), [])

  /** Updates visitor preferences locally and syncs to /api/jobs/preferences when signed in. */
  const updatePrefs = useCallback((next: UserPreferences) => {
    const clean = normalizePreferences(next)
    const synced = (p: UserPreferences) => JSON.stringify({ ...p, setup: '' })
    const changed = synced(clean) !== synced(readLocalPreferences())
    writeLocalPreferences(clean)
    setPrefs(clean)
    // `setup` is this device's own, and folding it must not replace choices still on their way here.
    if (ownerRef.current && changed) {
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
