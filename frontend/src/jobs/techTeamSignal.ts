/**
 * "Internal tech team vs. Consultants" signal for EmployerDossier:
 * Combines 3 evidence sources already present in the frontend bundle:
 *   1. Historical & open direct Data/IT ads (2021–2026) + verified career boards.
 *   2. Public procurement (TED awards where this organisation is the `buyer`) → IT vendors won.
 *   3. Open consultancy ads mentioning this organisation by name (e.g. "konsult till Avtalat").
 */
import type { BrickTone } from '../ui/bricks'
import type { Row } from './data'
import type { Employer, Organisation, Organisations } from './model'

export type TechTeamStatus =
  'consultancy' | 'internal' | 'small' | 'external_or_none'

export type BuyerVendor = {
  orgNumber: string
  name: string
  contracts: number
  latestTitle: string
  latestDate: string | null
  totalEur: number
}

export type TechTeamAnalysis = {
  status: TechTeamStatus
  tone: BrickTone
  historicalTotal: number
  activeYears: number
  openTotal: number
  topRoles: [string, number][]
  /** IT suppliers that won public TED contracts where this organisation was the buyer. */
  buyerVendors: BuyerVendor[]
  /** Open consultancy / intermediary ads that mention this organisation in headline or brief. */
  consultancyMentions: Row[]
  /** True when the organisation is private / non-profit (not covered by public LOU/TED tenders). */
  isPrivateOrNonProfit: boolean
}

const LEGAL_SUFFIX_RE =
  /\b(aktiebolag|ab|publ|sverige|sweden|nordic|nordics|group|holding|ömsesidig\s+sakförsäkring|ömsesidig\s+livförsäkring|ekonomisk\s+förening|ideell\s+förening|stiftelse|handelsbolag|hb|kb)\b/gi

/** Normalize an organisation name for safe buyer/mention matching. */
export function normalizeOrgStem(name: string): string {
  return name
    .toLowerCase()
    .replace(LEGAL_SUFFIX_RE, ' ')
    .replace(/[^\p{L}\p{N}\s-]/gu, ' ')
    .replace(/\s+/g, ' ')
    .trim()
}

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
}

export function analyzeTechTeam({
  orgNumber,
  name,
  sector,
  isConsultancy,
  emp,
  org,
  orgsFile,
  allRows,
  openAdsCount,
}: {
  orgNumber: string
  name: string
  sector: string
  isConsultancy: boolean
  emp?: Employer
  org?: Organisation
  orgsFile?: Organisations
  allRows: Row[]
  openAdsCount: number
}): TechTeamAnalysis {
  const hiring = emp?.hiring ?? []
  const historicalTotal = hiring.reduce((sum, [, n]) => sum + n, 0)
  const activeYears = hiring.filter(([, n]) => n > 0).length
  const careerPositions = org?.positions?.length ?? 0
  const openTotal = openAdsCount + careerPositions
  const topRoles = (emp?.roles ?? []).slice(0, 4)

  let status: TechTeamStatus
  let tone: BrickTone
  if (isConsultancy) {
    status = 'consultancy'
    tone = 'mid'
  } else if (
    historicalTotal >= 5 ||
    (activeYears >= 2 && historicalTotal >= 3) ||
    openTotal >= 2 ||
    careerPositions >= 1
  ) {
    status = 'internal'
    tone = 'junior'
  } else if (historicalTotal >= 1 || openTotal >= 1) {
    status = 'small'
    tone = 'mid'
  } else {
    status = 'external_or_none'
    tone = 'none'
  }

  // 1. Find IT vendors that won TED contracts where this organisation is the buyer
  const buyerVendors: BuyerVendor[] = []
  const fullLower = name.trim().toLowerCase()
  const stem = normalizeOrgStem(name)
  if (orgsFile && stem.length >= 5) {
    const stemRe = new RegExp(`(?:^|\\b)${escapeRegExp(stem)}(?:\\b|$)`, 'i')
    const byVendor = new Map<string, BuyerVendor>()

    for (const [vendorOrgNr, vendorOrg] of Object.entries(
      orgsFile.organisations,
    )) {
      if (vendorOrgNr === orgNumber || !vendorOrg.awards?.length) continue
      for (const aw of vendorOrg.awards) {
        const buyer = (aw.buyer ?? '').trim()
        const buyerLower = buyer.toLowerCase()
        const matched =
          (aw.buyer_number && aw.buyer_number === orgNumber) ||
          (buyer.length > 0 &&
            (buyerLower === fullLower ||
              (stem.length >= 6 && stemRe.test(normalizeOrgStem(buyer)))))
        if (!matched) continue

        const existing = byVendor.get(vendorOrgNr)
        const rawVal = aw.value ?? 0
        const cur = (aw.currency ?? 'SEK').toUpperCase()
        const fxToEur: Record<string, number> = {
          EUR: 1,
          SEK: 1 / 11.4,
          USD: 0.93,
          NOK: 1 / 11.6,
          DKK: 1 / 7.46,
          GBP: 1.18,
          CHF: 1.06,
        }
        const val = cur in fxToEur ? rawVal * fxToEur[cur] : 0
        const awDate = aw.signed ?? aw.decided ?? aw.first_observed ?? null
        if (existing) {
          existing.contracts += 1
          existing.totalEur += val
          if (
            awDate &&
            (!existing.latestDate || awDate > existing.latestDate)
          ) {
            existing.latestDate = awDate
            existing.latestTitle = aw.title ?? existing.latestTitle
          }
        } else {
          byVendor.set(vendorOrgNr, {
            orgNumber: vendorOrgNr,
            name: vendorOrg.name,
            contracts: 1,
            latestTitle: aw.title ?? '',
            latestDate: awDate,
            totalEur: val,
          })
        }
      }
    }
    buyerVendors.push(
      ...[...byVendor.values()].sort(
        (a, b) => b.contracts - a.contracts || b.totalEur - a.totalEur,
      ),
    )
  }

  // 2. Find open consultancy ads mentioning this organisation (useful for private/union/insurance orgs)
  const consultancyMentions: Row[] = []
  if (!isConsultancy && stem.length >= 4 && allRows.length > 0) {
    // Match the distinct stem with strict word boundaries (e.g. "Avtalat", "Folksam", "Fora")
    const mentionRe = new RegExp(
      `(?:^|[^\\p{L}\\p{N}])${escapeRegExp(stem)}(?:$|[^\\p{L}\\p{N}])`,
      'iu',
    )
    for (const r of allRows) {
      if (r.ad.organisation_number === orgNumber) continue
      const rowOrg = r.ad.organisation_number
        ? orgsFile?.organisations[r.ad.organisation_number]
        : undefined
      const isRowConsultancy = Boolean(rowOrg?.intermediary)
      if (!isRowConsultancy) continue
      const haystack = `${r.ad.headline} ${r.brief ?? ''}`
      if (mentionRe.test(haystack)) {
        consultancyMentions.push(r)
        if (consultancyMentions.length >= 6) break
      }
    }
  }

  return {
    status,
    tone,
    historicalTotal,
    activeYears,
    openTotal,
    topRoles,
    buyerVendors: buyerVendors.slice(0, 8),
    consultancyMentions,
    isPrivateOrNonProfit: sector !== 'public',
  }
}
