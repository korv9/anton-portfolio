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
import { countyOf } from './scope'
import { roleName } from './roles'

const SHOWN = 400

type Props = {
  orgs: Organisations
  stack: string[]
  query: Query
  counties: Map<string, string>
  /** The first publication day shown (the period). */
  since: string
  onOpenItem: (item: string) => void
  onPreviewContract?: (pubNum: string, primaryOrgId: string) => void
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

export default function AwardsFeed({
  orgs,
  stack,
  query,
  counties,
  since,
  onOpenItem,
  onPreviewContract,
}: Props) {
  const mine = new Set(stack)
  const county = countyOf(query.place, counties)

  const groupedContracts = useMemo(() => {
    const byPub = new Map<
      string,
      {
        a: Award
        suppliers: {
          id: string
          o: Organisation
          openAds: number
          inAdsCount: number
        }[]
        inNotice: { skill: string; matched: string }[]
      }
    >()
    for (const [id, o] of Object.entries(orgs.organisations)) {
      for (const a of o.awards) {
        if (
          a.published < since ||
          !inCounty(a, county, false) ||
          (query.role &&
            !(a.roles ?? []).some(([r]) => query.role.split(',').includes(r)))
        ) {
          continue
        }
        const inNotice = (a.skills ?? []).filter((s) => mine.has(s.skill))
        const inAdsCount = (o.skills?.asked ?? []).filter(([s]) =>
          mine.has(s),
        ).length
        const openAds = o.open.ads + (o.open.career_board ?? 0)
        const existing = byPub.get(a.publication_number)
        if (!existing) {
          byPub.set(a.publication_number, {
            a,
            suppliers: [{ id, o, openAds, inAdsCount }],
            inNotice,
          })
        } else {
          existing.suppliers.push({ id, o, openAds, inAdsCount })
        }
      }
    }
    return [...byPub.values()]
      .filter(
        (c) =>
          !stack.length ||
          c.inNotice.length > 0 ||
          c.suppliers.some((s) => s.inAdsCount > 0),
      )
      .map((c) => {
        c.suppliers.sort(
          (x, y) =>
            y.openAds - x.openAds ||
            y.inAdsCount - x.inAdsCount ||
            x.o.name.localeCompare(y.o.name, 'sv'),
        )
        return c
      })
      .sort(
        (x, y) =>
          y.a.published.localeCompare(x.a.published) ||
          x.a.publication_number.localeCompare(y.a.publication_number),
      )
  }, [orgs, since, county, query.role, stack])

  const [focusedGroup, setFocusedGroup] = useState<string | null>(null)
  const emptyChosen = useMemo(() => new Set<string>(), [])
  const shownRows = groupedContracts.slice(0, SHOWN)
  const isSingle = (a: Award, supCount: number) =>
    a.intensity === 'high' ||
    (a.kind !== 'framework' && Math.max(a.winners ?? 0, supCount) <= 1)
  const brickGroups: BrickGroup[] = [
    {
      key: 'single',
      label: l('Single-winner contracts', 'Direktkontrakt (ensam vinnare)'),
      tone: 'junior' as ExpTone,
      items: shownRows.filter((c) => isSingle(c.a, c.suppliers.length)),
    },
    {
      key: 'framework',
      label: l('Framework & multi-winner', 'Ramavtal & flera leverantörer'),
      tone: 'mid' as ExpTone,
      items: shownRows.filter((c) => !isSingle(c.a, c.suppliers.length)),
    },
  ]
    .filter((s) => s.items.length > 0)
    .map((sec) => ({
      key: sec.key,
      label: sec.label,
      count: sec.items.length,
      items: sec.items.map(({ a, suppliers, inNotice }) => {
        const primary = suppliers[0]
        const brickId = `contract::${a.publication_number}::${primary.id}`
        const totalWinners = Math.max(a.winners ?? 0, suppliers.length)
        const totalOpenAds = suppliers.reduce((sum, s) => sum + s.openAds, 0)
        const valueM =
          a.value != null && a.value >= 1_000_000
            ? `${Math.round(a.value / 1_000_000)}`
            : null
        const supplierLabel =
          totalWinners > 1
            ? `${primary.o.name} +${totalWinners - 1}`
            : primary.o.name
        const explicitSkills = (stack.length ? inNotice : (a.skills ?? []))
          .slice(0, 3)
          .map((s) => s.skill)
        const roleTags =
          explicitSkills.length > 0
            ? explicitSkills
            : (a.roles ?? []).slice(0, 2).map(([r]) => roleName(r))
        return {
          id: brickId,
          title: a.title ?? l('Untitled procurement', 'Upphandling utan titel'),
          subtitle: [supplierLabel, a.buyer, placeText(a)]
            .filter(Boolean)
            .join(' · '),
          tone: sec.tone,
          skills: roleTags.map((s) => ({
            name: s,
            matched:
              explicitSkills.includes(s) && (stack.length === 0 || mine.has(s)),
          })),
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
            : totalOpenAds > 0
              ? { num: String(totalOpenAds), unit: l('open', 'öppna') }
              : totalWinners > 1
                ? { num: String(totalWinners), unit: l('sup', 'lev') }
                : { num: a.published.slice(5), unit: '' },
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
        if (brickId.startsWith('contract::')) {
          const [, pubNum, orgId] = brickId.split('::')
          if (onPreviewContract && pubNum && orgId) {
            onPreviewContract(pubNum, orgId)
          } else {
            onOpenItem(brickId)
          }
        }
      }}
      onCloseCard={() => setFocusedGroup(null)}
      onFocusGroup={(k) => setFocusedGroup((cur) => (cur === k ? null : k))}
      empty={l('No award matches.', 'Ingen tilldelning matchar.')}
    />
  )
}
