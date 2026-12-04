import { useEffect, useState } from 'react'
import { fetchJson, resolveDataUrl } from './dataSource'

/** A published file: null while loading, 'error' when it cannot be read. */
type Loaded<T> = T | 'error' | null

const pending = new Map<string, Promise<unknown>>()
const resolved = new Map<string, unknown>()
const pathUrls = new Map<string, string>()

function cached<T>(path: string | null | undefined): Loaded<T> {
  if (!path) return null
  const url = pathUrls.get(path)
  return url && resolved.has(url) ? (resolved.get(url) as T) : null
}

export function useJson<T>(path: string | null | undefined): Loaded<T> {
  const [state, setState] = useState<{
    path: string | null | undefined
    value: Loaded<T>
  }>(() => ({ path, value: cached<T>(path) }))

  useEffect(() => {
    if (!path) {
      setState({ path, value: null })
      return
    }
    const immediate = cached<T>(path)
    if (immediate !== null) {
      setState({ path, value: immediate })
      return
    }
    setState({ path, value: null })
    let live = true
    resolveDataUrl(path)
      .then((url) => {
        pathUrls.set(path, url)
        if (resolved.has(url)) return resolved.get(url) as T
        let request = pending.get(url) as Promise<T> | undefined
        if (!request) {
          request = fetchJson<T>(path).then(
            (value) => {
              resolved.set(url, value)
              pending.delete(url)
              return value
            },
            (error) => {
              pending.delete(url)
              throw error
            },
          )
          pending.set(url, request)
        }
        return request
      })
      .then(
        (value) => {
          if (live) setState({ path, value })
        },
        (error: Error) => {
          console.warn(error.message)
          if (live) setState({ path, value: 'error' })
        },
      )
    return () => {
      live = false
    }
  }, [path])

  return state.path === path ? state.value : cached<T>(path)
}

export const ok = <T,>(d: Loaded<T>): d is T => d != null && d !== 'error'

/** The value, or null while it loads or after it failed. */
export const loaded = <T,>(d: Loaded<T>): T | null => (ok(d) ? d : null)
