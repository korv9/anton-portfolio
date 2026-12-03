import { Suspense, lazy, useEffect, useRef, useState } from 'react'
import { currentLocale, l, type Locale } from './i18n'
import { useRoute } from './router'
import { pageTitle } from './site/Header'
import SiteHeader from './site/SiteHeader'
import ProjectRail from './site/ProjectRail'
import { CvViewerProvider } from './site/CvViewer'
import HomePage from './home/HomePage'
import DebateBackdrop from './home/DebateBackdrop'
import ProjectStructure from './projects/ProjectStructure'
import { PageBoundary } from './site/PageBoundary'
import './site/editorial.css'

// The projects load on navigation, so the start page ships none of them.
const ProjectsHub = lazy(() => import('./projects/ProjectsHub'))
const AskTheLaw = lazy(() => import('./lawqa/AskTheLaw'))
const JobAssistantPage = lazy(() => import('./job-assistant/JobAssistantPage'))

export default function App() {
  const route = useRoute()
  const [language, setLanguage] = useState<Locale>(currentLocale)
  const toggleHadFocus = useRef(false)
  useEffect(() => {
    const update = () => {
      toggleHadFocus.current = Boolean(
        document.activeElement?.matches('.language-toggle'),
      )
      setLanguage(currentLocale())
    }
    window.addEventListener('localechange', update)
    return () => window.removeEventListener('localechange', update)
  }, [])
  useEffect(() => {
    document.documentElement.lang = language
    // <main> is keyed on the language, so a toggle inside it was replaced and focus fell to body.
    if (toggleHadFocus.current && document.activeElement === document.body)
      document.querySelector<HTMLElement>('main .language-toggle')?.focus()
    toggleHadFocus.current = false
  }, [language])
  // Each page names itself in the tab and the history: "<page> | Anton Ernstsson".
  useEffect(() => {
    const name = pageTitle(route)
    document.title = name
      ? `${name} | Anton Ernstsson`
      : 'ANTON ERNSTSSON DATA & AI'
  }, [route.path, route.page, language])

  // A new address scrolls to its section on the start page, or to the top elsewhere. Changing
  // only a view's filters (the query) keeps the reader where they are.
  useEffect(() => {
    if (route.page === 'home' && route.path !== '#start') return
    requestAnimationFrame(() =>
      window.scrollTo({ top: 0, behavior: 'instant' }),
    )
  }, [route.path, route.page])

  const { page, path } = route
  const workspace = page === 'lawqa' ? 'labs' : 'engineering'
  return (
    <CvViewerProvider>
      <div
        className={`site-shell${page === 'home' ? ' home-shell' : ' project-shell'}`}
        data-workspace={page === 'home' ? undefined : workspace}
      >
        {page === 'home' && <DebateBackdrop playIntro />}
        <a
          className="skip-link"
          href="#main"
          // The hash belongs to the router: as a plain link this would leave for the start page.
          onClick={(event) => {
            event.preventDefault()
            document.getElementById('main')?.focus()
          }}
        >
          {l('Skip to content', 'Hoppa till innehåll')}
        </a>
        {/* The start page has no header: it opens on the name alone. Project pages sit beside
            the index; the header stays for phones and is hidden on wide screens
            (project-rail.css). */}
        {page !== 'home' && <ProjectRail route={route} />}
        {page !== 'home' && <SiteHeader />}
        <main
          id="main"
          tabIndex={-1}
          // A new page enters with the projects-start motion: up from below, out of a blur.
          key={`${language}-${page}`}
          style={{ background: 'transparent' }}
        >
          <PageBoundary key={page}>
            <ProjectStructure route={route}>
              <Suspense
                fallback={
                  <p className="theme-loading ds-container" role="status">
                    {l('Loading…', 'Laddar…')}
                  </p>
                }
              >
                {page === 'home' && <HomePage path={path} />}
                {page === 'projects' && <ProjectsHub />}
                {page === 'lawqa' && <AskTheLaw route={route} />}
                {page === 'jobs' && <JobAssistantPage route={route} />}
              </Suspense>
            </ProjectStructure>
          </PageBoundary>
        </main>
      </div>
    </CvViewerProvider>
  )
}
