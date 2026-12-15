/**
 * Team-building signals: open ads whose text explicitly states that the employer is building,
 * scaling, or hiring a team (features.json `facts[ad_id].team_signal`). Rendered on the same
 * zoomable jobBricks canvas as the other Upcoming views, grouped by role family.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import BrickSurface from './BrickSurface'
import { https } from './data'
import type { BrickGroup } from './mapBricks'
import {
  ROLE_NAMES,
  type Delivered,
  type ExpTone,
  type Features,
} from './model'

type Props = {
  since: string
  onEmployer: (number: string) => void
}

const prettyRole = (r: string) =>
  ROLE_NAMES[r]
    ? l(...ROLE_NAMES[r])
    : r.replace(/_/g, ' ').replace(/\b\w/g, (ch) => ch.toUpperCase())

export default function TeamSignals({ since, onEmployer }: Props) {
  const adsFile = loaded(useJson<Delivered['ads']>('job-assistant/ads.json'))
  const featuresFile = loaded(useJson<Features>('job-assistant/features.json'))
  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)
  const emptyChosen = useMemo(() => new Set<string>(), [])

  const { groups, targets } = useMemo(() => {
    if (!adsFile || !featuresFile) {
      return {
        groups: [] as BrickGroup[],
        targets: new Map<string, { orgNumber?: string; url: string | null }>(),
      }
    }
    const facts = featuresFile.facts ?? {}
    const rows = adsFile.ads
      .filter(
        (a) =>
          !a.removed_at &&
          !a.expired &&
          !a.duplicate_of &&
          Boolean(facts[a.id]?.team_signal) &&
          (a.published ?? a.first_seen).slice(0, 10) >= since,
      )
      .sort((a, b) =>
        (b.published ?? b.first_seen).localeCompare(
          a.published ?? a.first_seen,
        ),
      )

    const byRole = new Map<string, typeof rows>()
    const map = new Map<string, { orgNumber?: string; url: string | null }>()
    for (const ad of rows) {
      const roleKey = facts[ad.id]?.role || 'other'
      const list = byRole.get(roleKey)
      if (list) list.push(ad)
      else byRole.set(roleKey, [ad])
    }

    const brickGroups: BrickGroup[] = [...byRole.entries()]
      .sort((a, b) => b[1].length - a[1].length)
      .map(([roleKey, items]) => ({
        key: roleKey,
        label: prettyRole(roleKey),
        count: items.length,
        items: items.map((a) => {
          const quote = (facts[a.id]?.team_signal ?? '').trim()
          const id = `team:${a.id}`
          map.set(id, {
            orgNumber: a.organisation_number ?? undefined,
            url: https(a.source_url) ?? null,
          })
          const pub = (a.published ?? a.first_seen).slice(0, 10)
          const ageDays = Math.max(
            0,
            Math.round((Date.now() - Date.parse(pub)) / 86_400_000),
          )
          const tone: ExpTone =
            ageDays <= 14 ? 'junior' : ageDays <= 45 ? 'mid' : 'none'
          return {
            id,
            title: a.headline,
            subtitle: [a.employer, a.municipality].filter(Boolean).join(' · '),
            tone,
            skills: quote
              ? [
                  {
                    name: `“${quote.slice(0, 48)}${quote.length > 48 ? '…' : ''}”`,
                    matched: true,
                  },
                ]
              : [],
            badge: { num: String(ageDays), unit: 'd' },
            kind: 'employer' as const,
          }
        }),
      }))

    return { groups: brickGroups, targets: map }
  }, [adsFile, featuresFile, since])

  if (!adsFile || !featuresFile) {
    return (
      <div className="jb-empty-stage">
        <p className="ja-empty" role="status">
          {l('Loading…', 'Laddar…')}
        </p>
      </div>
    )
  }

  return (
    <BrickSurface
      brickGroups={groups}
      chosenSet={emptyChosen}
      focusedGroupKey={focusedGroup}
      onOpenCard={(id) => {
        const target = targets.get(id)
        if (target?.orgNumber) onEmployer(target.orgNumber)
        else if (target?.url)
          window.open(target.url, '_blank', 'noopener,noreferrer')
      }}
      onCloseCard={() => setFocusedGroup(null)}
      onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
      empty={l(
        'No team-building signals found in open ads for this period yet.',
        'Inga teambuilding-signaler hittades i öppna annonser under perioden ännu.',
      )}
    />
  )
}
