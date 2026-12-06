/**
 * 7-section scroll-driven Job Search Overview layered over ONE sticky live JobMapCanvas.
 *
 * Scroll advances the story (Sections 1..7) without forced scroll-snapping; clicking any control
 * updates the current scene in place and never pushes the visitor to another chapter.
 * Returning visitors with a saved stack land directly on Section 7 ("What’s new for your stack?")
 * with "Edit stack" and "Replay guide" available.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { l } from '../i18n'
import {
  evaluateContractSignals,
  evidenceLevelLabel,
  intervalLabel,
  linksForVacancy,
} from './contractLinks'
import { https, type Delivered, type Mine, type Row } from './data'
import { buildGroups } from './grouping'
import JobMapCanvas from './JobMapCanvas'
import { clock, day as fmtDay, expLabel, expTone, num } from './labels'
import type { Award, Employers, Organisation, Organisations } from './model'
import {
  inPublishedWindow,
  openUniqueVacancies,
  sourceSummary,
} from './newMatches'
import {
  MATCH_WINDOWS,
  type MatchWindow,
  type UserPreferences,
} from './preferences'
import {
  DEFAULT_QUERY,
  freshnessAt,
  LEVELS,
  search as searchRows,
} from './query'
import { ALL_SWEDEN, DEFAULT_PLACE } from './scope'
import { evaluateTechnicalFit, type TechEvaluation } from './techMatch'
import './new-matches.css'

type Chapter = 1 | 2 | 3 | 4 | 5 | 6 | 7

const WINDOW_LABELS: Record<MatchWindow, [string, string]> = {
  '1': ['Today', 'I dag'],
  '7': ['Last 7 days', 'Senaste 7 dagarna'],
  '30': ['Last 30 days', 'Senaste 30 dagarna'],
}

const WINDOW_PHRASE: Record<MatchWindow, [string, string]> = {
  '1': ['today', 'i dag'],
  '7': ['in the last 7 days', 'senaste 7 dagarna'],
  '30': ['in the last 30 days', 'senaste 30 dagarna'],
}

const LEVEL_NAMES: Record<string, [string, string]> = {
  early_career: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
  up_to_3: ['0–3 years', '0–3 år'],
  junior: ['Says junior', 'Nämner junior'],
  not_senior: ['Not senior', 'Inte senior'],
}

type RolePreset = {
  id: string
  label: [string, string]
  skills: string[]
  topics: [string, string][]
}

const ROLE_PRESETS: RolePreset[] = [
  {
    id: 'data_engineer',
    label: ['Data Engineer', 'Data Engineer'],
    skills: ['Python', 'SQL', 'Azure', 'Databricks', 'dbt'],
    topics: [
      ['Data modelling', 'Datamodellering'],
      ['ETL & pipelines', 'ETL & pipelines'],
    ],
  },
  {
    id: 'analytics_bi',
    label: ['Analytics / BI', 'Analys / BI'],
    skills: ['SQL', 'Power BI', 'Python', 'Azure'],
    topics: [
      ['Semantic models', 'Semantiska modeller'],
      ['Self-service BI', 'Självbetjänings-BI'],
    ],
  },
  {
    id: 'backend_python',
    label: ['Backend / Python', 'Backend / Python'],
    skills: ['Python', 'SQL', 'Git', 'CI/CD', 'Linux'],
    topics: [
      ['APIs & services', 'API:er & tjänster'],
      ['Automated testing', 'Automatiserad testning'],
    ],
  },
  {
    id: 'ai_ml',
    label: ['AI / ML', 'AI / ML'],
    skills: ['Python', 'SQL', 'Azure', 'AWS', 'Kubernetes'],
    topics: [
      ['NLP & clustering', 'NLP & klustring'],
      ['Model deployment', 'Produktionssättning av modeller'],
    ],
  },
  {
    id: 'cloud_devops',
    label: ['Cloud / DevOps', 'Moln / DevOps'],
    skills: ['Azure', 'AWS', 'Kubernetes', 'Linux', 'CI/CD'],
    topics: [
      ['Infrastructure as code', 'Infrastruktur som kod'],
      ['Observability', 'Övervakning & drift'],
    ],
  },
]

function isJuniorRow(r: Row): boolean {
  const f = r.facts
  if (!f) return false
  if (f.experience_level) return f.experience_level === 'junior'
  const minY = f.years_min ?? f.years
  return !f.senior && (Boolean(f.junior) || (minY != null && minY <= 2))
}

function formatSek(val: number | null, currency: string | null): string {
  if (val == null || val <= 0) return ''
  const c = currency || 'SEK'
  if (val >= 1_000_000) return `${(val / 1_000_000).toFixed(1)}M ${c}`
  return `${num(Math.round(val))} ${c}`
}

type Props = {
  data: Delivered
  rows: Row[]
  orgs: Organisations | null
  employers: Employers | null
  day: string
  prefs: UserPreferences
  onPrefs: (next: UserPreferences) => void
  prefsSynced: boolean
  owner: boolean
  onOpenAd: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onViewAll: (extra?: { skill?: string }) => void
  onBrowseAll: () => void
  onOpenCluster: (roleKey: string) => void
  onSignIn: () => void
  onOpenEmployer: (orgNumber: string) => void
  onOpenUpcoming: () => void
}

export default function NewMatchesHero({
  data,
  rows,
  orgs,
  employers,
  day,
  prefs,
  onPrefs,
  prefsSynced,
  owner,
  onOpenAd,
  onMark,
  onViewAll,
  onBrowseAll,
  onSignIn,
  onOpenEmployer,
  onOpenUpcoming,
}: Props) {
  const initialReturning = useRef(prefs.stack.length > 0).current
  const [returningMode, setReturningMode] = useState(initialReturning)
  const [activeChapter, setActiveChapter] = useState<Chapter>(() =>
    initialReturning ? 7 : 1,
  )
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [presetsOpen, setPresetsOpen] = useState(false)
  const [activePresetId, setActivePresetId] = useState<string>('data_engineer')
  const [selectedTopics, setSelectedTopics] = useState<string[]>([])
  const [skillInput, setSkillInput] = useState('')
  const [requiredSkill, setRequiredSkill] = useState('')
  const [selectedAdId, setSelectedAdId] = useState<string | null>(null)
  const [quickModalAdId, setQuickModalAdId] = useState<string | null>(null)
  const [savedToast, setSavedToast] = useState(false)
  const [visibleMatchCount, setVisibleMatchCount] = useState<number>(0)
  const [exposedIds, setExposedIds] = useState<string[]>([])
  const [navigateToAd, setNavigateToAd] = useState<{
    id: string
    nonce: number
  } | null>(null)

  const chapterRefs = useRef<Partial<Record<Chapter, HTMLElement | null>>>({})
  const lastClickedScrollRef = useRef<number>(0)

  const handleViewportMatches = useCallback((count: number, ids: string[]) => {
    setVisibleMatchCount((prev) => (prev === count ? prev : count))
    setExposedIds((prev) =>
      prev.length === ids.length && prev.every((v, i) => v === ids[i])
        ? prev
        : ids,
    )
  }, [])

  // Observe chapter scroll position without forcing scroll-snapping
  useEffect(() => {
    if (returningMode) return
    if (typeof IntersectionObserver === 'undefined') return
    const entriesMap = new Map<Chapter, number>()
    const observer = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          const ch = Number(
            (e.target as HTMLElement).dataset.chapter,
          ) as Chapter
          if (ch) entriesMap.set(ch, e.intersectionRatio)
        }
        let bestCh: Chapter | null = null
        let bestRatio = 0
        for (const [ch, ratio] of entriesMap.entries()) {
          if (ratio > bestRatio) {
            bestRatio = ratio
            bestCh = ch
          }
        }
        if (bestCh && bestRatio > 0.15) {
          setActiveChapter(bestCh)
        }
      },
      {
        threshold: [0, 0.2, 0.45, 0.7],
        rootMargin: '-12% 0px -18% 0px',
      },
    )
    for (const ch of [1, 2, 3, 4, 5, 6, 7] as Chapter[]) {
      const el = chapterRefs.current[ch]
      if (el) observer.observe(el)
    }
    return () => observer.disconnect()
  }, [returningMode])

  const scrollToChapter = (ch: Chapter) => {
    if (returningMode) {
      setReturningMode(false)
      setActiveChapter(ch)
      requestAnimationFrame(() => {
        const el = chapterRefs.current[ch]
        el?.scrollIntoView({
          behavior: matchMedia('(prefers-reduced-motion: reduce)').matches
            ? 'auto'
            : 'smooth',
          block: 'start',
        })
      })
      return
    }
    setActiveChapter(ch)
    const el = chapterRefs.current[ch]
    el?.scrollIntoView({
      behavior: matchMedia('(prefers-reduced-motion: reduce)').matches
        ? 'auto'
        : 'smooth',
      block: 'start',
    })
  }

  const featuresUnavailable =
    data.missing.includes('features') || data.features.features.length === 0
  const catalogue = data.features.features
  const hasStack = prefs.stack.length > 0

  // Shared canonical open vacancy inventory (respecting deliberate Filters, never hiding non-matches on map)
  const openInventory = useMemo(() => {
    const hasExplicitFilter = Boolean(
      (prefs.place && prefs.place !== ALL_SWEDEN) ||
      prefs.level ||
      prefs.role ||
      prefs.work ||
      prefs.no_clearance ||
      requiredSkill,
    )
    if (!hasExplicitFilter) return openUniqueVacancies(rows)
    return searchRows(
      rows,
      {
        ...DEFAULT_QUERY,
        place: prefs.place || ALL_SWEDEN,
        level: prefs.level,
        role: prefs.role,
        work: prefs.work,
        skill: requiredSkill,
        no_clearance: prefs.no_clearance,
      },
      day,
    )
  }, [
    rows,
    prefs.place,
    prefs.level,
    prefs.role,
    prefs.work,
    prefs.no_clearance,
    requiredSkill,
    day,
  ])

  // Single shared technical-fit evaluation powering map cards, counts, and previews
  const evalMap = useMemo(() => {
    const map = new Map<string, TechEvaluation>()
    if (!hasStack || featuresUnavailable) return map
    for (const r of openInventory) {
      map.set(r.ad.id, evaluateTechnicalFit(r, prefs.stack))
    }
    return map
  }, [openInventory, prefs.stack, hasStack, featuresUnavailable])

  const openMatches = useMemo(() => {
    if (!hasStack || featuresUnavailable) return [] as Row[]
    const list = openInventory.filter((r) => evalMap.get(r.ad.id)?.eligible)
    list.sort((a, b) => {
      const sa = evalMap.get(a.ad.id)?.score ?? 0
      const sb = evalMap.get(b.ad.id)?.score ?? 0
      if (sb !== sa) return sb - sa
      return (b.ad.published ?? '').localeCompare(a.ad.published ?? '')
    })
    return list
  }, [openInventory, evalMap, hasStack, featuresUnavailable])

  const openMatchCount = openMatches.length

  const periodMatches = useMemo(() => {
    if (!hasStack || featuresUnavailable) return [] as Row[]
    return openMatches.filter((r) =>
      inPublishedWindow(r.ad.published, prefs.window, day),
    )
  }, [openMatches, prefs.window, day, hasStack, featuresUnavailable])

  const newlyDiscovered = useMemo(() => {
    if (!hasStack || featuresUnavailable) return [] as Row[]
    return openMatches.filter(
      (r) =>
        !r.ad.published &&
        inPublishedWindow(r.ad.first_seen, prefs.window, day),
    )
  }, [openMatches, prefs.window, day, hasStack, featuresUnavailable])

  // One live map grouped by role
  const mapGroups = useMemo(
    () => buildGroups(openInventory, 'role', 'none', 'size'),
    [openInventory],
  )
  const emptyChosenSet = useMemo(() => new Set<string>(), [])

  // Carry one identifiable vacancy forward from Section 3 into Sections 4, 5, and 6:
  // prefer a card the visitor clicked, then a highlighted card already visible in the viewport, then top match.
  const featuredRow = useMemo(() => {
    if (selectedAdId) {
      const hit = openInventory.find((r) => r.ad.id === selectedAdId)
      if (hit) return hit
    }
    if (hasStack) {
      const visibleMatchId = exposedIds.find((id) => evalMap.get(id)?.eligible)
      if (visibleMatchId) {
        const hit = openInventory.find((r) => r.ad.id === visibleMatchId)
        if (hit) return hit
      }
      if (openMatches[0]) return openMatches[0]
    }
    if (exposedIds[0]) {
      const hit = openInventory.find((r) => r.ad.id === exposedIds[0])
      if (hit) return hit
    }
    return openInventory[0] ?? null
  }, [selectedAdId, openInventory, hasStack, exposedIds, evalMap, openMatches])

  const featuredEval = featuredRow ? evalMap.get(featuredRow.ad.id) : undefined
  const featuredContractLinks = useMemo(
    () => (featuredRow && orgs ? linksForVacancy(featuredRow, orgs) : null),
    [featuredRow, orgs],
  )
  const historicalEval = useMemo(
    () => (orgs ? evaluateContractSignals(orgs, rows, day, 60) : null),
    [orgs, rows, day],
  )
  const quickModalRow = quickModalAdId
    ? (openInventory.find((r) => r.ad.id === quickModalAdId) ?? null)
    : null
  const quickModalEval = quickModalRow
    ? evalMap.get(quickModalRow.ad.id)
    : undefined

  // Section 5: Employer context behind featuredRow (from organisations.json + employers.json + observed ads)
  const employerContext = useMemo(() => {
    if (!featuredRow) return null
    const orgNum = featuredRow.ad.organisation_number ?? null
    const org: Organisation | null =
      orgNum && orgs?.organisations
        ? (orgs.organisations[orgNum] ?? null)
        : null
    const emp =
      orgNum && employers?.employers
        ? (employers.employers[orgNum] ?? null)
        : null
    const employerAds = rows.filter((r) =>
      orgNum
        ? r.ad.organisation_number === orgNum
        : r.ad.employer.toLowerCase() === featuredRow.ad.employer.toLowerCase(),
    )
    const juniorAds = employerAds
      .filter((r) => isJuniorRow(r))
      .sort((a, b) =>
        (b.ad.published ?? b.ad.first_seen).localeCompare(
          a.ad.published ?? a.ad.first_seen,
        ),
      )
    const openCount = employerAds.filter((r) => !r.ad.removed_at).length
    return {
      orgNum,
      name: org?.name ?? featuredRow.ad.employer,
      org,
      emp,
      totalObservedAds: employerAds.length,
      openCount,
      juniorAds,
      sampleJunior: juniorAds[0] ?? null,
    }
  }, [featuredRow, orgs, employers, rows])

  // Section 6: Sourced contract award — prefer employerContext's own awards, else name the clearest sourced example
  const contractExample = useMemo(() => {
    if (!orgs?.organisations) return null
    const pickBestAward = (awards: Award[]): Award | null => {
      if (!awards.length) return null
      return [...awards].sort((a, b) =>
        (b.published || '').localeCompare(a.published || ''),
      )[0]
    }
    if (employerContext?.org?.awards?.length) {
      const award = pickBestAward(employerContext.org.awards)
      if (award) {
        return {
          sameEmployer: true,
          orgNum: employerContext.orgNum,
          supplierName: employerContext.name,
          org: employerContext.org,
          award,
          employerAds: rows.filter(
            (r) => r.ad.organisation_number === employerContext.orgNum,
          ),
        }
      }
    }
    // Find clearest sourced supplier in organisations.json with a titled award and observed ads
    let best: {
      orgNum: string
      org: Organisation
      award: Award
      score: number
    } | null = null
    for (const [orgNum, org] of Object.entries(orgs.organisations)) {
      if (!org.awards?.length) continue
      const award = pickBestAward(org.awards)
      if (!award || !award.buyer) continue
      const hasTitle = Boolean(award.title || award.lot_titles?.[0]?.title)
      const score =
        (hasTitle ? 4 : 0) +
        (award.url ? 2 : 0) +
        (org.open.ads > 0 ? 3 : 0) +
        (award.skills?.length ? 2 : 0)
      if (!best || score > best.score) {
        best = { orgNum, org, award, score }
      }
    }
    if (!best) return null
    return {
      sameEmployer: false,
      orgNum: best.orgNum,
      supplierName: best.org.name,
      org: best.org,
      award: best.award,
      employerAds: rows.filter(
        (r) => r.ad.organisation_number === best!.orgNum,
      ),
    }
  }, [orgs, employerContext, rows])

  const placeOptions = useMemo(() => {
    const counties = new Set<string>()
    const cities = new Set<string>()
    for (const r of rows) {
      if (r.ad.region) counties.add(r.ad.region)
      if (r.ad.municipality) cities.add(r.ad.municipality)
    }
    return {
      counties: [...counties].sort((a, b) => a.localeCompare(b, 'sv')),
      cities: [...cities].sort((a, b) => a.localeCompare(b, 'sv')),
    }
  }, [rows])

  const addSkill = (name: string) => {
    const hit = catalogue.find(
      (f) => f.name.toLowerCase() === name.trim().toLowerCase(),
    )
    const canonical = hit?.name ?? name.trim()
    if (!canonical || prefs.stack.includes(canonical)) {
      setSkillInput('')
      return
    }
    onPrefs({ ...prefs, stack: [...prefs.stack, canonical] })
    setSkillInput('')
    setSavedToast(false)
  }

  const toggleSkill = (name: string) => {
    const next = prefs.stack.includes(name)
      ? prefs.stack.filter((s) => s !== name)
      : [...prefs.stack, name]
    onPrefs({ ...prefs, stack: next })
    setSavedToast(false)
  }

  const toggleTopic = (label: string) => {
    setSelectedTopics((prev) =>
      prev.includes(label) ? prev.filter((t) => t !== label) : [...prev, label],
    )
  }

  const handleOpenCardFromMap = (id: string) => {
    lastClickedScrollRef.current = window.scrollY
    setSelectedAdId(id)
    setQuickModalAdId(id)
  }

  const closeQuickModal = () => {
    setQuickModalAdId(null)
    requestAnimationFrame(() => {
      window.scrollTo({ top: lastClickedScrollRef.current, behavior: 'auto' })
    })
  }

  const activeFilterCount = [
    prefs.place && prefs.place !== ALL_SWEDEN,
    prefs.level,
    prefs.work,
    prefs.no_clearance,
    requiredSkill,
  ].filter(Boolean).length

  const topCatalogue = catalogue.slice(0, 8)
  const activePreset =
    ROLE_PRESETS.find((p) => p.id === activePresetId) ?? ROLE_PRESETS[0]
  const refreshedAt = clock(freshnessAt(data), day)
  const windowPhrase = l(...WINDOW_PHRASE[prefs.window])
  const preview = periodMatches.slice(0, 4)
  const total = periodMatches.length
  const showMatchOnMap =
    hasStack && !featuresUnavailable && (returningMode || activeChapter >= 3)
  const mapSelectedId =
    quickModalAdId ??
    (!returningMode && activeChapter >= 4 && activeChapter <= 6
      ? (featuredRow?.ad.id ?? null)
      : null)

  return (
    <div
      className="nm-experience"
      data-chapter={activeChapter}
      data-returning={returningMode ? '1' : '0'}
      data-match-total={hasStack && !featuresUnavailable ? total : ''}
      data-open-match-total={
        hasStack && !featuresUnavailable ? openMatchCount : ''
      }
      data-newly-discovered={
        hasStack && !featuresUnavailable ? newlyDiscovered.length : ''
      }
    >
      {/* ONE sticky full-bleed live JobMapCanvas mounted behind all 7 chapters */}
      <div className="nm-sticky-stage">
        <div
          className="odm-stage-canvas"
          data-plotted={openInventory.length}
          data-matched-plotted={
            hasStack && !featuresUnavailable ? openMatchCount : 0
          }
          data-selected-ad={mapSelectedId ?? ''}
        >
          <JobMapCanvas
            groups={mapGroups}
            chosenSet={emptyChosenSet}
            hasPopup={Boolean(quickModalAdId)}
            onOpenCard={handleOpenCardFromMap}
            onCloseCard={closeQuickModal}
            onFocusGroup={() => {}}
            evalMap={evalMap}
            hasStack={showMatchOnMap}
            focusedGroupKey={null}
            selectedAdId={mapSelectedId}
            highlightGroupHead={!returningMode && activeChapter === 2}
            navigateToAd={navigateToAd}
            onViewportMatches={handleViewportMatches}
            overviewMode
          />
        </div>

        {/* Localized directional gradient scrim behind lower-left copy */}
        <div className="nm-scrim" aria-hidden="true" />

        {/* Discreet top bar: live coverage, match legend (once stack active), Filters, Explore jobs */}
        <div className="nm-top-bar">
          <div className="nm-map-meta" aria-live="polite">
            <span className="nm-coverage-pill">
              {showMatchOnMap
                ? l(
                    `${num(openMatchCount)} of ${num(openInventory.length)} matching jobs shown on the map`,
                    `${num(openMatchCount)} av ${num(openInventory.length)} matchande jobb visas på kartan`,
                  )
                : l(
                    `${num(openInventory.length)} open roles in Sweden`,
                    `${num(openInventory.length)} öppna roller i Sverige`,
                  )}
            </span>
            {showMatchOnMap && (
              <ul
                className="nm-legend"
                aria-label={l('Match legend', 'Teckenförklaring')}
              >
                <li>
                  <span className="nm-dot is-strong" aria-hidden="true" />
                  {l('Strong', 'Stark')}
                </li>
                <li>
                  <span className="nm-dot is-partial" aria-hidden="true" />
                  {l('Partial', 'Delvis')}
                </li>
                <li>
                  <span className="nm-dot is-preferred" aria-hidden="true" />
                  {l('Preferred', 'Meriterande')}
                </li>
              </ul>
            )}
          </div>

          <div className="nm-top-actions">
            {(returningMode || activeChapter >= 3) && (
              <button
                type="button"
                className={`nm-ghost-btn${filtersOpen ? ' is-active' : ''}`}
                aria-expanded={filtersOpen}
                onClick={() => setFiltersOpen((v) => !v)}
              >
                {l('Filters', 'Filter')}
                {activeFilterCount > 0 && (
                  <span className="nm-badge">{activeFilterCount}</span>
                )}
              </button>
            )}
            <button
              type="button"
              className="nm-ghost-btn"
              onClick={onBrowseAll}
            >
              {l('Explore jobs', 'Utforska jobb')} →
            </button>
          </div>
        </div>

        {/* Deliberate hard-constraints Filters popover */}
        {filtersOpen && (
          <div
            className="nm-filters-popover"
            role="region"
            aria-label={l('Explicit job filters', 'Uttryckliga jobbfilter')}
          >
            <div className="nm-filters-head">
              <strong>{l('Hard filters', 'Hårda filter')}</strong>
              <button
                type="button"
                className="nm-link-btn"
                onClick={() => setFiltersOpen(false)}
              >
                {l('Done', 'Klar')}
              </button>
            </div>
            <p className="nm-filters-note">
              {l(
                'Your stack ranks jobs. Use filters here to narrow by location, level, or a required skill.',
                'Din stack rankar jobben. Använd filtren här för att avgränsa efter plats, nivå eller ett krav.',
              )}
            </p>
            <div className="nm-filter-grid">
              <label className="nm-field">
                <span>{l('Location', 'Plats')}</span>
                <select
                  value={prefs.place}
                  onChange={(e) => onPrefs({ ...prefs, place: e.target.value })}
                >
                  <option value={ALL_SWEDEN}>
                    {l('All of Sweden', 'Hela Sverige')}
                  </option>
                  <option value={DEFAULT_PLACE}>{DEFAULT_PLACE}</option>
                  <optgroup label={l('Counties', 'Län')}>
                    {placeOptions.counties.map((c) => (
                      <option key={`c-${c}`} value={c}>
                        {c}
                      </option>
                    ))}
                  </optgroup>
                  <optgroup label={l('Cities', 'Städer')}>
                    {placeOptions.cities.map((c) => (
                      <option key={`m-${c}`} value={c}>
                        {c}
                      </option>
                    ))}
                  </optgroup>
                </select>
              </label>

              <label className="nm-field">
                <span>{l('Experience', 'Erfarenhet')}</span>
                <select
                  value={prefs.level}
                  onChange={(e) => onPrefs({ ...prefs, level: e.target.value })}
                >
                  <option value="">{l('Any level', 'Alla nivåer')}</option>
                  {LEVELS.map((lv) => (
                    <option key={lv} value={lv}>
                      {l(...(LEVEL_NAMES[lv] ?? [lv, lv]))}
                    </option>
                  ))}
                </select>
              </label>

              <label className="nm-field">
                <span>{l('Require technology', 'Kräv teknik')}</span>
                <select
                  value={requiredSkill}
                  onChange={(e) => setRequiredSkill(e.target.value)}
                >
                  <option value="">
                    {l('Any technology', 'Valfri teknik')}
                  </option>
                  {catalogue.slice(0, 40).map((f) => (
                    <option key={f.name} value={f.name}>
                      {f.name}
                    </option>
                  ))}
                </select>
              </label>

              <label className="nm-field">
                <span>{l('Work mode', 'Arbetssätt')}</span>
                <select
                  value={prefs.work}
                  onChange={(e) => onPrefs({ ...prefs, work: e.target.value })}
                >
                  <option value="">{l('Any', 'Alla')}</option>
                  <option value="remote">{l('Remote', 'Distans')}</option>
                  <option value="hybrid">{l('Hybrid', 'Hybrid')}</option>
                  <option value="onsite">{l('On-site', 'På plats')}</option>
                </select>
              </label>
            </div>
            <label className="nm-check">
              <input
                type="checkbox"
                checked={prefs.no_clearance === '1'}
                onChange={(e) =>
                  onPrefs({
                    ...prefs,
                    no_clearance: e.target.checked ? '1' : '',
                  })
                }
              />
              <span>
                {l(
                  'Hide security-clearance ads',
                  'Dölj annonser med säkerhetsprövning',
                )}
              </span>
            </label>
          </div>
        )}

        {/* Quick detail overlay when clicking an exposed card on the map */}
        {quickModalRow && (
          <div
            className="nm-modal"
            role="dialog"
            aria-modal="false"
            aria-label={quickModalRow.ad.headline}
          >
            <div className="nm-match-head">
              <h3 className="nm-job-title">{quickModalRow.ad.headline}</h3>
              <button
                type="button"
                className="nm-link-btn"
                onClick={closeQuickModal}
              >
                {l('Close', 'Stäng')}
              </button>
            </div>
            <p className="nm-job-meta">
              {quickModalRow.ad.employer}
              {quickModalRow.ad.municipality
                ? ` · ${quickModalRow.ad.municipality}`
                : ''}
              {' · '}
              {quickModalRow.ad.published
                ? fmtDay(quickModalRow.ad.published)
                : l('Date unknown', 'Okänt datum')}
            </p>
            <p className="nm-job-meta">
              <span className={`ja-exp-tag is-${expTone(quickModalRow)}`}>
                {expLabel(quickModalRow)}
              </span>
              {sourceSummary(quickModalRow) && (
                <span> · {sourceSummary(quickModalRow)}</span>
              )}
            </p>
            {quickModalEval && (
              <p className="nm-match-reason">{quickModalEval.explanation}</p>
            )}
            {quickModalEval?.evidence?.[0] && (
              <blockquote className="nm-excerpt">
                “{quickModalEval.evidence[0].snippet}”
              </blockquote>
            )}
            <div className="nm-card-actions">
              <button
                type="button"
                className="nm-btn-primary"
                onClick={() => onOpenAd(quickModalRow.ad.id)}
              >
                {l('Read full ad', 'Läs hela annonsen')}
              </button>
              {https(
                quickModalRow.ad.application_url ?? quickModalRow.ad.source_url,
              ) && (
                <a
                  className="nm-btn-secondary"
                  href={https(
                    quickModalRow.ad.application_url ??
                      quickModalRow.ad.source_url,
                  )}
                  target="_blank"
                  rel="noreferrer"
                >
                  {l('Original listing ↗', 'Originalannons ↗')}
                </a>
              )}
              <button
                type="button"
                className="nm-btn-secondary"
                aria-pressed={quickModalRow.mine === 'saved'}
                onClick={() =>
                  onMark(
                    quickModalRow.ad.id,
                    quickModalRow.mine === 'saved' ? undefined : 'saved',
                  )
                }
              >
                {quickModalRow.mine === 'saved'
                  ? l('Saved', 'Sparad')
                  : l('Save job', 'Spara jobb')}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* FOREGROUND: Returning visitor lands directly on recent matches, OR 7 scroll-driven chapters */}
      <div className="nm-chapters">
        {returningMode ? (
          <section
            className="nm-chapter nm-chapter-returning"
            data-chapter="7"
            aria-labelledby="nm-returning-heading"
          >
            <div className="nm-chapter-card">
              <h2 id="nm-returning-heading" className="nm-headline">
                {l('What’s new for your stack?', 'Vad är nytt för din stack?')}
              </h2>
              <div
                className="nm-window-row"
                role="group"
                aria-label={l('Time window', 'Tidsperiod')}
              >
                {MATCH_WINDOWS.map((w) => (
                  <button
                    key={w}
                    type="button"
                    className="nm-window-pill"
                    aria-pressed={prefs.window === w}
                    onClick={() => onPrefs({ ...prefs, window: w })}
                  >
                    {l(...WINDOW_LABELS[w])}
                  </button>
                ))}
              </div>
              <div className="nm-live-row" aria-live="polite">
                <strong className="nm-live-count">
                  {l(
                    `${num(total)} matching jobs published ${windowPhrase}.`,
                    `${num(total)} matchande jobb publicerade ${windowPhrase}.`,
                  )}
                </strong>
                <span className="nm-live-sub">
                  {l(
                    `${num(openMatchCount)} open total · ${prefs.stack.join(', ')}`,
                    `${num(openMatchCount)} öppna totalt · ${prefs.stack.join(', ')}`,
                  )}
                </span>
              </div>
              {preview.length > 0 ? (
                <ol className="nm-preview-list">
                  {preview.map((r) => {
                    const ev = evalMap.get(r.ad.id)
                    return (
                      <li
                        key={r.ad.id}
                        className="nm-preview-item"
                        data-ad-id={r.ad.id}
                      >
                        <button
                          type="button"
                          className="nm-preview-btn"
                          onClick={() => handleOpenCardFromMap(r.ad.id)}
                        >
                          <span className="nm-preview-title">
                            {r.ad.headline}
                          </span>
                          <span className="nm-preview-meta">
                            {r.ad.employer}
                            {r.ad.municipality ? ` · ${r.ad.municipality}` : ''}
                            {r.ad.published
                              ? ` · ${fmtDay(r.ad.published)}`
                              : ''}
                          </span>
                          {ev && (
                            <span className={`nm-preview-fit is-${ev.tier}`}>
                              {ev.explanation}
                            </span>
                          )}
                        </button>
                      </li>
                    )
                  })}
                </ol>
              ) : (
                <p className="nm-empty-state">
                  {openMatchCount > 0
                    ? l(
                        `No matching jobs published ${windowPhrase}, but ${num(openMatchCount)} older open matches fit your stack.`,
                        `Inga matchande jobb publicerade ${windowPhrase}, men ${num(openMatchCount)} äldre öppna jobb matchar din stack.`,
                      )
                    : l(
                        'No open matches with the current stack and filters.',
                        'Inga öppna träffar med nuvarande stack och filter.',
                      )}
                </p>
              )}
              {newlyDiscovered.length > 0 && (
                <p className="nm-discovered-note">
                  {l(
                    `+ ${num(newlyDiscovered.length)} newly discovered without an original publication date (${windowPhrase}).`,
                    `+ ${num(newlyDiscovered.length)} nyupptäckta utan ursprungligt publiceringsdatum (${windowPhrase}).`,
                  )}
                </p>
              )}
              <div className="nm-actions">
                <button
                  type="button"
                  className="nm-btn-primary"
                  onClick={() =>
                    onViewAll(
                      requiredSkill ? { skill: requiredSkill } : undefined,
                    )
                  }
                >
                  {l(
                    `Explore matching jobs (${num(total)})`,
                    `Utforska matchande jobb (${num(total)})`,
                  )}
                </button>
                <button
                  type="button"
                  className="nm-btn-secondary"
                  onClick={onOpenUpcoming}
                >
                  {l('Explore contract signals', 'Utforska kontraktsignaler')}
                </button>
              </div>
              <div className="nm-actions">
                <button
                  type="button"
                  className="nm-link-btn"
                  onClick={() => scrollToChapter(3)}
                >
                  {l('Edit stack', 'Ändra stack')}
                </button>
                <button
                  type="button"
                  className="nm-link-btn"
                  onClick={() => scrollToChapter(1)}
                >
                  {l('Replay guide', 'Spela upp guide')}
                </button>
                <span className="nm-save-status">
                  {owner && prefsSynced
                    ? l('Synced to your account.', 'Synkad till ditt konto.')
                    : l(
                        'Saved locally in this browser.',
                        'Sparad lokalt i denna webbläsare.',
                      )}
                </span>
              </div>
            </div>
          </section>
        ) : (
          <>
            {/* SECTION 1 — FIRST VIEWPORT: PRESENT THE PRODUCT */}
            <section
              ref={(el) => {
                chapterRefs.current[1] = el
              }}
              className="nm-chapter nm-chapter-intro"
              data-chapter="1"
              aria-labelledby="nm-ch1-heading"
            >
              <div className="nm-chapter-card">
                <h2 id="nm-ch1-heading" className="nm-headline">
                  {l(
                    'Find open roles. See who might hire next.',
                    'Hitta öppna roller. Se vilka som kan anställa härnäst.',
                  )}
                </h2>
                <p className="nm-instruction">
                  {l(
                    'Explore jobs in Sweden that use your skills. Follow the employers behind them and see where a new contract could create demand for people like you.',
                    'Utforska jobb i Sverige som använder dina kunskaper. Följ arbetsgivarna bakom dem och se var nya kontrakt kan skapa behov av personer som dig.',
                  )}
                </p>
                <div className="nm-scroll-cue">
                  <button
                    type="button"
                    className="nm-link-btn"
                    onClick={() => scrollToChapter(2)}
                  >
                    {l(
                      'Scroll to see how it works ↓',
                      'Scrolla för att se hur det fungerar ↓',
                    )}
                  </button>
                </div>
              </div>
            </section>

            {/* SECTION 2 — FIRST SHORT SCROLL: EXPLAIN WHAT THE VISITOR IS SEEING */}
            <section
              ref={(el) => {
                chapterRefs.current[2] = el
              }}
              className="nm-chapter nm-chapter-short"
              data-chapter="2"
              aria-labelledby="nm-ch2-heading"
            >
              <div className="nm-chapter-card">
                <p className="nm-kicker">
                  {mapGroups[0]
                    ? `${mapGroups[0].label} · ${num(mapGroups[0].count)}`
                    : l('Grouped by role', 'Grupperat efter roll')}
                </p>
                <h2 id="nm-ch2-heading" className="nm-headline">
                  {l(
                    'Each card is an open role.',
                    'Varje kort är en öppen roll.',
                  )}
                </h2>
                <p className="nm-instruction">
                  {l(
                    'Jobs are grouped by the kind of work they involve. Open a card to see what the company does and what you’d work on.',
                    'Jobben är grupperade efter vilken typ av arbete de innebär. Öppna ett kort för att se vad företaget gör och vad du skulle jobba med.',
                  )}
                </p>
              </div>
            </section>

            {/* SECTION 3 — CHOOSE A STACK: LET THE MAP RESPOND */}
            <section
              ref={(el) => {
                chapterRefs.current[3] = el
              }}
              className="nm-chapter nm-chapter-interactive"
              data-chapter="3"
              aria-labelledby="nm-ch3-heading"
            >
              <div className="nm-chapter-card">
                {featuresUnavailable ? (
                  <>
                    <h2 id="nm-ch3-heading" className="nm-headline">
                      {l(
                        'Skills index is temporarily unavailable',
                        'Kompetensindex är tillfälligt otillgängligt',
                      )}
                    </h2>
                    <p className="nm-instruction">
                      {l(
                        'You can still browse all open vacancies directly.',
                        'Du kan fortfarande bläddra bland alla öppna annonser.',
                      )}
                    </p>
                    <div className="nm-actions">
                      <button
                        type="button"
                        className="nm-btn-primary"
                        onClick={onBrowseAll}
                      >
                        {l('Explore open jobs', 'Utforska öppna jobb')}
                      </button>
                    </div>
                  </>
                ) : (
                  <>
                    <h2 id="nm-ch3-heading" className="nm-headline">
                      {l(
                        'Which technologies would you like to work with?',
                        'Vilka tekniker vill du jobba med?',
                      )}
                    </h2>
                    <p className="nm-instruction">
                      {l(
                        'Pick a skill to highlight jobs that use it. Add another to discover more matches.',
                        'Välj en teknik för att markera jobb som använder den. Lägg till fler för att hitta fler träffar.',
                      )}
                    </p>

                    <div
                      className="nm-chip-cloud"
                      role="group"
                      aria-label={l(
                        'Popular technologies',
                        'Populära tekniker',
                      )}
                    >
                      {topCatalogue.map((f) => {
                        const active = prefs.stack.includes(f.name)
                        return (
                          <button
                            key={f.name}
                            type="button"
                            className="nm-chip"
                            aria-pressed={active}
                            onClick={() => toggleSkill(f.name)}
                          >
                            {active && (
                              <span
                                className="nm-chip-check"
                                aria-hidden="true"
                              >
                                ✓
                              </span>
                            )}
                            {f.name}
                          </button>
                        )
                      })}
                      {prefs.stack
                        .filter((s) => !topCatalogue.some((f) => f.name === s))
                        .map((s) => (
                          <button
                            key={s}
                            type="button"
                            className="nm-chip"
                            aria-pressed={true}
                            onClick={() => toggleSkill(s)}
                          >
                            <span className="nm-chip-check" aria-hidden="true">
                              ✓
                            </span>
                            {s}
                          </button>
                        ))}
                    </div>

                    <form
                      className="nm-add-row"
                      onSubmit={(e) => {
                        e.preventDefault()
                        addSkill(skillInput)
                      }}
                    >
                      <label
                        className="visually-hidden"
                        htmlFor="nm-skill-input"
                      >
                        {l('Add a skill', 'Lägg till teknik')}
                      </label>
                      <input
                        id="nm-skill-input"
                        type="text"
                        list="nm-skill-catalogue"
                        className="nm-input"
                        value={skillInput}
                        placeholder={l('Add a skill…', 'Lägg till teknik…')}
                        onChange={(e) => setSkillInput(e.target.value)}
                      />
                      <datalist id="nm-skill-catalogue">
                        {catalogue.map((f) => (
                          <option key={f.name} value={f.name} />
                        ))}
                      </datalist>
                      <button type="submit" className="nm-btn-secondary">
                        {l('Add', 'Lägg till')}
                      </button>
                      {hasStack && (
                        <button
                          type="button"
                          className="nm-link-btn"
                          onClick={() => onPrefs({ ...prefs, stack: [] })}
                        >
                          {l('Clear', 'Rensa')}
                        </button>
                      )}
                    </form>

                    <div className="nm-live-row" aria-live="polite">
                      <strong className="nm-live-count">
                        {hasStack
                          ? l(
                              `${num(openMatchCount)} matching open jobs`,
                              `${num(openMatchCount)} matchande öppna jobb`,
                            )
                          : l(
                              `${num(openInventory.length)} open roles on the map`,
                              `${num(openInventory.length)} öppna roller på kartan`,
                            )}
                      </strong>
                      {hasStack &&
                        openMatchCount > 0 &&
                        visibleMatchCount === 0 && (
                          <button
                            type="button"
                            className="nm-link-btn"
                            onClick={() => {
                              const first = openMatches[0]
                              if (first) {
                                setNavigateToAd({
                                  id: first.ad.id,
                                  nonce: Date.now(),
                                })
                              }
                            }}
                          >
                            {l('Go to a match →', 'Gå till en träff →')}
                          </button>
                        )}
                    </div>

                    {/* Optional helper: Explore skills by role (never overwrites visitor's stack) */}
                    <div className="nm-presets-box">
                      <button
                        type="button"
                        className="nm-link-btn"
                        aria-expanded={presetsOpen}
                        onClick={() => setPresetsOpen((v) => !v)}
                      >
                        {l(
                          'Not sure where to start? Explore skills by role.',
                          'Osäker på var du ska börja? Utforska tekniker efter roll.',
                        )}
                      </button>
                      {presetsOpen && (
                        <div className="nm-presets-drawer">
                          <div className="nm-preset-tabs" role="tablist">
                            {ROLE_PRESETS.map((p) => (
                              <button
                                key={p.id}
                                type="button"
                                role="tab"
                                aria-selected={activePresetId === p.id}
                                className="nm-preset-tab"
                                onClick={() => setActivePresetId(p.id)}
                              >
                                {l(...p.label)}
                              </button>
                            ))}
                          </div>
                          <p className="nm-preset-note">
                            {l(
                              `Common skills in recent ${l(...activePreset.label)} ads (click to add to your stack):`,
                              `Vanliga tekniker i nya annonser för ${l(...activePreset.label)} (klicka för att lägga till):`,
                            )}
                          </p>
                          <div className="nm-chip-cloud">
                            {activePreset.skills.map((s) => {
                              const active = prefs.stack.includes(s)
                              return (
                                <button
                                  key={s}
                                  type="button"
                                  className="nm-chip"
                                  aria-pressed={active}
                                  onClick={() => toggleSkill(s)}
                                >
                                  {active && (
                                    <span
                                      className="nm-chip-check"
                                      aria-hidden="true"
                                    >
                                      ✓
                                    </span>
                                  )}
                                  {s}
                                </button>
                              )
                            })}
                          </div>
                          <p className="nm-preset-note">
                            {l(
                              'Work topics (express an interest alongside your stack):',
                              'Arbetsområden (visar intresse vid sidan av din stack):',
                            )}
                          </p>
                          <div className="nm-chip-cloud">
                            {activePreset.topics.map(([en, sv]) => {
                              const label = l(en, sv)
                              const active = selectedTopics.includes(label)
                              return (
                                <button
                                  key={en}
                                  type="button"
                                  className="nm-chip"
                                  aria-pressed={active}
                                  onClick={() => toggleTopic(label)}
                                >
                                  {active && (
                                    <span
                                      className="nm-chip-check"
                                      aria-hidden="true"
                                    >
                                      ✓
                                    </span>
                                  )}
                                  {label}
                                </button>
                              )
                            })}
                          </div>
                        </div>
                      )}
                    </div>
                  </>
                )}
              </div>
            </section>

            {/* SECTION 4 — EXPLAIN ONE MATCH: USE THE EMPLOYER'S WORDS */}
            <section
              ref={(el) => {
                chapterRefs.current[4] = el
              }}
              className="nm-chapter nm-chapter-interactive"
              data-chapter="4"
              aria-labelledby="nm-ch4-heading"
            >
              <div className="nm-chapter-card">
                <h2 id="nm-ch4-heading" className="nm-headline">
                  {l('Why does this job match?', 'Varför matchar detta jobb?')}
                </h2>
                {featuredRow ? (
                  <article className="nm-match-card">
                    <div className="nm-match-head">
                      <h3 className="nm-job-title">
                        {featuredRow.ad.headline}
                      </h3>
                      {featuredEval && (
                        <span
                          className={`nm-tier-badge is-${featuredEval.tier}`}
                        >
                          {featuredEval.tier === 'strong'
                            ? l('Strong match', 'Stark träff')
                            : featuredEval.tier === 'partial'
                              ? l('Partial match', 'Delvis träff')
                              : featuredEval.tier === 'preferred'
                                ? l('Preferred skill', 'Meriterande')
                                : l('Open role', 'Öppen roll')}
                        </span>
                      )}
                    </div>
                    <p className="nm-job-meta">
                      {featuredRow.ad.employer}
                      {featuredRow.ad.municipality
                        ? ` · ${featuredRow.ad.municipality}`
                        : ''}
                      {' · '}
                      {featuredRow.ad.published
                        ? fmtDay(featuredRow.ad.published)
                        : featuredRow.ad.first_seen
                          ? l(
                              `First seen ${fmtDay(featuredRow.ad.first_seen)}`,
                              `Först sedd ${fmtDay(featuredRow.ad.first_seen)}`,
                            )
                          : l('Date unknown', 'Okänt datum')}
                    </p>
                    <p className="nm-job-meta">
                      <span className={`ja-exp-tag is-${expTone(featuredRow)}`}>
                        {expLabel(featuredRow)}
                      </span>
                      {sourceSummary(featuredRow) && (
                        <span> · {sourceSummary(featuredRow)}</span>
                      )}
                    </p>
                    {hasStack && featuredEval ? (
                      <>
                        <p className="nm-match-reason">
                          {featuredEval.explanation}
                        </p>
                        {featuredEval.evidence?.[0] && (
                          <blockquote className="nm-excerpt">
                            “{featuredEval.evidence[0].snippet}”
                          </blockquote>
                        )}
                      </>
                    ) : (
                      <>
                        <p className="nm-match-reason">
                          {l(
                            'You haven’t chosen a stack yet. Here are technologies mentioned in this ad — click any to add it:',
                            'Du har inte valt någon stack än. Här är tekniker som nämns i annonsen — klicka för att lägga till:',
                          )}
                        </p>
                        <div className="nm-chip-cloud">
                          {(featuredRow.features ?? []).slice(0, 5).map((s) => (
                            <button
                              key={s}
                              type="button"
                              className="nm-chip"
                              aria-pressed={prefs.stack.includes(s)}
                              onClick={() => toggleSkill(s)}
                            >
                              + {s}
                            </button>
                          ))}
                        </div>
                      </>
                    )}
                    <div className="nm-card-actions">
                      <button
                        type="button"
                        className="nm-btn-primary"
                        onClick={() => onOpenAd(featuredRow.ad.id)}
                      >
                        {l('Read full ad', 'Läs hela annonsen')}
                      </button>
                      {https(
                        featuredRow.ad.application_url ??
                          featuredRow.ad.source_url,
                      ) && (
                        <a
                          className="nm-btn-secondary"
                          href={https(
                            featuredRow.ad.application_url ??
                              featuredRow.ad.source_url,
                          )}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {l('Original listing ↗', 'Originalannons ↗')}
                        </a>
                      )}
                      <button
                        type="button"
                        className="nm-btn-secondary"
                        aria-pressed={featuredRow.mine === 'saved'}
                        onClick={() =>
                          onMark(
                            featuredRow.ad.id,
                            featuredRow.mine === 'saved' ? undefined : 'saved',
                          )
                        }
                      >
                        {featuredRow.mine === 'saved'
                          ? l('Saved', 'Sparad')
                          : l('Save job', 'Spara jobb')}
                      </button>
                    </div>
                  </article>
                ) : null}

                {/* Evidence-backed contract link when supported for the selected vacancy */}
                {featuredContractLinks?.primary && (
                  <article
                    className="nm-match-card"
                    aria-label={l(
                      'What’s behind this opening?',
                      'Vad ligger bakom tjänsten?',
                    )}
                  >
                    <p className="nm-kicker">
                      {l(
                        'What’s behind this opening?',
                        'Vad ligger bakom tjänsten?',
                      )}{' '}
                      ·{' '}
                      {evidenceLevelLabel(featuredContractLinks.primary.level)}
                    </p>
                    <h3 className="nm-job-title">
                      {featuredContractLinks.primary.contractTitle}
                    </h3>
                    <p className="nm-job-meta">
                      {featuredContractLinks.primary.buyerName ??
                        l('Public buyer', 'Offentlig köpare')}
                      {' · '}
                      {featuredContractLinks.primary.supplierName}
                      {intervalLabel(featuredContractLinks.primary)
                        ? ` · ${intervalLabel(featuredContractLinks.primary)}`
                        : ''}
                    </p>
                    {featuredContractLinks.primary.excerpt && (
                      <blockquote className="nm-excerpt">
                        “{featuredContractLinks.primary.excerpt}”
                      </blockquote>
                    )}
                    {featuredContractLinks.primary.unresolved && (
                      <p className="nm-job-meta">
                        {featuredContractLinks.primary.unresolved}
                      </p>
                    )}
                    <div className="nm-card-actions">
                      {https(featuredContractLinks.primary.contractUrl) && (
                        <a
                          className="nm-btn-secondary"
                          href={https(
                            featuredContractLinks.primary.contractUrl,
                          )}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {l('View contract ↗', 'Visa kontrakt ↗')}
                        </a>
                      )}
                      <button
                        type="button"
                        className="nm-btn-secondary"
                        onClick={() =>
                          onOpenEmployer(
                            featuredContractLinks.primary!.supplierOrgNumber,
                          )
                        }
                      >
                        {l('Related employer ads →', 'Relaterade annonser →')}
                      </button>
                    </div>
                  </article>
                )}
              </div>
            </section>

            {/* SECTION 5 — INTRODUCE THE EMPLOYER */}
            <section
              ref={(el) => {
                chapterRefs.current[5] = el
              }}
              className="nm-chapter nm-chapter-interactive"
              data-chapter="5"
              aria-labelledby="nm-ch5-heading"
            >
              <div className="nm-chapter-card">
                <h2 id="nm-ch5-heading" className="nm-headline">
                  {l('Who’s behind this opening?', 'Vem står bakom tjänsten?')}
                </h2>
                <p className="nm-instruction">
                  {l(
                    'See what the company does, which roles it has advertised, and whether it has advertised junior positions before.',
                    'Se vad företaget gör, vilka roller det har annonserat och om det har utlyst juniora tjänster tidigare.',
                  )}
                </p>
                {employerContext && (
                  <article className="nm-match-card">
                    <h3 className="nm-job-title">{employerContext.name}</h3>
                    <p className="nm-job-meta">
                      {[
                        employerContext.org?.sector === 'public'
                          ? l('Public sector', 'Offentlig sektor')
                          : employerContext.org?.intermediary
                            ? l('Staffing / consultancy', 'Bemanning / konsult')
                            : l('Employer', 'Arbetsgivare'),
                        employerContext.org?.hq_city,
                        l(
                          `${num(employerContext.openCount)} open ads now`,
                          `${num(employerContext.openCount)} öppna annonser nu`,
                        ),
                      ]
                        .filter(Boolean)
                        .join(' · ')}
                    </p>
                    {employerContext.org?.business_description && (
                      <p className="nm-match-reason">
                        {employerContext.org.business_description.slice(0, 180)}
                        {employerContext.org.business_description.length > 180
                          ? '…'
                          : ''}
                      </p>
                    )}
                    {employerContext.sampleJunior ? (
                      <p className="nm-discovered-note">
                        {l(
                          `Observed junior ad: “${employerContext.sampleJunior.ad.headline}” (${employerContext.sampleJunior.ad.published ? fmtDay(employerContext.sampleJunior.ad.published) : fmtDay(employerContext.sampleJunior.ad.first_seen)} · ${sourceSummary(employerContext.sampleJunior) || 'Platsbanken'}). Past ads show advertising activity, not verified hires.`,
                          `Observerad juniorannons: “${employerContext.sampleJunior.ad.headline}” (${employerContext.sampleJunior.ad.published ? fmtDay(employerContext.sampleJunior.ad.published) : fmtDay(employerContext.sampleJunior.ad.first_seen)} · ${sourceSummary(employerContext.sampleJunior) || 'Platsbanken'}). Tidigare annonser visar annonsering, inte bekräftade anställningar.`,
                        )}
                      </p>
                    ) : (
                      <p className="nm-discovered-note">
                        {l(
                          `No dated junior-level ad observed in our current dataset (${num(employerContext.totalObservedAds)} ads tracked for this employer).`,
                          `Ingen daterad juniorannons observerad i vårt nuvarande dataset (${num(employerContext.totalObservedAds)} annonser spårade för arbetsgivaren).`,
                        )}
                      </p>
                    )}
                    {employerContext.orgNum && (
                      <div className="nm-card-actions">
                        <button
                          type="button"
                          className="nm-btn-secondary"
                          onClick={() =>
                            onOpenEmployer(employerContext.orgNum!)
                          }
                        >
                          {l('Explore employer →', 'Utforska arbetsgivare →')}
                        </button>
                      </div>
                    )}
                  </article>
                )}
              </div>
            </section>

            {/* SECTION 6 — REVEAL THE EARLY OPPORTUNITY: CONTRACT SIGNALS */}
            <section
              ref={(el) => {
                chapterRefs.current[6] = el
              }}
              className="nm-chapter nm-chapter-interactive"
              data-chapter="6"
              aria-labelledby="nm-ch6-heading"
            >
              <div className="nm-chapter-card">
                <h2 id="nm-ch6-heading" className="nm-headline">
                  {l('Who might hire next?', 'Vilka kan anställa härnäst?')}
                </h2>
                <p className="nm-instruction">
                  {l(
                    'A contract can reveal upcoming work before a company advertises a role. See what the supplier agreed to deliver and whether similar work was followed by relevant job ads.',
                    'Ett nytt kontrakt kan visa kommande arbete innan en roll annonseras. Se vad leverantören ska leverera och om liknande uppdrag följts av relevanta jobbannonser.',
                  )}
                </p>
                {contractExample ? (
                  <article className="nm-match-card">
                    {!contractExample.sameEmployer && (
                      <p className="nm-kicker">
                        {l(
                          `Separate sourced example: ${contractExample.supplierName}`,
                          `Separat källbelagt exempel: ${contractExample.supplierName}`,
                        )}
                      </p>
                    )}
                    <h3 className="nm-job-title">
                      {contractExample.award.title ??
                        contractExample.award.lot_titles?.[0]?.title ??
                        l('Public IT contract award', 'Offentligt IT-kontrakt')}
                    </h3>
                    <p className="nm-job-meta">
                      {l('Buyer', 'Köpare')}:{' '}
                      {contractExample.award.buyer ??
                        l('Public buyer', 'Offentlig köpare')}
                      {' · '}
                      {l('Supplier', 'Leverantör')}:{' '}
                      {contractExample.supplierName}
                      {contractExample.award.published
                        ? ` · ${fmtDay(contractExample.award.published)}`
                        : ''}
                      {formatSek(
                        contractExample.award.value,
                        contractExample.award.currency,
                      )
                        ? ` · ${formatSek(contractExample.award.value, contractExample.award.currency)}`
                        : ''}
                    </p>
                    <ul className="nm-contract-qa">
                      <li>
                        <strong>{l('Won work:', 'Vunnet uppdrag:')}</strong>{' '}
                        {contractExample.award.kind === 'framework'
                          ? l('Framework agreement', 'Ramavtal')
                          : l('Awarded contract', 'Tilldelat kontrakt')}{' '}
                        ({contractExample.award.publication_number}, TED).
                      </li>
                      <li>
                        <strong>
                          {l('Observed job ads:', 'Observerade annonser:')}
                        </strong>{' '}
                        {l(
                          `${num(contractExample.employerAds.length)} Data/IT ads tracked (${num(contractExample.employerAds.filter(isJuniorRow).length)} junior-level).`,
                          `${num(contractExample.employerAds.length)} Data/IT-annonser spårade (${num(contractExample.employerAds.filter(isJuniorRow).length)} juniora).`,
                        )}
                      </li>
                      <li>
                        <strong>
                          {l('Why follow now:', 'Varför följa nu:')}
                        </strong>{' '}
                        {l(
                          'Contract awards are kept separate from open-vacancy counts and signal potential upcoming staffing demand.',
                          'Kontrakt hålls isär från öppna annonser och signalerar möjliga kommande rekryteringsbehov.',
                        )}
                      </li>
                    </ul>
                    <div className="nm-card-actions">
                      <button
                        type="button"
                        className="nm-btn-primary"
                        onClick={onOpenUpcoming}
                      >
                        {l(
                          'Explore contract signals →',
                          'Utforska kontraktsignaler →',
                        )}
                      </button>
                      {https(contractExample.award.url) && (
                        <a
                          className="nm-btn-secondary"
                          href={https(contractExample.award.url)}
                          target="_blank"
                          rel="noreferrer"
                        >
                          {l('View contract ↗', 'Visa kontrakt ↗')}
                        </a>
                      )}
                    </div>
                    {historicalEval && historicalEval.eligibleContracts > 0 && (
                      <p className="nm-job-meta">
                        {l(
                          `Historical check (60-day retrospective window): ${num(historicalEval.followedByRelevantAd)} of ${num(historicalEval.eligibleContracts)} eligible awards (${((historicalEval.shareFollowed ?? 0) * 100).toFixed(1)}%) were followed by a relevant ad${historicalEval.medianDaysToFirstAd != null ? ` (median ${historicalEval.medianDaysToFirstAd} days)` : ''}, including ${num(historicalEval.followedByJuniorAd)} junior ads. ${num(historicalEval.incompleteFollowUp)} recent awards have incomplete follow-up.`,
                          `Historisk kontroll (60 dagars retrospektivt fönster): ${num(historicalEval.followedByRelevantAd)} av ${num(historicalEval.eligibleContracts)} kvalificerade tilldelningar (${((historicalEval.shareFollowed ?? 0) * 100).toFixed(1)} %) följdes av en relevant annons${historicalEval.medianDaysToFirstAd != null ? ` (median ${historicalEval.medianDaysToFirstAd} dagar)` : ''}, varav ${num(historicalEval.followedByJuniorAd)} juniorannonser. ${num(historicalEval.incompleteFollowUp)} nya tilldelningar har ofullständig uppföljning.`,
                        )}
                      </p>
                    )}
                  </article>
                ) : (
                  <div className="nm-actions">
                    <button
                      type="button"
                      className="nm-btn-primary"
                      onClick={onOpenUpcoming}
                    >
                      {l(
                        'Explore contract signals →',
                        'Utforska kontraktsignaler →',
                      )}
                    </button>
                  </div>
                )}
              </div>
            </section>

            {/* SECTION 7 — FINISH WITH A PERSONALIZED OVERVIEW AND TWO NEXT ACTIONS */}
            <section
              ref={(el) => {
                chapterRefs.current[7] = el
              }}
              className="nm-chapter nm-chapter-final"
              data-chapter="7"
              aria-labelledby="nm-ch7-heading"
            >
              <div className="nm-chapter-card">
                <h2 id="nm-ch7-heading" className="nm-headline">
                  {hasStack
                    ? l(
                        'What’s new for your stack?',
                        'Vad är nytt för din stack?',
                      )
                    : l(
                        'Ready to explore open roles?',
                        'Redo att utforska öppna roller?',
                      )}
                </h2>

                {hasStack ? (
                  <>
                    <div
                      className="nm-window-row"
                      role="group"
                      aria-label={l('Time window', 'Tidsperiod')}
                    >
                      {MATCH_WINDOWS.map((w) => (
                        <button
                          key={w}
                          type="button"
                          className="nm-window-pill"
                          aria-pressed={prefs.window === w}
                          onClick={() => onPrefs({ ...prefs, window: w })}
                        >
                          {l(...WINDOW_LABELS[w])}
                        </button>
                      ))}
                    </div>

                    <div className="nm-live-row" aria-live="polite">
                      <strong className="nm-live-count">
                        {l(
                          `${num(total)} matching jobs published ${windowPhrase}.`,
                          `${num(total)} matchande jobb publicerade ${windowPhrase}.`,
                        )}
                      </strong>
                      <span className="nm-live-sub">
                        {l(
                          `${num(openMatchCount)} open total · refreshed ${refreshedAt}`,
                          `${num(openMatchCount)} öppna totalt · uppdaterad ${refreshedAt}`,
                        )}
                      </span>
                    </div>

                    {preview.length > 0 ? (
                      <ol className="nm-preview-list">
                        {preview.map((r) => {
                          const ev = evalMap.get(r.ad.id)
                          return (
                            <li
                              key={r.ad.id}
                              className="nm-preview-item"
                              data-ad-id={r.ad.id}
                            >
                              <button
                                type="button"
                                className="nm-preview-btn"
                                onClick={() => handleOpenCardFromMap(r.ad.id)}
                              >
                                <span className="nm-preview-title">
                                  {r.ad.headline}
                                </span>
                                <span className="nm-preview-meta">
                                  {r.ad.employer}
                                  {r.ad.municipality
                                    ? ` · ${r.ad.municipality}`
                                    : ''}
                                  {r.ad.published
                                    ? ` · ${fmtDay(r.ad.published)}`
                                    : ''}
                                </span>
                                {ev && (
                                  <span
                                    className={`nm-preview-fit is-${ev.tier}`}
                                  >
                                    {ev.explanation}
                                  </span>
                                )}
                              </button>
                            </li>
                          )
                        })}
                      </ol>
                    ) : (
                      <p className="nm-empty-state">
                        {openMatchCount > 0
                          ? l(
                              `No matching jobs published ${windowPhrase}, but ${num(openMatchCount)} older open matches fit your stack.`,
                              `Inga matchande jobb publicerade ${windowPhrase}, men ${num(openMatchCount)} äldre öppna jobb matchar din stack.`,
                            )
                          : l(
                              'No open vacancies match this combination with the current filters.',
                              'Inga öppna jobb matchar den här kombinationen med nuvarande filter.',
                            )}
                      </p>
                    )}

                    {newlyDiscovered.length > 0 && (
                      <p className="nm-discovered-note">
                        {l(
                          `+ ${num(newlyDiscovered.length)} newly discovered without an original publication date (${windowPhrase}).`,
                          `+ ${num(newlyDiscovered.length)} nyupptäckta utan ursprungligt publiceringsdatum (${windowPhrase}).`,
                        )}
                      </p>
                    )}

                    <div className="nm-actions">
                      <button
                        type="button"
                        className="nm-btn-primary"
                        onClick={() =>
                          onViewAll(
                            requiredSkill
                              ? { skill: requiredSkill }
                              : undefined,
                          )
                        }
                      >
                        {total === 0 && openMatchCount > 0
                          ? l('See all open matches', 'Visa alla öppna träffar')
                          : l(
                              `Explore matching jobs (${num(total)})`,
                              `Utforska matchande jobb (${num(total)})`,
                            )}
                      </button>
                      <button
                        type="button"
                        className="nm-btn-secondary"
                        onClick={onOpenUpcoming}
                      >
                        {l(
                          'Explore contract signals',
                          'Utforska kontraktsignaler',
                        )}
                      </button>
                    </div>

                    <div className="nm-save-bar">
                      <button
                        type="button"
                        className="nm-link-btn"
                        onClick={() => {
                          onPrefs({ ...prefs })
                          setSavedToast(true)
                          if (!owner) onSignIn()
                        }}
                      >
                        {l('Save my stack', 'Spara min stack')}
                      </button>
                      <button
                        type="button"
                        className="nm-link-btn"
                        onClick={() => scrollToChapter(3)}
                      >
                        {l('Edit stack', 'Ändra stack')}
                      </button>
                      <button
                        type="button"
                        className="nm-link-btn"
                        onClick={() => scrollToChapter(1)}
                      >
                        {l('Replay guide', 'Spela upp guide')}
                      </button>
                      <span className="nm-save-status">
                        {owner && prefsSynced
                          ? l(
                              'Saved in this browser and synced to your account.',
                              'Sparad i denna webbläsare och synkad till ditt konto.',
                            )
                          : savedToast
                            ? l(
                                'Saved in this browser. Sign in to sync across devices.',
                                'Sparad i denna webbläsare. Logga in för att synka mellan enheter.',
                              )
                            : l(
                                'Stored locally in this browser.',
                                'Lagras lokalt i denna webbläsare.',
                              )}
                      </span>
                    </div>
                  </>
                ) : (
                  <>
                    <p className="nm-instruction">
                      {l(
                        'Jump straight into all open roles across Sweden, or scroll back up to pick your skills.',
                        'Hoppa direkt in i alla öppna roller i Sverige, eller scrolla upp för att välja dina tekniker.',
                      )}
                    </p>
                    <div className="nm-actions">
                      <button
                        type="button"
                        className="nm-btn-primary"
                        onClick={onBrowseAll}
                      >
                        {l('Explore open jobs', 'Utforska öppna jobb')}
                      </button>
                      <button
                        type="button"
                        className="nm-btn-secondary"
                        onClick={onOpenUpcoming}
                      >
                        {l(
                          'Explore contract signals',
                          'Utforska kontraktsignaler',
                        )}
                      </button>
                    </div>
                  </>
                )}
              </div>
            </section>
          </>
        )}
      </div>
    </div>
  )
}
