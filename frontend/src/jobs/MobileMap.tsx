/**
 * The map tab below 960 px: optional Quick Setup, the filter bar, then the groups, one opened group
 * or the plain list. All read the same filtered ads as the desktop map.
 */
import {
  useEffect,
  useMemo,
  useRef,
  type ComponentProps,
  type ReactNode,
  type RefObject,
} from 'react'
import { l } from '../i18n'
import type { AdGroup } from './grouping'
import GroupWall from './GroupWall'
import JobList from './JobList'
import { num } from './labels'
import MobileControls from './MobileControls'
import type { Mine, Row } from './model'
import QuickSetup from './QuickSetup'
import './mobile-map.css'

type Props = {
  setup: ComponentProps<typeof QuickSetup> | null
  controls: ComponentProps<typeof MobileControls>
  loading: boolean
  /** Some of the ads, without a total, while the rest load. */
  preview: Row[]
  rows: Row[]
  groups: AdGroup[]
  focus: string
  root: RefObject<HTMLDivElement | null>
  onFocus: (key: string) => void
  onBack: () => void
  stack: string[]
  empty: string
  href: (id: string) => string
  onOpen: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  /** The contract map keeps its own brick wall. */
  contracts?: ReactNode
}

export default function MobileMap({
  setup,
  controls,
  loading,
  preview,
  rows,
  groups,
  focus,
  root,
  onFocus,
  onBack,
  stack,
  empty,
  href,
  onOpen,
  onMark,
  contracts,
}: Props) {
  const group = groups.find((g) => g.key === focus)
  // The filtered order (fit, date or deadline), not the group's own seniority order.
  const inGroup = useMemo(() => {
    const members = new Set(group?.rows)
    return rows.filter((r) => members.has(r))
  }, [group, rows])

  // Opening a group moves focus to its title, Back returns it to the brick that was opened.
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

  if (focus)
    return (
      <div className="mm" data-view="group" ref={root}>
        <header className="mm-head">
          <button type="button" className="mm-text" onClick={onBack}>
            ← {l('All groups', 'Alla grupper')}
          </button>
          {group && (
            <h2 ref={heading} tabIndex={-1}>
              {group.label} <span>{num(group.count)}</span>
            </h2>
          )}
        </header>
        {group ? (
          <JobList
            key={focus}
            rows={inGroup}
            stack={stack}
            href={href}
            onOpen={onOpen}
            onMark={onMark}
          />
        ) : (
          <p className="mm-note" role="status">
            {loading ? l('Loading jobs…', 'Laddar jobb…') : empty}
          </p>
        )}
      </div>
    )

  const list = controls.query.view === 'list'
  return (
    <div className="mm" data-view={list ? 'list' : 'groups'} ref={root}>
      {setup ? <QuickSetup {...setup} /> : <MobileControls {...controls} />}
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
              <JobList rows={preview} stack={[]} href={href} onOpen={onOpen} />
            )}
          </>
        ) : !rows.length ? (
          <p className="mm-note" role="status">
            {empty}
          </p>
        ) : list ? (
          <JobList
            rows={rows}
            stack={stack}
            href={href}
            onOpen={onOpen}
            onMark={onMark}
          />
        ) : (
          <GroupWall
            key={controls.dim}
            groups={groups}
            stack={stack}
            onOpen={onFocus}
          />
        ))}
    </div>
  )
}
