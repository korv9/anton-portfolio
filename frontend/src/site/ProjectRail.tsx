import { useEffect, useState } from 'react'
import { l } from '../i18n'
import { type Route } from '../router'
import Signature from '../home/Signature'
import LanguageToggle from './LanguageToggle'
import './project-rail.css'

/** A rail entry. */
type Item = { href: string; en: string; sv: string }

/** The index on every project page: Overview, then the projects. */
const ITEMS: Item[] = [
  { href: '#jobs', en: 'Job search', sv: 'Jobbsök' },
  { href: '#fraga-lagen', en: 'Allegora', sv: 'Allegora' },
]

/** The index entry a route belongs to. */
function activeHref(route: Route) {
  const byPage: Partial<Record<Route['page'], string>> = {
    projects: '#projects',
    jobs: '#jobs',
    lawqa: '#fraga-lagen',
  }
  return byPage[route.page]
}

/**
 * The projects start: a floating signature that leads home and an index on the left quarter,
 * shaded darker towards the edge with a little grain, so no page is a dead end. On phones the
 * index waits as a faint tab on the left edge and slides out over the page.
 */
export default function ProjectRail({ route }: { route: Route }) {
  const active = activeHref(route)
  const [open, setOpen] = useState(false)
  useEffect(() => setOpen(false), [route.path])
  useEffect(() => {
    if (!open) return
    const close = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setOpen(false)
    }
    window.addEventListener('keydown', close)
    return () => window.removeEventListener('keydown', close)
  }, [open])
  const link = (item: Item, overview = false) => (
    <a
      key={item.href}
      href={item.href}
      className={`rail-link${overview ? ' rail-overview' : ''}`}
      aria-current={item.href === active ? 'page' : undefined}
    >
      {l(item.en, item.sv)}
    </a>
  )
  return (
    <>
      <div
        className={`rail-shade${open ? ' is-open' : ''}`}
        aria-hidden="true"
        onClick={() => setOpen(false)}
      />
      <button
        type="button"
        className="rail-toggle"
        aria-expanded={open}
        aria-controls="project-rail"
        onClick={() => setOpen(!open)}
      >
        {l('Index', 'Index')}
      </button>
      <a
        className="rail-signature"
        href="#start"
        aria-label={l('Anton Ernstsson, home', 'Anton Ernstsson, start')}
      >
        <Signature
          className="rail-signature-ink"
          gradientId="rail-signature-ink"
        />
      </a>
      <nav className="rail-tools" aria-label={l('Site', 'Webbplats')}>
        <a href="#om-mig">{l('About', 'Om mig')}</a>
        <a href="https://github.com/korv9" target="_blank" rel="noreferrer">
          GitHub ↗
        </a>
        <LanguageToggle />
      </nav>
      <nav
        id="project-rail"
        className={`project-rail${open ? ' is-open' : ''}`}
        aria-label={l('Projects', 'Projekt')}
      >
        {link({ href: '#projects', en: 'Overview', sv: 'Översikt' }, true)}
        <div className="rail-group">{ITEMS.map((item) => link(item))}</div>
      </nav>
    </>
  )
}
