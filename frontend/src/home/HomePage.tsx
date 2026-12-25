/**
 * Minimalist typographic personal portfolio homepage.
 * Desktop: balanced two-column composition (sticky typographic navigation + editorial content).
 * Mobile: single-column interactive typographic index with inline section expansion.
 */
import { useEffect, useState } from 'react'
import { profile } from '../content'
import { currentLocale, l, type Locale } from '../i18n'
import { setHashParams } from '../router'
import { CvButton } from '../site/CvViewer'
import LanguageToggle from '../site/LanguageToggle'
import { useJsTheme } from '../jobs/theme'
import { ABOUT_PARAGRAPHS, type Bilingual } from './content'
import { EDUCATION, EXPERIENCE, THESIS } from './orbitContent'
import './home.css'

type Section = 'about' | 'experience' | 'education'

const GITHUB = 'https://github.com/korv9'
const MOBILE_QUERY = '(max-width: 859px)'

const b = (text: Bilingual) => l(text.en, text.sv)

const SECTION_TO_HASH: Record<Section, string> = {
  about: '#start',
  experience: '#erfarenhet',
  education: '#utbildning',
}

function sectionFromPath(path: string): Section {
  if (path === '#erfarenhet') return 'experience'
  if (path === '#utbildning') return 'education'
  return 'about'
}

function useIsMobile(): boolean {
  const [mobile, setMobile] = useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia(MOBILE_QUERY).matches
      : false,
  )
  useEffect(() => {
    const mq = window.matchMedia(MOBILE_QUERY)
    const onChange = (event: MediaQueryListEvent) => setMobile(event.matches)
    setMobile(mq.matches)
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  return mobile
}

function AboutBody({ showName }: { showName: boolean }) {
  return (
    <div className="home-about">
      {showName && (
        <h1 id="home-name" className="home-name">
          Anton Ernstsson
        </h1>
      )}
      <div className="home-about-copy">
        {ABOUT_PARAGRAPHS.map((paragraph, index) => (
          <p
            key={index}
            className={index === 0 ? 'home-about-lead' : 'home-about-paragraph'}
          >
            {b(paragraph)}
          </p>
        ))}
      </div>
    </div>
  )
}

function ExperienceBody() {
  return (
    <div className="home-entries">
      {EXPERIENCE.map((entry) => (
        <article key={entry.org} className="home-entry">
          <header className="home-entry-head">
            <h2 className="home-entry-title">{entry.org}</h2>
            <p className="home-entry-role">
              {b(entry.role)}
              {entry.kind ? ` · ${b(entry.kind)}` : ''}
            </p>
            <p className="home-entry-period">{b(entry.period)}</p>
          </header>
          <ul className="home-entry-points">
            {entry.points.map((point, index) => (
              <li key={index}>{b(point)}</li>
            ))}
          </ul>
          {entry.tech && (
            <p className="home-entry-tech">{entry.tech.join(' · ')}</p>
          )}
        </article>
      ))}
    </div>
  )
}

function EducationBody() {
  return (
    <div className="home-entries">
      <article className="home-entry">
        <header className="home-entry-head">
          <h2 className="home-entry-title">{EDUCATION[0].institution}</h2>
          <p className="home-entry-role">{b(EDUCATION[0].program)}</p>
          <p className="home-entry-period">{EDUCATION[0].period}</p>
        </header>
        <p className="home-entry-text">{b(EDUCATION[0].description)}</p>
      </article>

      <article className="home-entry">
        <header className="home-entry-head">
          <h2 className="home-entry-title">{b(THESIS.title)}</h2>
          <p className="home-entry-period">{b(THESIS.subtitle)}</p>
        </header>
        <div className="home-entry-copy">
          {THESIS.paragraphs.map((paragraph, index) => (
            <p key={index} className="home-entry-text">
              {b(paragraph)}
            </p>
          ))}
        </div>
      </article>

      <article className="home-entry">
        <header className="home-entry-head">
          <h2 className="home-entry-title">{EDUCATION[1].institution}</h2>
          <p className="home-entry-role">{b(EDUCATION[1].program)}</p>
          <p className="home-entry-period">{EDUCATION[1].period}</p>
        </header>
        <p className="home-entry-text">{b(EDUCATION[1].description)}</p>
      </article>
    </div>
  )
}

function SiteControls() {
  const [theme, setTheme] = useJsTheme()
  const nextTheme = theme === 'dark' ? 'light' : 'dark'
  return (
    <div
      className="home-controls"
      role="group"
      aria-label={l('Display preferences', 'Visningsinställningar')}
    >
      <LanguageToggle />
      <button
        type="button"
        className="home-control-btn"
        aria-label={
          theme === 'dark'
            ? l('Switch to light mode', 'Byt till ljust läge')
            : l('Switch to dark mode', 'Byt till mörkt läge')
        }
        aria-pressed={theme === 'light'}
        onClick={() => setTheme(nextTheme)}
      >
        {theme === 'dark' ? l('Light', 'Ljust') : l('Dark', 'Mörkt')}
      </button>
    </div>
  )
}

function ProjectAndContactGroups() {
  return (
    <>
      <div className="home-nav-group">
        <a className="home-nav-item" href="#jobbricks">
          jobBricks
        </a>
        <a className="home-nav-item" href="#platform">
          Data Platform
        </a>
        <a className="home-nav-item" href="#htr-tables">
          HTR Tables
        </a>
      </div>

      <div className="home-nav-group">
        {profile.cv && <CvButton label="CV" />}
        <a
          className="home-nav-item"
          href={GITHUB}
          target="_blank"
          rel="noopener noreferrer"
        >
          GitHub
        </a>
        {profile.linkedin && (
          <a
            className="home-nav-item"
            href={profile.linkedin}
            target="_blank"
            rel="noopener noreferrer"
          >
            LinkedIn
          </a>
        )}
        {profile.email && (
          <a className="home-nav-item" href={`mailto:${profile.email}`}>
            {l('Email', 'E-post')}
          </a>
        )}
      </div>
    </>
  )
}

export default function HomePage({ path }: { path: string }) {
  const locale: Locale = currentLocale()
  const isMobile = useIsMobile()
  const routeSection = sectionFromPath(path)

  // Mobile allows collapsing the active section without losing URL compatibility.
  const [mobileCollapsed, setMobileCollapsed] = useState(false)
  useEffect(() => {
    setMobileCollapsed(false)
  }, [path])

  const sections: { id: Section; label: string }[] = [
    { id: 'about', label: l('About', 'Om mig') },
    { id: 'experience', label: l('Experience', 'Erfarenhet') },
    { id: 'education', label: l('Education', 'Utbildning') },
  ]

  const selectDesktopSection = (next: Section) => {
    if (next === routeSection) return
    setHashParams(SECTION_TO_HASH[next], new URLSearchParams(), true)
    if (window.scrollY > 0) {
      window.scrollTo({ top: 0, behavior: 'instant' })
    }
  }

  const toggleMobileSection = (next: Section) => {
    if (next === routeSection && !mobileCollapsed) {
      setMobileCollapsed(true)
      return
    }
    setMobileCollapsed(false)
    if (next !== routeSection) {
      setHashParams(SECTION_TO_HASH[next], new URLSearchParams(), true)
    }
  }

  if (isMobile) {
    const expandedSection = mobileCollapsed ? null : routeSection
    return (
      <div className="home home-mobile" lang={locale}>
        <header className="home-mobile-header">
          <h1 id="home-name" className="home-name">
            Anton Ernstsson
          </h1>
        </header>

        <nav
          className="home-nav"
          aria-label={l('Portfolio navigation', 'Portfolionavigation')}
        >
          <div className="home-nav-group">
            {sections.map((section) => {
              const expanded = expandedSection === section.id
              const panelId = `home-mobile-panel-${section.id}`
              return (
                <div key={section.id} className="home-mobile-section">
                  <button
                    type="button"
                    className="home-nav-item"
                    aria-expanded={expanded}
                    aria-controls={panelId}
                    data-active={expanded || undefined}
                    onClick={() => toggleMobileSection(section.id)}
                  >
                    {section.label}
                  </button>
                  {expanded && (
                    <div id={panelId} className="home-mobile-panel">
                      {section.id === 'about' && <AboutBody showName={false} />}
                      {section.id === 'experience' && <ExperienceBody />}
                      {section.id === 'education' && <EducationBody />}
                    </div>
                  )}
                </div>
              )
            })}
          </div>

          <ProjectAndContactGroups />
        </nav>

        <footer className="home-mobile-footer">
          <SiteControls />
        </footer>
      </div>
    )
  }

  return (
    <div className="home home-desktop" lang={locale}>
      <div className="home-layout">
        <aside className="home-rail">
          <nav
            className="home-nav"
            aria-label={l('Portfolio navigation', 'Portfolionavigation')}
          >
            <div className="home-nav-group">
              {sections.map((section) => {
                const active = routeSection === section.id
                return (
                  <button
                    key={section.id}
                    type="button"
                    className="home-nav-item"
                    aria-current={active ? 'page' : undefined}
                    aria-pressed={active}
                    data-active={active || undefined}
                    onClick={() => selectDesktopSection(section.id)}
                  >
                    {section.label}
                  </button>
                )
              })}
            </div>

            <ProjectAndContactGroups />
          </nav>

          <SiteControls />
        </aside>

        <section
          className="home-content"
          aria-live="polite"
          aria-label={
            sections.find((s) => s.id === routeSection)?.label ??
            l('About', 'Om mig')
          }
        >
          {routeSection !== 'about' && (
            <h1 id="home-name" className="home-sr-only">
              Anton Ernstsson
            </h1>
          )}
          <div key={routeSection} className="home-panel">
            {routeSection === 'about' && <AboutBody showName />}
            {routeSection === 'experience' && <ExperienceBody />}
            {routeSection === 'education' && <EducationBody />}
          </div>
        </section>
      </div>
    </div>
  )
}
