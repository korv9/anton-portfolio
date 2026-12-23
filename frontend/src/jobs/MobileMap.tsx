/**
 * The jobs below 960 px as Map, List or New jobs, under one row of tabs. All three read the same
 * filtered ads as the desktop map.
 */
import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  type ComponentProps,
  type ReactNode,
  type RefObject,
} from 'react'
import { l } from '../i18n'
import Dropdown from '../ui/Dropdown'
import { BrickArrow, Chevron } from './BrickMarks'
import FilterPanel from './FilterPanel'
import {
  keepFocus,
  anyFilter,
  hiddenFilters,
  Option,
  withoutFilters,
} from './FilterRows'
import GroupWall, { Legend } from './GroupWall'
import { type AdGroup, type GroupDim } from './grouping'
import JobList, { type LineProps } from './JobList'
import { num } from './labels'
import type { Row } from './model'
import NewJobsFeed from './NewJobsFeed'
import type { Query } from './query'
import QuickSetup from './QuickSetup'

const VIEWS: [string, [string, string]][] = [
  ['', ['Map', 'Karta']],
  ['list', ['List', 'Lista']],
  ['new', ['New jobs', 'Nya jobb']],
]
const DIMS: [GroupDim, [string, string]][] = [
  ['role', ['Role', 'Yrkesroll']],
  ['employer', ['Employer', 'Arbetsgivare']],
  ['place', ['Location', 'Ort']],
  ['industry', ['Industry', 'Bransch']],
  ['seniority', ['Level', 'Nivå']],
  ['match', ['Match with my stack', 'Matchning mot min techstack']],
  ['employer_type', ['Employer type', 'Arbetsgivartyp']],
  ['contract', ['Public contract', 'Offentligt kontrakt']],
]
const SORTS: [string, [string, string]][] = [
  ['published', ['Newest first', 'Nyast först']],
  ['', ['Best match first', 'Bäst match först']],
  ['deadline', ['Closing soon first', 'Stänger snart först']],
]

type Props = {
  setup: Pick<
    ComponentProps<typeof QuickSetup>,
    'open' | 'onToggle' | 'onDone' | 'onClear'
  >
  panel: Omit<
    ComponentProps<typeof FilterPanel>,
    'panel' | 'query' | 'onQuery' | 'stack' | 'total'
  >
  feed: Omit<
    ComponentProps<typeof NewJobsFeed>,
    keyof LineProps | 'query' | 'onQuery'
  >
  line: LineProps
  query: Query
  onQuery: (q: Query) => void
  dim: GroupDim
  /** None until every ad is in. */
  total: number | null
  loading: boolean
  /** Some of the ads, without a total, while the rest load. */
  preview: Row[]
  rows: Row[]
  groups: AdGroup[]
  openAt: Map<string, number> | null
  root: RefObject<HTMLDivElement | null>
  onFocus: (key: string) => void
  onBack: () => void
  onEmployer: (org: string) => void
  empty: string
  /** The contract map keeps its own brick wall. */
  contracts?: ReactNode
}

/** Text tabs over a line of two bricks that moves to the open one. */
function Tabs({ view, onView }: { view: string; onView: (v: string) => void }) {
  const nav = useRef<HTMLElement>(null)
  const bar = useRef<HTMLSpanElement>(null)
  useLayoutEffect(() => {
    const place = () => {
      const tab = nav.current?.querySelector<HTMLElement>('[aria-current]')
      if (!tab || !bar.current) return
      bar.current.style.width = `${tab.offsetWidth}px`
      bar.current.style.transform = `translateX(${tab.offsetLeft}px)`
    }
    place()
    // The tabs change width when the typeface arrives.
    const watch = new ResizeObserver(place)
    for (const tab of nav.current?.querySelectorAll('button') ?? [])
      watch.observe(tab)
    return () => watch.disconnect()
  }, [view])
  return (
    <nav ref={nav} className="mm-tabs" aria-label={l('View', 'Vy')}>
      {VIEWS.map(([v, name]) => (
        <button
          key={v}
          type="button"
          aria-current={view === v ? 'page' : undefined}
          onClick={() => onView(v)}
        >
          {l(...name)}
        </button>
      ))}
      <span ref={bar} className="mm-tabs-bar" aria-hidden="true">
        <i />
        <i />
      </span>
    </nav>
  )
}

export default function MobileMap({
  setup,
  panel,
  feed,
  line,
  query,
  onQuery,
  dim,
  total,
  loading,
  preview,
  rows,
  groups,
  openAt,
  root,
  onFocus,
  onBack,
  onEmployer,
  empty,
  contracts,
}: Props) {
  const { focus } = query
  const group = groups.find((g) => g.key === focus)
  // The filtered order (date, fit or deadline), not the group's own seniority order.
  const inGroup = useMemo(() => {
    const members = new Set(group?.rows)
    return rows.filter((r) => members.has(r))
  }, [group, rows])

  // Opening a group moves focus to its title, Back returns it to the line that was opened.
  const heading = useRef<HTMLHeadingElement>(null)
  const from = useRef('')
  const ready = Boolean(group)
  useEffect(() => {
    if (focus) {
      if (ready) heading.current?.focus({ preventScroll: true })
      from.current = focus
      return
    }
    if (from.current)
      root.current
        ?.querySelector<HTMLElement>(
          `[data-group-key="${CSS.escape(from.current)}"]`,
        )
        ?.focus({ preventScroll: true })
    from.current = ''
  }, [focus, ready])
  const dialog = useRef<HTMLDialogElement>(null)

  if (focus && query.map !== 'contracts')
    return (
      <div className="mm" data-view="group" ref={root}>
        <header className="mm-head">
          <button type="button" className="mm-text" onClick={onBack}>
            ← {l('All groups', 'Alla grupper')}
          </button>
          {group && (
            <h2 ref={heading} tabIndex={-1}>
              {group.label} <span className="mm-count">{num(group.count)}</span>
            </h2>
          )}
          {group && dim === 'employer' && /^\d{10}$/.test(focus) && (
            <button
              type="button"
              className="mm-go"
              onClick={() => onEmployer(focus)}
            >
              {l('Employer profile', 'Visa företagsprofil')} <BrickArrow />
            </button>
          )}
        </header>
        {group ? (
          <JobList
            key={focus}
            rows={inGroup}
            {...line}
            noEmployer={dim === 'employer'}
          />
        ) : (
          <p className="mm-note" role="status">
            {loading ? l('Loading jobs…', 'Laddar jobb…') : empty}
          </p>
        )}
      </div>
    )

  const view = query.view === 'map' ? '' : query.view
  // New jobs shows every job until the reader asks for the filtered ones.
  const unfiltered = view === 'new' && query.feed !== 'mine'
  const more = unfiltered ? 0 : hiddenFilters(query)
  const sort = query.sort || (line.stack.length ? '' : 'published')
  /** A plain heading that opens a short list of choices. */
  const picker = <K extends string>(
    label: string,
    choices: [K, [string, string]][],
    value: K,
    pick: (v: K) => void,
    align?: 'end',
  ) => {
    const now = l(...(choices.find(([k]) => k === value) ?? choices[0])[1])
    return (
      <Dropdown
        className="mm-menu"
        align={align}
        name={`${now}, ${label}`}
        label={
          <>
            <span>{now}</span> <Chevron />
          </>
        }
      >
        {(close) =>
          choices.map(([k, name]) => (
            <Option
              key={k}
              on={k === value}
              onClick={() => {
                close()
                pick(k)
              }}
            >
              {l(...name)}
            </Option>
          ))
        }
      </Dropdown>
    )
  }
  const count = (
    <span className="mm-total" role="status">
      {total != null &&
        `${num(total)} ${l(total === 1 ? 'job' : 'jobs', 'jobb')}`}
    </span>
  )
  const none = (
    <p className="mm-note" role="status">
      {empty}{' '}
      {anyFilter(query) && (
        <button
          type="button"
          className="mm-text"
          onClick={() => onQuery(withoutFilters(query))}
        >
          {l('Clear all', 'Rensa alla')}
        </button>
      )}
    </p>
  )

  return (
    <div
      className="mm"
      data-view={view || 'groups'}
      ref={root}
      onClick={keepFocus}
    >
      <div className="mm-top">
        <Tabs
          view={view}
          onView={(v) => onQuery({ ...query, view: v, map: '', focus: '' })}
        />
        <button
          type="button"
          className="mm-filters"
          aria-haspopup="dialog"
          onClick={() => {
            if (unfiltered && anyFilter(query))
              onQuery({ ...query, feed: 'mine' })
            dialog.current?.showModal()
          }}
        >
          <svg viewBox="0 0 20 16" aria-hidden="true">
            <path d="M0 3h10M16 3h4M0 13h4M10 13h10" />
            <path d="M10 .5h5v5h-5zM4.5 10.5h5v5h-5z" />
          </svg>
          {l('Filters', 'Filter')}
          {more > 0 && ` (${more})`}
        </button>
      </div>
      {(view !== 'new' || query.feed === 'mine') && (
        <QuickSetup
          query={query}
          onQuery={onQuery}
          counts={panel.counts}
          total={contracts ? null : total}
          {...setup}
        />
      )}
      {contracts ??
        (loading ? (
          <>
            <p className="mm-note" role="status">
              {preview.length
                ? l(
                    'The first jobs. Loading the rest…',
                    'De första jobben. Laddar resten…',
                  )
                : l('Loading jobs…', 'Laddar jobb…')}
            </p>
            {preview.length > 0 && (
              <JobList rows={preview} {...line} stack={[]} onMark={undefined} />
            )}
          </>
        ) : view === 'new' ? (
          <NewJobsFeed {...feed} {...line} query={query} onQuery={onQuery} />
        ) : view === 'list' ? (
          <>
            <div className="mm-bar">
              {count}
              {picker(
                l('sort', 'sortering'),
                line.stack.length ? SORTS : SORTS.filter(([k]) => k),
                sort,
                (s) => onQuery({ ...query, sort: s }),
                'end',
              )}
            </div>
            {rows.length ? <JobList rows={rows} {...line} /> : none}
          </>
        ) : (
          <>
            <div className="mm-bar mm-bar-map">
              {picker(
                l('group by', 'gruppera efter'),
                DIMS.filter(([d]) => d !== 'match' || line.stack.length > 0),
                dim,
                (group) =>
                  onQuery({
                    ...query,
                    group,
                    sub: '',
                    groups: '',
                    focus: '',
                    open: '',
                  }),
              )}
              {count}
            </div>
            <Legend query={query} onQuery={onQuery} counts={panel.counts} />
            {rows.length ? (
              <GroupWall
                key={dim}
                groups={groups}
                dim={dim}
                rows={rows}
                query={query}
                onQuery={onQuery}
                onAll={onFocus}
                onEmployer={onEmployer}
                openAt={openAt}
                {...line}
                onMark={undefined}
              />
            ) : (
              none
            )}
          </>
        ))}
      <FilterPanel
        panel={dialog}
        query={query}
        onQuery={onQuery}
        stack={line.stack}
        total={total}
        {...panel}
      />
    </div>
  )
}
