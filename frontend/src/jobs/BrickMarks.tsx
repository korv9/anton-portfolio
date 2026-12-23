/** The small brick drawings of the phone views: a wall of shares, a seniority mark and an arrow. */
import { useMemo, useSyncExternalStore } from 'react'
import { l } from '../i18n'
import { brickWall, type AdGroup } from './grouping'
import { num } from './labels'
import type { ExpTone } from './model'

export const TONES: [ExpTone, [string, string]][] = [
  ['junior', ['Junior', 'Junior']],
  ['mid', ['Mid', 'Medel']],
  ['senior', ['Senior', 'Senior']],
  ['student', ['Student', 'Student']],
  ['none', ['Not stated', 'Ej angivet']],
]
export const toneName = (tone: ExpTone) =>
  l(...TONES.find(([t]) => t === tone)![1])

/** "Junior 12 · Senior 40": what a wall shows, in words. */
export const toneCounts = (tones: AdGroup['tones']) =>
  TONES.filter(([tone]) => tones[tone])
    .map(([tone, name]) => `${l(...name)} ${num(tones[tone])}`)
    .join(' · ')

const onResize = (then: () => void) => {
  addEventListener('resize', then)
  return () => removeEventListener('resize', then)
}
/** Bricks per row, so one stays about 18 px wide: 16 to 20 on a phone. */
const useColumns = () =>
  useSyncExternalStore(onResize, () =>
    Math.max(
      16,
      Math.min(36, Math.round((Math.min(innerWidth, 760) - 40) / 20)),
    ),
  )

/** One path per colour, so a wall of 50 bricks is at most four elements. */
export function Wall({
  tones,
  rows = 3,
  per = 1,
}: {
  tones: AdGroup['tones']
  rows?: number
  /** Jobs per brick, when several walls share one scale. */
  per?: number
}) {
  const columns = useColumns()
  const wall = useMemo(
    () =>
      brickWall(
        Object.fromEntries(
          TONES.map(([t]) => [
            t,
            tones[t] && Math.max(1, Math.round(tones[t] / per)),
          ]),
        ) as AdGroup['tones'],
        columns,
        rows,
      ),
    [tones, columns, rows, per],
  )
  return (
    <>
      <svg
        className="mm-wall"
        viewBox={`0 0 ${wall.width} ${wall.lines * 8 - 2}`}
        style={{ height: wall.lines * 8 - 2 }}
        preserveAspectRatio="none"
        aria-hidden="true"
      >
        {TONES.map(
          ([tone]) =>
            wall.paths[tone] && (
              <path key={tone} data-tone={tone} d={wall.paths[tone]} />
            ),
        )}
      </svg>
      <span className="visually-hidden">{toneCounts(tones)}</span>
    </>
  )
}

/** Three bricks as in the logo: two, and one centred below. */
export const ToneMark = ({ tone }: { tone: ExpTone }) => (
  <svg
    className="mm-mark"
    viewBox="0 0 16 9"
    data-tone={tone}
    aria-hidden="true"
  >
    <path d="M0 0h7v4H0zM9 0h7v4H9zM4.5 5h7v4h-7z" />
  </svg>
)

/** An arrow laid in bricks. A new `step` lays it again. */
export const BrickArrow = ({ step }: { step?: string | number | null }) => (
  <svg key={step} className="mm-arrow" viewBox="0 0 24 14" aria-hidden="true">
    <path d="M0 6h5v2H0z" />
    <path d="M6 6h5v2H6z" />
    <path d="M12 6h5v2h-5zM12 0h5v2h-5zM12 12h5v2h-5z" />
    <path d="M15 3h5v2h-5zM15 9h5v2h-5zM18 6h5v2h-5z" />
  </svg>
)

export const Chevron = () => (
  <svg className="mm-chevron" viewBox="0 0 12 8" aria-hidden="true">
    <path d="M1 1.5 6 6.5 11 1.5" />
  </svg>
)
