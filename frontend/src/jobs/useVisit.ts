/** The previous visit's cutoff for New jobs, kept in this browser only (newJobs.ts `nextVisit`). */
import { useCallback, useEffect, useState } from 'react'
import { nextVisit, VISIT_ENDS, type Cutoff, type Visit } from './newJobs'

const KEY = 'jobbricks-visit'

function write(visit: Visit) {
  try {
    localStorage.setItem(KEY, JSON.stringify(visit))
  } catch {
    /* Storage refused (private window): each load is then a first visit. */
  }
}

/** `built` is null until the data has loaded, so a failed load moves nothing. */
export function useVisit(built: string | null) {
  const [visit, setVisit] = useState<Visit | null>(null)
  useEffect(() => {
    if (!built) return
    let raw: string | null = null
    try {
      raw = localStorage.getItem(KEY)
    } catch {
      /* As above. */
    }
    // The cutoff found first stands for as long as the page is open.
    setVisit((v) => v ?? nextVisit(raw, built, Date.now()))
  }, [built])
  useEffect(() => {
    if (!visit) return
    write(visit)
    let hidden = 0
    let over = false
    const change = () => {
      const now = Date.now()
      if (document.visibilityState === 'visible')
        // Back after a long time with the old data still open: the next load is a new visit.
        over ||= hidden > 0 && now - hidden > VISIT_ENDS
      else {
        hidden = now
        if (!over) write({ ...visit, active: now })
      }
    }
    document.addEventListener('visibilitychange', change)
    return () => document.removeEventListener('visibilitychange', change)
  }, [visit])
  const review = useCallback(
    () =>
      setVisit((v) => v && { ...v, cutoff: { at: v.latest, reviewed: true } }),
    [],
  )
  return { cutoff: visit?.cutoff ?? (null as Cutoff | null), review }
}
