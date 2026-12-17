import { useEffect, useRef, useState } from 'react'
import { l } from '../i18n'
import { profile } from '../content'
import { setHashParams, type Route } from '../router'
import Signature from '../home/Signature'
import { CvButton } from './CvViewer'
import LanguageToggle from './LanguageToggle'
import { useJsTheme } from '../jobs/theme'
import './header.css'

type JobsTab =
  'overview' | 'map' | 'employers' | 'upcoming' | 'architecture' | 'profile'

const JOBS_VIEWS: [JobsTab, [string, string]][] = [
  ['overview', ['Overview', 'Översikt']],
  ['map', ['Map', 'Karta']],
  ['employers', ['Employers', 'Arbetsgivare']],
  ['upcoming', ['Upcoming', 'Kommande']],
  ['architecture', ['Data Platform', 'Data Platform']],
  ['profile', ['Profile', 'Profil']],
]

function activeJobsTab(params: URLSearchParams): JobsTab {
  const tabParam = params.get('tab')
  const hasDirectAdsIntent =
    params.has('ad') ||
    params.has('q') ||
    params.has('role') ||
    params.has('place') ||
    params.has('skill') ||
    params.has('list') ||
    params.has('work') ||
    params.has('level') ||
    params.has('hire') ||
    params.has('org')
  if (tabParam === 'overview') return 'overview'
  if (tabParam === 'employers') return 'employers'
  if (tabParam === 'upcoming') return 'upcoming'
  if (tabParam === 'architecture' || tabParam === 'market')
    return 'architecture'
  if (tabParam === 'profile' || tabParam === 'about') return 'profile'
  if (
    tabParam === 'map' ||
    params.get('view') === 'map' ||
    tabParam === 'ads' ||
    hasDirectAdsIntent
  )
    return 'map'
  return 'overview'
}

/** Sypher-style standalone header: brand on left, centered view tabs on #jobbricks, site links on right. */
export default function SiteHeader({ route }: { route: Route }) {
  const header = useRef<HTMLElement>(null)
  useEffect(() => {
    const element = header.current
    if (!element) return
    const update = () =>
      document.documentElement.style.setProperty(
        '--header-h',
        `${element.getBoundingClientRect().height}px`,
      )
    const observer = new ResizeObserver(update)
    observer.observe(element)
    update()
    return () => {
      observer.disconnect()
      document.documentElement.style.removeProperty('--header-h')
    }
  }, [])

  const [jsTheme, setJsTheme] = useJsTheme()
  const [menuOpen, setMenuOpen] = useState(false)
  const product =
    route.page === 'jobbricks'
      ? 'jobBricks'
      : route.page === 'platform'
        ? 'Data Platform'
        : l('Projects', 'Projekt')

  useEffect(() => {
    setMenuOpen(false)
  }, [route.hash])

  const currentTab =
    route.page === 'jobbricks' ? activeJobsTab(route.params) : null

  const goJobsTab = (t: JobsTab) => {
    if (t === 'architecture') {
      location.hash = '#platform'
      return
    }
    const p = new URLSearchParams(route.params)
    if (t === 'map') {
      p.set('tab', 'ads')
      p.set('view', 'map')
    } else {
      p.set('tab', t)
      p.delete('view')
      p.delete('focus')
    }
    p.delete('ad')
    if (t !== 'employers') p.delete('org')
    if (t !== 'upcoming') p.delete('days')
    if (t !== 'profile') p.delete('owner')
    setHashParams(route.path, p, true)
  }

  return (
    <header ref={header} className="site-header">
      <div className="site-brand">
        {route.page === 'jobbricks' ? (
          <a
            className="site-jobbricks"
            href="#jobbricks"
            aria-label="jobBricks"
            onClick={(e) => {
              e.preventDefault()
              goJobsTab('overview')
            }}
          >
            <svg
              className="site-bricks-icon"
              viewBox="0 0 80 40"
              width="48"
              height="24"
              fill="none"
              aria-hidden="true"
            >
              <g stroke="currentColor" strokeWidth="2.6" strokeLinecap="round">
                <line x1="2" y1="2" x2="78" y2="2" />
                <line x1="2" y1="14" x2="78" y2="14" />
                <line x1="2" y1="26" x2="78" y2="26" />
                <line x1="2" y1="38" x2="78" y2="38" />
                <line x1="12" y1="2" x2="12" y2="14" />
                <line x1="32" y1="2" x2="32" y2="14" />
                <line x1="52" y1="2" x2="52" y2="14" />
                <line x1="22" y1="14" x2="22" y2="26" />
                <line x1="42" y1="14" x2="42" y2="26" />
                <line x1="62" y1="14" x2="62" y2="26" />
                <line x1="12" y1="26" x2="12" y2="38" />
                <line x1="32" y1="26" x2="32" y2="38" />
                <line x1="52" y1="26" x2="52" y2="38" />
              </g>
            </svg>
            <h1 className="site-product">{product}</h1>
          </a>
        ) : (
          <>
            <a
              className="site-identity"
              href="#start"
              aria-label={l('Anton Ernstsson, home', 'Anton Ernstsson, start')}
            >
              <Signature
                className="site-signature"
                gradientId="site-signature-ink"
              />
            </a>
            <span className="site-product">{product}</span>
          </>
        )}
      </div>

      {route.page === 'jobbricks' && (
        <nav className="site-tabs" aria-label={l('Views', 'Vyer')}>
          {JOBS_VIEWS.map(([t, label]) => (
            <button
              key={t || 'ads'}
              type="button"
              className="site-tab"
              aria-pressed={currentTab === t}
              onClick={() => goJobsTab(t)}
            >
              {l(...label)}
            </button>
          ))}
        </nav>
      )}

      <button
        type="button"
        className="site-menu-toggle"
        aria-expanded={menuOpen}
        aria-label={
          menuOpen ? l('Close menu', 'Stäng meny') : l('Menu', 'Meny')
        }
        onClick={() => setMenuOpen((v) => !v)}
      >
        {menuOpen ? '×' : l('Menu', 'Meny')}
      </button>

      <nav
        className={`site-navigation${menuOpen ? ' is-open' : ''}`}
        aria-label={l('Main navigation', 'Huvudnavigation')}
      >
        {route.page !== 'jobbricks' && <a href="#jobbricks">jobBricks</a>}
        {route.page === 'platform' && (
          <a href="#jobbricks?tab=profile">{l('Profile', 'Profil')}</a>
        )}
        <a href="#om-mig">{l('About me', 'Om mig')}</a>
        {profile.cv && <CvButton label="CV" />}
        <a href="https://github.com/korv9" target="_blank" rel="noreferrer">
          GitHub ↗
        </a>
        {(route.page === 'jobbricks' || route.page === 'platform') && (
          <button
            type="button"
            className="site-theme-toggle"
            aria-label={
              jsTheme === 'dark'
                ? l('Switch to light mode', 'Byt till ljust läge')
                : l('Switch to dark mode', 'Byt till mörkt läge')
            }
            aria-pressed={jsTheme === 'light'}
            onClick={() => setJsTheme(jsTheme === 'dark' ? 'light' : 'dark')}
          >
            {jsTheme === 'dark' ? l('Light', 'Ljust') : l('Dark', 'Mörkt')}
          </button>
        )}
        <LanguageToggle />
      </nav>
    </header>
  )
}
