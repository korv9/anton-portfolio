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
import { expTone } from './labels'
import type { BrickGroup } from './mapBricks'
import type { ExpTone, Row } from './model'

function mobileYearsBadge(
  facts: Row['facts'],
  tone: ExpTone,
): { num: string; unit?: string } {
  if (facts?.years_min != null && facts?.years_max != null) {
    return { num: `${facts.years_min}–${facts.years_max}`, unit: 'y' }
  }
  if (facts?.years != null) {
    return { num: `${facts.years}+`, unit: 'y' }
  }
  if (tone === 'junior') return { num: '0–2', unit: 'y' }
  if (tone === 'mid') return { num: '2–4', unit: 'y' }
  if (tone === 'senior') return { num: '5+', unit: 'y' }
  return { num: '—' }
}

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
  hasPopup?: boolean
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
  hasPopup = false,
  focusedGroupKey = null,
  onOpenCard,
  onCloseCard,
  onFocusGroup,
  empty,
}: Props) {
  const isMobile = useIsMobile()
  const [useCanvas, setUseCanvas] = useState(false)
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
          hasPopup={hasPopup}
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
        <button
          type="button"
          className="jm-ed-word jb-mobile-switch"
          onClick={() => setUseCanvas(true)}
        >
          {l('Map ↗', 'Karta ↗')}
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
                          matchedTags={
                            chosenSet.size > 0 ? chosenSet : undefined
                          }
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
              // Grouping by seniority has no subgroups; the group itself then holds the ads.
              const rows = g.subgroups.length
                ? g.subgroups.flatMap((sg) => sg.rows)
                : g.rows
              const slice = rows.slice(0, remaining)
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
                      const badge = mobileYearsBadge(r.facts, tone)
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
                            metric={badge.num}
                            metricUnit={badge.unit}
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
