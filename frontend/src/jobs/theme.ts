/**
 * Scoped theme preference for Job Search (#jobs): defaults to dark mode (#101214)
 * with an accessible light-mode option persisted in localStorage.
 */
import { useEffect, useState } from 'react'

export type JsTheme = 'dark' | 'light'

const STORAGE_KEY = 'job-search-theme'
const EVENT_NAME = 'jsthemechange'

export function readJsTheme(): JsTheme {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw === 'light' || raw === 'dark') return raw
  } catch {
    // ignore storage errors
  }
  return 'dark'
}

export function setJsTheme(next: JsTheme): void {
  try {
    localStorage.setItem(STORAGE_KEY, next)
  } catch {
    // ignore storage errors
  }
  window.dispatchEvent(new CustomEvent(EVENT_NAME, { detail: next }))
}

export function useJsTheme(): [JsTheme, (next: JsTheme) => void] {
  const [theme, setTheme] = useState<JsTheme>(readJsTheme)
  useEffect(() => {
    const sync = () => setTheme(readJsTheme())
    window.addEventListener(EVENT_NAME, sync)
    window.addEventListener('storage', sync)
    return () => {
      window.removeEventListener(EVENT_NAME, sync)
      window.removeEventListener('storage', sync)
    }
  }, [])
  return [theme, setJsTheme]
}
