import { useCallback } from 'react'
import { setHashParams, type Route } from '../router'

/**
 * A view's choices, kept in the address (`#jobs?tab=market&show=close`), so any view can be
 * shared or bookmarked. Values that equal the default are left out of the address.
 */
export function useViewParams<T extends Record<string, string>>(
  route: Route,
  defaults: T,
): [T, (changes: Partial<T>) => void] {
  const values = { ...defaults }
  for (const key of Object.keys(defaults) as (keyof T)[]) {
    const value = route.params.get(String(key))
    if (value != null) values[key] = value as T[keyof T]
  }
  const set = useCallback(
    (changes: Partial<T>) => {
      const next = new URLSearchParams(route.params)
      for (const [key, value] of Object.entries(changes)) {
        if (value == null || value === defaults[key]) next.delete(key)
        else next.set(key, String(value))
      }
      setHashParams(route.path, next)
    },
    // Defaults are literals per view; only the route changes between calls.
    [route.path, route.params.toString()],
  )
  return [values, set]
}
