/**
 * Contextual advertisement preview rendered inside the shared EntityPreview dialog.
 * Follows the exact ad-first hierarchy:
 *   1. Job title
 *   2. Employer name (clickable)
 *   3. Location, experience and work arrangement in one compact line
 *   4. Application deadline
 *   5. Actual original advertisement description (or excerpt + direct link)
 *   6. Compact actions (Apply, Save, Mark as applied, Open full ad)
 *   7. Extracted technologies & processing link collapsed below the description.
 */
import { useMemo } from 'react'
import { l } from '../i18n'
import { parseAdSections } from './adSections'
import { https, workModeOf, type Mine, type Row, type WorkMode } from './data'
import EntityPreview from './EntityPreview'
import { day, expLabel, expTone } from './labels'
import { useAdText } from './useJobData'

const WORK_MODE_LABEL: Record<WorkMode, [string, string]> = {
  remote: ['Remote', 'Distans'],
  hybrid: ['Hybrid', 'Hybrid'],
  onsite: ['On-site', 'På plats'],
}

type Props = {
  row: Row
  chosenSet: Set<string>
  onClose: () => void
  onOpenInList: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onEmployer?: (orgNumber: string) => void
}

export default function JobMapLightbox({
  row,
  chosenSet,
  onClose,
  onOpenInList,
  onMark,
  onEmployer,
}: Props) {
  const { ad, facts, mine } = row
  const { text, loading } = useAdText(ad.id, !row.external)
  const tone = expTone(facts)
  const place = ad.municipality ?? ad.region ?? ''
  const exp = expLabel(facts)
  const workMode = row.work_mode ?? workModeOf(facts, ad.workplace_model)
  const apply = https(ad.application_url) ?? https(ad.source_url)
  const skills = row.features ?? []
  const saved = mine === 'saved'
  const applied = mine === 'applied'
  const sections = useMemo(() => (text ? parseAdSections(text) : []), [text])
  const orgNum = ad.organisation_number

  const metaLine = [place, exp, workMode ? l(...WORK_MODE_LABEL[workMode]) : '']
    .filter(Boolean)
    .join(' · ')

  const deadline = ad.application_deadline
    ? `${l('Apply by', 'Sök senast')} ${day(ad.application_deadline)}`
    : null

  return (
    <EntityPreview
      open
      ariaLabel={ad.headline}
      tone={tone}
      closeLabel={l('Close ad', 'Stäng annons')}
      onClose={onClose}
      header={
        <>
          <h2 className="ep-title">{ad.headline}</h2>
          <p className="ep-sub">
            {orgNum && onEmployer ? (
              <button
                type="button"
                className="btn-text"
                style={{ minHeight: 'auto', padding: 0, color: 'inherit' }}
                onClick={() => onEmployer(orgNum)}
              >
                {ad.employer}
              </button>
            ) : (
              ad.employer
            )}
          </p>
          {metaLine && (
            <p className="ep-meta" data-exp={tone}>
              {metaLine}
            </p>
          )}
          {deadline && <p className="ep-meta">{deadline}</p>}
        </>
      }
      actions={
        <>
          {apply && (
            <a className="btn" href={apply} target="_blank" rel="noreferrer">
              {l('Apply', 'Ansök')} ↗
            </a>
          )}
          <button
            type="button"
            className="btn-quiet"
            aria-pressed={saved}
            onClick={() => onMark(ad.id, saved ? undefined : 'saved')}
          >
            {saved ? l('Saved', 'Sparad') : l('Save', 'Spara')}
          </button>
          <button
            type="button"
            className="btn-quiet"
            aria-pressed={applied}
            onClick={() => onMark(ad.id, applied ? undefined : 'applied')}
          >
            {applied
              ? l('Applied', 'Sökt')
              : l('Mark as applied', 'Markera som sökt')}
          </button>
          <button
            type="button"
            className="btn-text"
            onClick={() => onOpenInList(ad.id)}
          >
            {l('Open full ad', 'Öppna hela annonsen')}
          </button>
        </>
      }
    >
      {row.external ? (
        <div className="ep-section">
          {row.brief && <p className="ep-text">{row.brief}</p>}
          {apply && (
            <p className="ep-text">
              <a href={apply} target="_blank" rel="noreferrer">
                {l('Read original advertisement', 'Läs originalannonsen')} ↗
              </a>
            </p>
          )}
        </div>
      ) : loading ? (
        <p className="ep-meta">
          {l('Loading description…', 'Laddar beskrivning…')}
        </p>
      ) : sections.length > 0 ? (
        <div className="jm-sections-stack">
          {sections.map((sec) => (
            <section key={sec.key} className="ep-section" data-sec={sec.key}>
              <h3 className="ep-section-title">{sec.title}</h3>
              {sec.blocks.map((b, bi) =>
                b.kind === 'ul' ? (
                  <ul key={bi} className="jm-ad-list">
                    {b.items.map((item, ii) => (
                      <li key={ii}>{item}</li>
                    ))}
                  </ul>
                ) : (
                  <p key={bi} className="ep-text">
                    {b.text}
                  </p>
                ),
              )}
            </section>
          ))}
        </div>
      ) : (
        <p className="ep-meta">
          {l(
            'Full description is available on the original ad.',
            'Hela beskrivningen finns på originalannonsen.',
          )}
        </p>
      )}

      {(skills.length > 0 || ad.id) && (
        <details className="ja-details-fold">
          <summary>
            {l(
              'Technologies & processing details',
              'Tekniker & bearbetningsdetaljer',
            )}
          </summary>
          {skills.length > 0 && (
            <ul className="ep-skill-list" style={{ marginBottom: '10px' }}>
              {skills.slice(0, 14).map((s) => (
                <li
                  key={s}
                  className="ep-skill"
                  data-chosen={chosenSet.has(s) || undefined}
                >
                  {s}
                </li>
              ))}
            </ul>
          )}
          <a
            className="btn-text"
            href={'#platform?view=inspect&id=' + encodeURIComponent(ad.id)}
          >
            {l('How was this job processed?', 'Hur behandlades annonsen?')}
          </a>
        </details>
      )}
    </EntityPreview>
  )
}
