/**
 * The start page, about Anton for a recruiter: the signature, name, role and links on the first
 * screen, then About with the contact links, selected work, experience above education, and the
 * way on to the projects (#projects).
 */
import { useEffect, useRef, useState } from 'react'
import Lenis from 'lenis'
import 'lenis/dist/lenis.css'
import { profile } from '../content'
import { ABOUT, FEATURED_PROJECT } from './content'
import { l, currentLocale } from '../i18n'
import { CvButton } from '../site/CvViewer'
import { scrollToElement } from '../ui/scrollTo'
import {
  ADDITIONAL,
  ADDITIONAL_EDUCATION,
  EDUCATION,
  EXPERIENCE,
  THESIS,
  type Bilingual,
} from './orbitContent'
import LanguageToggle from '../site/LanguageToggle'
import Signature from './Signature'
import './home.css'

const b = (text: Bilingual) => l(text.en, text.sv)

/** The sections a global address points at; the header's links scroll to them. */
const SECTIONS = ['#kontakt', '#om-mig', '#erfarenhet', '#utbildning']
const GITHUB = 'https://github.com/korv9'

function Identity() {
  return (
    <section
      className="home-screen home-identity"
      id="start"
      aria-labelledby="home-name"
    >
      <div className="home-mark">
        <Signature />
        <div className="home-byline">
          <h1 id="home-name" className="home-name">
            Anton Ernstsson
          </h1>
          <p className="home-role">
            {l(
              'Junior Software Developer · Data & AI',
              'Junior mjukvaruutvecklare · Data & AI',
            )}
          </p>
        </div>
      </div>
      <nav
        className="home-hero-dock"
        aria-label={l('Quick actions', 'Snabbval')}
      >
        <a
          className="home-hero-action home-hero-action-primary"
          href="#jobbricks"
        >
          jobBricks <span aria-hidden="true">→</span>
        </a>
        {profile.cv && <CvButton label="CV" />}
        <a className="home-hero-action" href="#om-mig">
          {l('About me', 'Om mig')} <span aria-hidden="true">↓</span>
        </a>
      </nav>
    </section>
  )
}

/** The email and profiles, directly under the About paragraphs. */
function Contact() {
  return (
    <div className="home-contact" id="kontakt">
      <nav
        className="home-links"
        aria-label={l('CV and profiles', 'CV och profiler')}
      >
        {profile.cv && <CvButton />}
        {profile.email && (
          <a href={`mailto:${profile.email}`}>{l('Email me', 'Mejla mig')}</a>
        )}
        {profile.linkedin && (
          <a href={profile.linkedin} target="_blank" rel="noreferrer">
            LinkedIn
          </a>
        )}
        <a href={GITHUB} target="_blank" rel="noreferrer">
          GitHub
        </a>
        <LanguageToggle />
      </nav>
    </div>
  )
}

type BrickModal = {
  tone: 'junior' | 'mid' | 'senior' | 'none'
  title: string
  subtitle: string
  period: string
  parts?: { heading: string; text: string }[]
  summary?: string
  tech?: string[]
}

/** About (airy Overview intro), then Map-style brick clusters with clickable brick details. */
function Profile() {
  const [openBrick, setOpenBrick] = useState<BrickModal | null>(null)

  useEffect(() => {
    if (!openBrick) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenBrick(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [openBrick])

  return (
    <section
      className="home-screen home-profile"
      aria-label={l('Profile', 'Profil')}
    >
      {/* Airy Overview-style intro: large floating text, zero heavy box */}
      <div className="home-intro" id="om-mig" lang={currentLocale()}>
        <p className="home-about-lead">{l(ABOUT[0].en, ABOUT[0].sv)}</p>
        <Contact />
      </div>

      {/* Map-style brick clusters in open space */}
      <div className="home-clusters">
        {/* Cluster 1: Experience (3 bricks — 2 on row 1, 1 staggered on row 2) */}
        <div className="home-cluster" id="erfarenhet">
          <h2 className="home-cluster-head">
            {l('Experience', 'Erfarenhet')}{' '}
            <span className="home-section-count">{EXPERIENCE.length + 1}</span>
          </h2>
          <div className="home-brick-rows">
            <div className="home-brick-row">
              {EXPERIENCE.map((job) => (
                <button
                  key={job.org}
                  type="button"
                  className="home-brick"
                  data-brick="mid"
                  onClick={() =>
                    setOpenBrick({
                      tone: 'mid',
                      title: job.role,
                      subtitle: `${job.org} · ${b(job.kind)}`,
                      period: b(job.period),
                      parts: job.parts.map((p) => ({
                        heading: b(p.heading),
                        text: b(p.text),
                      })),
                      tech: job.tech,
                    })
                  }
                >
                  <div className="home-brick-top">
                    <h3 className="home-brick-title">{job.role}</h3>
                    <p className="home-brick-sub">{job.org}</p>
                  </div>
                  <div className="home-brick-bottom">
                    <span className="home-job-tech">
                      {job.tech.slice(0, 3).map((tech, i) => (
                        <span
                          key={tech}
                          className={i < 2 ? 'home-tech-hi' : 'home-tech-lo'}
                        >
                          {tech}
                        </span>
                      ))}
                    </span>
                    <span className="home-brick-badge">
                      <span className="home-badge-num">
                        {job.org === 'Avtalat' ? '2026' : '25–26'}
                      </span>
                    </span>
                  </div>
                </button>
              ))}
            </div>
            <div className="home-brick-row home-brick-row-stagger">
              <button
                type="button"
                className="home-brick"
                data-brick="none"
                onClick={() =>
                  setOpenBrick({
                    tone: 'none',
                    title: b(ADDITIONAL.role),
                    subtitle: ADDITIONAL.org,
                    period: ADDITIONAL.period,
                    summary: b(ADDITIONAL.text),
                  })
                }
              >
                <div className="home-brick-top">
                  <h3 className="home-brick-title">{b(ADDITIONAL.role)}</h3>
                  <p className="home-brick-sub">{ADDITIONAL.org}</p>
                </div>
                <div className="home-brick-bottom">
                  <span className="home-job-tech">
                    <span className="home-tech-lo">
                      {l('Operations', 'Drift & QA')}
                    </span>
                  </span>
                  <span className="home-brick-badge">
                    <span className="home-badge-num">22–25</span>
                  </span>
                </div>
              </button>
            </div>
          </div>
        </div>

        {/* Cluster 2: Education (3 bricks — 2 on row 1, 1 staggered on row 2) */}
        <div className="home-cluster" id="utbildning">
          <h2 className="home-cluster-head">
            {l('Education', 'Utbildning')}{' '}
            <span className="home-section-count">{EDUCATION.length + 2}</span>
          </h2>
          <div className="home-brick-rows">
            <div className="home-brick-row">
              {EDUCATION.map((e) => (
                <button
                  key={e.school}
                  type="button"
                  className="home-brick"
                  data-brick="junior"
                  onClick={() =>
                    setOpenBrick({
                      tone: 'junior',
                      title: b(e.title),
                      subtitle: e.school,
                      period: e.period,
                      summary: b(e.note),
                      tech: ['Python', 'Machine Learning', 'Fullstack', 'SQL'],
                    })
                  }
                >
                  <div className="home-brick-top">
                    <h3 className="home-brick-title">{b(e.title)}</h3>
                    <p className="home-brick-sub">{e.school}</p>
                  </div>
                  <div className="home-brick-bottom">
                    <span className="home-job-tech">
                      <span className="home-tech-hi">Python</span>
                      <span className="home-tech-hi">AI</span>
                      <span className="home-tech-lo">Fullstack</span>
                    </span>
                    <span className="home-brick-badge">
                      <span className="home-badge-num">24–26</span>
                    </span>
                  </div>
                </button>
              ))}

              <button
                type="button"
                className="home-brick"
                data-brick="senior"
                onClick={() =>
                  setOpenBrick({
                    tone: 'senior',
                    title: b(THESIS.title),
                    subtitle: b(THESIS.kind),
                    period: '2026',
                    parts: THESIS.parts.map((p) => ({
                      heading: b(p.heading),
                      text: b(p.text),
                    })),
                    tech: THESIS.tech,
                  })
                }
              >
                <div className="home-brick-top">
                  <h3 className="home-brick-title">
                    {l('Degree project · NLP', 'Examensarbete · NLP')}
                  </h3>
                  <p className="home-brick-sub">{b(THESIS.kind)}</p>
                </div>
                <div className="home-brick-bottom">
                  <span className="home-job-tech">
                    {THESIS.tech.slice(0, 3).map((tech, i) => (
                      <span
                        key={tech}
                        className={i < 2 ? 'home-tech-hi' : 'home-tech-lo'}
                      >
                        {tech}
                      </span>
                    ))}
                  </span>
                  <span className="home-brick-badge">
                    <span className="home-badge-num">2026</span>
                  </span>
                </div>
              </button>
            </div>
            <div className="home-brick-row home-brick-row-stagger">
              <button
                type="button"
                className="home-brick"
                data-brick="none"
                onClick={() =>
                  setOpenBrick({
                    tone: 'none',
                    title: b(ADDITIONAL_EDUCATION.title),
                    subtitle: ADDITIONAL_EDUCATION.school,
                    period: ADDITIONAL_EDUCATION.period,
                    summary: b(ADDITIONAL_EDUCATION.text),
                  })
                }
              >
                <div className="home-brick-top">
                  <h3 className="home-brick-title">
                    {l('Social Work', 'Socionomprogrammet')}
                  </h3>
                  <p className="home-brick-sub">
                    {ADDITIONAL_EDUCATION.school}
                  </p>
                </div>
                <div className="home-brick-bottom">
                  <span className="home-job-tech">
                    <span className="home-tech-lo">
                      {l('Social science', 'Samhällsvetenskap')}
                    </span>
                  </span>
                  <span className="home-brick-badge">
                    <span className="home-badge-num">21–22</span>
                  </span>
                </div>
              </button>
            </div>
          </div>
        </div>

        {/* Cluster 3: Selected work (1 green hero brick linking straight to #jobbricks) */}
        <div className="home-cluster" id="featured-project">
          <h2 className="home-cluster-head">
            {b(FEATURED_PROJECT.eyebrow)}{' '}
            <span className="home-section-count">1</span>
          </h2>
          <div className="home-brick-rows">
            <div className="home-brick-row">
              <a
                className="home-brick home-brick-link"
                data-brick="junior"
                href="#jobbricks"
              >
                <div className="home-brick-top">
                  <h3 className="home-brick-title">
                    {b(FEATURED_PROJECT.title)}
                  </h3>
                  <p className="home-brick-sub">
                    {l(
                      'Swedish tech jobs, company financials & EU tenders',
                      'Svenska techjobb, bolagsdata & EU-upphandlingar',
                    )}
                  </p>
                </div>
                <div className="home-brick-bottom">
                  <span className="home-job-tech">
                    <span className="home-tech-hi">DuckDB</span>
                    <span className="home-tech-hi">dbt</span>
                    <span className="home-tech-lo">React</span>
                  </span>
                  <span className="home-brick-badge">
                    <span className="home-badge-num">2 500+</span>
                    <span className="home-badge-unit">→</span>
                  </span>
                </div>
              </a>
            </div>
          </div>
        </div>
      </div>

      {/* Lightbox when clicking any Experience / Education brick */}
      {openBrick && (
        <div
          className="home-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={openBrick.title}
          onClick={() => setOpenBrick(null)}
        >
          <div
            className="home-modal"
            data-brick={openBrick.tone}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="home-modal-head">
              <div>
                <h3 className="home-modal-title">{openBrick.title}</h3>
                <p className="home-modal-sub">
                  {openBrick.subtitle} <span className="home-sep">·</span>{' '}
                  <span className="home-modal-period">{openBrick.period}</span>
                </p>
              </div>
              <button
                type="button"
                className="home-modal-close"
                aria-label={l('Close', 'Stäng')}
                onClick={() => setOpenBrick(null)}
              >
                ×
              </button>
            </div>
            {openBrick.summary && (
              <p className="home-modal-summary">{openBrick.summary}</p>
            )}
            {openBrick.parts && (
              <div className="home-modal-parts">
                {openBrick.parts.map((p) => (
                  <div key={p.heading}>
                    <h4 className="home-job-part">{p.heading}</h4>
                    <p className="home-job-text">{p.text}</p>
                  </div>
                ))}
              </div>
            )}
            {openBrick.tech && openBrick.tech.length > 0 && (
              <p className="home-job-tech home-modal-tech">
                {openBrick.tech.map((tech, i) => (
                  <span
                    key={tech}
                    className={i < 3 ? 'home-tech-hi' : 'home-tech-lo'}
                  >
                    {tech}
                  </span>
                ))}
              </p>
            )}
          </div>
        </div>
      )}
    </section>
  )
}

export default function HomePage({ path }: { path: string }) {
  // Slow, eased wheel scrolling on the start page only; touch keeps the native feel, reduced
  // motion keeps plain scrolling, and scrolling boxes (the CV viewer) scroll on their own.
  const lenis = useRef<Lenis | null>(null)
  useEffect(() => {
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
    const smooth = new Lenis({
      autoRaf: true,
      lerp: 0.1,
      allowNestedScroll: true,
    })
    lenis.current = smooth
    return () => {
      smooth.destroy()
      lenis.current = null
    }
  }, [])

  // A section address (from the header, the footer or a shared link) scrolls to its section:
  // a glide within the page, a jump when the page opens on it.
  const last = useRef<string | null>(null)
  useEffect(() => {
    const glide = last.current !== null && last.current !== path
    last.current = path
    if (!SECTIONS.includes(path)) return
    const frame = requestAnimationFrame(() => {
      const el = document.getElementById(path.slice(1))
      if (glide && el && lenis.current)
        lenis.current.scrollTo(el, { offset: -100, duration: 1.4 })
      else scrollToElement(el, { glide })
    })
    return () => cancelAnimationFrame(frame)
  }, [path])
  return (
    <div className="home" lang={currentLocale()}>
      <Identity />
      <Profile />
      <footer className="home-cta">
        <a className="home-cta-link" href="#jobbricks">
          {b(FEATURED_PROJECT.cta)} <span aria-hidden="true">→</span>
        </a>
      </footer>
    </div>
  )
}
