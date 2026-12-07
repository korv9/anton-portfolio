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
    id: 'thesis',
    title: t('ITSM Clustering', 'ITSM Clustering'),
    descriptor: t('NLP, fallstudie hos Avtalat', 'NLP, case study at Avtalat'),
    summary: t(
      'Anton grupperade liknande IT-supportärenden för att ge IT-teamet ett underlag för utredning av återkommande fel.',
      'I grouped similar IT support tickets to help the IT team investigate recurring faults.',
    ),
    question: t(
      'Hur hittar IT-teamet återkommande fel bland tusentals enskilda supportärenden?',
      'How can the IT team find recurring faults among thousands of individual support tickets?',
    ),
    built: t(
      'Datakvalitetsmätning av 21 633 incidentärenden och ett NLP-flöde i Azure Databricks. Efter filtrering anonymiserades 19 847 unika incidenter; den slutliga klustringen använde 16 811.',
      'Data quality measurement of 21,633 incident tickets and an NLP pipeline in Azure Databricks. After filtering, 19,847 unique incidents were anonymised; the final clustering run used 16,811.',
    ),
    result: t(
      '121 grupper av liknande ärenden, varav 72 saknade problemkoppling: kandidater att granska, inte bevisade rotorsaker. Två metodfynd: platshållare från anonymiseringen kan skapa falska kluster, och en ordlista med 70 interna systemnamn höjde andelen problemkopplade ärenden i det bästa klustret med 16 procentenheter utan att modellen ändrades.',
      '121 groups of similar tickets, 72 with no existing problem link: candidates for review, not proven root causes. Two findings on method: anonymisation placeholders can create false clusters, and a 70-term glossary of internal system names raised the share of problem-linked tickets in the best cluster by 16 percentage points without changing the model.',
    ),
    tech: [
      'Python',
      'Databricks',
      'sentence-transformers',
      'UMAP',
      'HDBSCAN',
      'MLflow',
    ],
    href: '#thesis',
    category: 'ai',
    status: 'live',
  },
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
  {
    id: 'ask-the-law',
    title: t('Allegora', 'Allegora'),
    descriptor: t(
      'Fråga om svensk lag eller EU:s AI-förordning och få svar med citat ur lagtexten.',
      'Ask about Swedish law or the EU AI Act and get answers quoting the legal text.',
    ),
    summary: t(
      'Frågor om svensk lag, besvarade ur alla lagar och förordningar som gäller, och om EU:s AI-förordning. Svaret kontrolleras ord för ord mot lagtexten och berättas sedan som en fabel med sensmoral.',
      'Questions about Swedish law, answered from every law and ordinance in force, and about the EU AI Act. The answer is checked word for word against the legal text, then retold as a fable with a moral.',
    ),
    question: t(
      'Kan en språkmodell svara på frågor om lagtext utan att hitta på citat, och snabbt nog att samtala med?',
      'Can a language model answer questions on legal text without inventing quotes, and fast enough to hold a conversation?',
    ),
    built: t(
      'De 1 767 lagar och 3 045 förordningar som gäller, delade per paragraf och inbäddade med Vertex AI. En tjänst på Cloud Run hittar de åtta närmaste paragraferna, från högst fyra lagar. En Cloudflare Worker låter Claude svara ur dem och skickar svaret som utkast medan det skrivs.',
      'The 1,767 laws and 3,045 ordinances in force, split by paragraph and embedded with Vertex AI. A Cloud Run service finds the eight nearest paragraphs, from at most four laws. A Cloudflare Worker has Claude answer from them and sends the answer as a draft while it is written.',
    ),
    result: t(
      'Varje citat kontrolleras mot sin paragraf innan svaret får sitt ✓, och fabeln skrivs först efter kontrollen. Ett svar som inte klarar kontrollen tas bort, och bara de hittade paragraferna visas.',
      'Every quote is checked against its paragraph before the answer gets its ✓, and the fable is written only after the check. An answer that fails the check is removed, and only the paragraphs found are shown.',
    ),
    tech: [
      'Claude Sonnet 5.5',
      'Vertex AI',
      'Cloud Run',
      'Cloudflare Workers',
      'TypeScript',
      'React',
      'Python',
    ],
    href: '#fraga-lagen',
    category: 'ai',
    status: 'experimental',
    code: 'https://github.com/korv9/anton-portfolio/blob/main/docs/products/allegora/allegora-gcp.md',
    pages: ['lawqa'],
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
