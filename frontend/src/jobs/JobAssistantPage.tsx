/**
 * #jobs, the desk: every open Data/IT ad, with its fit against the reader's own stack (stack.ts,
 * docs/products/jobs/job-assistant.md). One top row (title, a compact search, last update), list tabs
 * with counts and compact filters, the list ("Ads") on the left and the open ad on the right; under 760 px the ad
 * replaces the list with a back button. The search, filters, list, tab and open ad live in the
 * address, so a link shares the view and the back button closes an ad. Marks (saved, applied,
 * closed) are kept on this device, and in the owner store with the owner token.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { l } from '../i18n'
import { setHashParams, type Route } from '../router'
import AdDetail from './AdDetail'
import Bar, { Notes } from './Bar'
import Filters, { FilterControls, activeFilterCount, type Tab } from './Filters'
import { clock } from './labels'
import Market, { MARKET_VIEW } from './Market'
import JobList from './JobList'
import OverviewBoard from './OverviewBoard'
import EmployersView from './EmployersView'
import ProfileView from './ProfileView'
import Upcoming from './Upcoming'
import ScopeBar from './ScopeBar'
import CoreShares from './CoreShares'
import { coreShares } from './shares'
import { countiesOf, inProfile, profileOf, rowInPlace } from './scope'
import Company from './Company'
import StackPicker from './StackPicker'
import { stackOf } from './stack'
import { similar } from './similar'
import { deadlines } from './ics'
import { useJobData } from './useJobData'
import { loaded, useJson } from '../useJson'
import type { Organisations } from './model'
import { https, ownerToken, recordsNote, rows as joinRows } from './data'
import {
  daysBetween,
  facetCounts,
  listCounts,
  parseQuery,
  queryParams,
  search as searchRows,
  today,
  type List,
  type Query,
} from './query'
import './job-assistant.css'
import './job-assistant-desk.css'
import './job-assistant-motion.css'
import './job-assistant-sections.css'
import { scrollToElement } from '../ui/scrollTo'

const PAGE = 50
const narrow = () => matchMedia('(max-width: 760px)').matches
const EMPTY: Record<List, [string, string]> = {
  saved: ['Nothing saved yet.', 'Inget sparat än.'],
  applied: ['Nothing marked as applied yet.', 'Inget markerat som sökt än.'],
  closed: ['Nothing closed yet.', 'Inget stängt än.'],
  all: ['No ad matches this view.', 'Ingen annons passar den här vyn.'],
}

const STACK_KEY = 'job-assistant-stack'

export default function JobAssistantPage({ route }: { route: Route }) {
  const [owner, setOwner] = useState(() => Boolean(ownerToken()))
  const { data, records, mine, mark, unsynced, failed, retry } =
    useJobData(owner)
  const orgs = loaded(
    useJson<Organisations>('job-assistant/organisations.json'),
  )
  const [more, setMore] = useState({ key: '', n: PAGE })
  // Motion runs only after the reader acts, never on first paint (job-assistant-motion.css).
  const [moved, setMoved] = useState(false)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const listRef = useRef<HTMLOListElement>(null)
  // Set when this page opened the ad, so closing it can step back instead of adding history.
  const openedHere = useRef<{ id: string; y: number } | null>(null)
  const now = useMemo(() => new Date(), [data])
  const day = today(now)

  const all = useMemo(() => (data ? joinRows(data, mine) : []), [data, mine])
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
    route.params.has('org')
  const tab: Tab =
    tabParam === 'overview'
      ? 'overview'
      : tabParam === 'employers'
        ? 'employers'
        : tabParam === 'upcoming'
          ? 'upcoming'
          : tabParam === 'market'
            ? 'market'
            : tabParam === 'profile' || tabParam === 'about'
              ? 'profile'
              : tabParam === 'ads' || hasDirectAdsIntent
                ? ''
                : 'overview'
  const adId = route.params.get('ad')
  const shown = useMemo(() => searchRows(all, query), [all, query])
  const lists = useMemo(() => listCounts(all, query), [all, query])
  const counts = useMemo(() => facetCounts(all, query), [all, query])
  const counties = useMemo(() => countiesOf(all), [all])
  const featureKinds = useMemo(
    () => new Map((data?.features.features ?? []).map((f) => [f.name, f.kind])),
    [data],
  )
  // The scope alone (role and place), for the core technology shares.
  const core = useMemo(
    () =>
      coreShares(
        all.filter(
          (r) =>
            rowInPlace(r, query.place) && inProfile(r.facts?.role, query.role),
        ),
        data?.features.features ?? [],
        profileOf(query.role),
      ),
    [all, query.place, query.role, data],
  )
  const qKey = queryParams(new URLSearchParams(), query).toString()
  const limit = more.key === qKey ? more.n : PAGE
  const opened = adId ? all.find((r) => r.ad.id === adId) : undefined
  // The list runs nearest deadline first, so the first row can be an ad whose date has passed.
  const selected =
    opened ??
    (adId
      ? undefined
      : (shown.find(
          (r) => (daysBetween(day, r.ad.application_deadline) ?? 0) >= 0,
        ) ?? shown[0]))

  const go = (params: URLSearchParams, push = false) =>
    setHashParams(route.path, params, push)
  const setQuery = (q: Query, push = false, keepTab = false) => {
    setMoved(true)
    const p = queryParams(route.params, q, defaultList)
    if (!keepTab) p.set('tab', 'ads')
    if (p.get('tab') !== 'market')
      for (const k of Object.keys(MARKET_VIEW)) p.delete(k)
    if (p.get('tab') !== 'upcoming') p.delete('days')
    if (p.get('tab') !== 'profile') p.delete('owner')
    if (q.list !== query.list) p.delete('ad')
    go(p, push)
  }
  const saveStack = (stack: string[]) => {
    const value = stack.join(',')
    try {
      if (value) localStorage.setItem(STACK_KEY, value)
      else localStorage.removeItem(STACK_KEY)
    } catch {
      // Storage refused (private window): the address alone keeps the stack.
    }
    setQuery({ ...query, stack: value }, true)
  }
  // Role, place and period keep the view they were changed in.
  const setScope = (q: Query, push = false) => setQuery(q, push, true)
  const withAd = (id: string) => {
    const p = new URLSearchParams(route.params)
    p.set('ad', id)
    p.set('tab', 'ads')
    return p
  }
  const href = (id: string) => `${route.path}?${withAd(id)}`
  const open = (id: string) => {
    setMoved(true)
    openedHere.current = { id, y: window.scrollY }
    go(withAd(id), true)
  }
  const openEmployer = (orgNumber: string) => {
    setMoved(true)
    const p = new URLSearchParams(route.params)
    p.set('tab', 'employers')
    p.set('org', orgNumber)
    p.delete('ad')
    go(p, true)
  }
  const close = () => {
    if (openedHere.current?.id === adId) history.back()
    else {
      const p = new URLSearchParams(route.params)
      p.delete('ad')
      go(p)
    }
  }
  const showTab = (t: Tab) => {
    const p = new URLSearchParams(route.params)
    if (t === '') p.set('tab', 'ads')
    else if (t === 'overview') p.set('tab', 'overview')
    else p.set('tab', t)
    p.delete('ad')
    if (t !== 'employers') p.delete('org')
    if (t !== 'market') for (const k of Object.keys(MARKET_VIEW)) p.delete(k)
    if (t !== 'upcoming') p.delete('days')
    if (t !== 'profile') p.delete('owner')
    go(p, true)
  }

  // The stack stays on this device: an address without one takes the last one chosen here.
  useEffect(() => {
    try {
      const stored = localStorage.getItem(STACK_KEY)
      if (stored && !route.params.has('stack'))
        go(queryParams(route.params, { ...query, stack: stored }, defaultList))
    } catch {
      // Storage refused (private window): the address alone keeps the stack.
    }
  }, [])

  // An opened ad on a phone: its back button is where the reader lands, below the site header.
  useEffect(() => {
    if (!adId || !narrow()) return
    scrollToElement(document.querySelector('.ja-detail'))
    document
      .querySelector<HTMLElement>('.ja-back')
      ?.focus({ preventScroll: true })
  }, [adId])

  // Back on the list (mobile), the reader returns to where they were and to the ad they opened.
  useEffect(() => {
    const last = openedHere.current
    if (adId || !last) return
    if (narrow()) window.scrollTo({ top: last.y })
    listRef.current
      ?.querySelector<HTMLElement>(`a[href$="ad=${CSS.escape(last.id)}"]`)
      ?.focus({ preventScroll: true })
    openedHere.current = null
  }, [adId])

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

  const updatedIso = data?.status.fetched_until ?? data?.ads.generated_at

  return (
    <div className="ja ds-container" data-moved={moved || undefined}>
      <div className="ja-subbar">
        <div className="ja-subbar-left">
          {updatedIso && (
            <span className="ja-updated">
              {l('Last update:', 'Senast uppdaterad:')}{' '}
              <strong className="ja-fact-num">{clock(updatedIso, day)}</strong>
            </span>
          )}
          {data && (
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
          )}
        </div>
        <div className="ja-subbar-right">
          <Bar
            data={data}
            q={query.q}
            onSearch={(q) => setQuery({ ...query, q })}
            day={day}
          />
          {data && (tab === '' || tab === 'upcoming') && (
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
          )}
        </div>
      </div>
      {data && <Notes data={data} now={now} />}
      {owner && records.problem && (
        <p className="ja-notes" role="status">
          {l(...recordsNote(records.problem))}
        </p>
      )}

      {failed ? (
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
      ) : !data ? (
        <p className="ja-empty" role="status">
          {l('Loading the ads…', 'Laddar annonserna…')}
        </p>
      ) : tab === 'overview' ? (
        <OverviewBoard
          data={data}
          rows={all}
          onOpenAd={open}
          onOpenEmployer={openEmployer}
          onSkill={(skill) => setQuery({ ...query, skill, list: 'all' }, true)}
          onTab={showTab}
        />
      ) : tab === 'employers' ? (
        <EmployersView
          selectedOrg={route.params.get('org') ?? undefined}
          rows={all}
          onSelectOrg={openEmployer}
          onOpenAd={open}
          onSkill={(skill) => setQuery({ ...query, skill, list: 'all' }, true)}
          onBack={() => history.back()}
        />
      ) : tab === 'market' ? (
        <Market route={route} />
      ) : tab === 'profile' ? (
        <ProfileView
          data={data}
          rows={all}
          stack={stackOf(query.stack)}
          onStack={saveStack}
          onOpenAd={open}
          owner={owner}
          ownerOpen={route.params.has('owner')}
          onOwner={setOwner}
          available={records.available}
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
                onEmployer={openEmployer}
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
                <div className="ja-desk" data-open={adId ? 'true' : 'false'}>
                  <JobList
                    rows={shown.slice(0, limit)}
                    total={shown.length}
                    selectedId={selected?.ad.id}
                    href={href}
                    onOpen={open}
                    onMore={() => setMore({ key: qKey, n: limit + PAGE })}
                    empty={l(...EMPTY[query.list])}
                    day={day}
                    listRef={listRef}
                    listKey={`${query.list}|${qKey}`}
                    chosen={[
                      ...new Set([
                        ...stackOf(query.stack),
                        ...stackOf(query.skill),
                      ]),
                    ]}
                  />
                  {selected ? (
                    <AdDetail
                      key={selected.ad.id}
                      row={selected}
                      opened={selected === opened}
                      onMark={(id, m) => {
                        setMoved(true)
                        mark(id, m)
                      }}
                      kept={kept}
                      today={day}
                      stack={stackOf(query.stack)}
                      similar={similar(selected, all)}
                      href={href}
                      onBack={close}
                      onSkill={(skill) =>
                        setQuery({ ...query, skill, list: 'all' }, true)
                      }
                      onEmployer={openEmployer}
                      featureKinds={featureKinds}
                    />
                  ) : adId ? (
                    <Gone
                      id={adId}
                      ad={data.ads.ads.find((a) => a.id === adId)}
                      onBack={close}
                    />
                  ) : (
                    query.org && (
                      <Company
                        number={query.org}
                        onSkill={(skill) => setQuery({ ...query, skill }, true)}
                        onEmployer={openEmployer}
                      />
                    )
                  )}
                </div>
              </>
            )}
          </div>
          {filtersOpen && (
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
