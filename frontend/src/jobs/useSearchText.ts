/** A search box that types freely and tells the address after a short pause. */
import { useEffect, useRef, useState } from 'react'

export function useSearchText(q: string, commit: (q: string) => void) {
  const [text, setText] = useState(q)
  // What this box last sent: only another value of `q` came from elsewhere and replaces the text.
  const sent = useRef(q)
  const latest = useRef(commit)
  latest.current = commit
  useEffect(() => {
    if (q === sent.current) return
    sent.current = q
    setText(q)
  }, [q])
  useEffect(() => {
    if (text.trim() === sent.current) return
    const wait = setTimeout(() => {
      sent.current = text.trim()
      latest.current(sent.current)
    }, 150)
    return () => clearTimeout(wait)
  }, [text])
  return [text, setText] as const
}
