import { useEffect, useState } from 'react'
import { l } from '../i18n'
import { fetchJson } from '../dataSource'
import {
  expTone,
  https,
  loadDelivered,
  rows,
  type Organisations,
  type Row,
  type Delivered,
} from '../jobs/data'
import { date, fmt, navigate, useFile } from './model'
import { Facts, Missing } from './parts'

const endpoint = '/api/platform/diagnostics'
type Report = {
  subject: string
  at: string
  run: string
  checkpoints: string[][]
  cooldowns: string[][]
  examples: [string, string, number][]
  neuron_cap: number | null
}
type Diagnostic = {
  generated_at: string
  run: string
  contacts_removed: number | null
  required: number | null
  preferred: number | null
  level: string | null
  model: string | null
  events: string[][]
}
type Reference = [string, string, string, string, string | null, string | null]
type Evidence = {
  schema: number
  rows: Reference[]
  truncated: boolean
  meta?: Record<string, [string, string, boolean, number]>
  events?: Record<string, [string, string | null, string][]>
}

function explainMatchRule(rule: string): string {
  switch (rule) {
    case 'canonical':
      return l(
        'Selected as the primary canonical record for this vacancy.',
        'Vald som primär kanonisk post för denna tjänst.',
      )
    case 'platsbanken_id':
      return l(
        'Merged because the external listing references the exact Platsbanken ad ID.',
        'Sammanslagen eftersom externannonsen pekar på exakt Platsbanken-ID.',
      )
    case 'ats_requisition_id':
      return l(
        'Merged because both records share the same ATS platform, tenant, and requisition ID.',
        'Sammanslagen eftersom båda posterna delar ATS-plattform, tenant och rekryterings-ID.',
      )
    case 'application_url':
      return l(
        'Merged because both records resolve to the same normalized HTTPS application URL.',
        'Sammanslagen eftersom båda posterna leder till samma normaliserade ansöknings-URL.',
      )
    case 'employer_title_location':
      return l(
        'Merged across sources by verified employer, normalized title, compatible location, and <=45-day window.',
        'Sammanslagen över källor på verifierad arbetsgivare, normaliserad titel, plats och <=45 dagars fönster.',
      )
    default:
      return rule
  }
}

export function OwnerDiagnostics() {
  const data = useFile<{ reports: Report[] }>(endpoint)
  if (!data?.reports?.length) return null
  return (
    <section>
      <h2>{l('Owner diagnostics', 'Ägardiagnostik')}</h2>
      {data.reports.map((r) => (
        <details key={r.subject}>
          <summary>
            {r.subject} · {date(r.at)} · #{r.run}
          </summary>
          <Facts
            items={{
              [l('Daily neuron limit', 'Daglig neurongräns')]: r.neuron_cap,
            }}
          />
          {r.checkpoints.length > 0 && (
            <>
              <h3>{l('Checkpoints', 'Kontrollpunkter')}</h3>
              <ul>
                {r.checkpoints.map(([source, type, status, at], i) => (
                  <li key={i}>
                    {source} · {type} · {status} · {date(at)}
                  </li>
                ))}
              </ul>
            </>
          )}
          {r.cooldowns.length > 0 && (
            <>
              <h3>{l('Retry after', 'Försök igen efter')}</h3>
              <ul>
                {r.cooldowns.map(([why, at], i) => (
                  <li key={i}>
                    {why} · {date(at)}
                  </li>
                ))}
              </ul>
            </>
          )}
          {r.examples.length > 0 && (
            <>
              <h3>{l('Duplicate keys', 'Dubblettnycklar')}</h3>
              <ul>
                {r.examples.map(([name, key, n], i) => (
                  <li key={i}>
                    {name} · {key} × {n}
                  </li>
                ))}
              </ul>
            </>
          )}
        </details>
      ))}
    </section>
  )
}

function OwnerRecord({ id, generated }: { id: string; generated: string }) {
  const row = useFile<Diagnostic>(endpoint + '?id=' + encodeURIComponent(id))
  if (!row) return null
  if (row.generated_at !== generated)
    return (
      <p>
        {l(
          'Diagnostics belong to another release.',
          'Diagnostiken gäller en annan version.',
        )}
      </p>
    )
  return (
    <section>
      <h3>
        {l('Owner diagnostics', 'Ägardiagnostik')} · #{row.run}
      </h3>
      <Facts
        items={{
          [l('Contacts removed', 'Borttagna kontaktuppgifter')]:
            row.contacts_removed,
          [l('Required criteria', 'Krav')]: row.required,
          [l('Preferred criteria', 'Meriter')]: row.preferred,
          [l('Cached level', 'Cachad nivå')]: row.level,
          [l('Model', 'Modell')]: row.model,
        }}
      />
      <ol>
        {row.events.map(([event, at], i) => (
          <li key={i}>
            {date(at)} · {event}
          </li>
        ))}
      </ol>
    </section>
  )
}

// Career-board rows use a UI hash of a normalized URL. The warehouse hashes the original.
async function careerRecord(delivery: Delivered, id: string) {
  const orgs = await fetchJson<Organisations>(
    'job-assistant/organisations.json',
  )
  const row = rows(delivery, {}, orgs).find((r) => r.ad.id === id)
  if (!row) return null
  const digest = await crypto.subtle.digest(
    'SHA-256',
    new TextEncoder().encode(row.ad.source_url),
  )
  const external =
    'ats-' +
    Array.from(new Uint8Array(digest, 0, 8), (n) =>
      n.toString(16).padStart(2, '0'),
    ).join('')
  return { row, external }
}

type InspectorProps = { id: string; evidenceUrl?: string; signedIn: boolean }

export function RecordInspector(props: InspectorProps) {
  const go = navigate(new URLSearchParams({ view: 'inspect' }))
  return (
    <>
      <h1>{l('Record inspector', 'Postgranskning')}</h1>
      <form
        className="dp-tools"
        onSubmit={(event) => {
          event.preventDefault()
          const id = String(
            new FormData(event.currentTarget).get('id') ?? '',
          ).trim()
          if (id) go({ id })
        }}
      >
        <label>
          {l(
            'Job ID, canonical ID, employer, org.nr, or title',
            'Jobb-ID, kanoniskt ID, arbetsgivare, org.nr eller titel',
          )}
          <input
            key={props.id}
            name="id"
            type="search"
            defaultValue={props.id}
            required
            maxLength={100}
            spellCheck={false}
            autoComplete="off"
          />
        </label>
        <button type="submit">{l('Inspect', 'Granska')}</button>
      </form>
      {props.id && <RecordTrace {...props} />}
    </>
  )
}

function RecordTrace({ id, evidenceUrl, signedIn }: InspectorProps) {
  const [delivery, set] = useState<Delivered | null>()
  useEffect(() => {
    let active = true
    loadDelivered().then(
      (d) => {
        if (active) set(d)
      },
      () => {
        if (active) set(null)
      },
    )
    return () => {
      active = false
    }
  }, [])
  const evidence = useFile<Evidence>(
    evidenceUrl ?? '',
    (d) =>
      d.schema === 1 &&
      Array.isArray(d.rows) &&
      d.rows.every(
        (r) =>
          Array.isArray(r) &&
          r.length === 6 &&
          r.every((v) => v === null || typeof v === 'string'),
      ),
  )
  const [career, setCareer] = useState<{ row: Row; external: string } | null>()
  const board = /^ats-[a-f0-9]{8}$/.test(id)
  useEffect(() => {
    let active = true
    setCareer(undefined)
    if (board && delivery)
      careerRecord(delivery, id).then(
        (value) => {
          if (active) setCareer(value)
        },
        () => {
          if (active) setCareer(null)
        },
      )
    return () => {
      active = false
    }
  }, [id, board, delivery])
  if (board && career === undefined && delivery) return <Missing loading />
  const position = career?.row.ad.id === id ? career : undefined
  if (!delivery) return <Missing loading={delivery === undefined} />
  const key =
    position?.external ?? id.trim().replace(/^links-(?=ats-|jsearch-)/, '')
  const refs = evidence?.rows ?? []
  const canonical =
    refs.find((r) => r[0] === key)?.[0] ??
    refs.find((r) => r[2] === key)?.[0] ??
    key
  const group = refs.filter((r) => r[0] === canonical)
  const pb =
    delivery.ads.ads.find((a) => a.id === key) ??
    delivery.ads.ads.find((a) => a.id === canonical)
  const link = pb
    ? undefined
    : delivery.links.ads.find(
        (a) => 'links-' + a.link_id === canonical || a.link_id === canonical,
      )
  const ad = position?.row.ad ?? pb ?? link
  if (!ad && !group.length) {
    // Support searching by employer name, org number, or title when input is not an exact ID.
    const needle = key.toLowerCase()
    const matches =
      needle.length >= 2
        ? [
            ...delivery.ads.ads
              .filter(
                (a) =>
                  (a.headline || '').toLowerCase().includes(needle) ||
                  (a.employer || '').toLowerCase().includes(needle) ||
                  (a.organisation_number || '').includes(needle),
              )
              .slice(0, 15)
              .map((a) => ({
                id: a.id,
                headline: a.headline,
                employer: a.employer ?? '—',
                source: 'platsbanken',
              })),
            ...delivery.links.ads
              .filter(
                (a) =>
                  (a.headline || '').toLowerCase().includes(needle) ||
                  (a.employer || '').toLowerCase().includes(needle) ||
                  (a.organisation_number || '').includes(needle),
              )
              .slice(0, 15)
              .map((a) => ({
                id: 'links-' + a.link_id,
                headline: a.headline,
                employer: a.employer ?? '—',
                source: a.link_id.startsWith('ats-')
                  ? 'ats'
                  : a.link_id.startsWith('jsearch-')
                    ? 'jsearch'
                    : 'job_links',
              })),
          ].slice(0, 20)
        : []
    if (matches.length) {
      const go = navigate(new URLSearchParams())
      return (
        <section>
          <h2>
            {l('Matching records', 'Matchande poster')} ({matches.length})
          </h2>
          <div className="dp-scroll">
            <table>
              <thead>
                <tr>
                  <th>{l('Title', 'Titel')}</th>
                  <th>{l('Employer', 'Arbetsgivare')}</th>
                  <th>{l('Source', 'Källa')}</th>
                </tr>
              </thead>
              <tbody>
                {matches.map((m) => (
                  <tr
                    key={m.id}
                    onClick={() => go({ view: 'inspect', id: m.id })}
                  >
                    <td>
                      <button>{m.headline}</button>
                    </td>
                    <td>{m.employer}</td>
                    <td>{m.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )
    }
    return <Missing loading={!!evidenceUrl && evidence === undefined} />
  }
  const meta = evidence?.meta?.[canonical]
  const lifecycle = evidence?.events?.[canonical] ?? []
  const facts = position
    ? position.row.facts
    : pb
      ? delivery.features.facts?.[pb.id]
      : link?.facts
  const skills = position
    ? position.row.features
    : pb
      ? delivery.features.ads[pb.id]?.map(
          (i) => delivery.features.features[i]?.name,
        )
      : link?.features
  const url = https(
    position?.row.ad.source_url ?? pb?.source_url ?? link?.links[0]?.url,
  )
  return (
    <article>
      <h2>{ad?.headline ?? canonical}</h2>
      {ad && (
        <>
          <p>
            {ad.employer} · {ad.municipality}
          </p>
          <Facts
            items={{
              [l('Canonical ID', 'Kanoniskt ID')]: group.length
                ? canonical
                : null,
              [l('Delivery file', 'Leveransfil')]: position
                ? 'organisations.json'
                : pb
                  ? 'ads.json'
                  : 'links.json',
              [l('UI ID', 'ID i gränssnittet')]:
                position?.row.ad.id ?? pb?.id ?? 'links-' + link?.link_id,
              [l('Published', 'Publicerad')]: ad.published,
              [l('First seen', 'Först sedd')]: ad.first_seen,
              [l('Duplicate of', 'Dubblett av')]: pb?.duplicate_of,
              [l('Delivery status', 'Leveransstatus')]: pb
                ? pb.removed_at
                  ? l('Removed', 'Borttagen')
                  : pb.expired
                    ? l('Expired', 'Utgången')
                    : l('Open', 'Öppen')
                : null,
            }}
          />
          {url && (
            <a href={url} target="_blank" rel="noreferrer">
              {l('Source listing', 'Ursprungsannons')} ↗
            </a>
          )}
          <h3>{l('Extracted attributes', 'Extraherade egenskaper')}</h3>
          <Facts
            items={{
              [l('Role', 'Roll')]: facts?.role,
              [l('Organisation number', 'Organisationsnummer')]:
                ad.organisation_number,
              [l('Minimum years', 'Minsta antal år')]:
                facts?.years_min ?? facts?.years,
              [l('Maximum years', 'Högsta antal år')]:
                facts?.years_max ?? facts?.years,
              [l('Junior signal', 'Juniorsignal')]: facts?.junior,
              [l('Graduate signal', 'Nyexaminerad')]: facts?.graduate,
              [l('Displayed level', 'Visad nivå')]: facts
                ? expTone(facts)
                : null,
              [l('Experience', 'Erfarenhet')]: facts?.experience_level,
              [l('Work mode', 'Arbetsform')]: facts?.work_mode,
              [l('Skills', 'Kompetenser')]: skills?.join(', '),
              [l('Required', 'Krav')]: facts?.required?.join(', '),
              [l('Preferred', 'Meriter')]: facts?.preferred?.join(', '),
            }}
          />
        </>
      )}
      {facts && expTone(facts) === 'junior' && (
        <p>
          {(facts.years_min ?? facts.years) != null
            ? l(
                'The display rule places this experience range in the junior group.',
                'Visningsregeln placerar erfarenhetsintervallet i juniorgruppen.',
              )
            : facts.experience_level
              ? l(
                  'The delivered experience level is junior. The original classification method is unavailable here.',
                  'Levererad erfarenhetsnivå är junior. Den ursprungliga klassificeringsmetoden saknas här.',
                )
              : l(
                  'The display rule uses the junior or graduate signal.',
                  'Visningsregeln använder signalen för junior eller nyexaminerad.',
                )}
        </p>
      )}
      <a href="#platform?view=catalog&table=int_canonical_jobs&tab=lineage">
        {l('Trace the canonical model', 'Följ den kanoniska modellen')} →
      </a>
      <h3>{l('Source records', 'Källposter')}</h3>
      {group.length ? (
        <>
          <p>
            silver.int_canonical_jobs → gold.dim_job + gold.fact_job_ad ·{' '}
            <code>{canonical}</code>
          </p>
          <div className="dp-scroll">
            <table>
              <thead>
                <tr>
                  {[
                    l('Source', 'Källa'),
                    l('External ID', 'Externt ID'),
                    l('Match rule', 'Matchningsregel'),
                    l('First seen', 'Först sedd'),
                    'last_seen_date',
                  ].map((h) => (
                    <th key={h} scope="col">
                      {h}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {group.map((row, i) => (
                  <tr key={i}>
                    <td>{fmt(row[1])}</td>
                    <td>{fmt(row[2])}</td>
                    <td>
                      <code>{fmt(row[3])}</code>
                      <br />
                      <small>{explainMatchRule(row[3])}</small>
                    </td>
                    <td>{fmt(row[4])}</td>
                    <td>{fmt(row[5])}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {meta && (
            <Facts
              items={{
                [l('Canonical primary source', 'Kanonisk huvudkälla')]: meta[0],
                [l('Warehouse status', 'Lagerstatus')]: meta[1],
                [l('Data/IT classified', 'Data/IT-klassad')]: meta[2]
                  ? l('Yes', 'Ja')
                  : l('No', 'Nej'),
                [l('Contributing sources', 'Bidragande källor')]: meta[3],
              }}
            />
          )}
          <h3>{l('Lifecycle events', 'Livscykelhändelser')}</h3>
          {lifecycle.length > 0 ? (
            <div className="dp-scroll">
              <table>
                <thead>
                  <tr>
                    <th>{l('Event', 'Händelse')}</th>
                    <th>{l('Date', 'Datum')}</th>
                    <th>{l('Source', 'Källa')}</th>
                  </tr>
                </thead>
                <tbody>
                  {lifecycle.map(([etype, edate, src], i) => (
                    <tr key={i}>
                      <td>
                        <code>{etype}</code>
                      </td>
                      <td>{fmt(edate)}</td>
                      <td>{src}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : (
            <p>
              {l(
                'No stored lifecycle events for this record in the current snapshot.',
                'Inga lagrade livscykelhändelser finns för denna post i aktuell ögonblicksbild.',
              )}
            </p>
          )}
          {group.some((row) => row[1] === 'platsbanken') && (
            <p>
              {l(
                'For Platsbanken, last_seen_date uses the source change date or falls back to first observation. It can predate ingestion and does not verify freshness.',
                'För Platsbanken visar last_seen_date källans ändringsdatum eller, om det saknas, första observationen. Datumet kan ligga före inläsningen och visar inte hur färsk datan är.',
              )}
            </p>
          )}
        </>
      ) : !evidenceUrl ? (
        <p>
          {l(
            'Source-record evidence is unavailable while the catalog is out of sync with the active release.',
            'Källpostbevis visas inte medan katalogen ligger efter den aktiva releasen.',
          )}
        </p>
      ) : (
        <Missing loading={evidence === undefined} />
      )}
      {evidence?.truncated && (
        <p>
          {l('The source list is incomplete.', 'Källistan är ofullständig.')}
        </p>
      )}
      {signedIn && pb && (
        <OwnerRecord
          key={pb.id}
          id={pb.id}
          generated={delivery.ads.generated_at}
        />
      )}
    </article>
  )
}
