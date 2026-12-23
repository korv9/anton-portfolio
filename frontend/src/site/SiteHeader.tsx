import { useEffect, useRef } from 'react'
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

function BricksIcon() {
  return (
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
  )
}

/**
 * Brand on the left, view tabs and site links on wide screens. Below 960 px, where the brick map also
 * becomes touch cards, one row: brand, About me and a Menu dialog that holds every destination.
 */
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
  const menu = useRef<HTMLDialogElement>(null)
  const product =
    route.page === 'jobbricks'
      ? 'jobBricks'
      : route.page === 'platform'
        ? 'Data Platform'
        : l('Projects', 'Projekt')

  // The browser traps focus, handles Escape and returns focus to the Menu button on close.
  const closeMenu = () => menu.current?.close()
  useEffect(closeMenu, [route.hash])
  useEffect(() => {
    const wide = matchMedia('(min-width: 960px)')
    wide.addEventListener('change', closeMenu)
    return () => wide.removeEventListener('change', closeMenu)
  }, [])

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
    if (t !== 'employers') {
      p.delete('org')
      p.delete('section')
    }
    if (t !== 'upcoming') {
      p.delete('days')
      p.delete('uview')
      p.delete('item')
    }
    if (t !== 'profile') p.delete('owner')
    setHashParams(route.path, p, true)
  }

  const themed = route.page === 'jobbricks' || route.page === 'platform'
  const themeToggle = themed && (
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
  )
  const current = route.page === 'platform' ? 'architecture' : currentTab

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
            <BricksIcon />
            <h1 className="site-product">{product}</h1>
          </a>
        ) : (
          <>
            {route.page === 'platform' && (
              <a
                className="site-jobbricks site-compact-brand"
                href="#jobbricks"
              >
                <BricksIcon />
                <span className="site-product">jobBricks</span>
              </a>
            )}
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

      <div className="site-compact">
        <a href="#om-mig">{l('About me', 'Om mig')}</a>
        <button
          type="button"
          className="site-menu-toggle"
          aria-haspopup="dialog"
          onClick={(e) => {
            // Safari does not focus a tapped button, and the dialog returns focus to what had it.
            e.currentTarget.focus()
            menu.current?.showModal()
          }}
        >
          {l('Menu', 'Meny')}
        </button>
      </div>
      <dialog
        ref={menu}
        className="site-menu"
        aria-label={l('Menu', 'Meny')}
        // The panel fills the dialog box, so a click on the dialog itself is on its backdrop.
        onClick={(e) => e.target === e.currentTarget && closeMenu()}
      >
        <div className="site-menu-panel">
          <button type="button" className="site-menu-close" onClick={closeMenu}>
            {l('Close', 'Stäng')}
          </button>
          <nav aria-label={l('Destinations', 'Sidor')}>
            {JOBS_VIEWS.map(([t, label]) => (
              <a
                key={t}
                href={
                  t === 'architecture'
                    ? '#platform'
                    : `#jobbricks?tab=${t === 'map' ? 'ads' : t}`
                }
                aria-current={current === t ? 'page' : undefined}
                onClick={(e) => {
                  closeMenu()
                  if (route.page !== 'jobbricks') return
                  e.preventDefault()
                  goJobsTab(t)
                }}
              >
                {l(...label)}
              </a>
            ))}
          </nav>
          <div className="site-menu-settings">
            {themeToggle}
            <LanguageToggle />
          </div>
        </div>
      </dialog>

      <nav
        className="site-navigation"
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
        {themeToggle}
        <LanguageToggle />
      </nav>
    </header>
  )
}
