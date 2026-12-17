/**
 * New contract awards: the latest TED awards to Swedish suppliers (organisations.json `awards`),
 * newest publication first, each with what the contract is, who bought and who won, the lots, its
 * dates named for what they are, and a link to the notice in TED. Two kinds of evidence for a
 * technology are kept apart: what the procurement documents name, and what the supplier's own ads
 * have asked for. With a stack, only awards matching it on either evidence are listed, and each
 * says whether the supplier has an open ad that names the stack now, per watched source.
 *
 * The place filter reads where the contract is performed (eForms), never the buyer's or the
 * supplier's address: a nationwide contract matches every place and says so, one performed in the
 * EEA likewise, and one whose notice gives no place is left out unless asked for. The role filter
 * reads the roles the procurement's own text names (a reading, not a vacancy).
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import BrickSurface from './BrickSurface'
import type { BrickGroup } from './mapBricks'
import type { Award, ExpTone, Organisation, Organisations } from './model'
import type { Query } from './query'
import { countyOf, type Profile } from './scope'
import { profileName } from './ScopeBar'

const SHOWN = 400

type Props = {
  orgs: Organisations
  stack: string[]
  query: Query
  counties: Map<string, string>
  /** The first publication day shown (the period). */
  since: string
  onEmployer: (number: string) => void
}

/** Where an award is performed, in words. */
function placeText(a: Award) {
  const p = a.place
  if (!p || p.scope === 'unknown')
    return l('Place of performance not stated', 'Utförandeort ej angiven')
  if (p.scope === 'national')
    return l('Nationwide (anywhere in Sweden)', 'Riksomfattande (hela Sverige)')
  if (p.scope === 'eea') return l('Anywhere in the EEA', 'Var som helst i EES')
  return p.counties.join(', ')
}

/** Whether an award is performed in the county; a nationwide or EEA contract is. */
function inCounty(a: Award, county: string | null, unknown: boolean) {
  const p = a.place
  if (!p || p.scope === 'unknown') return unknown || county === null
  if (county === null || p.scope === 'national' || p.scope === 'eea')
    return true
  return p.counties.includes(county)
}

/** Open ads naming the stack, per source; null where the source does not cover the organisation. */
export function openForStack(o: Organisation, stack: string[]) {
  const sum = (i: number) =>
    stack.reduce((n, s) => n + (o.skills?.open[s]?.[i] ?? 0), 0)
  return {
    ads: sum(0),
    elsewhere: sum(1),
    career_board: o.open.career_board == null ? null : sum(2),
  }
}

/** What is open now, said for the stack when there is one, else for every Data/IT ad. */
export function openText(o: Organisation, stack: string[]) {
  if (stack.length === 0) {
    const board = o.open.career_board == null ? '–' : o.open.career_board
    return l(
      `Open Data/IT ads: ${o.open.ads} Platsbanken · ${o.open.elsewhere} other boards · ${board} career board`,
      `Öppna Data/IT-annonser: ${o.open.ads} Platsbanken · ${o.open.elsewhere} andra jobbsajter · ${board} karriärsida`,
    )
  }
  const m = openForStack(o, stack)
  if (m.ads + m.elsewhere + (m.career_board ?? 0) > 0)
    return l(
      `Open ad matching your stack: ${m.ads} Platsbanken · ${m.elsewhere} other boards · ${m.career_board ?? '–'} career board`,
      `Öppen annons som matchar din stack: ${m.ads} Platsbanken · ${m.elsewhere} andra jobbsajter · ${m.career_board ?? '–'} karriärsida`,
    )
  return m.career_board == null
    ? l(
        'No matching ad observed on Platsbanken or other boards; its career board is not covered',
        'Ingen matchande annons observerad på Platsbanken eller andra jobbsajter; karriärsidan täcks inte',
      )
    : l(
        'No matching ad observed in the watched sources',
        'Ingen matchande annons observerad i bevakade källor',
      )
}

function dates(a: Award) {
  return [
    l(`published in TED ${a.published}`, `publicerad i TED ${a.published}`),
    a.decided && l(`awarded ${a.decided}`, `tilldelad ${a.decided}`),
    a.signed && l(`signed ${a.signed}`, `undertecknad ${a.signed}`),
  ]
    .filter(Boolean)
    .join(' · ')
}

export default function AwardsFeed({
  orgs,
  stack,
  query,
  counties,
  since,
  onEmployer,
}: Props) {
  const mine = new Set(stack)
  const county = countyOf(query.place, counties)
  const rows = Object.entries(orgs.organisations)
    .flatMap(([id, o]) => o.awards.map((a) => ({ id, o, a })))
    .filter(
      ({ a }) =>
        a.published >= since &&
        inCounty(a, county, false) &&
        (!query.role || (a.roles ?? []).some(([r]) => r === query.role)),
    )
    .map((r) => ({
      ...r,
      inNotice: (r.a.skills ?? []).filter((s) => mine.has(s.skill)),
      inAds: (r.o.skills?.asked ?? []).filter(([s]) => mine.has(s)),
    }))
    .filter((r) => !stack.length || r.inNotice.length || r.inAds.length)
    .sort(
      (x, y) =>
        y.a.published.localeCompare(x.a.published) ||
        x.a.publication_number.localeCompare(y.a.publication_number) ||
        x.o.name.localeCompare(y.o.name, 'sv'),
    )
  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)
  const emptyChosen = useMemo(() => new Set<string>(), [])
  const shownRows = rows.slice(0, SHOWN)
  const isSingle = (a: Award) =>
    a.intensity === 'high' || (a.kind !== 'framework' && a.winners === 1)
  const brickLookup = new Map<string, string>()
  const brickGroups: BrickGroup[] = [
    {
      key: 'single',
      label: l('Single-winner contracts', 'Ensam-vinnare kontrakt'),
      tone: 'junior' as ExpTone,
      items: shownRows.filter(({ a }) => isSingle(a)),
    },
    {
      key: 'framework',
      label: l('Framework & multi-winner', 'Ramavtal & flera vinnare'),
      tone: 'mid' as ExpTone,
      items: shownRows.filter(({ a }) => !isSingle(a)),
    },
  ]
    .filter((s) => s.items.length > 0)
    .map((sec) => ({
      key: sec.key,
      label: sec.label,
      count: sec.items.length,
      items: sec.items.map(({ id, o, a, inNotice }) => {
        const brickId = `${a.publication_number}-${id}`
        brickLookup.set(brickId, id)
        const valueM =
          a.value != null && a.value >= 1_000_000
            ? `${Math.round(a.value / 1_000_000)}`
            : null
        const skillTags = (stack.length ? inNotice : (a.skills ?? []))
          .slice(0, 3)
          .map((s) => s.skill)
        const roleTags =
          skillTags.length > 0
            ? skillTags
            : (a.roles ?? [])
                .slice(0, 2)
                .map(([r]) => profileName(r as Profile))
        return {
          id: brickId,
          title: a.title ?? l('Untitled procurement', 'Upphandling utan titel'),
          subtitle: `${o.name} · ${a.buyer ?? '–'} · ${placeText(a)} · ${dates(a)}`,
          tone: sec.tone,
          skills: roleTags.map((s, i) => ({ name: s, matched: i < 2 })),
          badge: valueM
            ? {
                num: valueM,
                unit:
                  a.currency === 'EUR'
                    ? 'M€'
                    : a.currency === 'USD'
                      ? 'M$'
                      : a.currency && a.currency !== 'SEK'
                        ? `M ${a.currency}`
                        : 'M kr',
              }
            : {
                num:
                  a.winners === 1
                    ? '1w'
                    : a.kind === 'framework'
                      ? 'FW'
                      : 'TED',
                unit: '',
              },
          kind: 'contract' as const,
        }
      }),
    }))

  return (
    <BrickSurface
      brickGroups={brickGroups}
      chosenSet={emptyChosen}
      focusedGroupKey={focusedGroup}
      onOpenCard={(brickId) => {
        const orgId = brickLookup.get(brickId)
        if (orgId) onEmployer(orgId)
      }}
      onCloseCard={() => setFocusedGroup(null)}
      onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
      empty={l('No award matches.', 'Ingen tilldelning matchar.')}
    />
  )
}
