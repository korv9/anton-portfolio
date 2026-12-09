/**
 * Zoomable jobBricks canvas space for Upcoming:
 *   mode === 'jobs': Verified career-board positions grouped by role family, color-coded by freshness.
 *   mode === 'signals': Model-scored hiring signals grouped by probability tier (70%+ green, 45-69% amber, <45% neutral).
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { https } from './data'
import JobMapCanvas from './JobMapCanvas'
import type { BrickGroup } from './mapBricks'
import {
  ROLE_NAMES,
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
}

const SHOWN = 400
const prettyRole = (r: string) =>
  ROLE_NAMES[r]
    ? l(...ROLE_NAMES[r])
    : r.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase())

export default function WatchJobs({
  mode,
  query,
  orgs,
  signals,
  employers,
  counties,
  since,
  onEmployer,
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
          const url = https(p.url)
          const brickId = `pos:${p.url}`
          links.set(brickId, { url: url ?? null, orgId: id })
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
    if (jobCanvas.groups.length === 0) {
      return (
        <p className="ja-empty" role="status">
          {l(
            'No career-board position matches.',
            'Ingen karriärsidestjänst matchar.',
          )}
        </p>
      )
    }
    return (
      <JobMapCanvas
        groups={[]}
        brickGroups={jobCanvas.groups}
        chosenSet={emptyChosen}
        hasPopup={false}
        focusedGroupKey={focusedGroup}
        onOpenCard={(brickId) => {
          const hit = jobCanvas.links.get(brickId)
          if (hit?.url) window.open(hit.url, '_blank', 'noopener,noreferrer')
          else if (hit) onEmployer(hit.orgId)
        }}
        onCloseCard={() => setFocusedGroup(null)}
        onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
      />
    )
  }

  if (!signals?.gate.passed) {
    return (
      <p className="ja-empty" role="status">
        {l('No forecast today.', 'Ingen prognos i dag.')}
      </p>
    )
  }
  if (signalGroups.length === 0) {
    return (
      <p className="ja-empty" role="status">
        {l('No hiring signal matches.', 'Ingen rekryteringssignal matchar.')}
      </p>
    )
  }
  return (
    <JobMapCanvas
      groups={[]}
      brickGroups={signalGroups}
      chosenSet={emptyChosen}
      hasPopup={false}
      focusedGroupKey={focusedGroup}
      onOpenCard={(orgId) => onEmployer(orgId)}
      onCloseCard={() => setFocusedGroup(null)}
      onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
    />
  )
}
