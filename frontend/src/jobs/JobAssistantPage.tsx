/**
 * #jobs, the desk: every open Data/IT ad, with its fit against the reader's own stack (stack.ts,
 * docs/products/jobs/job-assistant.md). One top row (title, a compact search, last update), list tabs
 * with counts and compact filters, the list ("Ads") on the left and the open ad on the right; under 760 px the ad
 * replaces the list with a back button. The search, filters, list, tab and open ad live in the
 * address, so a link shares the view and the back button closes an ad. Marks (saved, applied,
 * closed) are kept on this device, and in the owner store with the owner token.
 */
import {
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { l } from '../i18n'
import {
  goBackOrFallback,
  returnLabelOf,
  setHashParams,
  type Route,
} from '../router'
import AdDetail from './AdDetail'
import { Notes } from './Bar'
import Filters, { FilterControls, activeFilterCount, type Tab } from './Filters'
import JobMap from './JobMap'
import GroupBar from './GroupBar'
import MobileMap from './MobileMap'
import { anyFilter, filterKey, withoutFilters } from './FilterRows'
import { newJobs, SINCE, type Since } from './newJobs'
import { isStackMatch, openUniqueVacancies } from './newMatches'
import { useVisit } from './useVisit'
import { useIsMobile } from './BrickSurface'
import { usePreview } from './usePreview'
import {
  hasSavedFilters,
  PREF_FILTERS,
  type UserPreferences,
} from './preferences'
import JobBackdrop from './JobBackdrop'
import Overview from './Overview'
import EmployersView from './EmployersView'
import ProfileView from './ProfileView'
import Upcoming, { type UpcomingView } from './Upcoming'
import ScopeBar from './ScopeBar'
import CoreShares from './CoreShares'
import { coreShares } from './shares'
import { countiesOf, inProfile, profileOf, rowInPlace } from './scope'
import StackPicker from './StackPicker'
import { stackOf } from './stack'
import { similar } from './similar'
import { deadlines } from './ics'
import { useJobData } from './useJobData'
import { useAuth } from './useAuth'
import { scoreCvMatch, type CvMatchResult } from './cvMatch'
import {
  readLocalCv,
  writeLocalCv,
  type CvProfile,
  type StoredCv,
} from './cvParser'
import { loaded, useJson } from '../useJson'
import type { Employers, Organisations, Row, Signals } from './model'
import { buildContractGroups, buildEmployerGroups } from './mapBricks'
import {
  buildGroups,
  filterByGroups,
  listGroupOptions,
  resolveGroupDim,
  resolveGroupSort,
  resolveSubgroupDim,
  selectedGroupsOf,
} from './grouping'
import {
  deleteCv,
  https,
  loadCv,
  ownerToken,
  recordsNote,
  rows as joinRows,
  type Mine,
  saveCv,
} from './data'
import {
  DEFAULT_QUERY,
  SEMANTIC_SEARCH_ENABLED,
  facetCounts,
  filterCandidatePool,
  listCounts,
  parseQuery,
  queryParams,
  search as searchRows,
  today,
  type List,
  type Query,
} from './query'
import {
  encodeQueryVector,
  hybridRankRows,
  loadSemanticIndex,
  type HybridDiagnostics,
} from './semantic'
import '@fontsource-variable/inter-tight/wght.css'
import './job-assistant.css'
import './job-assistant-desk.css'
import './job-assistant-motion.css'
import './job-assistant-sections.css'
import './mobile-map.css'
import { scrollToElement } from '../ui/scrollTo'

const narrow = () => matchMedia('(max-width: 760px)').matches
const EMPTY: Record<List, [string, string]> = {
  saved: ['Nothing saved yet.', 'Inget sparat än.'],
  applied: ['Nothing marked as applied yet.', 'Inget markerat som sökt än.'],
  closed: ['Nothing closed yet.', 'Inget stängt än.'],
  all: ['No ad matches this view.', 'Ingen annons passar den här vyn.'],
}

const NO_ROWS: Row[] = []
const overviewActions = () => [
  ...document.querySelectorAll<HTMLElement>('.ja-overview :is(button, a)'),
]

/** Roles first; one role or one place would be a single brick, so the next question instead. */
const phoneGrouping = (q: Query) =>
  !q.role || q.role.includes(',') ? 'role' : !q.place ? 'place' : 'employer'

export default function JobAssistantPage({ route }: { route: Route }) {
  const auth = useAuth()
  const [owner] = useState(() => Boolean(ownerToken()))
  const signedIn = Boolean(auth.user || owner)
  const [cv, setCv] = useState<StoredCv | null>(readLocalCv)
  const {
    data,
    records,
    mine,
    mark,
    prefs,
    updatePrefs,
    prefsSynced,
    unsynced,
    failed,
    retry,
  } = useJobData(signedIn)

  useEffect(() => {
    if (!auth.user) return
    let live = true
    void loadCv(true).then((remote) => {
      if (!live) return
      if (remote) {
        writeLocalCv(remote)
        setCv(remote)
      }
    })
    return () => {
      live = false
    }
  }, [auth.user])

  const handleSaveCv = async (payload: {
    filename: string | null
    profile: CvProfile
    store_text: boolean
    extracted_text?: string
  }) => {
    let updatedAt = new Date().toISOString()
    let hasText = Boolean(payload.store_text && payload.extracted_text?.trim())
    if (auth.user) {
      const res = await saveCv(payload)
      updatedAt = res.updated_at
      hasText = res.has_text
    }
    const stored: StoredCv = {
      filename: payload.filename,
      profile: payload.profile,
      has_text: hasText,
      updated_at: updatedAt,
    }
    writeLocalCv(stored)
    setCv(stored)
  }

  const handleDeleteCv = async () => {
    if (auth.user) await deleteCv()
    writeLocalCv(null)
    setCv(null)
  }

  const handleAccountDeleted = () => {
    writeLocalCv(null)
    setCv(null)
    retry()
  }
  // These wait for the ads: on a slow phone they would share its connection and delay the first job.
  const later = (name: string) => (data ? `job-assistant/${name}.json` : null)
  const orgsFile = useJson<Organisations>(later('organisations'))
  const orgs = loaded(orgsFile)
  const employersFile = useJson<Employers>(later('employers'))
  const employers = loaded(employersFile)
  // Motion runs only after the reader acts, never on first paint (job-assistant-motion.css).
  const [moved, setMoved] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  /** Scroll position of each phone view, by address. */
  const scrolled = useRef(new Map<string, number>())
  const mapRef = useRef<HTMLDivElement>(null)
  // Set when this page opened the ad, so closing it can step back instead of adding history.
  const openedHere = useRef<{ id: string; y: number } | null>(null)
  const now = useMemo(() => new Date(), [data])
  const day = today(now)

  const all = useMemo(
    () => (data ? joinRows(data, mine, orgs) : []),
    [data, mine, orgs],
  )
  function markJob(id: string, value: Mine | undefined) {
    setMoved(true)
    mark(all.find((row) => row.ad.id === id)?.reviewId ?? id, value)
  }
  const defaultList: List = 'all'
  const query = useMemo(
    () => parseQuery(route.params, all, defaultList),
    [route.params, all, defaultList],
  )
  const tabParam = route.params.get('tab')
  const hasDirectAdsIntent =
    route.params.has('ad') ||
    route.params.has('q') ||
    route.params.has('role') ||
    route.params.has('place') ||
    route.params.has('skill') ||
    route.params.has('list') ||
    route.params.has('work') ||
    route.params.has('level') ||
    route.params.has('hire') ||
    route.params.has('source') ||
    route.params.has('org') ||
    route.params.has('view') ||
    route.params.has('group') ||
    route.params.has('sub') ||
    route.params.has('groups') ||
    route.params.has('industry') ||
    route.params.has('focus') ||
    route.params.has('pub') ||
    route.params.has('match')
  const tab: Tab =
    tabParam === 'overview'
      ? 'overview'
      : tabParam === 'employers'
        ? 'employers'
        : tabParam === 'upcoming'
          ? 'upcoming'
          : tabParam === 'profile' || tabParam === 'about'
            ? 'profile'
            : tabParam === 'ads' || hasDirectAdsIntent
              ? ''
              : 'overview'
  const adId = route.params.get('ad')
  // Only the map of employers reads it.
  const signals = loaded(
    useJson<Signals>(
      tab === '' && query.map === 'employers' ? later('signals') : null,
    ),
  )
  const isMobile = useIsMobile()
  // New jobs has no desktop design of its own; a shared link shows the phone's view there.
  const mobileMap = (isMobile || query.view === 'new') && tab === '' && !adId
  // An address that says more than the tab is a choice already made, often by someone else.
  // The stack saved here is put in every address and is no such choice.
  const chosenAddress = [...route.params].some(
    ([k, v]) =>
      k !== 'tab' &&
      k !== 'view' &&
      k !== 'feed' &&
      k !== 'since' &&
      k !== 'open' &&
      !(k === 'stack' && v === prefs.stack.join(',')),
  )
  // What decides which jobs match and how they are grouped. Opening an ad, a group or another view
  // changes the address but not this, so the filters are not worked out again then.
  const phone = isMobile || query.view === 'new'
  const filters = JSON.stringify({
    ...query,
    stack: query.stack || (phone ? prefs.stack.join(',') : ''),
    view: '',
    feed: '',
    since: '',
    open: '',
    focus: '',
    from: '',
    // New jobs has its own period, and a phone shows the newest first unless a stack ranks the jobs.
    pub: query.view === 'new' ? '' : query.pub,
    sort:
      query.sort ||
      (phone && !prefs.stack.length && !query.stack ? 'published' : ''),
  })
  const applied = useMemo(() => JSON.parse(filters) as Query, [filters])
  const deferredQuery = useDeferredValue(applied)
  const isFilterPending = applied !== deferredQuery
  // Overview works out its own numbers, so the map's lists and groups are not made for it.
  const listed = tab === 'overview' ? NO_ROWS : all
  const lexicalRows = useMemo(
    () => searchRows(listed, deferredQuery, day),
    [listed, deferredQuery, day],
  )
  const [semanticState, setSemanticState] = useState<{
    key: string
    rows: Row[]
  } | null>(null)
  const semanticKey = useMemo(
    () =>
      SEMANTIC_SEARCH_ENABLED && deferredQuery.q.trim()
        ? `${listed.length}|${day}|${JSON.stringify(deferredQuery)}`
        : '',
    [listed.length, day, deferredQuery],
  )

  useEffect(() => {
    if (!SEMANTIC_SEARCH_ENABLED || !semanticKey || !listed.length) return
    const qText = deferredQuery.q.trim()
    if (!qText) return
    const controller = new AbortController()
    let active = true
    const run = async () => {
      const [index, encoded] = await Promise.all([
        loadSemanticIndex(),
        encodeQueryVector(qText, { signal: controller.signal }),
      ])
      if (!active || controller.signal.aborted) return
      const pool = filterCandidatePool(listed, deferredQuery, day)
      const result = hybridRankRows(
        pool,
        qText,
        encoded.ok ? encoded.vector : null,
        index,
        {
          queryEncodeMs: encoded.encodeMs,
          provider: encoded.ok ? encoded.provider : 'bm25f_fallback',
          fallbackReason: encoded.ok ? null : encoded.reason,
        },
      )
      if (!active || controller.signal.aborted) return
      setSemanticState({ key: semanticKey, rows: result.rows })
      if (typeof window !== 'undefined') {
        ;(
          window as unknown as {
            __JOBBRICKS_SEARCH_DIAGNOSTICS__?: HybridDiagnostics
          }
        ).__JOBBRICKS_SEARCH_DIAGNOSTICS__ = result.diagnostics
      }
    }
    void run()
    return () => {
      active = false
      controller.abort()
    }
  }, [semanticKey, listed, deferredQuery, day])

  const filteredRows =
    SEMANTIC_SEARCH_ENABLED && semanticKey && semanticState?.key === semanticKey
      ? semanticState.rows
      : lexicalRows
  // Role groups need no employer file, so a phone can show them first.
  const groupDim = resolveGroupDim(
    // A link to an opened group without its dimension means the wide map's own, industry.
    deferredQuery.group ||
      (isMobile && !query.focus && !deferredQuery.groups
        ? phoneGrouping(deferredQuery)
        : ''),
  )
  const subDim = isMobile
    ? 'none'
    : resolveSubgroupDim(deferredQuery.sub, groupDim)
  const matchStack = useMemo(
    () => (query.stack ? stackOf(query.stack) : prefs.stack),
    [query.stack, prefs.stack],
  )
  const groupSort = resolveGroupSort(deferredQuery.gsort)
  const selectedGroupKeys = useMemo(
    () => selectedGroupsOf(deferredQuery.groups),
    [deferredQuery.groups],
  )
  const industryOptions = useMemo(
    () => listGroupOptions(filteredRows, 'industry', 'size', employers, orgs),
    [filteredRows, employers, orgs],
  )
  /** The two filters that need the employer files. */
  const byEmployer = useCallback(
    (rows: typeof all) => {
      let base = deferredQuery.industry
        ? filterByGroups(
            rows,
            'industry',
            [deferredQuery.industry],
            employers,
            orgs,
          )
        : rows
      if (deferredQuery.has_contract === '1' && orgs)
        base = base.filter(
          (r) =>
            Boolean(r.ad.organisation_number) &&
            (orgs.organisations[r.ad.organisation_number!]?.awards?.length ??
              0) > 0,
        )
      return base
    },
    [deferredQuery.industry, deferredQuery.has_contract, employers, orgs],
  )
  const industryFiltered = useMemo(
    () => byEmployer(filteredRows),
    [byEmployer, filteredRows],
  )
  const groupOptions = useMemo(
    () =>
      listGroupOptions(
        industryFiltered,
        groupDim,
        groupSort,
        employers,
        orgs,
        matchStack,
      ),
    [industryFiltered, groupDim, groupSort, employers, orgs, matchStack],
  )
  const rawShown = useMemo(
    () =>
      filterByGroups(
        industryFiltered,
        groupDim,
        selectedGroupKeys,
        employers,
        orgs,
        matchStack,
      ),
    [
      industryFiltered,
      groupDim,
      selectedGroupKeys,
      employers,
      orgs,
      matchStack,
    ],
  )
  const cvScores = useMemo(() => {
    const map = new Map<string, CvMatchResult>()
    if (!cv || cv.profile.skills.length === 0) return map
    for (const r of rawShown) {
      map.set(r.ad.id, scoreCvMatch(r, cv.profile))
    }
    return map
  }, [rawShown, cv])
  const shown = useMemo(() => {
    if (query.sort !== 'cv' || cvScores.size === 0) return rawShown
    return [...rawShown].sort(
      (a, b) =>
        (cvScores.get(b.ad.id)?.score ?? 0) -
        (cvScores.get(a.ad.id)?.score ?? 0),
    )
  }, [rawShown, query.sort, cvScores])
  const mapGroups = useMemo(
    () =>
      buildGroups(
        shown,
        groupDim,
        subDim,
        groupSort,
        employers,
        orgs,
        matchStack,
      ),
    [shown, groupDim, subDim, groupSort, employers, orgs, matchStack],
  )
  const hasSkillStrengths = useMemo(
    () =>
      all.some(
        (r) => (r.required?.length ?? 0) > 0 || (r.preferred?.length ?? 0) > 0,
      ),
    [all],
  )
  const isMap = tab === ''
  const chosenSkills = useMemo(
    () => [...new Set([...stackOf(query.stack), ...stackOf(query.skill)])],
    [query.stack, query.skill],
  )
  const chosenSkillSet = useMemo(() => new Set(chosenSkills), [chosenSkills])
  const lists = useMemo(
    () => listCounts(listed, deferredQuery),
    [listed, deferredQuery],
  )
  // The counts beside each choice are what choosing it gives, so they follow the filters that are
  // not counted themselves: date, match and the employer's industry and contracts.
  const counts = useMemo(() => {
    const { pub, match, stack, industry, has_contract } = deferredQuery
    const rows =
      pub || match
        ? searchRows(listed, { ...DEFAULT_QUERY, pub, match, stack }, day)
        : listed
    return facetCounts(
      industry || has_contract ? byEmployer(rows) : rows,
      deferredQuery,
    )
  }, [listed, deferredQuery, day, byEmployer])
  const counties = useMemo(() => countiesOf(all), [all])
  const contractMapData = useMemo(
    () =>
      isMap && deferredQuery.map === 'contracts'
        ? buildContractGroups(
            orgs,
            employers,
            deferredQuery,
            counties,
            day,
            chosenSkillSet,
          )
        : null,
    [isMap, deferredQuery, orgs, employers, counties, day, chosenSkillSet],
  )
  const employerMapData = useMemo(
    () =>
      isMap && deferredQuery.map === 'employers'
        ? buildEmployerGroups(
            employers,
            orgs,
            signals,
            deferredQuery,
            counties,
            chosenSkillSet,
          )
        : null,
    [isMap, deferredQuery, employers, orgs, signals, counties, chosenSkillSet],
  )
  const customBrickData = contractMapData ?? employerMapData
  const featureKinds = useMemo(
    () => new Map((data?.features.features ?? []).map((f) => [f.name, f.kind])),
    [data],
  )
  // The scope alone (role and place), for the core technology shares.
  const core = useMemo(
    () =>
      coreShares(
        listed.filter(
          (r) =>
            rowInPlace(r, query.place) && inProfile(r.facts?.role, query.role),
        ),
        data?.features.features ?? [],
        profileOf(query.role),
      ),
    [listed, query.place, query.role, data],
  )
  const opened = adId
    ? (shown.find(
        (r) =>
          r.ad.id === adId ||
          r.canonical_id === adId ||
          r.merged_ids?.includes(adId),
      ) ??
      all.find(
        (r) =>
          r.ad.id === adId ||
          r.canonical_id === adId ||
          r.merged_ids?.includes(adId),
      ))
    : undefined

  const go = (
    params: URLSearchParams,
    push = false,
    meta?: { returnLabel?: string },
  ) => {
    if (push) {
      scrolled.current.set(location.hash, window.scrollY)
      if (tab === 'overview')
        leftAt.current = overviewActions().indexOf(
          document.activeElement as HTMLElement,
        )
      scrolled.current.delete(`${route.path}?${params}`)
    }
    setHashParams(route.path, params, push, meta)
  }
  /** My choices, unfolded until the reader has answered or folded them; null before they act. */
  const [setupOpen, setSetupOpen] = useState<boolean | null>(null)
  const showSetup =
    setupOpen ?? (!prefs.setup && !hasSavedFilters(prefs) && !chosenAddress)
  const setQuery = (next: Query, push = false, keepTab = false) => {
    setMoved(true)
    // New jobs starts with every job. Changing a filter there asks for the filtered ones.
    const q =
      next.view === 'new' &&
      query.view === 'new' &&
      filterKey(next) !== filterKey(query)
        ? { ...next, feed: 'mine' }
        : next
    const p = queryParams(route.params, q, defaultList)
    if (!keepTab) p.set('tab', 'ads')
    if (p.get('tab') !== 'upcoming') {
      p.delete('days')
      p.delete('uview')
      p.delete('item')
    }
    if (p.get('tab') !== 'profile') p.delete('owner')
    if (q.list !== query.list) p.delete('ad')
    if (setupOpen === null) setSetupOpen(showSetup)
    // Clearing every filter is a choice too: say so, or the saved ones would return.
    if (anyFilter(q)) p.delete('all')
    else if (isMobile && hasSavedFilters(prefs) && anyFilter(query))
      p.set('all', '1')
    go(p, push)
  }
  const useSaved = (saved: UserPreferences, view = query.view) => {
    // Everything else is cleared, so the choices give exactly what they say.
    const next: Query = {
      ...DEFAULT_QUERY,
      stack: saved.stack.join(','),
      view,
      feed: view === 'new' ? 'mine' : '',
      since: query.since,
    }
    for (const k of PREF_FILTERS) next[k] = saved[k]
    setQuery(next)
  }
  const saveChoices = () => {
    const next = { ...prefs, setup: 'done' as const }
    for (const k of PREF_FILTERS) next[k] = query[k]
    updatePrefs(next)
  }
  const saveStack = (stack: string[]) => {
    updatePrefs({ ...prefs, stack })
    setQuery({ ...query, stack: stack.join(',') }, true)
  }
  /** From Overview to the jobs with exactly these filters; `everything` keeps the saved ones away. */
  const openJobs = (filters: Partial<Query>, everything = false) => {
    setMoved(true)
    const next = { ...DEFAULT_QUERY, stack: prefs.stack.join(','), ...filters }
    const p = queryParams(new URLSearchParams(), next, defaultList)
    p.set('tab', 'ads')
    if (everything && isMobile && hasSavedFilters(prefs)) p.set('all', '1')
    go(p, true, { returnLabel: currentReturnLabel() })
  }
  const choose = (choice: Partial<Query>) => {
    const p = queryParams(route.params, { ...query, ...choice }, defaultList)
    p.set('tab', 'overview')
    go(p)
  }
  // Role, place and period keep the view they were changed in.
  const setScope = (q: Query, push = false) => setQuery(q, push, true)
  const currentReturnLabel = (): string => {
    if (adId) return l('Back to advertisement', 'Tillbaka till annonsen')
    if (tab === 'employers')
      return route.params.get('org')
        ? l('Back to employer', 'Tillbaka till arbetsgivaren')
        : l('Back to employers', 'Tillbaka till arbetsgivare')
    if (tab === 'upcoming') {
      const it = route.params.get('item')
      if (it?.startsWith('contract::'))
        return l('Back to contract details', 'Tillbaka till kontraktsdetaljer')
      if (it?.startsWith('pos::'))
        return l('Back to position details', 'Tillbaka till tjänstedetaljer')
      if (it?.startsWith('signal::'))
        return l('Back to hiring signal', 'Tillbaka till rekryteringssignal')
      return l('Back to Upcoming', 'Tillbaka till Kommande')
    }
    if (tab === 'overview')
      return l('Back to Overview', 'Tillbaka till översikt')
    if (tab === 'profile') return l('Back to Profile', 'Tillbaka till Profil')
    if (query.focus) return l('Back to group', 'Tillbaka till gruppen')
    if (mobileMap && query.view === 'list')
      return l('Back to the list', 'Tillbaka till listan')
    if (query.view === 'new')
      return l('Back to New jobs', 'Tillbaka till nya jobb')
    return l('Back to the map', 'Tillbaka till kartan')
  }
  const withAd = (id: string) => {
    const p =
      tab === ''
        ? new URLSearchParams(route.params)
        : new URLSearchParams(query.stack ? { stack: query.stack } : undefined)
    p.set('ad', id)
    p.set('tab', 'ads')
    p.delete('item')
    p.delete('uview')
    return p
  }
  const href = (id: string) => `${route.path}?${withAd(id)}`
  const open = (id: string) => {
    setMoved(true)
    openedHere.current = { id, y: window.scrollY }
    go(withAd(id), true, { returnLabel: currentReturnLabel() })
  }
  const openInList = (id: string) => {
    open(id)
  }
  const employerSectionRaw = route.params.get('section')
  const employerSection =
    employerSectionRaw === 'ads' ||
    employerSectionRaw === 'contracts' ||
    employerSectionRaw === 'financials'
      ? employerSectionRaw
      : 'overview'
  const setEmployerSection = (
    section: 'overview' | 'ads' | 'contracts' | 'financials',
  ) => {
    const p = new URLSearchParams(route.params)
    if (section === 'overview') p.delete('section')
    else p.set('section', section)
    go(p, false)
  }
  const openEmployer = (orgNumber: string) => {
    setMoved(true)
    const p = new URLSearchParams()
    if (query.stack) p.set('stack', query.stack)
    p.set('tab', 'employers')
    p.set('org', orgNumber)
    go(p, true, { returnLabel: currentReturnLabel() })
  }
  const upcomingViewRaw = route.params.get('uview')
  const upcomingView: UpcomingView =
    upcomingViewRaw === 'signals' ||
    upcomingViewRaw === 'contracts' ||
    upcomingViewRaw === 'team'
      ? upcomingViewRaw
      : 'jobs'
  const upcomingItem = route.params.get('item') || undefined
  const setUpcomingView = (v: UpcomingView, push = false) => {
    const p = new URLSearchParams(route.params)
    p.set('tab', 'upcoming')
    if (v === 'jobs') p.delete('uview')
    else p.set('uview', v)
    p.delete('item')
    go(p, push)
  }
  const openUpcomingItem = (item: string) => {
    setMoved(true)
    const p = new URLSearchParams(route.params)
    p.set('tab', 'upcoming')
    if (item.startsWith('contract::')) p.set('uview', 'contracts')
    else if (item.startsWith('signal::')) p.set('uview', 'signals')
    p.set('item', item)
    p.delete('ad')
    p.delete('org')
    p.delete('section')
    go(p, true, { returnLabel: currentReturnLabel() })
  }
  const closeUpcomingItem = () => {
    goBackOrFallback(() => {
      const p = new URLSearchParams(route.params)
      p.delete('item')
      p.set('tab', 'upcoming')
      go(p, false)
    })
  }
  const close = () => {
    goBackOrFallback(() => {
      const p = new URLSearchParams(route.params)
      p.delete('ad')
      go(p, false)
    })
  }
  const closeEmployer = () => {
    goBackOrFallback(() => {
      const p = new URLSearchParams()
      if (query.stack) p.set('stack', query.stack)
      p.set('tab', 'employers')
      go(p, false)
    })
  }
  const filterEmployerAds = (org: string) =>
    setQuery(
      {
        ...DEFAULT_QUERY,
        stack: query.stack,
        org,
        view: 'map',
        map: '',
      },
      true,
    )
  const showTab = (t: Tab) => {
    const p = new URLSearchParams(route.params)
    if (t === '') {
      p.set('tab', 'ads')
      if (!p.get('stack')) {
        p.delete('match')
        p.delete('pub')
        p.delete('from')
      }
    } else if (t === 'overview') p.set('tab', 'overview')
    else p.set('tab', t)
    p.delete('ad')
    if (t !== 'employers') {
      p.delete('org')
      p.delete('section')
    }
    if (t !== 'upcoming') {
      p.delete('days')
      p.delete('uview')
      p.delete('item')
    }
    if (t !== 'profile') p.delete('owner')
    if (t === 'overview') {
      p.delete('pub')
      p.delete('match')
      p.delete('from')
    }
    go(p, true)
  }

  // The saved choices open a phone's map when the address makes none, once per visit to the tab. A link
  // with filters shows what its sender saw, and never changes what is saved here.
  const entered = useRef<Tab | null>(null)
  useEffect(() => {
    if (entered.current === tab) return
    entered.current = tab
    const phone = isMobile && tab === ''
    if (phone ? chosenAddress : route.params.has('stack')) return
    const saved = { ...query, stack: prefs.stack.join(',') }
    if (phone) for (const k of PREF_FILTERS) saved[k] = prefs[k]
    go(queryParams(route.params, saved, defaultList))
  }, [tab])

  // On a new device the account's choices arrive after the page: they count as saved here then,
  // unless the reader has already begun.
  const synced = useRef(false)
  useEffect(() => {
    if (!prefsSynced || synced.current) return
    synced.current = true
    if (mobileMap && !chosenAddress && !moved)
      if (hasSavedFilters(prefs)) {
        const next = { ...query, stack: prefs.stack.join(',') }
        for (const k of PREF_FILTERS) next[k] = prefs[k]
        go(queryParams(route.params, next, defaultList))
      }
  }, [prefsSynced, prefs])

  // Back on a phone returns to where the reader was in the groups, a group or the list.
  const employerList =
    isMobile && tab === 'employers' && !route.params.get('org')
  useEffect(() => {
    if (mobileMap || employerList || tab === 'overview')
      window.scrollTo({
        top: scrolled.current.get(location.hash) ?? 0,
        // The phone map keeps its glide: a jump there lands short of the saved place.
        behavior: tab === 'overview' ? 'instant' : 'auto',
      })
  }, [mobileMap, employerList, tab === 'overview', query.focus, query.view])

  // Another view opens at its top with its heading in focus. Back to Overview returns to the place
  // and the action it was left at.
  const arrived = useRef(`${tab} ${upcomingItem}`)
  const leftAt = useRef(-1)
  useEffect(() => {
    const here = `${tab} ${upcomingItem}`
    if (arrived.current === here) return
    arrived.current = here
    if (adId) return
    const target =
      tab === 'overview'
        ? overviewActions()[leftAt.current]
        : document.querySelector<HTMLElement>('.ja :is(h1, h2)')
    if (tab !== 'overview') {
      // At once: Safari stops a gliding scroll when something takes focus.
      window.scrollTo({
        top: scrolled.current.get(location.hash) ?? 0,
        behavior: 'instant',
      })
      target?.setAttribute('tabindex', '-1')
    }
    target?.focus({ preventScroll: true })
  }, [tab, upcomingItem, adId])

  // An employer profile takes focus on a phone, and its line gets it back.
  const employer = tab === 'employers' ? route.params.get('org') : null
  const lastEmployer = useRef<string | null>(null)
  useEffect(() => {
    const last = lastEmployer.current
    lastEmployer.current = employer
    if (!isMobile || employer === last) return
    document
      .querySelector<HTMLElement>(
        employer
          ? '.ja-back-inline'
          : `[data-group-key="${CSS.escape(last ?? '')}"]`,
      )
      ?.focus({ preventScroll: true })
  }, [employer, isMobile])

  // An opened ad on a phone: its back button is where the reader lands, below the site header.
  useEffect(() => {
    if (!adId || !narrow()) return
    scrollToElement(document.querySelector('.ja-detail'))
    document
      .querySelector<HTMLElement>('.ja-back')
      ?.focus({ preventScroll: true })
  }, [adId])

  // Back on the list (mobile) or map (all viewports), restore scroll and focus to the opened ad.
  useEffect(() => {
    const last = openedHere.current
    if (adId || !last) return
    // Other views keep their own scroll position.
    if (isMap) window.scrollTo({ top: last.y })
    const container = isMap ? mapRef.current : document
    container
      ?.querySelector<HTMLElement>(
        `[data-ad-id="${CSS.escape(last.id)}"], a[href$="ad=${CSS.escape(last.id)}"]`,
      )
      ?.focus({ preventScroll: true })
    openedHere.current = null
  }, [adId, isMap, tab])

  const kept = records.available
    ? unsynced
      ? l(
          'Saved on this device; the owner store did not answer.',
          'Sparat på den här enheten; ägarlagringen svarade inte.',
        )
      : l(
          'Saved on this device and in the owner store',
          'Sparat på den här enheten och i ägarlagringen',
        )
    : l('Saved on this device', 'Sparat på den här enheten')

  const showSubbar = Boolean(
    data && tab === '' && !isMap && (query.from === 'overview' || query.org),
  )
  const lockMap =
    (isMap && !adId && !query.focus && !mobileMap) ||
    (tab === 'employers' && !route.params.get('org')) ||
    (tab === 'upcoming' && !upcomingItem)

  useEffect(() => {
    document.documentElement.classList.toggle('jm-lock-scroll', lockMap)
    return () => {
      document.documentElement.classList.remove('jm-lock-scroll')
    }
  }, [lockMap])

  const unavailable = l(
    'The employer data could not be loaded, so this view is unavailable. Try again later.',
    'Arbetsgivardata kunde inte laddas, så vyn är inte tillgänglig. Försök igen senare.',
  )
  const contractMap = query.map === 'contracts'
  const generatedAt = data?.ads.generated_at ?? null
  // The ads are complete once the employer file has added the career-page positions, and their
  // groups and industries once the register has. Until then no number is shown.
  const complete = Boolean(data) && orgsFile !== null && employersFile !== null
  const isNew = mobileMap && query.view === 'new'
  const newest = usePreview(
    mobileMap && !complete && !(isNew && query.feed === 'stack'),
    isNew && !query.feed ? withoutFilters(query) : query,
  )
  const needsEmployers = Boolean(
    query.has_contract ||
    query.industry ||
    query.org ||
    // New jobs is not grouped.
    (query.view !== 'new' &&
      ['industry', 'employer_type', 'contract'].includes(groupDim)),
  )
  const employerDataMissing = complete && needsEmployers && !(orgs && employers)
  // A visit has been given the data once all of it is here.
  const { cutoff, review } = useVisit(
    orgs && employers && !data?.missing.includes('links') ? generatedAt : null,
  )
  const feed = useMemo(() => {
    const rows = !isNew
      ? []
      : query.feed === 'mine'
        ? employerDataMissing
          ? []
          : shown
        : query.feed === 'stack'
          ? openUniqueVacancies(all).filter((r) => isStackMatch(r, matchStack))
          : openUniqueVacancies(all)
    const since = SINCE.find((s) => s === query.since) ?? ('7' as Since)
    return newJobs(rows, since, now, cutoff)
  }, [
    isNew,
    query.feed,
    query.since,
    shown,
    all,
    matchStack,
    now,
    cutoff,
    employerDataMissing,
  ])
  const openAt = useMemo(() => {
    if (!mobileMap || groupDim !== 'employer') return null
    const n = new Map<string, number>()
    for (const { ad } of openUniqueVacancies(all)) {
      const org = ad.organisation_number
      if (org) n.set(org, (n.get(org) ?? 0) + 1)
    }
    return n
  }, [mobileMap, groupDim, all])
  const partial = contractMap
    ? []
    : !data || isNew
      ? newest
      : needsEmployers
        ? []
        : shown.slice(0, 40)
  const total =
    !complete || employerDataMissing
      ? null
      : contractMap
        ? (customBrickData?.total ?? 0)
        : isNew
          ? feed.total
          : shown.length
  const mapView = (
    <JobMap
      groups={mapGroups}
      brickGroups={customBrickData?.groups}
      total={customBrickData ? customBrickData.total : shown.length}
      dim={groupDim}
      focusKey={query.focus}
      onFocus={(focus) => setQuery({ ...query, focus }, Boolean(focus))}
      href={href}
      onOpen={open}
      onOpenInList={openInList}
      onMark={markJob}
      onEmployer={openEmployer}
      onFilterEmployerAds={filterEmployerAds}
      day={day}
      chosen={chosenSkills}
      empty={l(...EMPTY[query.list])}
      mapRef={mapRef}
    />
  )

  return (
    <div
      className={tab === 'overview' ? 'ja ja-is-overview' : 'ja ds-container'}
      data-moved={moved || undefined}
      data-map-locked={lockMap || undefined}
      data-filtering={isFilterPending ? 'true' : undefined}
    >
      {!isMap && tab !== 'overview' && <JobBackdrop />}
      {showSubbar && (
        <div className="ja-subbar">
          <div className="ja-subbar-left">
            {!tab && query.from === 'overview' && (
              <button
                type="button"
                className="btn-quiet nm-back-overview"
                onClick={() => showTab('overview')}
              >
                ← {l('Back to Overview', 'Tillbaka till översikt')}
              </button>
            )}
            <Filters
              query={query}
              onQuery={setQuery}
              lists={lists}
              tab={tab}
              onTab={showTab}
              orgName={
                query.org && (orgs?.organisations[query.org]?.name ?? query.org)
              }
            />
          </div>
          {false && (
            <div className="ja-subbar-right">
              <button
                type="button"
                className="ja-tab ja-filter-toggle"
                aria-expanded={filtersOpen}
                aria-controls="ja-filter-panel"
                onClick={() => setFiltersOpen((v) => !v)}
              >
                {l('Filters', 'Filter')}
                {activeFilterCount(query) > 0 && (
                  <span className="ja-count">({activeFilterCount(query)})</span>
                )}
              </button>
            </div>
          )}
        </div>
      )}
      {data && tab === 'profile' && <Notes data={data} now={now} />}
      {owner && records.problem && (
        <p className="ja-notes" role="status">
          {l(...recordsNote(records.problem))}
        </p>
      )}

      {tab === 'overview' ? (
        <Overview
          rows={complete ? all : null}
          partial={!orgs || Boolean(data?.missing.includes('links'))}
          failed={failed}
          onRetry={retry}
          orgs={orgs}
          employers={employers}
          features={data?.features.features ?? []}
          today={day}
          now={now}
          cutoff={cutoff}
          prefs={prefs}
          cv={cv}
          phone={isMobile}
          query={query}
          onChoose={choose}
          onJobs={openJobs}
          onCv={() => showTab('profile')}
          onEmployers={() => showTab('employers')}
          onUpcoming={() => setUpcomingView('contracts', true)}
          onOpenAd={open}
          onEmployer={openEmployer}
          onContract={(pubNum, org) =>
            openUpcomingItem(`contract::${pubNum}::${org}`)
          }
        />
      ) : failed ? (
        <div className="ja-empty" role="alert">
          <p>
            {l(
              'The ads could not be loaded: ',
              'Annonserna kunde inte läsas: ',
            )}
            {failed}
          </p>
          <button type="button" className="btn-quiet" onClick={retry}>
            {l('Try again', 'Försök igen')}
          </button>
        </div>
      ) : mobileMap ? (
        <MobileMap
          setup={{
            open: showSetup,
            onToggle: () => {
              setSetupOpen(!showSetup)
              if (showSetup && !prefs.setup)
                updatePrefs({ ...prefs, setup: 'skipped' })
            },
            onDone: () => {
              saveChoices()
              setSetupOpen(false)
              window.scrollTo({ top: 0 })
            },
            onClear: () => setQuery(withoutFilters(query)),
          }}
          panel={{
            counts: complete ? counts : null,
            industries: complete ? industryOptions : [],
            orgName: orgs?.organisations[query.org]?.name,
            hasSaved: hasSavedFilters(prefs),
            onUseSaved: () => useSaved(prefs),
            onSave: saveChoices,
          }}
          feed={{
            feed,
            today: day,
            cutoff,
            problem:
              query.feed === 'mine' && employerDataMissing ? unavailable : '',
            onReviewed: review,
            onFeed: (feed) => {
              const next = { ...query, feed }
              if (feed === 'mine' && !anyFilter(query)) {
                for (const k of PREF_FILTERS) next[k] = prefs[k]
              }
              setQuery(next)
              if (feed === 'mine' && !anyFilter(next)) setSetupOpen(true)
            },
          }}
          line={{ stack: matchStack, href, onOpen: open, onMark: markJob }}
          query={query}
          onQuery={setQuery}
          dim={groupDim}
          total={total}
          loading={!complete}
          preview={partial}
          rows={employerDataMissing ? [] : shown}
          groups={mapGroups}
          openAt={openAt}
          root={mapRef}
          onFocus={(focus) =>
            setQuery({ ...query, group: groupDim, focus }, true)
          }
          onBack={() =>
            goBackOrFallback(() => setQuery({ ...query, focus: '' }))
          }
          onEmployer={openEmployer}
          empty={
            employerDataMissing
              ? unavailable
              : anyFilter(query)
                ? l(
                    'No jobs match these filters.',
                    'Inga jobb matchar filtren.',
                  )
                : l(...EMPTY[query.list])
          }
          contracts={contractMap && complete ? mapView : undefined}
        />
      ) : !data ? (
        <p className="ja-empty" role="status">
          {l('Loading the ads…', 'Laddar annonserna…')}
        </p>
      ) : tab === 'employers' ? (
        <EmployersView
          selectedOrg={route.params.get('org') ?? undefined}
          selectedSection={employerSection}
          onSelectSection={setEmployerSection}
          rows={all}
          query={query}
          onQuery={setScope}
          jobHref={href}
          userStack={[
            ...stackOf(query.stack),
            ...prefs.stack,
            ...(cv?.profile.skills ?? []),
          ]}
          onSelectOrg={openEmployer}
          onOpenAd={open}
          onOpenContract={(pubNum, orgId) =>
            openUpcomingItem(`contract::${pubNum}::${orgId}`)
          }
          onSkill={(skill) => setQuery({ ...query, skill, list: 'all' }, true)}
          onFilterEmployerAds={filterEmployerAds}
          onBack={closeEmployer}
          backLabel={returnLabelOf() ?? l('All employers', 'Alla arbetsgivare')}
        />
      ) : tab === 'profile' ? (
        <ProfileView
          data={data}
          rows={all}
          stack={stackOf(query.stack)}
          onStack={saveStack}
          onOpenAd={open}
          auth={auth}
          cv={cv}
          onSaveCv={handleSaveCv}
          onDeleteCv={handleDeleteCv}
          onAccountDeleted={handleAccountDeleted}
          ownerOpen={route.params.has('owner')}
          available={records.available}
          unsynced={unsynced}
          problem={records.problem}
        />
      ) : (
        <div className={`ja-workspace${filtersOpen ? ' is-filtering' : ''}`}>
          <div className="ja-main">
            {tab === 'upcoming' ? (
              <Upcoming
                query={query}
                onQuery={setScope}
                counties={counties}
                rows={all}
                view={upcomingView}
                onView={setUpcomingView}
                selectedItem={upcomingItem}
                backLabel={
                  returnLabelOf() ??
                  l('Back to Upcoming', 'Tillbaka till Kommande')
                }
                onOpenItem={openUpcomingItem}
                onBackFromItem={closeUpcomingItem}
                onEmployer={openEmployer}
                onOpenAd={open}
                onExploreJobs={filterEmployerAds}
              />
            ) : (
              <>
                {query.list === 'saved' &&
                  shown.some((r) => r.ad.application_deadline) && (
                    <button
                      type="button"
                      className="btn-quiet ja-calendar"
                      onClick={() => {
                        const file = new Blob(
                          [deadlines(shown, location.origin + '/', new Date())],
                          { type: 'text/calendar' },
                        )
                        const a = document.createElement('a')
                        const url = URL.createObjectURL(file)
                        a.href = url
                        a.download = 'ansokningsdagar.ics'
                        a.click()
                        setTimeout(() => URL.revokeObjectURL(url), 1000)
                      }}
                    >
                      {l(
                        'Deadlines to my calendar (.ics)',
                        'Sista ansökningsdagar till kalendern (.ics)',
                      )}
                    </button>
                  )}
                {isMap && !adId && (
                  <GroupBar
                    query={query}
                    onQuery={setQuery}
                    options={groupOptions}
                    industryOptions={industryOptions}
                    totalFiltered={
                      customBrickData
                        ? customBrickData.total
                        : filteredRows.length
                    }
                    totalShown={
                      customBrickData ? customBrickData.total : shown.length
                    }
                    counts={counts}
                    filtersOpen={filtersOpen}
                    filterCount={activeFilterCount(query)}
                    onToggleFilters={() => setFiltersOpen((v) => !v)}
                  />
                )}
                {isMap ? (
                  <>
                    {adId && opened ? (
                      <div className="jm-detail-overlay">
                        <AdDetail
                          key={opened.ad.id}
                          row={opened}
                          opened
                          onMark={markJob}
                          kept={kept}
                          today={day}
                          stack={
                            stackOf(query.stack).length
                              ? stackOf(query.stack)
                              : prefs.stack
                          }
                          similar={similar(opened, all)}
                          href={href}
                          onOpenAd={open}
                          onBack={close}
                          backLabel={
                            returnLabelOf() ??
                            (query.focus
                              ? l('Back to group', 'Tillbaka till gruppen')
                              : l('Back to the map', 'Tillbaka till kartan'))
                          }
                          onSkill={(skill) =>
                            setQuery({ ...query, skill, list: 'all' }, true)
                          }
                          onEmployer={openEmployer}
                          onOpenContract={(pubNum, orgId) =>
                            openUpcomingItem(`contract::${pubNum}::${orgId}`)
                          }
                          featureKinds={featureKinds}
                          cvMatch={
                            cv && cv.profile.skills.length > 0
                              ? (cvScores.get(opened.ad.id) ??
                                scoreCvMatch(opened, cv.profile))
                              : null
                          }
                        />
                      </div>
                    ) : adId ? (
                      <div className="jm-detail-overlay">
                        <Gone
                          id={adId}
                          ad={data.ads.ads.find((a) => a.id === adId)}
                          onBack={close}
                        />
                      </div>
                    ) : null}
                    {!isMobile && (
                      <div
                        className="jm-map-host"
                        hidden={Boolean(adId)}
                        style={adId ? { display: 'none' } : undefined}
                      >
                        {mapView}
                      </div>
                    )}
                  </>
                ) : null}
              </>
            )}
          </div>
          {filtersOpen && !isMap && (
            <aside
              id="ja-filter-panel"
              className="ja-sidebar"
              aria-label={l('Filters', 'Filtrering')}
            >
              <ScopeBar
                query={query}
                onQuery={setScope}
                places={counts.place}
                roles={counts.role}
                counties={counties}
                total={lists.all}
              />
              {!tab && (
                <>
                  <FilterControls
                    query={query}
                    onQuery={setQuery}
                    counts={counts}
                    hasSkillStrengths={hasSkillStrengths}
                  />
                  <CoreShares
                    total={core.total}
                    shares={core.shares}
                    stack={stackOf(query.stack)}
                    onStack={saveStack}
                  />
                  <StackPicker
                    catalogue={data.features.features}
                    stack={stackOf(query.stack)}
                    rows={all}
                    onStack={saveStack}
                  />
                </>
              )}
            </aside>
          )}
        </div>
      )}
    </div>
  )
}

/** An opened ad that is not on the board: removed, expired, or older than the file. */
function Gone({
  id,
  ad,
  onBack,
}: {
  id: string
  ad?: { headline: string; source_url: string }
  onBack: () => void
}) {
  const source = https(ad?.source_url)
  return (
    <article className="ja-detail" aria-labelledby="ja-detail-title">
      <button type="button" className="btn-text ja-back" onClick={onBack}>
        {l('Back to the list', 'Tillbaka till listan')}
      </button>
      <div className="ja-detail-main">
        <h2 id="ja-detail-title">
          {ad?.headline ?? l(`Ad ${id}`, `Annons ${id}`)}
        </h2>
        <p className="ja-muted">
          {l(
            'This ad is closed or removed, so it is no longer on the board.',
            'Annonsen är stängd eller borttagen, så den finns inte längre på tavlan.',
          )}
        </p>
        {source && (
          <p>
            <a href={source} target="_blank" rel="noreferrer">
              {l('Original ad', 'Originalannonsen')}
            </a>
          </p>
        )}
      </div>
    </article>
  )
}
