/**
 * Unified jobBricks surface for desktop and mobile:
 * - Desktop (>= 960px): 120fps zoomable & pannable JobMapCanvas brick-space.
 * - Mobile (< 960px): thumb-friendly grouped <BrickCard /> wall by default, with an
 *   optional one-tap switch to the interactive zoomable canvas.
 */
import { useEffect, useState } from 'react'
import { l } from '../i18n'
import BrickCard from './BrickCard'
import type { AdGroup } from './grouping'
import JobMapCanvas from './JobMapCanvas'
import { expLabel, expTone } from './labels'
import type { BrickGroup } from './mapBricks'

const MOBILE_QUERY = '(max-width: 959px)'

export function useIsMobile(): boolean {
  const [mobile, setMobile] = useState(() =>
    typeof window !== 'undefined'
      ? window.matchMedia(MOBILE_QUERY).matches
      : false,
  )
  useEffect(() => {
    if (typeof window === 'undefined') return
    const mq = window.matchMedia(MOBILE_QUERY)
    const onChange = () => setMobile(mq.matches)
    onChange()
    mq.addEventListener('change', onChange)
    return () => mq.removeEventListener('change', onChange)
  }, [])
  return mobile
}

type Props = {
  groups?: AdGroup[]
  brickGroups?: BrickGroup[]
  chosenSet: Set<string>
  focusedGroupKey?: string | null
  onOpenCard: (id: string) => void
  onCloseCard: () => void
  onFocusGroup: (key: string) => void
  empty: string
}

export default function BrickSurface({
  groups = [],
  brickGroups,
  chosenSet,
  focusedGroupKey = null,
  onOpenCard,
  onCloseCard,
  onFocusGroup,
  empty,
}: Props) {
  const isMobile = useIsMobile()
  const [useCanvas, setUseCanvas] = useState(true)
  const [mobileLimit, setMobileLimit] = useState(80)

  const hasData = brickGroups ? brickGroups.length > 0 : groups.length > 0
  if (!hasData) {
    return (
      <div className="jb-empty-stage">
        <p className="ja-empty" role="status">
          {empty}
        </p>
      </div>
    )
  }

  // Both desktop and mobile open in the 120fps zoomable brick-space by default; mobile can switch to list.
  if (!isMobile || useCanvas) {
    return (
      <div className="jb-canvas-stage">
        {isMobile && (
          <button
            type="button"
            className="jb-mobile-mode-btn"
            onClick={() => setUseCanvas(false)}
          >
            {l('Brick list', 'Brick-lista')}
          </button>
        )}
        <JobMapCanvas
          groups={groups}
          brickGroups={brickGroups}
          chosenSet={chosenSet}
          hasPopup={false}
          focusedGroupKey={focusedGroupKey}
          onOpenCard={onOpenCard}
          onCloseCard={onCloseCard}
          onFocusGroup={onFocusGroup}
        />
      </div>
    )
  }

  // Mobile (< 960px): grouped <BrickCard /> wall with exact Map brick design.
  let remaining = mobileLimit
  const totalCount = brickGroups
    ? brickGroups.reduce((sum, g) => sum + g.items.length, 0)
    : groups.reduce((sum, g) => sum + g.count, 0)

  return (
    <div className="jb-mobile-surface">
      <div className="jb-mobile-surface-bar">
        <span className="jb-section-count">
          {totalCount.toLocaleString()} {l('bricks', 'bricks')}
        </span>
        <button
          type="button"
          className="jm-ed-word"
          onClick={() => setUseCanvas(true)}
        >
          {l('Interactive map ↗', 'Interaktiv karta ↗')}
        </button>
      </div>

      <div className="jb-brick-sections">
        {brickGroups
          ? brickGroups.map((g) => {
              if (remaining <= 0) return null
              const slice = g.items.slice(0, remaining)
              remaining -= slice.length
              if (slice.length === 0) return null
              return (
                <section key={g.key} className="jb-brick-section">
                  <h2 className="jb-section-head">
                    {g.label}{' '}
                    <span className="jb-section-count">{g.count}</span>
                  </h2>
                  <ul className="jb-brick-wall">
                    {slice.map((item) => (
                      <li key={item.id}>
                        <BrickCard
                          tone={item.tone}
                          title={item.title}
                          subtitle={item.subtitle}
                          tags={item.skills.slice(0, 3).map((s) => s.name)}
                          metric={item.badge.num}
                          metricUnit={item.badge.unit || undefined}
                          onClick={() => onOpenCard(item.id)}
                        />
                      </li>
                    ))}
                  </ul>
                </section>
              )
            })
          : groups.map((g) => {
              if (remaining <= 0) return null
              const allRows = g.subgroups.flatMap((sg) => sg.rows)
              const slice = allRows.slice(0, remaining)
              remaining -= slice.length
              if (slice.length === 0) return null
              return (
                <section key={g.key} className="jb-brick-section">
                  <h2 className="jb-section-head">
                    {g.label}{' '}
                    <span className="jb-section-count">{g.count}</span>
                  </h2>
                  <ul className="jb-brick-wall">
                    {slice.map((r) => {
                      const tone = expTone(r.facts)
                      const exp = expLabel(r.facts)
                      const shortExp = exp
                        .replace(/\s*(?:yrs?|år)\b/i, '')
                        .replace(/^not specified$|^ej angivet$/i, '–')
                      const hasY = /\d/.test(shortExp)
                      const place =
                        r.ad.municipality ??
                        r.ad.region ??
                        l('Sweden', 'Sverige')
                      return (
                        <li key={r.ad.id}>
                          <BrickCard
                            tone={tone}
                            title={r.ad.headline}
                            subtitle={`${r.ad.employer} · ${place}`}
                            tags={r.features?.slice(0, 3)}
                            metric={shortExp}
                            metricUnit={hasY ? 'y' : undefined}
                            onClick={() => onOpenCard(r.ad.id)}
                          />
                        </li>
                      )
                    })}
                  </ul>
                </section>
              )
            })}
      </div>

      {totalCount > mobileLimit && (
        <button
          type="button"
          className="btn-quiet ja-more"
          onClick={() => setMobileLimit((n) => n + 80)}
        >
          {l(
            `Show more (${totalCount - mobileLimit} left)`,
            `Visa fler (${totalCount - mobileLimit} kvar)`,
          )}
        </button>
      )}
    </div>
  )
}
