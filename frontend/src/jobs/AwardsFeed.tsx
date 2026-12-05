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
import { useState } from 'react'
import { l } from '../i18n'
import { https } from './data'
import type { Award, Organisation, Organisations } from './model'
import type { Query } from './query'
import { countyOf, type Profile } from './scope'
import { profileName } from './ScopeBar'

const SHOWN = 100
const KIND: Record<NonNullable<Award['kind']>, [string, string]> = {
  framework: ['Framework agreement', 'Ramavtal'],
  signed: ['Signed contract', 'Undertecknat avtal'],
  award: ['Award', 'Tilldelning'],
}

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
  const [unknown, setUnknown] = useState(false)
  const county = countyOf(query.place, counties)
  const rows = Object.entries(orgs.organisations)
    .flatMap(([id, o]) => o.awards.map((a) => ({ id, o, a })))
    .filter(
      ({ a }) =>
        a.published >= since &&
        inCounty(a, county, unknown) &&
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
  const c = orgs.ted_coverage
  return (
    <>
      <p className="ja-muted">
        {l(
          `Contract awards to Swedish suppliers in TED (IT services and software), newest first.${c ? ` ${c.eforms} of ${c.notices} notices have their lots and winners read from the notice itself.` : ''}`,
          `Tilldelningar till svenska leverantörer i TED (IT-tjänster och programvara), nyast först.${c ? ` ${c.eforms} av ${c.notices} meddelanden har delkontrakt och vinnare lästa ur meddelandet.` : ''}`,
        )}
        {stack.length > 0 &&
          l(
            ` Only awards matching your stack in the procurement documents or in the supplier's own ads.`,
            ` Bara tilldelningar som matchar din stack i upphandlingsunderlaget eller i leverantörens egna annonser.`,
          )}
      </p>
      {county && (
        <label className="ja-check">
          <input
            type="checkbox"
            checked={unknown}
            onChange={(e) => setUnknown(e.target.checked)}
          />{' '}
          {l(
            'Include contracts whose place of performance is not stated',
            'Ta med kontrakt utan angiven utförandeort',
          )}
        </label>
      )}
      {rows.length === 0 && (
        <p className="ja-empty" role="status">
          {l('No award matches.', 'Ingen tilldelning matchar.')}
        </p>
      )}
      <ol className="ja-awards-feed">
        {rows.slice(0, SHOWN).map(({ id, o, a, inNotice, inAds }) => {
          const tedUrl = https(
            a.url ??
              `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(a.publication_number)}`,
          )
          return (
            <li key={`${a.publication_number}-${id}`}>
              <p>
                <strong>
                  {a.title ??
                    l('Untitled procurement', 'Upphandling utan titel')}
                </strong>
                {a.kind && ` · ${l(...KIND[a.kind])}`}
                {(a.intensity === 'high' ||
                  (a.kind !== 'framework' && a.winners === 1)) &&
                  ` · ${l('Single winner (high staffing signal)', 'Ensam vinnare (stark rekryteringssignal)')}`}
              </p>
              <p>
                {l('Buyer', 'Köpare')}: {a.buyer ?? '–'} ·{' '}
                {l('Supplier', 'Leverantör')}:{' '}
                <button
                  type="button"
                  className="btn-quiet"
                  onClick={() => onEmployer(id)}
                >
                  {o.name}
                </button>
                {a.winners != null &&
                  a.winners > 1 &&
                  l(
                    ` (one of ${a.winners} winners)`,
                    ` (en av ${a.winners} vinnare)`,
                  )}
              </p>
              {a.source === 'eforms' && (a.lot_titles ?? []).length > 0 && (
                <p>
                  {l('Lots won', 'Vunna delkontrakt')}:{' '}
                  {(a.lot_titles ?? [])
                    .map((x) => (x.title ? `${x.id} ${x.title}` : x.id))
                    .join(' · ')}
                </p>
              )}
              {a.source === 'search' && (
                <p className="ja-muted">
                  {l(
                    "From TED's search answer: lots and winners not verified in the notice",
                    'Från TED:s sökning: delkontrakt och vinnare ej verifierade i meddelandet',
                  )}
                </p>
              )}
              <p className="ja-muted">
                {dates(a)}
                {a.value != null &&
                  a.currency &&
                  ` · ${l('its tenders', 'dess anbud')} ${Math.round(a.value).toLocaleString('sv-SE')} ${a.currency}`}
                {' · '}
                {tedUrl ? (
                  <a href={tedUrl} rel="noreferrer" target="_blank">
                    TED {a.publication_number}
                  </a>
                ) : (
                  <span>TED {a.publication_number}</span>
                )}
              </p>
              <p>
                {l('Performed', 'Utförs')}: {placeText(a)}
              </p>
              {(a.roles ?? []).length > 0 && (
                <p>
                  {l(
                    'Could need (reading of the procurement, not a vacancy)',
                    'Kan behöva (tolkning av upphandlingen, inte en ledig tjänst)',
                  )}
                  :{' '}
                  {(a.roles ?? [])
                    .map(([r, w]) => `${profileName(r as Profile)} (”${w}”)`)
                    .join(', ')}
                </p>
              )}
              <p>
                {l('In the procurement documents', 'I upphandlingsunderlaget')}:{' '}
                {(stack.length ? inNotice : (a.skills ?? []))
                  .map((s) => `${s.skill} (”${s.matched}”)`)
                  .join(', ') || l('no technology named', 'ingen teknik nämnd')}
              </p>
              <p>
                {l(
                  "In the supplier's own ads",
                  'I leverantörens egna annonser',
                )}
                :{' '}
                {(stack.length ? inAds : (o.skills?.asked ?? []).slice(0, 6))
                  .map(([s, n]) => `${s} ${n}`)
                  .join(', ') ||
                  l('no ad naming one', 'ingen annons som nämner någon')}
              </p>
              <p>{openText(o, stack)}</p>
            </li>
          )
        })}
      </ol>
    </>
  )
}
