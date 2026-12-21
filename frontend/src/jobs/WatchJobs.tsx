/**
 * Zoomable jobBricks canvas space for Upcoming:
 *   mode === 'jobs': Verified career-board positions grouped by role family, color-coded by freshness.
 *   mode === 'signals': Model-scored hiring signals grouped by probability tier (70%+ green, 45-69% amber, <45% neutral).
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { https } from './data'
import { prettyRole } from './labels'
import BrickSurface from './BrickSurface'
import type { BrickGroup } from './mapBricks'
import {
  type Employers,
  type ExpTone,
  type Organisations,
  type Signals,
} from './model'
import { daysBetween, type Query } from './query'
import { ALL_SWEDEN, inPlace, inProfile, placeOf } from './scope'

type Props = {
  mode: 'jobs' | 'signals'
  query: Query
  orgs: Organisations
  signals: Signals | null
  employers: Employers | null
  counties: Map<string, string>
  since: string
  onEmployer: (number: string) => void
  onOpenItem: (item: string) => void
}

const SHOWN = 400

export default function WatchJobs({
  mode,
  query,
  orgs,
  signals,
  employers,
  counties,
  since,
  onEmployer,
  onOpenItem,
}: Props) {
  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)
  const emptyChosen = useMemo(() => new Set<string>(), [])
  const whole = placeOf(query.place) === ALL_SWEDEN
  const refDay = orgs.generated_at.slice(0, 10)

  const jobCanvas = useMemo(() => {
    if (mode !== 'jobs')
      return {
        groups: [] as BrickGroup[],
        links: new Map<string, { url: string | null; orgId: string }>(),
      }
    const positions = Object.entries(orgs.organisations)
      .flatMap(([id, o]) => (o.positions ?? []).map((p) => ({ id, o, p })))
      .filter(
        ({ p }) =>
          inProfile(p.role, query.role) && (p.first_seen ?? '') >= since,
      )
      .filter(({ p }) =>
        p.municipality ? inPlace(p.municipality, p.county, query.place) : whole,
      )
      .sort((a, b) =>
        (b.p.first_seen ?? '').localeCompare(a.p.first_seen ?? ''),
      )
      .slice(0, SHOWN)

    const links = new Map<string, { url: string | null; orgId: string }>()
    const byRole = new Map<string, typeof positions>()
    for (const item of positions) {
      const k = item.p.role || 'other'
      const list = byRole.get(k)
      if (list) list.push(item)
      else byRole.set(k, [item])
    }
    const groups: BrickGroup[] = [...byRole.entries()]
      .sort((a, b) => b[1].length - a[1].length)
      .map(([roleKey, items]) => ({
        key: roleKey,
        label: prettyRole(roleKey),
        count: items.length,
        items: items.map(({ id, o, p }) => {
          const posIdx = o.positions ? o.positions.indexOf(p) : -1
          const brickId = posIdx >= 0 ? `pos::${id}::${posIdx}` : `pos:${p.url}`
          links.set(brickId, { url: https(p.url) ?? null, orgId: id })
          const age = daysBetween(p.first_seen, refDay)
          const tone: ExpTone =
            age != null && age <= 7
              ? 'junior'
              : age != null && age <= 30
                ? 'mid'
                : 'none'
          const place = p.municipality
            ? p.municipality
            : (p.location ?? l('Sweden', 'Sverige'))
          return {
            id: brickId,
            title: p.title,
            subtitle: `${o.name} · ${place}`,
            tone,
            skills: (o.skills?.asked ?? []).slice(0, 3).map(([s], i) => ({
              name: s,
              matched: i < 2,
            })),
            badge:
              age != null && age >= 0
                ? { num: String(age), unit: 'd' }
                : { num: 'ATS', unit: '' },
            kind: 'employer' as const,
          }
        }),
      }))
    return { groups, links }
  }, [mode, orgs, query.role, query.place, since, whole, refDay])

  const signalGroups = useMemo<BrickGroup[]>(() => {
    if (mode !== 'signals' || !signals?.gate.passed) return []
    const leads = Object.entries(signals.employers)
      .map(([id, s]) => {
        const e = employers?.employers[id]
        const places = (e?.municipalities ?? []).filter(([m]) =>
          inPlace(m, counties.get(m) ?? null, query.place),
        )
        const roles = (e?.roles ?? []).filter(([r]) => inProfile(r, query.role))
        return { id, s, places, roles }
      })
      .filter((x) => x.places.length && x.roles.length)
      .sort(
        (a, b) =>
          b.s.percent - a.s.percent || a.s.name.localeCompare(b.s.name, 'sv'),
      )
      .slice(0, SHOWN)

    const tiers = [
      {
        key: 'high',
        label: l('High probability (70%+)', 'Hög sannolikhet (70%+)'),
        tone: 'junior' as ExpTone,
        items: leads.filter((x) => x.s.percent >= 70),
      },
      {
        key: 'mid',
        label: l('Strong signal (45–69%)', 'Stark signal (45–69%)'),
        tone: 'mid' as ExpTone,
        items: leads.filter((x) => x.s.percent >= 45 && x.s.percent < 70),
      },
      {
        key: 'watch',
        label: l('Watchlist (<45%)', 'Bevakning (<45%)'),
        tone: 'none' as ExpTone,
        items: leads.filter((x) => x.s.percent < 45),
      },
    ].filter((t) => t.items.length > 0)

    return tiers.map((tier) => ({
      key: tier.key,
      label: tier.label,
      count: tier.items.length,
      items: tier.items.map(({ id, s, places, roles }) => ({
        id,
        title: s.name,
        subtitle: [
          places
            .slice(0, 2)
            .map(([m]) => m)
            .join(', '),
          `${s.open} ${l('open now', 'öppna nu')}`,
        ]
          .filter(Boolean)
          .join(' · '),
        tone: tier.tone,
        skills: roles.slice(0, 3).map(([r], i) => ({
          name: prettyRole(r),
          matched: i < 2,
        })),
        badge: { num: String(s.percent), unit: '%' },
        kind: 'employer' as const,
      })),
    }))
  }, [mode, signals, employers, counties, query.place, query.role])

  if (mode === 'jobs') {
    return (
      <BrickSurface
        brickGroups={jobCanvas.groups}
        chosenSet={emptyChosen}
        focusedGroupKey={focusedGroup}
        onOpenCard={(brickId) => {
          if (brickId.startsWith('pos::')) {
            onOpenItem(brickId)
            return
          }
          const hit = jobCanvas.links.get(brickId)
          if (hit) onEmployer(hit.orgId)
        }}
        onCloseCard={() => setFocusedGroup(null)}
        onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
        empty={l(
          'No career-board position matches.',
          'Ingen karriärsidestjänst matchar.',
        )}
      />
    )
  }

  if (!signals?.gate.passed) {
    return (
      <div className="jb-empty-stage">
        <p className="ja-empty" role="status">
          {l('No forecast today.', 'Ingen prognos i dag.')}
        </p>
      </div>
    )
  }
  return (
    <BrickSurface
      brickGroups={signalGroups}
      chosenSet={emptyChosen}
      focusedGroupKey={focusedGroup}
      onOpenCard={(orgId) => onOpenItem(`signal::${orgId}`)}
      onCloseCard={() => setFocusedGroup(null)}
      onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
      empty={l(
        'No hiring signal matches.',
        'Ingen rekryteringssignal matchar.',
      )}
    />
  )
}
