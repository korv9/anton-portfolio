/**
 * The employer under an ad: what its own Data/IT ads in employers.json say (features.py): sector
 * from the organisation number, ads per month, open ads, roles, the technologies it names most and
 * how long its ads stay up, and from Bolagsverket its industry (SNI) and annual-report years
 * (CompanyYears). Read only when an ad is open; absent for an ad without a legal entity's
 * number. Every technology is a button that filters the board on it.
 */
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import CompanyYears, { HiringYears, IndustryVarsel } from './CompanyYears'
import { ROLE_NAMES, type Employers, type Signals } from './model'

const SECTORS: Record<string, [string, string]> = {
  public: ['Public sector', 'Offentlig sektor'],
  company: ['Limited company', 'Aktiebolag'],
  cooperative: ['Cooperative', 'Ekonomisk förening'],
  nonprofit: ['Non-profit or foundation', 'Ideell förening eller stiftelse'],
  partnership: ['Partnership', 'Handelsbolag eller enkelt bolag'],
  foreign: ['Foreign company', 'Utländskt företag'],
  other: ['Other legal form', 'Annan juridisk form'],
}

type Props = {
  number?: string | null
  onSkill: (name: string) => void
  onEmployer: (name: string) => void
}

export default function Company({ number, onSkill, onEmployer }: Props) {
  const file = loaded(useJson<Employers>('job-assistant/employers.json'))
  const e = number ? file?.employers[number] : undefined
  const signal = loaded(useJson<Signals>('job-assistant/signals.json'))
  const coming = number ? signal?.employers[number] : undefined
  if (!file || !e) return null
  const top = Math.max(...e.months, 1)
  const last = file.months.at(-1)
  return (
    <section className="ja-company" aria-labelledby="ja-company-title">
      <h3 id="ja-company-title">
        {l('About the employer', 'Om arbetsgivaren')}
      </h3>
      <p>
        <strong>{e.name}</strong> · {l(...SECTORS[e.sector])}
        {e.intermediary &&
          ` · ${l('consultancy or staffing firm', 'konsult- eller bemanningsbolag')}`}
      </p>
      <dl className="ja-company-facts">
        {e.sni && e.sni.length > 0 && (
          <div>
            <dt className="ja-label">{l('Industry (SNI)', 'Bransch (SNI)')}</dt>
            <dd lang="sv">
              {[e.section?.text, ...e.sni.map((s) => s.text ?? s.code)]
                .filter(Boolean)
                .join(' · ')}
            </dd>
          </div>
        )}
        <div>
          <dt className="ja-label">{l('Data/IT ads', 'Data/IT-annonser')}</dt>
          <dd>
            {l(
              `${e.ads} since ${e.first}, ${e.open} open`,
              `${e.ads} sedan ${e.first}, ${e.open} öppna`,
            )}
          </dd>
        </div>
        {coming && (
          <div>
            <dt className="ja-label">
              {l('New ad within 60 days', 'Ny annons inom 60 dagar')}
            </dt>
            <dd>
              {coming.percent} %
              {(coming.ats_open ?? 0) > 0 &&
                l(
                  `, ${coming.ats_open} open on its career page`,
                  `, ${coming.ats_open} öppna på karriärsidan`,
                )}
            </dd>
          </div>
        )}
        {e.median_days_up != null && (
          <div>
            <dt className="ja-label">
              {l('Ads stay up', 'Annonser ligger ute')}
            </dt>
            <dd>
              {l(
                `${e.median_days_up} days (median)`,
                `${e.median_days_up} dagar (median)`,
              )}
            </dd>
          </div>
        )}
        {e.roles.length > 0 && (
          <div>
            <dt className="ja-label">{l('Roles', 'Roller')}</dt>
            <dd>
              {e.roles
                .map(([r, n]) => `${l(...(ROLE_NAMES[r] ?? [r, r]))} ${n}`)
                .join(' · ')}
            </dd>
          </div>
        )}
        {e.municipalities.length > 0 && (
          <div>
            <dt className="ja-label">{l('Places', 'Orter')}</dt>
            <dd>{e.municipalities.map(([m, n]) => `${m} ${n}`).join(' · ')}</dd>
          </div>
        )}
      </dl>
      <figure className="ja-months">
        <div aria-hidden="true">
          {e.months.map((n, i) => (
            <span
              key={file.months[i]}
              style={{ blockSize: `${(n / top) * 100}%` }}
              title={`${file.months[i]}: ${n}`}
            />
          ))}
        </div>
        <figcaption className="ja-label">
          {l(
            `New ads per month, ${file.months[0]} to ${last}`,
            `Nya annonser per månad, ${file.months[0]} till ${last}`,
          )}
          <span className="visually-hidden">
            {': ' + e.months.map((n, i) => `${file.months[i]} ${n}`).join(', ')}
          </span>
        </figcaption>
      </figure>
      {e.hiring && file.hiring && (
        <HiringYears hiring={e.hiring} partial={file.hiring.partial} />
      )}
      {e.section && file.varsel?.sections[e.section.code] && (
        <IndustryVarsel
          name={e.section.text}
          months={file.varsel.months}
          counts={file.varsel.sections[e.section.code].months}
        />
      )}
      {e.years && e.years.length > 0 && <CompanyYears years={e.years} />}
      {e.features.length > 0 && (
        <>
          <p className="ja-label">
            {l('Technologies its ads name', 'Tekniker i dess annonser')}
          </p>
          <ul className="ja-tags">
            {e.features.map(([name, n]) => (
              <li key={name}>
                <button type="button" onClick={() => onSkill(name)}>
                  {name} <span className="ja-count">{n}</span>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      <button
        type="button"
        className="btn-text"
        onClick={() => onEmployer(e.name)}
      >
        {l(`All ads from ${e.name}`, `Alla annonser från ${e.name}`)}
      </button>
    </section>
  )
}
