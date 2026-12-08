/** Project names, descriptions and menu order shared by every site entry point. */
import type { Page, Route } from '../router'

export type Bilingual = { sv: string; en: string }
const t = (sv: string, en: string): Bilingual => ({ sv, en })

type ProjectStatus = 'live' | 'experimental' | 'in-progress' | 'study'

type ProjectEntry = {
  id: string
  title: Bilingual
  /** A few words under the title in menus: the kind of work. */
  descriptor: Bilingual
  /** One sentence: what the project is. */
  summary: Bilingual
  /** The question or problem it starts from. */
  question: Bilingual
  /** What was built. */
  built: Bilingual
  /** What it shows or achieved. */
  result: Bilingual
  tech: string[]
  /** Where it opens: a page on this site, an outside repository, or '' for no public page. */
  href: string
  category: 'ai' | 'data'
  status: ProjectStatus
  /**
   * Optional plain-language question and finding, kept alongside the technical description.
   */
  home?: { question: Bilingual }
  /** Exploratory research: listed under Research & experiments, apart from other work. */
  research?: boolean
  code?: string | string[]
  /** A group project: say so. */
  team?: Bilingual
  /** The pages of the site that belong to this project (for the breadcrumb and active state). */
  pages?: Page[]
  /** Addresses of this project that the router gives a page shared with others. */
  paths?: (path: string) => boolean
}

export const PROJECTS: ProjectEntry[] = [
  {
    id: 'jobbricks',
    title: t('jobBricks', 'jobBricks'),
    descriptor: t(
      'Alla öppna Data/IT-annonser: sök, filtrera på teknik och arbetsgivare, spara.',
      'Every open Data/IT job ad: search, filter by technology and employer, save.',
    ),
    summary: t(
      'Alla öppna Data/IT-annonser i Sverige från JobTech och andra jobbsajter, matchade mot din egen teknikstack med arbetsgivarinsikter och marknadsvy.',
      'Every open Data/IT job ad in Sweden from JobTech and other job boards, matched against your own tech stack with employer intelligence and a market view.',
    ),
    question: t(
      'Hur ser efterfrågan på teknik ut i öppna IT-jobb i Sverige, och vilka arbetsgivare är på väg att rekrytera?',
      'What is the real demand for technologies across open Swedish IT jobs, and which employers are about to hire?',
    ),
    built: t(
      'En Python-, dbt- och DuckDB-pipeline som körs varannan timme via GitHub Actions: läser JobStream, JobAd Links, karriärsidor, TED-upphandlingar och Bolagsverkets årsredovisningar, testar datakvaliteten och publicerar till Cloudflare R2 och D1.',
      'A Python, dbt and DuckDB pipeline running every two hours via GitHub Actions: ingests JobStream, JobAd Links, career boards, TED contract awards and Bolagsverket annual reports, runs dbt quality tests and publishes to Cloudflare R2 and D1.',
    ),
    result: t(
      'En granskningslista där passformen visas som antal matchade tekniker utan procentsats, verkliga teknikandelar per roll och ort, arbetsgivarpaneler och en marknads- och driftvy.',
      'A review desk showing stack fit as matched technology counts with no percentage, real technology shares by role and place, employer panels, and market and pipeline status views.',
    ),
    tech: [
      'Python',
      'dbt',
      'DuckDB',
      'Workers AI',
      'Cloudflare R2',
      'Cloudflare Workers',
      'React',
      'TypeScript',
    ],
    href: '#jobbricks',
    category: 'ai',
    status: 'live',
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/jobs/job-assistant.md',
    pages: ['jobbricks'],
  },
]

/** The projects on the projects page and in the rail, in order (site/ProjectRail.tsx). */
export const PROJECT_GROUPS = [{ label: 'Projects', ids: ['jobbricks'] }]

/** The project a route belongs to, if any. */
export function projectForRoute(
  route: Pick<Route, 'page' | 'path'>,
): ProjectEntry | undefined {
  return (
    PROJECTS.find((p) => p.paths?.(route.path)) ??
    PROJECTS.find((p) => p.pages?.includes(route.page))
  )
}
