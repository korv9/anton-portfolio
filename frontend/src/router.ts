/**
 * Hash routing for the whole site: the start page and its sections, the projects page
 * (#projects) and jobBricks (#jobbricks). A route is `#path` with optional query parameters, so a chosen view can be
 * shared as a link. The legacy `#jobs` route redirects cleanly; any other address leads to the start page.
 */
import { useEffect, useRef, useState } from 'react'

export type Page = 'home' | 'projects' | 'jobbricks' | 'platform' | 'htr-tables'

export type NavState = {
  /** Monotonic depth inside the SPA session (0 on initial load / direct URL / refresh). */
  navIdx?: number
  /** Contextual Back label for the destination view pushed onto history. */
  returnLabel?: string
}

export type Route = {
  /** The full hash, e.g. `#jobbricks?skill=Databricks`. */
  hash: string
  /** The hash without its query, e.g. `#jobbricks`. */
  path: string
  params: URLSearchParams
  page: Page
}

const PAGES: Record<string, Page> = {
  '#platform': 'platform',
  '#start': 'home',
  '#kontakt': 'home',
  '#om-mig': 'home',
  '#erfarenhet': 'home',
  '#utbildning': 'home',
  '#projects': 'projects',
  '#jobbricks': 'jobbricks',
  '#htr-tables': 'htr-tables',
}
const MOVED: Record<string, string> = {
  '#jobs': '#jobbricks',
}

/** Where an address leads now, if it is not one of the site's own. */
function redirectOf(path: string): string | undefined {
  if (MOVED[path]) return MOVED[path]
  return path in PAGES ? undefined : '#start'
}

export function parseHash(raw: string): Route {
  const hash = raw || '#start'
  const [rawPath, query = ''] = hash.split('?')
  const path = redirectOf(rawPath) ?? rawPath
  if (
    path === '#jobbricks' &&
    ['architecture', 'market'].includes(
      new URLSearchParams(query).get('tab') ?? '',
    )
  )
    return parseHash('#platform?view=lineage')
  return { hash, path, params: new URLSearchParams(query), page: PAGES[path] }
}

function readNavState(): NavState {
  const st = history.state
  return st && typeof st === 'object' ? (st as NavState) : {}
}

/** True when at least one in-app pushState transition precedes the current entry. */
export function hasInternalHistory(): boolean {
  return (readNavState().navIdx ?? 0) > 0
}

/** Optional contextual Back label stored on the current history entry. */
export function returnLabelOf(): string | undefined {
  const lbl = readNavState().returnLabel
  return typeof lbl === 'string' && lbl.length > 0 ? lbl : undefined
}

/**
 * Step back in browser history when we have an internal history entry, otherwise invoke
 * an explicit in-app fallback (so direct links and refreshed tabs never eject the user).
 */
export function goBackOrFallback(fallback: () => void) {
  if (hasInternalHistory()) history.back()
  else fallback()
}

/** The current route; follows hash changes and applies redirects in the address bar. */
export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(location.hash))
  const lastHash = useRef(location.hash)
  useEffect(() => {
    const update = () => {
      const [rawPath, query] = window.location.hash.split('?')
      const target = window.location.hash ? redirectOf(rawPath) : undefined
      if (target || location.pathname !== '/') {
        // Replace, preserving existing history.state so navIdx/returnLabel survive.
        history.replaceState(
          history.state,
          '',
          '/' + (target ?? rawPath) + (query ? `?${query}` : ''),
        )
      }
      if (window.location.hash === lastHash.current) return
      lastHash.current = window.location.hash
      setRoute(parseHash(window.location.hash))
    }
    update()
    window.addEventListener('hashchange', update)
    window.addEventListener('popstate', update)
    return () => {
      window.removeEventListener('hashchange', update)
      window.removeEventListener('popstate', update)
    }
  }, [])
  return route
}

/**
 * Replace the query of the current hash without adding a history entry per filter change, or
 * with `push` add one, so back and forward step through chosen views.
 */
export function setHashParams(
  path: string,
  params: URLSearchParams,
  push = false,
  meta?: { returnLabel?: string },
) {
  const query = params.toString()
  const next = query ? `${path}?${query}` : path
  if (window.location.hash === next) return
  const cur = readNavState()
  if (push) {
    const nextState: NavState = {
      navIdx: (cur.navIdx ?? 0) + 1,
      ...(meta?.returnLabel ? { returnLabel: meta.returnLabel } : {}),
    }
    history.pushState(nextState, '', next)
  } else {
    history.replaceState(history.state, '', next)
  }
  window.dispatchEvent(new HashChangeEvent('hashchange'))
}
