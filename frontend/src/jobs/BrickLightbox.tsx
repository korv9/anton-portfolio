/**
 * Contextual previews for Employers and Public Contracts built on the shared EntityPreview dialog.
 * - EmployerPreview: compact preview powered by lightweight EmployerIndexItem + already-loaded ads.
 * - ContractPreview: compact preview with multi-supplier awareness and explicit vs inferred separation.
 * - BrickLightbox (default): adapter for JobMap BrickItem (contracts/employers on Map).
 */
import { l } from '../i18n'
import { https, type Row } from './data'
import EntityPreview from './EntityPreview'
import { num } from './labels'
import type { BrickItem } from './mapBricks'
import type { EmployerIndexItem } from './employerMatch'
import type { Award, ExpTone, Organisation } from './model'
import { roleName } from './roles'

function formatMoney(
  value: number | null | undefined,
  currency: string | null | undefined,
): string | null {
  if (value == null || value <= 0) return null
  const cur = currency || 'SEK'
  if (value >= 1_000_000_000)
    return `${(value / 1_000_000_000).toFixed(1)}B ${cur}`
  if (value >= 1_000_000) return `${(value / 1_000_000).toFixed(1)}M ${cur}`
  return `${num(Math.round(value))} ${cur}`
}

function modelLabel(model: string | null | undefined): string | null {
  switch (model) {
    case 'product_or_direct':
    case 'direct':
      return l('Direct employer', 'Direkt arbetsgivare')
    case 'consulting':
      return l('IT consultancy', 'IT-konsultbolag')
    case 'staffing_recruitment':
    case 'staffing':
      return l('Staffing & recruitment', 'Bemanning & rekrytering')
    case 'public_sector':
    case 'public':
      return l('Public sector', 'Offentlig sektor')
    default:
      return null
  }
}

function formatAwardPlace(award: Award): string | null {
  if (!award.place || award.place.scope === 'unknown') return null
  if (award.place.scope === 'national')
    return l('Nationwide (Sweden)', 'Riksomfattande (Sverige)')
  if (award.place.scope === 'eea') return l('EEA', 'EES')
  return award.place.counties.length > 0
    ? award.place.counties.join(', ')
    : null
}

export type EmployerPreviewProps = {
  employer: EmployerIndexItem
  openRows: Row[]
  chosenSet?: Set<string>
  onClose: () => void
  onOpenProfile: (orgNumber: string) => void
  onOpenAd?: (adId: string) => void
  onFilterEmployerAds?: (orgNumber: string) => void
}

export function EmployerPreview({
  employer,
  openRows,
  chosenSet,
  onClose,
  onOpenProfile,
  onOpenAd,
  onFilterEmployerAds,
}: EmployerPreviewProps) {
  const openCount = Math.max(employer.open, openRows.length)
  const tone: ExpTone = openCount > 0 ? 'junior' : 'none'
  const typeOrIndustry =
    modelLabel(employer.business_model) ?? employer.industry
  const location = employer.city ?? employer.region
  const subtitle = [typeOrIndustry, location].filter(Boolean).join(' · ')
  const cleanName = employer.name.replace(/\s+/g, ' ').trim()

  const ads12m = employer.ads_12m ?? 0
  const grad12m = employer.grad_12m ?? 0
  const junior12m = employer.junior_12m ?? 0
  const ted12m = employer.ted_12m ?? 0

  const hiringLines: string[] = []
  if (openCount > 0) {
    hiringLines.push(
      openCount === 1
        ? l('1 open position', '1 öppen tjänst')
        : l(
            `${num(openCount)} open positions`,
            `${num(openCount)} öppna tjänster`,
          ),
    )
  } else if (ads12m > 0) {
    hiringLines.push(
      l(
        `No current vacancies · ${num(ads12m)} ads in the past 12 months`,
        `Inga öppna tjänster just nu · ${num(ads12m)} annonser senaste 12 mån`,
      ),
    )
  } else {
    hiringLines.push(l('No current vacancies', 'Inga öppna tjänster just nu'))
  }

  if (grad12m > 0) {
    hiringLines.push(
      grad12m === 1
        ? l(
            '1 graduate ad in the past 12 months',
            '1 nyexaminerad-annons senaste 12 mån',
          )
        : l(
            `${num(grad12m)} graduate ads in the past 12 months`,
            `${num(grad12m)} nyexaminerad-annonser senaste 12 mån`,
          ),
    )
  } else if (junior12m > 0) {
    hiringLines.push(
      l(
        `${num(junior12m)} junior ads in the past 12 months`,
        `${num(junior12m)} juniorannonser senaste 12 mån`,
      ),
    )
  }

  if (ted12m > 0) {
    hiringLines.push(
      ted12m === 1
        ? l('1 recent public contract', '1 nytt offentligt kontrakt')
        : l(
            `${num(ted12m)} recent public contracts`,
            `${num(ted12m)} nya offentliga kontrakt`,
          ),
    )
  }

  const topSkills = (employer.top_skills ?? []).slice(0, 6)
  const topRoles = employer.top_roles ?? []
  const sampleAds = openRows.slice(0, 4)

  return (
    <EntityPreview
      open
      ariaLabel={cleanName}
      tone={tone}
      closeLabel={l(
        'Close employer preview',
        'Stäng förhandsvisning av arbetsgivare',
      )}
      onClose={onClose}
      header={
        <>
          <h2 className="ep-title">{cleanName}</h2>
          {subtitle && <p className="ep-sub">{subtitle}</p>}
          <p className="ep-meta" data-exp={tone}>
            {hiringLines.join(' · ')}
          </p>
        </>
      }
      skills={
        topSkills.length > 0 ? (
          <ul className="ep-skill-list">
            {topSkills.map((s: string) => (
              <li
                key={s}
                className="ep-skill"
                data-chosen={chosenSet?.has(s) || undefined}
              >
                {s}
              </li>
            ))}
          </ul>
        ) : undefined
      }
      actions={
        <>
          <button
            type="button"
            className="btn"
            onClick={() => {
              onClose()
              onOpenProfile(employer.org)
            }}
          >
            {l('View employer profile →', 'Visa arbetsgivarprofil →')}
          </button>
          {openCount > 0 && onFilterEmployerAds && (
            <button
              type="button"
              className="btn-quiet"
              onClick={() => {
                onClose()
                onFilterEmployerAds(employer.org)
              }}
            >
              {l(
                `All ${num(openCount)} open jobs →`,
                `Alla ${num(openCount)} öppna jobb →`,
              )}
            </button>
          )}
        </>
      }
    >
      {sampleAds.length > 0 ? (
        <section className="ep-section">
          <h3 className="ep-section-title">
            {l('Open positions', 'Öppna tjänster')}
          </h3>
          <ul className="ep-row-list">
            {sampleAds.map((r) => {
              const adPlace = r.ad.municipality ?? r.ad.region ?? ''
              return (
                <li key={r.ad.id} className="ep-row-item">
                  <button
                    type="button"
                    className="ep-row-btn"
                    onClick={() => {
                      onClose()
                      onOpenAd?.(r.ad.id)
                    }}
                  >
                    <span className="ep-row-primary">{r.ad.headline}</span>
                    {adPlace && (
                      <span className="ep-row-secondary">{adPlace}</span>
                    )}
                  </button>
                </li>
              )
            })}
          </ul>
        </section>
      ) : (
        topRoles.length > 0 && (
          <section className="ep-section">
            <h3 className="ep-section-title">
              {l('Previously advertised areas', 'Tidigare annonserade områden')}
            </h3>
            <p className="ep-text">
              {topRoles
                .slice(0, 4)
                .map((r: string) => roleName(r))
                .join(' · ')}
            </p>
          </section>
        )
      )}
    </EntityPreview>
  )
}

export type ContractSupplierSummary = {
  orgId: string
  name: string
  openAds: number
}

export type ContractPreviewProps = {
  award: Award
  primaryOrgId: string
  primaryOrg?: Organisation
  suppliers: ContractSupplierSummary[]
  chosenSet?: Set<string>
  onClose: () => void
  onOpenDetails: (itemId: string) => void
  onOpenEmployer: (orgNumber: string) => void
}

export function ContractPreview({
  award,
  primaryOrgId,
  primaryOrg,
  suppliers,
  chosenSet,
  onClose,
  onOpenDetails,
  onOpenEmployer,
}: ContractPreviewProps) {
  const title =
    award.title?.trim() ||
    l('Public IT procurement', 'Offentlig IT-upphandling')
  const isSingle =
    award.intensity === 'high' ||
    (award.kind !== 'framework' && (award.winners ?? 1) === 1)
  const tone: ExpTone = isSingle ? 'junior' : 'mid'
  const placeStr = formatAwardPlace(award)
  const valStr = formatMoney(award.value, award.currency)
  const dateStr = award.signed ?? award.decided ?? award.published
  const buyerMeta = [award.buyer, placeStr, dateStr].filter(Boolean).join(' · ')

  const kindLabel = isSingle
    ? l('Single-winner contract', 'Direktkontrakt (ensam vinnare)')
    : award.kind === 'framework' || award.framework
      ? l('Framework agreement', 'Ramavtal')
      : l('Contract award', 'Kontraktstilldelning')
  const totalWinners = Math.max(award.winners ?? 0, suppliers.length)
  const metaLine = [
    kindLabel,
    totalWinners > 1
      ? l(`${totalWinners} suppliers`, `${totalWinners} leverantörer`)
      : null,
    valStr,
  ]
    .filter(Boolean)
    .join(' · ')

  const explicitSkills = (award.skills ?? []).map((s) => s.skill).slice(0, 8)
  const workAreas = [
    ...new Set((award.roles ?? []).map(([roleKey]) => roleName(roleKey))),
  ].slice(0, 4)

  const tedUrl = https(
    award.url ??
      `https://ted.europa.eu/en/notice/-/detail/${encodeURIComponent(award.publication_number)}`,
  )
  const detailItemId = `contract::${award.publication_number}::${primaryOrgId}`
  const displaySuppliers =
    suppliers.length > 0
      ? suppliers
      : primaryOrg
        ? [
            {
              orgId: primaryOrgId,
              name: primaryOrg.name,
              openAds:
                primaryOrg.open.ads + (primaryOrg.open.career_board ?? 0),
            },
          ]
        : []

  return (
    <EntityPreview
      open
      ariaLabel={title}
      tone={tone}
      closeLabel={l(
        'Close contract preview',
        'Stäng förhandsvisning av kontrakt',
      )}
      onClose={onClose}
      header={
        <>
          <h2 className="ep-title">{title}</h2>
          {buyerMeta && <p className="ep-sub">{buyerMeta}</p>}
          <p className="ep-meta" data-exp={tone}>
            {metaLine}
          </p>
        </>
      }
      skills={
        explicitSkills.length > 0 ? (
          <ul className="ep-skill-list">
            {explicitSkills.map((s) => (
              <li
                key={s}
                className="ep-skill"
                data-chosen={chosenSet?.has(s) || undefined}
              >
                {s}
              </li>
            ))}
          </ul>
        ) : undefined
      }
      actions={
        <>
          <button
            type="button"
            className="btn"
            onClick={() => {
              onClose()
              onOpenDetails(detailItemId)
            }}
          >
            {l('View contract details →', 'Visa kontraktsdetaljer →')}
          </button>
          <button
            type="button"
            className="btn-quiet"
            onClick={() => onOpenEmployer(primaryOrgId)}
          >
            {l('View employer →', 'Visa arbetsgivare →')}
          </button>
          {tedUrl && (
            <a
              className="btn-text"
              href={tedUrl}
              target="_blank"
              rel="noreferrer"
            >
              {l('Original notice ↗', 'Originalannons ↗')}
            </a>
          )}
        </>
      }
    >
      {displaySuppliers.length > 0 && (
        <section className="ep-section">
          <h3 className="ep-section-title">
            {totalWinners > 1
              ? l(
                  `Awarded suppliers (${totalWinners})`,
                  `Tilldelade leverantörer (${totalWinners})`,
                )
              : l('Supplier', 'Leverantör')}
          </h3>
          <ul className="ep-row-list">
            {displaySuppliers.slice(0, 5).map((sup) => (
              <li key={sup.orgId} className="ep-row-item">
                <button
                  type="button"
                  className="ep-row-btn"
                  onClick={() => onOpenEmployer(sup.orgId)}
                >
                  <span className="ep-row-primary">{sup.name}</span>
                  {sup.openAds > 0 && (
                    <span className="ep-row-secondary">
                      {sup.openAds}{' '}
                      {sup.openAds === 1
                        ? l('open job', 'öppet jobb')
                        : l('open jobs', 'öppna jobb')}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
          {totalWinners > displaySuppliers.slice(0, 5).length && (
            <p className="ep-meta">
              {l(
                `+${totalWinners - displaySuppliers.slice(0, 5).length} more suppliers in this contract`,
                `+${totalWinners - displaySuppliers.slice(0, 5).length} fler leverantörer i detta kontrakt`,
              )}
            </p>
          )}
        </section>
      )}

      {workAreas.length > 0 && (
        <section className="ep-section">
          <h3 className="ep-section-title">
            {l('Relevant work areas', 'Relevanta arbetsområden')}
          </h3>
          <p className="ep-text">{workAreas.join(' · ')}</p>
        </section>
      )}
    </EntityPreview>
  )
}

type LightboxProps = {
  item: BrickItem
  chosenSet: Set<string>
  onClose: () => void
  onEmployer: (orgNumber: string) => void
  onFilterEmployerAds: (orgNumber: string) => void
  onOpenContractDetails?: (itemId: string) => void
}

export default function BrickLightbox({
  item,
  chosenSet,
  onClose,
  onEmployer,
  onFilterEmployerAds,
  onOpenContractDetails,
}: LightboxProps) {
  if (item.kind === 'contract' && item.contract) {
    const { orgId, org, award } = item.contract
    return (
      <ContractPreview
        award={award}
        primaryOrgId={orgId}
        primaryOrg={org}
        suppliers={[
          {
            orgId,
            name: org.name,
            openAds: org.open.ads + (org.open.career_board ?? 0),
          },
        ]}
        chosenSet={chosenSet}
        onClose={onClose}
        onOpenDetails={(itemId) => {
          if (onOpenContractDetails) {
            onOpenContractDetails(itemId)
          } else {
            onEmployer(orgId)
          }
        }}
        onOpenEmployer={(id) => {
          onClose()
          onEmployer(id)
        }}
      />
    )
  }

  if (item.kind === 'employer' && item.employer) {
    const e = item.employer
    const tone: ExpTone = e.openAds > 0 ? 'junior' : 'none'
    const subtitle = [e.industryLabel, e.city].filter(Boolean).join(' · ')
    const meta = [
      e.openAds > 0
        ? e.openAds === 1
          ? l('1 open position', '1 öppen tjänst')
          : l(
              `${num(e.openAds)} open positions`,
              `${num(e.openAds)} öppna tjänster`,
            )
        : l('No current vacancies', 'Inga öppna tjänster just nu'),
      e.employees != null
        ? `${num(e.employees)} ${l('employees', 'anställda')}`
        : null,
      e.recentContracts.length > 0
        ? `${e.recentContracts.length} ${l('public contracts', 'offentliga kontrakt')}`
        : null,
    ]
      .filter(Boolean)
      .join(' · ')

    return (
      <EntityPreview
        open
        ariaLabel={e.name}
        tone={tone}
        closeLabel={l('Close employer', 'Stäng arbetsgivare')}
        onClose={onClose}
        header={
          <>
            <h2 className="ep-title">{e.name}</h2>
            {subtitle && <p className="ep-sub">{subtitle}</p>}
            <p className="ep-meta" data-exp={tone}>
              {meta}
            </p>
          </>
        }
        skills={
          e.topSkills.length > 0 ? (
            <ul className="ep-skill-list">
              {e.topSkills.slice(0, 8).map((s) => (
                <li
                  key={s}
                  className="ep-skill"
                  data-chosen={chosenSet.has(s) || undefined}
                >
                  {s}
                </li>
              ))}
            </ul>
          ) : undefined
        }
        actions={
          <>
            <button
              type="button"
              className="btn"
              onClick={() => {
                onClose()
                onEmployer(e.orgId)
              }}
            >
              {l('View employer profile →', 'Visa arbetsgivarprofil →')}
            </button>
            {e.openAds > 0 && (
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
            )}
          </>
        }
      >
        {e.recentContracts.length > 0 ? (
          <section className="ep-section">
            <h3 className="ep-section-title">
              {l('Recent public contracts', 'Senaste offentliga kontrakt')}
            </h3>
            <ul className="ep-row-list">
              {e.recentContracts.slice(0, 4).map((a) => (
                <li key={a.publication_number} className="ep-row-item">
                  <div className="ep-row-btn" style={{ cursor: 'default' }}>
                    <span className="ep-row-primary">
                      {a.title ||
                        l('Public IT procurement', 'Offentlig upphandling')}
                    </span>
                    <span className="ep-row-secondary">{a.published}</span>
                  </div>
                </li>
              ))}
            </ul>
          </section>
        ) : (
          <p className="ep-text">
            {l(
              'Open the employer profile to explore hiring history, contracts and financial statements.',
              'Öppna arbetsgivarprofilen för att se annonseringshistorik, kontrakt och nyckeltal.',
            )}
          </p>
        )}
      </EntityPreview>
    )
  }

  return null
}
