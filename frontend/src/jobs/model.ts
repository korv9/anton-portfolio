/** Types and pure logic of the job assistant: the joined rows and the personal statuses. */
export type FitClass = 'strong' | 'possible' | 'stretch' | 'outside'
export const CLASSES: FitClass[] = ['strong', 'possible', 'stretch', 'outside']
/** The reader's own marks on an ad: the only personal functions on the board. */
export const MINE = ['saved', 'applied', 'closed'] as const
export type Mine = (typeof MINE)[number]
/** Statuses the owner store (D1, worker/jobs.ts) accepts; older ones are read into a mark. */
export type Status =
  | 'new'
  | 'review'
  | 'interesting'
  | 'pass'
  | 'applied'
  | 'interview'
  | 'offer'
  | 'rejected'
  | 'closed'
/** A mark as the owner store writes it; none is written as 'new'. */
export const TO_STORE: Record<Mine, Status> = {
  saved: 'interesting',
  applied: 'applied',
  closed: 'closed',
}
/** A stored status as a mark: interview and offer still count as applied, a pass or no as closed. */
export const FROM_STORE: Record<Status, Mine | undefined> = {
  new: undefined,
  review: undefined,
  interesting: 'saved',
  applied: 'applied',
  interview: 'applied',
  offer: 'applied',
  pass: 'closed',
  rejected: 'closed',
  closed: 'closed',
}

export type Ad = {
  review_aliases?: string[]
  id: string
  headline: string
  employer: string
  /** A legal entity's number, the key of employers.json; null when JobTech gives none. */
  organisation_number?: string | null
  municipality: string | null
  region: string | null
  occupation: string | null
  employment_type: string | null
  working_hours: string | null
  /** JobTech workplace model label when available (Distansarbete, Hybridarbete, Arbete på plats). */
  workplace_model?: string | null
  published: string | null
  changed: string | null
  first_seen: string
  application_deadline: string | null
  removed_at: string | null
  duplicate_of: string | null
  source_url: string
  application_url: string | null
  expired: boolean
}
/** status.json (platform/gold/job_assistant/export.py `status`): what moves on every run. */
export type RunStatus = {
  fetched_until: string | null
  /** Absent in files written before it. */
  pipeline?: {
    flow: 'realtime' | 'hourly'
    last_fetch: { at: string; fetched_until: string | null } | null
    latency_minutes: { median: number | null; publications: number }
    /** Absent in files written before it. */
    last_day?: {
      /** Cycles: collects that ended well. */
      runs: number
      /** Absent in files written before it. */
      published?: number
      failed: number
      changes: number
      /** Collect to publication, over the cycles that published changes. */
      run_seconds_median: number | null
      workers_ai_neurons: number
    }
  }
  runs: { day: string; runs: number; runs_ok: number; runs_failed: number }[]
}
export type Delivered = {
  /** Releases before status.json carried its fields in ads.json (data.ts reads them there). */
  ads: {
    generated_at: string
    counts: { current: number; removed: number; duplicates: number }
    ads: Ad[]
  } & Partial<RunStatus>
  status: RunStatus
  features: Features
  /** links.json (export.py): ads only other job boards carry, without text. */
  links: { ads: LinkAd[] }
  /** The optional files that failed to load. */
  missing: Optional[]
}
/** features.json (platform/silver/job_assistant/features.py): the catalogue and each board ad's features. */
export type Feature = {
  name: string
  kind: string
  ads: number
  share: number
  open: number
  share_recent: number | null
  share_before: number | null
  roles: [string, number][]
}
export type Features = {
  window?: {
    from: string
    to: string
    days: number
    ads: number
    covered_from: string
  }
  features: Feature[]
  /** Ad id to indexes into features. */
  ads: Record<string, number[]>
  /** Per board ad its role, full remote work and seniority (platform/helpers/job_roles.py). */
  facts?: Record<string, Facts>
  /** Organisation numbers of consultancy and staffing firms (platform/silver/job_assistant/industry.py). */
  intermediaries?: string[]
}
export type WorkMode = 'remote' | 'hybrid' | 'onsite'
export type EarlyCareerEvidence = {
  assessment: 'explicitly_accessible' | 'likely_accessible'
  signals: string[]
  quote: string
  model_version: string
}
/** What an ad says about the job; false and empty facts are left out of the file. */
export type Facts = {
  role?: string
  remote?: boolean
  junior?: boolean
  /** The ad says that new graduates may apply. Not a level: a mid-level ad can say it too. */
  graduate?: boolean
  /** The words in the ad that say so. */
  graduate_quote?: string
  /** A senior or lead title. */
  senior?: boolean
  /** The most years of experience the ad asks for. */
  years?: number
  /** Lower bound when the ad states an explicit range like "1-3 years". */
  years_min?: number
  /** Upper bound when the ad states an explicit range like "1-3 years". */
  years_max?: number
  /** The level the ad asks for: junior (0-2 yrs), mid (2-4 yrs) or senior (5+ yrs). */
  experience_level?: 'junior' | 'mid' | 'senior'
  /** The evidence behind the level, or open_levels when the ad hires at several and has none. */
  level_reason?:
    | 'title'
    | 'programme'
    | 'years'
    | 'wording'
    | 'context'
    | 'ai'
    | 'open_levels'
  /** What the ad offers when it is not ordinary employment. */
  opportunity?:
    | 'internship'
    | 'lia'
    | 'thesis'
    | 'student_job'
    | 'graduate_program'
    | 'trainee'
  /** Canonical skills found in required/must-have context. */
  required?: string[]
  /** Canonical skills found in meriterande/nice-to-have context. */
  preferred?: string[]
  /** Language codes explicitly required by the ad (e.g. ['sv'], ['sv', 'en']). */
  languages?: string[]
  /** True when security clearance or citizenship is required. */
  clearance?: boolean
  /** Normalized work arrangement derived from workplace_model or description. */
  work_mode?: WorkMode
  /** Exact sentence from the ad signalling team-building or hiring expansion. */
  team_signal?: string
  /** Sprint 3.14: Quote-verified early-career accessibility evidence (experimental, feature-flagged). */
  early_career?: EarlyCareerEvidence
}
export type AdFeatures = Facts
/** employers.json (features.py): what one legal entity's own Data/IT ads say about it. */
export type Employer = {
  name: string
  /** A consultancy or staffing firm whose people work at its clients (industry.py). */
  intermediary?: boolean
  sector:
    | 'public'
    | 'company'
    | 'cooperative'
    | 'nonprofit'
    | 'partnership'
    | 'foreign'
    | 'other'
  ads: number
  open: number
  first: string
  last: string
  months: number[]
  roles: [string, number][]
  features: [string, number][]
  municipalities: [string, number][]
  median_days_up: number | null
  /** SNI industry codes from Bolagsverket's register (companies.py), when fetched. */
  sni?: { code: string; text: string | null }[]
  /** The SNI section of the main code, e.g. J Information and communication. */
  section?: { code: string; text: string } | null
  years?: CompanyYear[]
  /** Data/IT ads per publication year since 2021 (features.py `hiring`). */
  hiring?: [string, number][]
}
/** One financial year from an annual report (companies.py); a figure the report lacks is absent. */
export type CompanyYear = {
  year_end: string
  employees?: number
  revenue?: number
  profit?: number
}
/** signals.json (platform/gold/job_assistant/signals.py): the chance of a new Data/IT ad within 60 days. */
export type Signals = {
  origin: string
  horizon_days: number
  gate: { passed: boolean }
  employers: Record<
    string,
    {
      name: string
      percent: number
      open: number
      /** Open Data/IT positions on its career board; null when it has none that answered. */
      ats_open: number | null
      /** Factual triggers behind the score ('Why now?'). */
      reasons?: string[]
      /** True when a fresh external trigger exists while Platsbanken shows 0 open ads. */
      fresh_signal?: boolean
    }
  >
}
/** A TED contract award to one organisation (organisations.py); each date says what it is. */
export type Award = {
  publication_number: string
  /** Published in TED: the first day the award was public. */
  published: string
  /** The buyer's award decision, when the notice's eForms results give it. */
  decided: string | null
  /** The contract's signing, when given. */
  signed: string | null
  buyer: string | null
  buyer_number: string | null
  lots: number | null
  /** Winning organisations on the whole notice. */
  winners: number | null
  framework: boolean | null
  /** Its own winning tenders' value; null unless the notice states it per tender. */
  value: number | null
  currency: string | null
  /** eforms: read lot by lot; search: only TED's unpaired search answer. */
  source: 'eforms' | 'search'
  /** The procedure's title in TED. */
  title?: string | null
  /** framework: a framework agreement; signed: a signed contract; award: an award decision. */
  kind?: 'framework' | 'signed' | 'award'
  /** Staffing intensity: high = single-winner non-framework, medium = multi-winner, framework = ramavtal, unknown = search-only fallback. */
  intensity?: 'high' | 'medium' | 'framework' | 'unknown'
  /** The lots it won; a title where the eForms notice gives one. */
  lot_titles?: { id: string; title: string | null }[]
  /** Technologies the procurement documents name, with the words found (the job search's vocabulary). */
  skills?: { skill: string; matched: string }[]
  /** The notice in TED. */
  url?: string
  /** When this pipeline first held the notice's results. */
  first_observed?: string | null
  /** Where the contract is performed (not where buyer or supplier sit). */
  place?: {
    scope: 'national' | 'eea' | 'counties' | 'unknown'
    counties: string[]
  }
  /** Role profiles its title and descriptions read as, with the words found: a reading, not a vacancy. */
  roles?: [string, string][]
  /** AI-classified IT procurement domain (Workers AI ted_nlp.py), when available. */
  category?: string
  /** AI-classified delivery model (consultancy, managed_service, product_license, mixed), when available. */
  delivery_model?: string
}
/** A Data/IT position open on an employer's own career board on the latest day read. */
export type Position = {
  title: string
  url: string
  first_seen: string | null
  /** The role category its title reads as (helpers/job_roles.py). */
  role: string
  location: string | null
  /** Where its location names a municipality the ads name; else null. */
  municipality: string | null
  county: string | null
  /** Its level and opportunity, read from its text. */
  facts?: Facts
}
/** organisations.json (platform/gold/job_assistant/organisations.py): one entry per legal entity. */
export type Organisation = {
  name: string
  name_source: 'ads' | 'career_board' | 'ted' | 'register'
  /** SCB's registered name, as SCB writes it. */
  legal_name: string | null
  aliases: string[]
  sector: Employer['sector']
  intermediary: boolean
  /** Registration/founding date from Bolagsverket API (YYYY-MM-DD), when fetched. */
  registered_date?: string | null
  /** True when Bolagsverket reports deregistration or ongoing insolvency/restructuring. */
  insolvency_warning?: boolean
  /** Official registered business description from Bolagsverket API, when fetched. */
  business_description?: string | null
  /** Registered HQ postal city from Bolagsverket API, when fetched. */
  hq_city?: string | null
  /** Open now per watched source; null where the source does not cover it. */
  open: { ads: number; elsewhere: number; career_board: number | null }
  last_ad: string | null
  career_boards: number
  awards: Award[]
  skills?: {
    /** The technologies its own Platsbanken ads named most, with how many ads. */
    asked: [string, number][]
    /** Per technology its open ads naming it now: [Platsbanken, other job boards, career board]. */
    open: Record<string, [number, number, number]>
  }
  positions?: Position[]
}
export type Organisations = {
  generated_at: string
  /** The day each source was last observed. */
  sources: {
    ads: string | null
    elsewhere: string | null
    career_board: string | null
    ted: string | null
  }
  organisations: Record<string, Organisation>
  /** Award notices, and how many of them have their eForms results read. */
  ted_coverage?: { notices: number; eforms: number }
}
export type EmployerAwardBaseline = {
  eligible_awards: number
  followed_within_60d: number
  baseline_pre_60d: number
  post_60d_pct: number
  pre_60d_pct: number
  diff_pp: number
  avg_post_ads_60d: number
  avg_pre_ads_60d: number
  window: string
}
export type ContractJobMatchItem = {
  canonical_job_id: string
  ad_id: string
  headline: string
  municipality: string | null
  job_published_date: string | null
  days_after_award: number
  match_score: number
  evidence_tier: 'verified_reference' | 'strong_inferred' | 'weak_inferred'
  matched_skills: string[]
  competing_contracts_count: number
  is_open: boolean
}
export type JobContractMatchItem = {
  publication_number: string
  organisation_number: string
  title: string | null
  buyer: string | null
  published_date: string | null
  days_after_award: number
  match_score: number
  evidence_tier: 'verified_reference' | 'strong_inferred'
  matched_skills: string[]
  is_framework_agreement: boolean
  winners_on_notice: number
}
export type ContractMatchesFile = {
  schema_version: number
  generated_at: string
  method: string
  baselines: Record<string, EmployerAwardBaseline>
  by_contract: Record<
    string,
    { pre_award_count: number; matches: ContractJobMatchItem[] }
  >
  by_job: Record<string, JobContractMatchItem[]>
}
export type Employers = {
  months: string[]
  hiring?: { years: string[]; partial: string }
  /** Notices of redundancy per SNI 2025 section and month (varsel.py): the industry's, not the employer's. */
  varsel?: {
    months: string[]
    sections: Record<string, { name: string; months: Record<string, number> }>
  }
  method: string
  employers: Record<string, Employer>
}
/** A released file other than ads.json that could not be read; the page goes on without it. */
export type Optional = 'features' | 'links'
export type LinkAd = {
  review_aliases?: string[]
  link_id: string
  /** Canonical/safe external ID matching warehouse fact_job_ad (for Record Inspector deep links). */
  canonical_id?: string
  source_kind?: 'job_links' | 'ats' | 'jsearch'
  headline: string
  employer: string | null
  municipality: string | null
  region: string | null
  employment_type: string | null
  published: string | null
  first_seen: string
  application_deadline: string | null
  /** JobTech's short summary of the ad, contact details redacted; absent in older files. */
  brief?: string | null
  features?: string[]
  facts?: Facts
  links: { site: string; url: string }[]
  /** The legal entity its employer name ties to in the ad store; absent when none or several. */
  organisation_number?: string | null
}
export type Review = { status: Status; note: string; updated_at?: string }
export type Records = {
  reviews: Record<string, Review>
  available: boolean
  /** Why the records could not be read with a token: refused, no storage (503), or unreachable. */
  problem?: 'token' | 'storage' | 'offline'
}

/** What the owner sees when the records could not be read, as [English, Swedish]. */
export function recordsNote(p: Records['problem']): [string, string] {
  if (p === 'token')
    return [
      'The owner token was not accepted, so statuses are kept on this device only.',
      'Ägartoken godtogs inte, så status sparas bara på den här enheten.',
    ]
  if (p === 'storage')
    return [
      'The owner store is not set up yet, so statuses are kept on this device only.',
      'Ägarlagringen är inte uppsatt än, så status sparas bara på den här enheten.',
    ]
  return [
    'The owner store could not be reached just now, so statuses are kept on this device.',
    'Ägarlagringen gick inte att nå just nu, så status sparas på den här enheten.',
  ]
}

export { https } from '../links.ts'

export type VacancySource = {
  source: 'platsbanken' | 'job_links' | 'ats' | 'jsearch'
  label: string
  source_id: string
  url: string
  employer: string
  published: string | null
  first_seen: string
  match_evidence?:
    | 'canonical'
    | 'ats_requisition_id'
    | 'application_url'
    | 'employer_title_location'
}

export type Row = {
  ad: Ad
  /** Role, work mode, seniority, clearance, languages and requirements (features.json `facts`). */
  facts?: Facts
  mine?: Mine
  reviewId?: string
  features?: string[]
  required?: string[]
  preferred?: string[]
  languages?: string[]
  clearance?: boolean
  work_mode?: WorkMode
  /** Posted by a consultancy or staffing firm. */
  intermediary?: boolean
  /** An ad only other job boards carry (links.json): the boards that hold it. */
  external?: { site: string; url: string }[]
  /** JobTech's short summary of an external ad. */
  brief?: string | null
  /** Contributing source records after cross-source deduplication. */
  sources?: VacancySource[]
  /** Canonical and merged source IDs so deep links and saved marks survive merges. */
  merged_ids?: string[]
  /** Origin kind of the primary record. */
  source_kind?: 'platsbanken' | 'job_links' | 'ats' | 'jsearch'
  /** Warehouse canonical/safe external ID for Record Inspector links. */
  canonical_id?: string
}

/** Consistent open job count across EmployersView and EmployerDossier. */
export function orgOpenCount(
  org: Organisation | undefined,
  fallbackOpen = 0,
): number {
  if (!org) return fallbackOpen
  return (
    (org.open?.ads ?? 0) +
    (org.open?.elsewhere ?? 0) +
    (org.open?.career_board ?? org.positions?.length ?? 0)
  )
}

const WORKPLACE_MODE: Record<string, WorkMode> = {
  distansarbete: 'remote',
  remote: 'remote',
  hybridarbete: 'hybrid',
  hybrid: 'hybrid',
  'arbete på plats': 'onsite',
  onsite: 'onsite',
  'on-site': 'onsite',
  'on site': 'onsite',
}
const VALID_WORK_MODES = new Set<string>(['remote', 'hybrid', 'onsite'])

function stringList(v: unknown): string[] | undefined {
  if (!Array.isArray(v)) return undefined
  const out = v.filter(
    (x): x is string => typeof x === 'string' && x.length > 0,
  )
  return out.length ? out : undefined
}

export function workModeOf(
  facts?: Facts,
  workplaceModel?: string | null,
): WorkMode | undefined {
  if (facts?.work_mode && VALID_WORK_MODES.has(facts.work_mode))
    return facts.work_mode
  const mapped = workplaceModel
    ? WORKPLACE_MODE[workplaceModel.trim().toLowerCase()]
    : undefined
  if (mapped) return mapped
  return facts?.remote ? 'remote' : undefined
}

export function parseFacts(
  raw?: Facts,
  workplaceModel?: string | null,
): Facts | undefined {
  const mode = workModeOf(raw, workplaceModel)
  if (!raw && !mode) return undefined
  const required = stringList(raw?.required)
  const preferred = stringList(raw?.preferred)
  const languages = stringList(raw?.languages)
  const clearance = raw?.clearance === true ? true : undefined
  const out: Facts = {
    ...(raw?.role ? { role: raw.role } : {}),
    ...(raw?.remote ? { remote: true } : {}),
    ...(raw?.junior ? { junior: true } : {}),
    ...(raw?.graduate ? { graduate: true } : {}),
    ...(raw?.graduate_quote ? { graduate_quote: raw.graduate_quote } : {}),
    ...(raw?.senior ? { senior: true } : {}),
    ...(raw?.years != null ? { years: raw.years } : {}),
    ...(raw?.years_min != null ? { years_min: raw.years_min } : {}),
    ...(raw?.years_max != null ? { years_max: raw.years_max } : {}),
    ...(raw?.experience_level
      ? { experience_level: raw.experience_level }
      : {}),
    ...(raw?.level_reason ? { level_reason: raw.level_reason } : {}),
    ...(raw?.opportunity ? { opportunity: raw.opportunity } : {}),
    ...(raw?.team_signal ? { team_signal: raw.team_signal } : {}),
    ...(raw?.early_career &&
    typeof raw.early_career === 'object' &&
    typeof raw.early_career.quote === 'string' &&
    Array.isArray(raw.early_career.signals) &&
    raw.early_career.signals.length > 0
      ? { early_career: raw.early_career }
      : {}),
    ...(required ? { required } : {}),
    ...(preferred ? { preferred } : {}),
    ...(languages ? { languages } : {}),
    ...(clearance ? { clearance } : {}),
    ...(mode ? { work_mode: mode } : {}),
  }
  return Object.keys(out).length ? out : undefined
}

function atsPlatformLabel(url: string): string {
  const u = url.toLowerCase()
  if (u.includes('teamtailor.com') || /\/jobs\/\d+-[\w-]+/.test(u))
    return 'Teamtailor'
  if (u.includes('greenhouse.io')) return 'Greenhouse'
  if (u.includes('lever.co')) return 'Lever'
  if (u.includes('ashbyhq.com')) return 'Ashby'
  if (u.includes('smartrecruiters.com')) return 'SmartRecruiters'
  if (u.includes('recruitee.com')) return 'Recruitee'
  if (u.includes('workable.com')) return 'Workable'
  if (u.includes('personio.')) return 'Personio'
  if (u.includes('varbi.com')) return 'Varbi'
  return 'Career site'
}

function stableHash(text: string): string {
  let h = 2166136261
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i)
    h = Math.imul(h, 16777619)
  }
  return (h >>> 0).toString(16).padStart(8, '0')
}

function titleSkills(title: string, catalogue: string[]): string[] {
  if (!title || !catalogue.length) return []
  const lower = title.toLowerCase()
  return catalogue.filter((name) => {
    const escaped = name.toLowerCase().replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    return new RegExp(`(^|[^a-z0-9])${escaped}($|[^a-z0-9])`, 'i').test(lower)
  })
}

const SUPPORT_ROLE_RE =
  /\b(?:service\s*desk|servicedesk|help\s*desk|helpdesk|supporttekniker|it[- ]?support|teknisk support|supportmedarbetare|supportkonsult|supportansvarig|supportchef|it[- ]?tekniker|datatekniker|pc[- ]?tekniker|onsite[- ]?tekniker|first[- ]?line|second[- ]?line|1st[- ]?line|2nd[- ]?line|deskside|desktop support|application support|applikationssupport|kundsupport|kundtjänst|användarsupport|drifttekniker)\b/i

const DEV_KEEP_RE =
  /\b(?:\w*utvecklare|developer|software engineer|data engineer|ml engineer|analytics engineer|devops|architect|arkitekt|programmerare)\b/i

function isItSupportAd(
  headline: string,
  occupation?: string | null,
  role?: string,
): boolean {
  if (role === 'it_support') return true
  if (DEV_KEEP_RE.test(headline)) return false
  return (
    SUPPORT_ROLE_RE.test(headline) ||
    Boolean(occupation && SUPPORT_ROLE_RE.test(occupation))
  )
}

/**
 * The board's rows: every open ad (not removed, not expired, not a duplicate), and any other ad
 * the reader has marked, plus external links (JobAd Links / ATS / JSearch) and verified career-board
 * positions from organisations.json when loaded.
 */
export function rows(
  d: Delivered,
  mine: Record<string, Mine>,
  orgs?: Organisations | null,
): Row[] {
  const names = d.features.features.map((f) => f.name)
  const middle = new Set(d.features.intermediaries)
  // Keep the original D1/localStorage key on edits. Never choose between conflicting reviews.
  function review(id: string, aliases: string[] = []) {
    const saved = aliases.filter((key) => mine[key])
    const reviewId = !mine[id] && saved.length === 1 ? saved[0] : id
    return { reviewId, mine: mine[reviewId], merged_ids: [id, ...aliases] }
  }
  const platsbanken: Row[] = d.ads.ads.flatMap((ad): Row[] => {
    const record = review(ad.id, ad.review_aliases)
    if (!((!ad.removed_at && !ad.expired && !ad.duplicate_of) || record.mine))
      return []
    const facts = parseFacts(d.features.facts?.[ad.id], ad.workplace_model)
    const src: VacancySource = {
      source: 'platsbanken',
      label: 'Platsbanken',
      source_id: ad.id,
      url: ad.application_url ?? ad.source_url,
      employer: ad.employer,
      published: ad.published,
      first_seen: ad.first_seen,
      match_evidence: 'canonical',
    }
    return [
      {
        ad,
        facts,
        ...record,
        features:
          d.features.ads[ad.id]?.map((i) => names[i]) ??
          (names.length ? [] : undefined),
        ...(facts?.required ? { required: facts.required } : {}),
        ...(facts?.preferred ? { preferred: facts.preferred } : {}),
        ...(facts?.languages ? { languages: facts.languages } : {}),
        ...(facts?.clearance ? { clearance: true } : {}),
        ...(facts?.work_mode ? { work_mode: facts.work_mode } : {}),
        intermediary: middle.has(ad.organisation_number ?? ''),
        source_kind: 'platsbanken',
        sources: [src],
      },
    ]
  })

  const linkRows: Row[] = (d.links?.ads ?? []).map((a) => {
    const facts = parseFacts(a.facts)
    const id = `links-${a.link_id}`
    const kind = a.source_kind ?? 'job_links'
    const label =
      a.links[0]?.site || (kind === 'ats' ? 'Career site' : 'JobAd Links')
    const src: VacancySource = {
      source: kind,
      label,
      source_id: id,
      url: a.links[0].url,
      employer: a.employer ?? '',
      published: a.published,
      first_seen: a.first_seen,
      match_evidence: 'canonical',
    }
    return {
      ad: {
        id,
        headline: a.headline,
        employer: a.employer ?? '',
        municipality: a.municipality,
        region: a.region,
        occupation: null,
        employment_type: a.employment_type,
        working_hours: null,
        published: a.published,
        changed: null,
        first_seen: a.first_seen,
        application_deadline: a.application_deadline,
        removed_at: null,
        duplicate_of: null,
        source_url: a.links[0].url,
        application_url: a.links[0].url,
        expired: false,
        organisation_number: a.organisation_number ?? null,
      },
      ...review(id, a.review_aliases),
      facts,
      ...(facts?.required ? { required: facts.required } : {}),
      ...(facts?.preferred ? { preferred: facts.preferred } : {}),
      ...(facts?.languages ? { languages: facts.languages } : {}),
      ...(facts?.clearance ? { clearance: true } : {}),
      ...(facts?.work_mode ? { work_mode: facts.work_mode } : {}),
      features: a.features,
      external: a.links,
      brief: a.brief,
      intermediary: middle.has(a.organisation_number ?? ''),
      source_kind: kind,
      canonical_id: a.canonical_id,
      sources: [src],
    }
  })

  // Surface verified ATS career-board positions from organisations.json if not already in links.json
  const seenUrls = new Set<string>(
    linkRows.map((r) =>
      r.ad.source_url.split('?')[0].replace(/\/$/, '').toLowerCase(),
    ),
  )
  const atsRows: Row[] = []
  if (orgs?.organisations) {
    for (const [orgNum, org] of Object.entries(orgs.organisations)) {
      for (const pos of org.positions ?? []) {
        if (!pos.url?.startsWith('https://')) continue
        const normUrl = pos.url.split('?')[0].replace(/\/$/, '').toLowerCase()
        if (seenUrls.has(normUrl)) continue
        seenUrls.add(normUrl)
        const id = `ats-${stableHash(normUrl)}`
        const site = atsPlatformLabel(pos.url)
        const firstSeen = pos.first_seen ?? orgs.sources.career_board ?? ''
        const feats = titleSkills(pos.title, names)
        const src: VacancySource = {
          source: 'ats',
          label: site,
          source_id: id,
          url: pos.url,
          employer: org.name,
          published: null,
          first_seen: firstSeen,
          match_evidence: 'canonical',
        }
        atsRows.push({
          ad: {
            id,
            headline: pos.title,
            employer: org.name,
            organisation_number: orgNum,
            municipality: pos.municipality,
            region: pos.county,
            occupation: null,
            employment_type: null,
            working_hours: null,
            published: null,
            changed: null,
            first_seen: firstSeen,
            application_deadline: null,
            removed_at: null,
            duplicate_of: null,
            source_url: pos.url,
            application_url: pos.url,
            expired: false,
          },
          mine: mine[id],
          facts: parseFacts({ ...pos.facts, role: pos.role }),
          features: feats.length ? feats : undefined,
          external: [{ site, url: pos.url }],
          intermediary: Boolean(org.intermediary || middle.has(orgNum)),
          source_kind: 'ats',
          sources: [src],
          merged_ids: [id],
        })
      }
    }
  }

  return [...platsbanken, ...linkRows, ...atsRows].filter(
    (r) =>
      r.mine || !isItSupportAd(r.ad.headline, r.ad.occupation, r.facts?.role),
  )
}

export type ExpTone = 'junior' | 'mid' | 'senior' | 'student' | 'none'

/** Opportunities only students can take. Trainee and graduate programmes are first jobs. */
const STUDENT_ONLY = new Set(['internship', 'lia', 'thesis', 'student_job'])

/** The brick colour of an ad. The level is the platform's (helpers/job_roles.py), never worked out
 * again here, and a student opportunity is its own colour so it cannot pass for junior employment. */
export function expTone(facts?: Facts): ExpTone {
  if (facts?.opportunity && STUDENT_ONLY.has(facts.opportunity))
    return 'student'
  return facts?.experience_level ?? 'none'
}

export const ROLE_NAMES: Record<string, [string, string]> = {
  data_engineering: ['Data Engineering', 'Data Engineering'],
  analytics_engineering: ['Analytics Engineering', 'Analytics Engineering'],
  applied_ai: ['Applied AI', 'Tillämpad AI'],
  ml_engineering: ['ML Engineering', 'ML Engineering'],
  python_backend: ['Python Backend', 'Python-backend'],
  bi: ['BI', 'BI'],
  data_analysis: ['Data Analysis', 'Dataanalys'],
  fullstack: ['Full stack', 'Fullstack'],
  frontend: ['Frontend', 'Frontend'],
  other: ['Other', 'Annat'],
}
