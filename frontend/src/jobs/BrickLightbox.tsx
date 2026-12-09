/**
 * Minimalist Warm Espresso Editorial popup for Contract bricks and Employer bricks on the Map.
 * Reuses the exact .jm-popup-backdrop / .jm-expanded-card visual grammar (huge role/entity title,
 * zero boxes, zero divider lines, floating blue/warm skills, borderless editorial links).
 */
import { useEffect } from 'react'
import { l } from '../i18n'
import { openText } from './AwardsFeed'
import { https } from './data'
import { num } from './labels'
import type { BrickItem } from './mapBricks'

type Props = {
  item: BrickItem
  chosenSet: Set<string>
  onClose: () => void
  onEmployer: (orgNumber: string) => void
  onFilterEmployerAds: (orgNumber: string) => void
}

function formatMoney(
  value: number | null,
  currency: string | null,
): string | null {
  if (value == null || value <= 0) return null
  const cur = currency || 'SEK'
  if (value >= 1_000_000_000)
    return `${(value / 1_000_000_000).toFixed(1)}B ${cur}`
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M ${cur}`
  return `${num(Math.round(value))} ${cur}`
}

function formatMsek(sek: number | null): string | null {
  if (sek == null) return null
  const m = sek / 1_000_000
  if (Math.abs(m) >= 100) return `${Math.round(m)} MSEK`
  if (Math.abs(m) >= 1) return `${m.toFixed(1)} MSEK`
  return `${num(Math.round(sek / 1_000))} kSEK`
}

export default function BrickLightbox({
  item,
  chosenSet,
  onClose,
  onEmployer,
  onFilterEmployerAds,
}: Props) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  if (item.kind === 'contract' && item.contract) {
    const { orgId, org, award, industryLabel, inNoticeSkills, supplierSkills } =
      item.contract
    const tedUrl = https(
      award.url ??
        `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(award.publication_number)}`,
    )
    const highIntensity =
      award.intensity === 'high' ||
      (award.kind !== 'framework' && award.winners === 1)
    const kindLabel = highIntensity
      ? l('Single-winner contract', 'Ensam vinnare (direktkontrakt)')
      : award.kind === 'framework' || award.framework
        ? l('Framework agreement', 'Ramavtal')
        : l('Contract award', 'Tilldelning')
    const valStr = formatMoney(award.value, award.currency)
    const placeStr =
      !award.place || award.place.scope === 'unknown'
        ? l('Place not stated', 'Utförandeort ej angiven')
        : award.place.scope === 'national'
          ? l('Nationwide (Sweden)', 'Riksomfattande (Sverige)')
          : award.place.scope === 'eea'
            ? l('EEA', 'EES')
            : award.place.counties.join(', ')
    const timeline = [
      l(
        `Published in TED ${award.published}`,
        `Publicerad i TED ${award.published}`,
      ),
      award.decided &&
        l(`Awarded ${award.decided}`, `Tilldelad ${award.decided}`),
      award.signed && l(`Signed ${award.signed}`, `Signerad ${award.signed}`),
    ]
      .filter(Boolean)
      .join(' · ')
    const allSkills = [
      ...new Set([...inNoticeSkills, ...supplierSkills]),
    ].slice(0, 14)

    return (
      <div
        className="jm-popup-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label={item.title}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(e) => {
          if (e.target === e.currentTarget) onClose()
        }}
      >
        <article className="jm-expanded-card" data-exp={item.tone}>
          <header className="jm-expanded-head">
            <div className="jm-expanded-titles">
              <h2 className="jm-expanded-title">{item.title}</h2>
              <p className="jm-expanded-company">
                {org.name}
                {award.buyer
                  ? ` · ${l('Buyer', 'Köpare')}: ${award.buyer}`
                  : ''}
              </p>
              <p className="jm-expanded-place">
                {placeStr} · {industryLabel}
              </p>
              <p className="jm-expanded-seniority" data-exp={item.tone}>
                {kindLabel}
                {valStr ? ` · ${valStr}` : ''}
                {award.winners != null && award.winners > 1
                  ? ` · ${award.winners} ${l('winners', 'vinnare')}`
                  : ''}
              </p>
            </div>
            <button
              type="button"
              className="jm-expanded-close"
              aria-label={l('Close contract', 'Stäng kontrakt')}
              onClick={onClose}
            >
              ×
            </button>
          </header>

          {allSkills.length > 0 && (
            <ul className="jm-expanded-techs">
              {allSkills.map((s) => (
                <li
                  key={s}
                  className="jm-expanded-tech"
                  data-chosen={chosenSet.has(s) || undefined}
                >
                  {s}
                </li>
              ))}
            </ul>
          )}

          <div className="jm-expanded-body">
            <div className="jm-sections-stack">
              <section className="jm-ad-section">
                <h3 className="jm-ad-section-title">
                  {l(
                    'Timeline & hiring window',
                    'Tidslinje & rekryteringsläge',
                  )}
                </h3>
                <p className="jm-ad-p">{timeline}</p>
                <p className="jm-ad-p">{openText(org, [...chosenSet])}</p>
              </section>

              {award.lot_titles && award.lot_titles.length > 0 && (
                <section className="jm-ad-section">
                  <h3 className="jm-ad-section-title">
                    {l('Won lots', 'Vunna delområden')}
                  </h3>
                  <ul className="jm-ad-list">
                    {award.lot_titles.slice(0, 6).map((lt) => (
                      <li key={lt.id}>{lt.title || lt.id}</li>
                    ))}
                  </ul>
                </section>
              )}
            </div>
          </div>

          <footer className="jm-expanded-actions">
            {tedUrl && (
              <a className="btn" href={tedUrl} target="_blank" rel="noreferrer">
                {l('Open notice in TED ↗', 'Öppna i TED ↗')}
              </a>
            )}
            <button
              type="button"
              className="btn-quiet"
              onClick={() => {
                onClose()
                onEmployer(orgId)
              }}
            >
              {l('Employer dossier →', 'Arbetsgivardossier →')}
            </button>
            <button
              type="button"
              className="btn-quiet"
              onClick={() => {
                onClose()
                onFilterEmployerAds(orgId)
              }}
            >
              {l("Supplier's open ads →", 'Leverantörens öppna annonser →')}
            </button>
          </footer>
        </article>
      </div>
    )
  }

  if (item.kind === 'employer' && item.employer) {
    const e = item.employer
    const revStr = formatMsek(e.revenue)
    const profStr = formatMsek(e.profit)

    return (
      <div
        className="jm-popup-backdrop"
        role="dialog"
        aria-modal="true"
        aria-label={e.name}
        onPointerDown={(e) => e.stopPropagation()}
        onClick={(ev) => {
          if (ev.target === ev.currentTarget) onClose()
        }}
      >
        <article className="jm-expanded-card" data-exp={item.tone}>
          <header className="jm-expanded-head">
            <div className="jm-expanded-titles">
              <h2 className="jm-expanded-title">{e.name}</h2>
              <p className="jm-expanded-company">
                {e.industryLabel}
                {e.city ? ` · ${e.city}` : ''}
              </p>
              <p className="jm-expanded-seniority" data-exp={item.tone}>
                {e.employees != null
                  ? `${num(e.employees)} ${l('employees', 'anställda')}`
                  : l('Headcount not reported', 'Antal anställda ej angivet')}
                {e.openAds > 0
                  ? ` · ${e.openAds} ${l('open ads', 'öppna annonser')}`
                  : ''}
                {e.recentContracts.length > 0
                  ? ` · ${e.recentContracts.length} ${l('TED contracts', 'TED-kontrakt')}`
                  : ''}
              </p>
            </div>
            <button
              type="button"
              className="jm-expanded-close"
              aria-label={l('Close employer', 'Stäng arbetsgivare')}
              onClick={onClose}
            >
              ×
            </button>
          </header>

          {e.topSkills.length > 0 && (
            <ul className="jm-expanded-techs">
              {e.topSkills.map((s) => (
                <li
                  key={s}
                  className="jm-expanded-tech"
                  data-chosen={chosenSet.has(s) || undefined}
                >
                  {s}
                </li>
              ))}
            </ul>
          )}

          <div className="jm-expanded-body">
            <div className="jm-sections-stack">
              {(revStr || profStr || e.yearEnd) && (
                <section className="jm-ad-section">
                  <h3 className="jm-ad-section-title">
                    {l('Latest annual report', 'Senaste årsredovisning')}
                    {e.yearEnd ? ` (${e.yearEnd.slice(0, 4)})` : ''}
                  </h3>
                  <p className="jm-ad-p">
                    {[
                      e.employees != null &&
                        `${l('Employees', 'Anställda')}: ${num(e.employees)}`,
                      revStr && `${l('Revenue', 'Omsättning')}: ${revStr}`,
                      profStr && `${l('Profit', 'Resultat')}: ${profStr}`,
                    ]
                      .filter(Boolean)
                      .join(' · ')}
                  </p>
                </section>
              )}

              {e.signalPercent != null && (
                <section className="jm-ad-section">
                  <h3 className="jm-ad-section-title">
                    {l(
                      'Hiring signal (60 days)',
                      'Rekryteringssignal (60 dagar)',
                    )}
                  </h3>
                  <p className="jm-ad-p">
                    {e.signalPercent}%{' '}
                    {l(
                      'estimated likelihood of a new Data/IT ad.',
                      'bedömd sannolikhet för ny Data/IT-annons.',
                    )}
                    {e.signalReasons.length > 0
                      ? ` ${e.signalReasons.join(' · ')}`
                      : ''}
                  </p>
                </section>
              )}

              {e.recentContracts.length > 0 && (
                <section className="jm-ad-section">
                  <h3 className="jm-ad-section-title">
                    {l(
                      'Recent public contracts',
                      'Senaste offentliga kontrakt',
                    )}
                  </h3>
                  <ul className="jm-ad-list">
                    {e.recentContracts.slice(0, 4).map((a) => (
                      <li key={a.publication_number}>
                        {a.title ||
                          l('Public IT procurement', 'Offentlig upphandling')}
                        {a.buyer ? ` — ${a.buyer}` : ''} ({a.published})
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>
          </div>

          <footer className="jm-expanded-actions">
            <button
              type="button"
              className="btn"
              onClick={() => {
                onClose()
                onEmployer(e.orgId)
              }}
            >
              {l('Open full dossier →', 'Öppna full dossier →')}
            </button>
            <button
              type="button"
              className="btn-quiet"
              onClick={() => {
                onClose()
                onFilterEmployerAds(e.orgId)
              }}
            >
              {l('View open ads →', 'Visa öppna annonser →')}
            </button>
          </footer>
        </article>
      </div>
    )
  }

  return null
}
