/**
 * Ads view brick wall: renders grouped jobBricks sections (matching Map's grouped layout)
 * using the reusable BrickCard component, with pagination and CV match scores.
 */
import type { RefObject } from 'react'
import { l } from '../i18n'
import BrickCard from './BrickCard'
import type { CvMatchResult } from './cvMatch'
import type { AdGroup } from './grouping'
import { expLabel, expTone, markLabel } from './labels'
import type { Row } from './model'
import { daysBetween } from './query'

type Props = {
  rows: Row[]
  /** Optional grouped sections matching Map's GROUP BY dimension. */
  groups?: AdGroup[]
  total: number
  selectedId?: string
  href: (id: string) => string
  onOpen: (id: string) => void
  onMore: () => void
  empty: string
  day: string
  listRef: RefObject<HTMLOListElement | null>
  listKey: string
  chosen: string[]
  cvScores?: Map<string, CvMatchResult>
  sortByCv?: boolean
  onToggleCvSort?: () => void
}

function AdBrick({
  row: { ad, mine, facts, features },
  day,
  href,
  current,
  onOpen,
  cvScore,
}: {
  row: Row
  day: string
  href: string
  current: boolean
  onOpen: (id: string) => void
  cvScore?: number
}) {
  const days = daysBetween(day, ad.application_deadline)
  const place =
    ad.municipality ?? ad.region ?? l('place not stated', 'ort ej angiven')
  const exp = expLabel(facts)
  const tone = expTone(facts)
  const shortExp = exp
    .replace(/\s*(?:yrs?|år)\b/i, '')
    .replace(/^not specified$|^ej angivet$/i, '–')
  const hasY = /\d/.test(shortExp)
  const metaParts = [
    days != null && days >= 0 ? `${days}d` : null,
    cvScore != null ? `${cvScore}% CV` : null,
    mine ? markLabel(mine) : null,
  ].filter(Boolean)
  return (
    <BrickCard
      tone={tone}
      title={ad.headline}
      subtitle={`${ad.employer} · ${place}`}
      tags={features?.slice(0, 4)}
      meta={metaParts.join(' · ') || undefined}
      metric={shortExp}
      metricUnit={hasY ? 'y' : undefined}
      href={href}
      active={current}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return
        e.preventDefault()
        onOpen(ad.id)
      }}
    />
  )
}

export default function JobList(p: Props) {
  const visibleIds = new Set(p.rows.map((r) => r.ad.id))
  const groupedSections = p.groups
    ? p.groups
        .map((g) => ({
          key: g.key,
          label: g.label,
          totalCount: g.count,
          items: g.subgroups
            .flatMap((sg) => sg.rows)
            .filter((r) => visibleIds.has(r.ad.id)),
        }))
        .filter((s) => s.items.length > 0)
    : null

  return (
    <div className="jb-ads-wall">
      <p className="visually-hidden" aria-live="polite" aria-atomic="true">
        {p.total === 1
          ? l('1 job', '1 jobb')
          : l(`${p.total} jobs`, `${p.total} jobb`)}
      </p>
      {p.total === 0 ? (
        <p className="ja-empty">{p.empty}</p>
      ) : groupedSections && groupedSections.length > 0 ? (
        <div className="jb-brick-sections" key={p.listKey}>
          {groupedSections.map((sec, idx) => (
            <section key={sec.key} className="jb-brick-section">
              <h2
                className="jb-section-head"
                id={idx === 0 ? 'ja-list-head' : undefined}
              >
                {sec.label}{' '}
                <span className="jb-section-count">{sec.totalCount}</span>
              </h2>
              <ol
                className="jb-brick-wall jb-brick-wall-staggered"
                ref={idx === 0 ? p.listRef : undefined}
              >
                {sec.items.map((r) => (
                  <li key={r.ad.id}>
                    <AdBrick
                      row={r}
                      day={p.day}
                      href={p.href(r.ad.id)}
                      current={r.ad.id === p.selectedId}
                      onOpen={p.onOpen}
                      cvScore={p.cvScores?.get(r.ad.id)?.score}
                    />
                  </li>
                ))}
              </ol>
            </section>
          ))}
        </div>
      ) : (
        <ol
          className="jb-brick-wall jb-brick-wall-staggered"
          ref={p.listRef}
          key={p.listKey}
        >
          {p.rows.map((r) => (
            <li key={r.ad.id}>
              <AdBrick
                row={r}
                day={p.day}
                href={p.href(r.ad.id)}
                current={r.ad.id === p.selectedId}
                onOpen={p.onOpen}
                cvScore={p.cvScores?.get(r.ad.id)?.score}
              />
            </li>
          ))}
        </ol>
      )}
      {p.rows.length < p.total && (
        <button type="button" className="btn-quiet ja-more" onClick={p.onMore}>
          {l(
            `Show more (${p.rows.length} of ${p.total})`,
            `Visa fler (${p.rows.length} av ${p.total})`,
          )}
        </button>
      )}
    </div>
  )
}
