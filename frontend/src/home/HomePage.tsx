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
import {
  Brick,
  BrickCluster,
  BrickModal,
  type BrickModalData,
} from '../ui/bricks'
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
        <a className="home-hero-action" href="#platform">
          Data Platform <span aria-hidden="true">→</span>
        </a>
        <a className="home-hero-action" href="#projects">
          {l('Other projects', 'Övriga projekt')}{' '}
          <span aria-hidden="true">↗</span>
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

/** About (airy Overview intro), then Map-style brick clusters powered by ui/bricks. */
function Profile() {
  const [openBrick, setOpenBrick] = useState<BrickModalData | null>(null)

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
        <BrickCluster
          id="erfarenhet"
          title={l('Experience', 'Erfarenhet')}
          count={EXPERIENCE.length + 1}
          rows={[
            EXPERIENCE.map((job) => (
              <Brick
                key={job.org}
                tone="mid"
                title={job.role}
                subtitle={job.org}
                tags={job.tech.slice(0, 3)}
                metric={job.org === 'Avtalat' ? '2026' : '25–26'}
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
              />
            )),
            [
              <Brick
                key={ADDITIONAL.org}
                tone="none"
                title={b(ADDITIONAL.role)}
                subtitle={ADDITIONAL.org}
                tags={[l('Operations', 'Drift & QA')]}
                metric={l('22–now', '22–nu')}
                onClick={() =>
                  setOpenBrick({
                    tone: 'none',
                    title: b(ADDITIONAL.role),
                    subtitle: ADDITIONAL.org,
                    period: b(ADDITIONAL.period),
                    summary: b(ADDITIONAL.text),
                  })
                }
              />,
            ],
          ]}
        />

        <BrickCluster
          id="utbildning"
          title={l('Education', 'Utbildning')}
          count={EDUCATION.length + 2}
          rows={[
            [
              ...EDUCATION.map((e) => (
                <Brick
                  key={e.school}
                  tone="junior"
                  title={b(e.title)}
                  subtitle={e.school}
                  tags={['Python', 'AI', 'Fullstack']}
                  metric="24–26"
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
                />
              )),
              <Brick
                key="thesis"
                tone="senior"
                title={l('Degree project · NLP', 'Examensarbete · NLP')}
                subtitle={b(THESIS.kind)}
                tags={THESIS.tech.slice(0, 3)}
                metric="2026"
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
              />,
            ],
            [
              <Brick
                key={ADDITIONAL_EDUCATION.school}
                tone="none"
                title={l('Social Work', 'Socionomprogrammet')}
                subtitle={ADDITIONAL_EDUCATION.school}
                tags={[l('Social science', 'Samhällsvetenskap')]}
                metric="21–22"
                onClick={() =>
                  setOpenBrick({
                    tone: 'none',
                    title: b(ADDITIONAL_EDUCATION.title),
                    subtitle: ADDITIONAL_EDUCATION.school,
                    period: ADDITIONAL_EDUCATION.period,
                    summary: b(ADDITIONAL_EDUCATION.text),
                  })
                }
              />,
            ],
          ]}
        />

        <BrickCluster
          id="featured-project"
          title={b(FEATURED_PROJECT.eyebrow)}
          count={1}
          rows={[
            [
              <Brick
                key="jobbricks"
                tone="junior"
                title={b(FEATURED_PROJECT.title)}
                subtitle={l(
                  'Job search & data platform for Swedish IT roles',
                  'Jobbsök & dataplattform för svenska IT-roller',
                )}
                tags={['DuckDB', 'dbt', 'React']}
                metric="5 000+"
                metricUnit="→"
                href="#jobbricks"
              />,
            ],
          ]}
        />
      </div>

      <BrickModal data={openBrick} onClose={() => setOpenBrick(null)} />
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
