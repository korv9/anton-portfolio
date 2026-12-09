/**
 * Jobs Map view: 120fps HiDPI <canvas> orbital constellation on desktop (drag to pan, scroll to
 * zoom, click card to enlarge, click group heading to drill in), touch-friendly group index on
 * mobile, and semantic accessible group list for keyboard & screen-reader parity.
 */
import { useEffect, useMemo, useRef, useState } from 'react'
import { l } from '../i18n'
import type { AdGroup, GroupDim } from './grouping'
import BrickLightbox from './BrickLightbox'
import JobMapCanvas from './JobMapCanvas'
import JobMapFocus from './JobMapFocus'
import JobMapLightbox from './JobMapLightbox'
import { num } from './labels'
import type { BrickGroup, BrickItem } from './mapBricks'
import type { Mine, Row } from './model'
import './job-map.css'

type Props = {
  groups: AdGroup[]
  brickGroups?: BrickGroup[]
  total: number
  dim: GroupDim
  focusKey: string
  onFocus: (key: string) => void
  href: (id: string) => string
  onOpen: (id: string) => void
  onOpenInList: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onEmployer?: (orgNumber: string) => void
  onFilterEmployerAds?: (orgNumber: string) => void
  day: string
  chosen: string[]
  empty: string
  mapRef?: React.RefObject<HTMLDivElement | null>
}

export default function JobMap({
  groups,
  brickGroups,
  total,
  focusKey,
  onFocus,
  href,
  onOpen,
  onOpenInList,
  onMark,
  onEmployer,
  onFilterEmployerAds,
  day,
  chosen,
  empty,
  mapRef,
}: Props) {
  const [collapsed, setCollapsed] = useState<Set<string>>(() => new Set())
  const [previewId, setPreviewId] = useState<string | null>(null)
  const [isMobile, setIsMobile] = useState(
    () =>
      typeof matchMedia !== 'undefined' &&
      matchMedia('(max-width: 760px)').matches,
  )
  const localRef = useRef<HTMLDivElement>(null)
  const containerRef = mapRef ?? localRef

  useEffect(() => {
    if (typeof matchMedia === 'undefined') return
    const mq = matchMedia('(max-width: 760px)')
    const onChange = () => setIsMobile(mq.matches)
    onChange()
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])

  const chosenSet = useMemo(() => new Set(chosen), [chosen])
  const focused = focusKey ? groups.find((g) => g.key === focusKey) : undefined
  const previewRow: Row | undefined = useMemo(() => {
    if (!previewId || brickGroups) return undefined
    for (const g of groups) {
      const hit = g.rows.find((r) => r.ad.id === previewId)
      if (hit) return hit
    }
    return undefined
  }, [groups, brickGroups, previewId])

  const previewBrick: BrickItem | undefined = useMemo(() => {
    if (!previewId || !brickGroups) return undefined
    for (const g of brickGroups) {
      const hit = g.items.find((item) => item.id === previewId)
      if (hit) return hit
    }
    return undefined
  }, [brickGroups, previewId])

  const visibleCanvasGroups = useMemo(
    () =>
      groups.map((g) =>
        collapsed.has(g.key) ? { ...g, rows: [], subgroups: [] } : g,
      ),
    [groups, collapsed],
  )

  const toggleCollapse = (key: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev)
      if (next.has(key)) next.delete(key)
      else next.add(key)
      return next
    })
  }

  return (
    <div
      className="jm-root"
      ref={containerRef}
      data-total-ads={total}
      data-group-count={groups.length}
    >
      {total === 0 ? (
        <div className="jm-empty">
          <p>{empty}</p>
        </div>
      ) : focused ? (
        <JobMapFocus
          group={focused}
          onBack={() => onFocus('')}
          href={href}
          onOpen={onOpen}
          day={day}
          chosenSet={chosenSet}
        />
      ) : isMobile ? (
        <ul
          className="jm-mobile-index"
          aria-label={l('Job ad groups', 'Annonsgrupper')}
        >
          {groups.map((g) => (
            <li key={g.key} data-group-key={g.key} data-group-count={g.count}>
              <button
                type="button"
                className="jm-mobile-group-btn"
                onClick={() => onFocus(g.key)}
              >
                <span className="jm-mobile-group-top">
                  <span className="jm-group-name">{g.label}</span>
                  <span className="jm-group-count">{num(g.count)}</span>
                </span>
                <span className="jm-strip" aria-hidden="true">
                  {g.tones.junior > 0 && (
                    <span
                      className="jm-strip-seg"
                      data-exp="junior"
                      style={{ width: `${(g.tones.junior / g.count) * 100}%` }}
                    />
                  )}
                  {g.tones.mid > 0 && (
                    <span
                      className="jm-strip-seg"
                      data-exp="mid"
                      style={{ width: `${(g.tones.mid / g.count) * 100}%` }}
                    />
                  )}
                  {g.tones.senior > 0 && (
                    <span
                      className="jm-strip-seg"
                      data-exp="senior"
                      style={{ width: `${(g.tones.senior / g.count) * 100}%` }}
                    />
                  )}
                  {g.tones.none > 0 && (
                    <span
                      className="jm-strip-seg"
                      data-exp="none"
                      style={{ width: `${(g.tones.none / g.count) * 100}%` }}
                    />
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <>
          <JobMapCanvas
            groups={visibleCanvasGroups}
            brickGroups={brickGroups}
            chosenSet={chosenSet}
            hasPopup={Boolean(previewId)}
            onOpenCard={(id) => setPreviewId(id)}
            onCloseCard={() => setPreviewId(null)}
            onFocusGroup={brickGroups ? () => {} : onFocus}
          >
            {previewRow && (
              <JobMapLightbox
                row={previewRow}
                chosenSet={chosenSet}
                onClose={() => setPreviewId(null)}
                onOpenInList={(id) => {
                  setPreviewId(null)
                  onOpenInList(id)
                }}
                onMark={onMark}
              />
            )}
            {previewBrick && (
              <BrickLightbox
                item={previewBrick}
                chosenSet={chosenSet}
                onClose={() => setPreviewId(null)}
                onEmployer={(orgNum) => onEmployer?.(orgNum)}
                onFilterEmployerAds={(orgNum) => onFilterEmployerAds?.(orgNum)}
              />
            )}
          </JobMapCanvas>
          {/* Screen-reader & keyboard group index (visually hidden so the map stays completely clean) */}
          <div
            className="jm-group-strip visually-hidden"
            aria-label={l('Jump to group', 'Hoppa till grupp')}
          >
            {groups.map((g) => {
              const isCol = collapsed.has(g.key)
              return (
                <div
                  key={g.key}
                  className="jm-group-card jm-group-pill"
                  data-group-key={g.key}
                  data-group-count={g.count}
                  data-collapsed={isCol || undefined}
                >
                  <button
                    type="button"
                    className="jm-group-title-btn"
                    onClick={() => onFocus(g.key)}
                  >
                    <span className="jm-group-name">{g.label}</span>
                    <span className="ja-count">{num(g.count)}</span>
                  </button>
                  <button
                    type="button"
                    className="btn-text jm-collapse-btn"
                    aria-expanded={!isCol}
                    onClick={() => toggleCollapse(g.key)}
                  >
                    {isCol ? l('Expand', 'Visa') : l('Collapse', 'Dölj')}
                  </button>
                  {!isCol && total <= 400 && (
                    <div className="jm-group-body visually-hidden">
                      {g.rows.map((r) => (
                        <a
                          key={r.ad.id}
                          className="jm-tile"
                          href={href(r.ad.id)}
                          data-ad-id={r.ad.id}
                          onClick={(e) => {
                            e.preventDefault()
                            setPreviewId(r.ad.id)
                          }}
                        >
                          {r.ad.headline}
                        </a>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
          </div>
        </>
      )}
    </div>
  )
}
