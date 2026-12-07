/**
 * Hash routing for the whole site: the start page and its sections, the projects page
 * (#projects), jobBricks (#jobbricks) and Allegora (#fraga-lagen). A route is `#path` with optional query parameters, so a chosen view can be
 * shared as a link. Legacy routes (`#jobs`, `#lagboken`) redirect cleanly; any other address leads to the start page.
 */
import { useEffect, useState } from 'react'

export type Page = 'home' | 'projects' | 'jobbricks' | 'lawqa'

export type Route = {
  /** The full hash, e.g. `#jobbricks?skill=Databricks`. */
  hash: string
  /** The hash without its query, e.g. `#jobbricks`. */
  path: string
  params: URLSearchParams
  page: Page
}

const PAGES: Record<string, Page> = {
  '#start': 'home',
  '#kontakt': 'home',
  '#om-mig': 'home',
  '#erfarenhet': 'home',
  '#utbildning': 'home',
  '#projects': 'projects',
  '#jobbricks': 'jobbricks',
  '#fraga-lagen': 'lawqa',
}
const MOVED: Record<string, string> = {
  '#jobs': '#jobbricks',
  '#lagboken': '#fraga-lagen',
}

/** Where an address leads now, if it is not one of the site's own. */
function redirectOf(path: string): string | undefined {
  if (MOVED[path]) return MOVED[path]
  return path in PAGES ? undefined : '#start'
}

/** Allegora is a long read: it lands on its own sections. */
export function isLongRead(path: string) {
  return path === '#fraga-lagen'
}

export function parseHash(raw: string): Route {
  const hash = raw || '#start'
  const [rawPath, query = ''] = hash.split('?')
  const path = redirectOf(rawPath) ?? rawPath
  return { hash, path, params: new URLSearchParams(query), page: PAGES[path] }
}

/** The current route; follows hash changes and applies redirects in the address bar. */
export function useRoute(): Route {
  const [route, setRoute] = useState(() => parseHash(location.hash))
  useEffect(() => {
    const update = () => {
      const [rawPath, query] = window.location.hash.split('?')
      const target = window.location.hash ? redirectOf(rawPath) : undefined
      if (target || location.pathname !== '/') {
        // Replace, so the back button does not bounce through the old address.
        history.replaceState(
          null,
          '',
          '/' + (target ?? rawPath) + (query ? `?${query}` : ''),
        )
      }
      setRoute(parseHash(location.hash))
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
) {
  const query = params.toString()
  const next = query ? `${path}?${query}` : path
  if (window.location.hash === next) return
  if (push) history.pushState(null, '', next)
  else history.replaceState(null, '', next)
  window.dispatchEvent(new HashChangeEvent('hashchange'))
}
