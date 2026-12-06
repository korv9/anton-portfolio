/**
 * Evidence-backed contract-to-vacancy linker & chronological early-signal evaluator.
 *
 * Three strict evidence levels:
 *  - 'hiring_for_contract'  ("Hiring for this contract"): employer or attributable source explicitly
 *    states recruitment is for the identifiable assignment (contract ID or named buyer + distinctive
 *    deliverable/project in hiring context).
 *  - 'likely_contract_match' ("Likely contract match"): supplier identity + plausible post-award
 *    timing + multiple distinctive non-generic assignment details agree (generic tech/city overlap
 *    like "Azure" + "Stockholm" alone is rejected; framework placement alone is insufficient).
 *  - 'advertised_after_award' ("Advertised after award"): supplier identity + verified post-award
 *    publication date, but assignment cannot be identified. Shown on employer timeline only;
 *    strictly excluded from confirmed contract-linked vacancy counts.
 */
import { l } from '../i18n.ts'
import type { Award, Organisation, Organisations, Row } from './model.ts'

export type EvidenceLevel =
  'hiring_for_contract' | 'likely_contract_match' | 'advertised_after_award'

export type ContractKindLabel =
  | 'call_off'
  | 'signed_contract'
  | 'award'
  | 'framework'
  | 'tender'
  | 'private_contract'

export type DateRecord = {
  value: string
  kind: 'award' | 'decided' | 'signed' | 'first_observed' | 'published'
  source: string
}

export type ContractVacancyLink = {
  /** Deterministic stable ID: `${vacancyId}::${publicationNumber}` */
  id: string
  vacancyId: string
  publicationNumber: string
  supplierOrgNumber: string
  supplierName: string
  buyerName: string | null
  contractTitle: string
  contractKind: ContractKindLabel
  contractUrl: string | null
  vacancyUrl: string | null
  level: EvidenceLevel
  score: number
  /** Exact days from reference contract date to original vacancy publication date (null if unknown). */
  daysAfterEvent: number | null
  eventMeasured: 'award' | 'decided' | 'signed' | 'announcement' | null
  contractDates: DateRecord[]
  vacancyDates: DateRecord[]
  matchedSignals: string[]
  /** Exact excerpt from vacancy text supporting the link when available. */
  excerpt: string | null
  /** Explicit statement of what remains unconfirmed for non-confirmed levels. */
  unresolved: string | null
}

export type VacancyContractLinks = {
  vacancyId: string
  /** Confirmed or likely links (eligible for vacancy-level display & counts). */
  linked: ContractVacancyLink[]
  /** Timeline-only observations (excluded from confirmed contract-linked counts). */
  timelineOnly: ContractVacancyLink[]
  /** Top link across linked (or null if none). */
  primary: ContractVacancyLink | null
}

export type EmployerContractTimeline = {
  award: Award
  contractKind: ContractKindLabel
  contractTitle: string
  referenceDate: string | null
  referenceEvent: 'signed' | 'decided' | 'award' | null
  beforeAds: { row: Row; daysBefore: number }[]
  afterAds: { row: Row; daysAfter: number; link: ContractVacancyLink }[]
  undatedAds: Row[]
}

export type HistoricalSignalEval = {
  mode: 'prospective' | 'retrospective' | 'mixed'
  followUpDays: number
  datasetEndDate: string
  eligibleContracts: number
  incompleteFollowUp: number
  followedByRelevantAd: number
  shareFollowed: number | null
  linkedToContract: number
  followedByJuniorAd: number
  medianDaysToFirstAd: number | null
  /** Post-award ad rate per 60d vs. supplier's own pre-award ad rate per 60d in the same role family. */
  postAwardRatePerWindow: number | null
  baselineRatePerWindow: number | null
  sparseWarning: boolean
  prospectiveCount: number
  retrospectiveCount: number
}

/** Generic terms that MUST NOT by themselves promote a link to 'likely_contract_match'. */
const GENERIC_TERMS = new Set([
  'azure',
  'aws',
  'gcp',
  'cloud',
  'python',
  'java',
  'sql',
  'react',
  'javascript',
  'typescript',
  'kubernetes',
  'docker',
  'linux',
  'git',
  'agile',
  'scrum',
  'devops',
  'ci/cd',
  'stockholm',
  'göteborg',
  'malmö',
  'sverige',
  'sweden',
  'remote',
  'hybrid',
  'konsult',
  'konsulter',
  'konsulttjänster',
  'utvecklare',
  'systemutvecklare',
  'systemutveckling',
  'it',
  'data',
  'digital',
  'support',
  'förvaltning',
  'ramavtal',
  'upphandling',
  'avtal',
  'tjänster',
  'resurskonsulter',
  'kompetensförsörjning',
  'projekt',
  'uppdrag',
  'teknik',
  'lösning',
  'plattform',
  'system',
  'drift',
  'säkerhet',
  'test',
  'analys',
  'utveckling',
  'ab',
  'kommun',
  'region',
  'statens',
  'myndighet',
  'för',
  'och',
  'med',
  'till',
  'inom',
  'avseende',
  'specifik',
  'call',
  'for',
  'competition',
  'services',
  'solution',
  'management',
  'the',
  'and',
  'with',
])

const HIRING_PURPOSE_RE =
  /(?:söker|rekryterar|behöver|anställer|till\s+vårt\s+(?:nya\s+)?uppdrag|för\s+(?:vårt\s+)?(?:nya\s+)?(?:uppdrag|avtal|kontrakt|avrop)|hiring\s+for|recruiting\s+for|new\s+contract\s+with|won\s+(?:a\s+)?contract)/i

function isoDay(s: string | null | undefined): string | null {
  if (!s) return null
  const m = s.match(/^(\d{4}-\d{2}-\d{2})/)
  return m ? m[1] : null
}

function diffDays(laterIso: string, earlierIso: string): number {
  const a = Date.parse(`${laterIso}T12:00:00Z`)
  const b = Date.parse(`${earlierIso}T12:00:00Z`)
  return Math.round((a - b) / 86_400_000)
}

export function classifyContractKind(award: Award): ContractKindLabel {
  const title = (
    award.title ??
    award.lot_titles?.[0]?.title ??
    ''
  ).toLowerCase()
  if (/\b(?:avrop|call[- ]?off|förnyad konkurrensutsättning)\b/i.test(title)) {
    return 'call_off'
  }
  if (award.kind === 'framework' || award.framework === true) {
    return 'framework'
  }
  if (award.kind === 'signed' || award.signed) {
    return 'signed_contract'
  }
  if (award.source === 'eforms' || award.kind === 'award' || award.decided) {
    return 'award'
  }
  return 'award'
}

export function contractTitleOf(award: Award): string {
  return (
    award.title ||
    award.lot_titles?.find((lt) => lt.title)?.title ||
    l('Public IT contract award', 'Offentligt IT-kontrakt')
  )
}

function referenceEventOf(award: Award): {
  date: string | null
  event: 'signed' | 'decided' | 'award' | null
} {
  const signed = isoDay(award.signed)
  if (signed) return { date: signed, event: 'signed' }
  const decided = isoDay(award.decided)
  if (decided) return { date: decided, event: 'decided' }
  const published = isoDay(award.published)
  if (published) return { date: published, event: 'award' }
  return { date: null, event: null }
}

function collectContractDates(award: Award): DateRecord[] {
  const out: DateRecord[] = []
  const src = award.source === 'eforms' ? 'TED eForms' : 'TED'
  if (isoDay(award.decided))
    out.push({ value: isoDay(award.decided)!, kind: 'decided', source: src })
  if (isoDay(award.signed))
    out.push({ value: isoDay(award.signed)!, kind: 'signed', source: src })
  if (isoDay(award.published))
    out.push({ value: isoDay(award.published)!, kind: 'award', source: src })
  if (isoDay(award.first_observed))
    out.push({
      value: isoDay(award.first_observed)!,
      kind: 'first_observed',
      source: 'pipeline',
    })
  return out
}

function collectVacancyDates(row: Row): DateRecord[] {
  const out: DateRecord[] = []
  const src =
    row.sources?.[0]?.source === 'platsbanken'
      ? 'Platsbanken'
      : (row.sources?.[0]?.source ?? 'Job board')
  if (isoDay(row.ad.published))
    out.push({
      value: isoDay(row.ad.published)!,
      kind: 'published',
      source: src,
    })
  if (isoDay(row.ad.first_seen))
    out.push({
      value: isoDay(row.ad.first_seen)!,
      kind: 'first_observed',
      source: 'pipeline',
    })
  return out
}

/** Extract distinctive (non-generic) deliverable/project tokens from contract title & lot titles. */
function distinctiveTokens(text: string): string[] {
  const raw = text
    .toLowerCase()
    .replace(/[^a-zåäö0-9_-]+/gi, ' ')
    .split(/\s+/)
    .filter((w) => w.length >= 3 && !GENERIC_TERMS.has(w) && !/^\d+$/.test(w))
  return [...new Set(raw)]
}

function normalizeBuyerTokens(buyer: string | null): string[] {
  if (!buyer) return []
  const cleaned = buyer
    .toLowerCase()
    .replace(/[-–—,]/g, ' ')
    .replace(
      /\b(serviceförvaltningen|trafiknämnden|styrelsen|ab|aktiebolag|statens)\b/gi,
      ' ',
    )
    .trim()
  const parts = cleaned.split(/\s+/).filter((w) => w.length >= 4)
  return [...new Set(parts)]
}

function extractSentenceContaining(
  text: string,
  needle: string,
): string | null {
  if (!text || !needle) return null
  const idx = text.toLowerCase().indexOf(needle.toLowerCase())
  if (idx < 0) return null
  const start = Math.max(0, text.lastIndexOf('.', idx) + 1)
  const endDot = text.indexOf('.', idx + needle.length)
  const end =
    endDot >= 0
      ? Math.min(text.length, endDot + 1)
      : Math.min(text.length, idx + 160)
  return text.slice(start, end).trim().slice(0, 220)
}

/**
 * Evaluate a single (vacancy, supplierOrg, award) candidate pair.
 * Returns null if the vacancy does not belong to the supplier or has no valid relationship.
 */
export function evaluateContractVacancyPair(
  row: Row,
  supplierOrgNumber: string,
  supplierOrg: Organisation,
  award: Award,
  adText?: string | null,
): ContractVacancyLink | null {
  // 1. Strict supplier identity check: MUST match supplier org number (never buyer!)
  const adOrg = row.ad.organisation_number ?? null
  if (adOrg) {
    if (adOrg !== supplierOrgNumber) return null
    // Guard against buyer mistaken for hiring supplier
    if (
      award.buyer_number &&
      adOrg === award.buyer_number &&
      adOrg !== supplierOrgNumber
    ) {
      return null
    }
  } else {
    // Fallback to verified alias match only when org number is absent on the ad
    const adEmp = row.ad.employer.trim().toLowerCase()
    const validNames = new Set(
      [supplierOrg.name, supplierOrg.legal_name, ...(supplierOrg.aliases ?? [])]
        .filter((x): x is string => Boolean(x))
        .map((x) => x.trim().toLowerCase()),
    )
    if (!validNames.has(adEmp)) return null
  }

  const text = `${row.ad.headline}\n${adText ?? ''}`
  const textLower = text.toLowerCase()
  const kind = classifyContractKind(award)
  const title = contractTitleOf(award)
  const ref = referenceEventOf(award)
  const adPub = isoDay(row.ad.published)
  const adFirstSeen = isoDay(row.ad.first_seen)

  // Detect republished pre-award ad: if first_seen or original publication date is BEFORE the contract
  // reference date, it cannot be counted as "published after award" (unless explicitly naming the contract).
  const daysAfterEvent = ref.date && adPub ? diffDays(adPub, ref.date) : null
  const firstSeenBeforeAward =
    ref.date && adFirstSeen ? diffDays(adFirstSeen, ref.date) < -14 : false

  const matchedSignals: string[] = []
  let excerpt: string | null = null

  // Signal A: Explicit contract / publication number in ad text
  const pubNum = award.publication_number?.trim()
  const hasContractId = Boolean(
    pubNum && pubNum.length >= 6 && textLower.includes(pubNum.toLowerCase()),
  )
  if (hasContractId && pubNum) {
    matchedSignals.push(`Contract ID ${pubNum}`)
    excerpt = extractSentenceContaining(text, pubNum)
  }

  // Signal B: Named buyer in ad text
  const buyerFull = award.buyer?.trim() ?? ''
  const buyerTokens = normalizeBuyerTokens(award.buyer)
  const buyerHit =
    (buyerFull.length >= 5 && textLower.includes(buyerFull.toLowerCase())) ||
    (buyerTokens.length > 0 && buyerTokens.every((t) => textLower.includes(t)))
  if (buyerHit && buyerFull) {
    matchedSignals.push(`Named buyer (${buyerFull})`)
    if (!excerpt) {
      excerpt = extractSentenceContaining(text, buyerTokens[0] ?? buyerFull)
    }
  }

  // Signal C: Distinctive (non-generic) deliverable/project tokens from contract title
  const contractTokens = distinctiveTokens(
    `${title} ${(award.lot_titles ?? []).map((lt) => lt.title ?? '').join(' ')}`,
  )
  const matchedDeliverables = contractTokens.filter((tok) => {
    const re = new RegExp(
      `\\b${tok.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`,
      'i',
    )
    return re.test(text)
  })
  if (matchedDeliverables.length > 0) {
    matchedSignals.push(
      `Distinctive deliverable (${matchedDeliverables.slice(0, 3).join(', ')})`,
    )
    if (!excerpt) {
      excerpt = extractSentenceContaining(text, matchedDeliverables[0])
    }
  }

  // Signal D: Role family overlap (supporting, never sufficient alone)
  const awardRoles = new Set((award.roles ?? []).map(([r]) => r))
  const roleOverlap = Boolean(row.facts?.role && awardRoles.has(row.facts.role))
  if (roleOverlap && row.facts?.role) {
    matchedSignals.push(`Role family (${row.facts.role.replace(/_/g, ' ')})`)
  }

  // Signal E: County overlap (supporting, never sufficient alone)
  const countyOverlap = Boolean(
    row.ad.region &&
    award.place?.counties?.some(
      (c) => c.toLowerCase() === row.ad.region!.toLowerCase(),
    ),
  )
  if (countyOverlap && row.ad.region) {
    matchedSignals.push(`Work location (${row.ad.region})`)
  }

  // Signal F: Explicit hiring purpose wording
  const hasHiringPurpose = HIRING_PURPOSE_RE.test(text)

  // Determine strict evidence level
  let level: EvidenceLevel | null = null
  let unresolved: string | null = null
  let score = 0

  // Level 1: "Hiring for this contract"
  if (
    hasContractId ||
    (buyerHit &&
      matchedDeliverables.length >= 1 &&
      hasHiringPurpose &&
      kind !== 'framework')
  ) {
    level = 'hiring_for_contract'
    score = 100 + matchedDeliverables.length * 10 + (hasContractId ? 25 : 0)
    unresolved = null
  }
  // Level 2: "Likely contract match"
  // Requires non-framework assignment (or call-off), plausible post-award timing (not republished pre-award),
  // and multiple distinctive signals (buyer + deliverable, or 2+ distinctive deliverables + role/location).
  else if (
    kind !== 'framework' &&
    !firstSeenBeforeAward &&
    (daysAfterEvent == null ||
      (daysAfterEvent >= -14 && daysAfterEvent <= 180)) &&
    ((buyerHit && (matchedDeliverables.length >= 1 || roleOverlap)) ||
      (matchedDeliverables.length >= 2 &&
        (roleOverlap || countyOverlap || hasHiringPurpose)) ||
      (matchedDeliverables.length >= 1 && roleOverlap && countyOverlap))
  ) {
    level = 'likely_contract_match'
    score =
      60 +
      (buyerHit ? 20 : 0) +
      matchedDeliverables.length * 10 +
      (roleOverlap ? 8 : 0) +
      (countyOverlap ? 6 : 0)
    unresolved = l(
      'The employer has not explicitly confirmed that this opening is for this contract.',
      'Arbetsgivaren har inte uttryckligen bekräftat att annonsen gäller just detta kontrakt.',
    )
  }
  // Level 3: "Advertised after award" (timeline observation only; requires verified publication date AFTER award)
  else if (
    daysAfterEvent != null &&
    daysAfterEvent >= 0 &&
    daysAfterEvent <= 180 &&
    !firstSeenBeforeAward
  ) {
    level = 'advertised_after_award'
    score =
      Math.max(10, 40 - Math.floor(daysAfterEvent / 10)) + (roleOverlap ? 5 : 0)
    unresolved =
      kind === 'framework'
        ? l(
            'Framework agreement placement does not confirm a specific call-off or assignment.',
            'En plats på ett ramavtal bekräftar inte ett specifikt avrop eller uppdrag.',
          )
        : l(
            'Timing follows the award, but the ad does not identify this specific assignment.',
            'Tidpunkten följer efter tilldelningen, men annonsen identifierar inte just detta uppdrag.',
          )
  }

  if (!level) return null

  return {
    id: `${row.ad.id}::${award.publication_number}`,
    vacancyId: row.ad.id,
    publicationNumber: award.publication_number,
    supplierOrgNumber,
    supplierName: supplierOrg.name,
    buyerName: award.buyer,
    contractTitle: title,
    contractKind: kind,
    contractUrl: award.url ?? null,
    vacancyUrl: row.ad.application_url ?? row.ad.source_url ?? null,
    level,
    score,
    daysAfterEvent,
    eventMeasured: ref.event,
    contractDates: collectContractDates(award),
    vacancyDates: collectVacancyDates(row),
    matchedSignals,
    excerpt,
    unresolved,
  }
}

/** Find all evidence-backed links (preserving competing candidate contracts) for a single vacancy. */
export function linksForVacancy(
  row: Row,
  orgs: Organisations | null,
  adText?: string | null,
): VacancyContractLinks {
  const empty: VacancyContractLinks = {
    vacancyId: row.ad.id,
    linked: [],
    timelineOnly: [],
    primary: null,
  }
  if (!orgs?.organisations) return empty

  const orgNum = row.ad.organisation_number
  let entries: [string, Organisation][] = []
  if (orgNum && orgs.organisations[orgNum]) {
    entries = [[orgNum, orgs.organisations[orgNum]]]
  } else {
    const adEmp = row.ad.employer.trim().toLowerCase()
    for (const [k, org] of Object.entries(orgs.organisations)) {
      if (!org.awards?.length) continue
      const names = [org.name, org.legal_name, ...(org.aliases ?? [])]
        .filter((x): x is string => Boolean(x))
        .map((x) => x.trim().toLowerCase())
      if (names.includes(adEmp)) {
        entries.push([k, org])
        break
      }
    }
  }

  const seenPubs = new Set<string>()
  const linked: ContractVacancyLink[] = []
  const timelineOnly: ContractVacancyLink[] = []

  for (const [sOrgNum, sOrg] of entries) {
    for (const award of sOrg.awards ?? []) {
      if (!award.publication_number || seenPubs.has(award.publication_number))
        continue
      const link = evaluateContractVacancyPair(
        row,
        sOrgNum,
        sOrg,
        award,
        adText,
      )
      if (!link) continue
      seenPubs.add(award.publication_number)
      if (
        link.level === 'hiring_for_contract' ||
        link.level === 'likely_contract_match'
      ) {
        linked.push(link)
      } else {
        timelineOnly.push(link)
      }
    }
  }

  linked.sort((a, b) => b.score - a.score)
  timelineOnly.sort(
    (a, b) => (a.daysAfterEvent ?? 999) - (b.daysAfterEvent ?? 999),
  )

  return {
    vacancyId: row.ad.id,
    linked,
    timelineOnly,
    primary: linked[0] ?? null,
  }
}

/** Build employer before/after timelines for every award won by an organisation (deduplicated by vacancy ID). */
export function buildEmployerTimelines(
  orgNumber: string,
  org: Organisation,
  employerRows: Row[],
  texts?: Record<string, string>,
): EmployerContractTimeline[] {
  const uniqueRows = new Map<string, Row>()
  for (const r of employerRows) {
    if (!uniqueRows.has(r.ad.id)) uniqueRows.set(r.ad.id, r)
  }
  const rows = [...uniqueRows.values()]

  return [...(org.awards ?? [])]
    .sort((a, b) => (b.published || '').localeCompare(a.published || ''))
    .map((award) => {
      const ref = referenceEventOf(award)
      const beforeAds: { row: Row; daysBefore: number }[] = []
      const afterAds: {
        row: Row
        daysAfter: number
        link: ContractVacancyLink
      }[] = []
      const undatedAds: Row[] = []

      for (const r of rows) {
        const pub = isoDay(r.ad.published)
        if (!pub) {
          undatedAds.push(r)
          continue
        }
        if (!ref.date) continue
        const delta = diffDays(pub, ref.date)
        if (delta < 0 && delta >= -120) {
          beforeAds.push({ row: r, daysBefore: Math.abs(delta) })
        } else if (delta >= 0 && delta <= 180) {
          const link = evaluateContractVacancyPair(
            r,
            orgNumber,
            org,
            award,
            texts?.[r.ad.id],
          )
          if (link) afterAds.push({ row: r, daysAfter: delta, link })
        }
      }

      beforeAds.sort((a, b) => a.daysBefore - b.daysBefore)
      afterAds.sort((a, b) => a.daysAfter - b.daysAfter)

      return {
        award,
        contractKind: classifyContractKind(award),
        contractTitle: contractTitleOf(award),
        referenceDate: ref.date,
        referenceEvent: ref.event,
        beforeAds,
        afterAds,
        undatedAds,
      }
    })
}

function isJuniorVacancy(r: Row): boolean {
  const f = r.facts
  if (!f) return false
  if (f.experience_level) return f.experience_level === 'junior'
  const minY = f.years_min ?? f.years
  return !f.senior && (Boolean(f.junior) || (minY != null && minY <= 2))
}

/**
 * Chronological historical evaluation of whether contracts provide an early advertising signal.
 * At each contract's availability date, uses only information available by that date, checks whether
 * a unique relevant vacancy appeared within `followUpDays`, and compares against that supplier's
 * own pre-award advertising rate in the preceding window of equal length.
 */
export function evaluateContractSignals(
  orgs: Organisations,
  rows: Row[],
  datasetEndDate: string,
  followUpDays = 60,
  texts?: Record<string, string>,
): HistoricalSignalEval {
  const uniqueById = new Map<string, Row>()
  for (const r of rows) {
    if (!uniqueById.has(r.ad.id)) uniqueById.set(r.ad.id, r)
  }
  const byOrg = new Map<string, Row[]>()
  for (const r of uniqueById.values()) {
    const on = r.ad.organisation_number
    if (!on) continue
    const list = byOrg.get(on)
    if (list) list.push(r)
    else byOrg.set(on, [r])
  }

  let eligibleContracts = 0
  let incompleteFollowUp = 0
  let followedByRelevantAd = 0
  let linkedToContract = 0
  let followedByJuniorAd = 0
  let prospectiveCount = 0
  let retrospectiveCount = 0
  let totalPostAds = 0
  let totalPreAds = 0
  const daysToFirst: number[] = []

  const endIso = isoDay(datasetEndDate) ?? new Date().toISOString().slice(0, 10)

  for (const [orgNum, org] of Object.entries(orgs.organisations)) {
    if (!org.awards?.length) continue
    const supplierAds = byOrg.get(orgNum) ?? []

    for (const award of org.awards) {
      const pubDate = isoDay(award.published)
      const obsDate = isoDay(award.first_observed)
      // Prospective only when the pipeline genuinely observed the notice within 14 days of TED publication;
      // otherwise classify as a retrospective reconstruction anchored on TED publication date.
      const isProspective = Boolean(
        obsDate &&
        pubDate &&
        diffDays(obsDate, pubDate) >= 0 &&
        diffDays(obsDate, pubDate) <= 14,
      )
      const availDate = isProspective ? obsDate : (pubDate ?? obsDate)
      if (!availDate) continue

      const daysAvailable = diffDays(endIso, availDate)
      if (daysAvailable < followUpDays) {
        incompleteFollowUp++
        continue
      }

      eligibleContracts++
      if (isProspective) prospectiveCount++
      else retrospectiveCount++

      const awardRoles = new Set((award.roles ?? []).map(([r]) => r))
      const matchesRole = (r: Row) =>
        awardRoles.size === 0 || !r.facts?.role || awardRoles.has(r.facts.role)

      const postAds: { row: Row; delta: number }[] = []
      let preCount = 0

      for (const r of supplierAds) {
        const pub = isoDay(r.ad.published)
        if (!pub) continue
        if (!matchesRole(r)) continue
        const delta = diffDays(pub, availDate)
        if (delta > 0 && delta <= followUpDays) {
          postAds.push({ row: r, delta })
        } else if (delta < 0 && delta >= -followUpDays) {
          preCount++
        }
      }

      totalPostAds += postAds.length
      totalPreAds += preCount

      if (postAds.length > 0) {
        followedByRelevantAd++
        postAds.sort((a, b) => a.delta - b.delta)
        daysToFirst.push(postAds[0].delta)
        if (postAds.some((p) => isJuniorVacancy(p.row))) {
          followedByJuniorAd++
        }
        const hasConfirmedOrLikely = postAds.some((p) => {
          const link = evaluateContractVacancyPair(
            p.row,
            orgNum,
            org,
            award,
            texts?.[p.row.ad.id],
          )
          return (
            link?.level === 'hiring_for_contract' ||
            link?.level === 'likely_contract_match'
          )
        })
        if (hasConfirmedOrLikely) linkedToContract++
      }
    }
  }

  daysToFirst.sort((a, b) => a - b)
  const medianDaysToFirstAd =
    daysToFirst.length === 0
      ? null
      : daysToFirst.length % 2 === 1
        ? daysToFirst[Math.floor(daysToFirst.length / 2)]
        : Math.round(
            (daysToFirst[daysToFirst.length / 2 - 1] +
              daysToFirst[daysToFirst.length / 2]) /
              2,
          )

  const mode: HistoricalSignalEval['mode'] =
    prospectiveCount > 0 && retrospectiveCount > 0
      ? 'mixed'
      : prospectiveCount > 0
        ? 'prospective'
        : 'retrospective'

  return {
    mode,
    followUpDays,
    datasetEndDate: endIso,
    eligibleContracts,
    incompleteFollowUp,
    followedByRelevantAd,
    shareFollowed:
      eligibleContracts > 0 ? followedByRelevantAd / eligibleContracts : null,
    linkedToContract,
    followedByJuniorAd,
    medianDaysToFirstAd,
    postAwardRatePerWindow:
      eligibleContracts > 0 ? totalPostAds / eligibleContracts : null,
    baselineRatePerWindow:
      eligibleContracts > 0 ? totalPreAds / eligibleContracts : null,
    sparseWarning: eligibleContracts < 20 || followedByRelevantAd < 5,
    prospectiveCount,
    retrospectiveCount,
  }
}

export function evidenceLevelLabel(level: EvidenceLevel): string {
  if (level === 'hiring_for_contract')
    return l('Hiring for this contract', 'Rekryterar för detta kontrakt')
  if (level === 'likely_contract_match')
    return l('Likely contract match', 'Trolig kontraktskoppling')
  return l('Advertised after award', 'Annonserad efter tilldelning')
}

export function intervalLabel(link: ContractVacancyLink): string | null {
  if (link.daysAfterEvent == null || !link.eventMeasured) return null
  const evEn =
    link.eventMeasured === 'signed'
      ? 'signing'
      : link.eventMeasured === 'decided'
        ? 'award decision'
        : 'award'
  const evSv =
    link.eventMeasured === 'signed'
      ? 'signering'
      : link.eventMeasured === 'decided'
        ? 'tilldelningsbeslut'
        : 'tilldelning'
  if (link.daysAfterEvent === 0)
    return l(
      `Published same day as ${evEn}`,
      `Publicerad samma dag som ${evSv}`,
    )
  if (link.daysAfterEvent > 0)
    return l(
      `Published ${link.daysAfterEvent} days after ${evEn}`,
      `Publicerad ${link.daysAfterEvent} dagar efter ${evSv}`,
    )
  return l(
    `Published ${Math.abs(link.daysAfterEvent)} days before ${evEn}`,
    `Publicerad ${Math.abs(link.daysAfterEvent)} dagar före ${evSv}`,
  )
}
