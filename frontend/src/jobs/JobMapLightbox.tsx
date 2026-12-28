/**
 * Contextual advertisement preview rendered inside the shared EntityPreview dialog.
 * Displays role title, employer, location, experience level, tech stack, structured description
 * sections, and primary/secondary actions (Apply, Save, Open full details).
 */
import { useMemo } from 'react'
import { l } from '../i18n'
import { parseAdSections } from './adSections'
import { https, type Mine, type Row } from './data'
import EntityPreview from './EntityPreview'
import { expLabel, expTone } from './labels'
import { useAdText } from './useJobData'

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
  const apply = https(ad.application_url) ?? https(ad.source_url)
  const skills = row.features ?? []
  const saved = mine === 'saved'
  const sections = useMemo(() => (text ? parseAdSections(text) : []), [text])
  const orgNum = ad.organisation_number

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
            {place ? ` · ${place}` : ''}
          </p>
          <p className="ep-meta" data-exp={tone}>
            {expLabel(facts)}
          </p>
        </>
      }
      skills={
        skills.length > 0 ? (
          <ul className="ep-skill-list">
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
        ) : undefined
      }
      actions={
        <>
          {apply && (
            <a className="btn" href={apply} target="_blank" rel="noreferrer">
              {l('Apply / Original ad ↗', 'Ansök / Originalannons ↗')}
            </a>
          )}
          <button
            type="button"
            className="btn-quiet"
            onClick={() => onOpenInList(ad.id)}
          >
            {l('Open full ad →', 'Öppna hela annonsen →')}
          </button>
          <button
            type="button"
            className="btn-quiet"
            aria-pressed={saved}
            onClick={() => onMark(ad.id, saved ? undefined : 'saved')}
          >
            {saved ? l('Saved', 'Sparad') : l('Save', 'Spara')}
          </button>
          <a
            className="btn-text"
            href={'#platform?view=inspect&id=' + encodeURIComponent(ad.id)}
          >
            {l('Inspect in Data Platform →', 'Granska i Data Platform →')}
          </a>
        </>
      }
    >
      {row.external ? (
        <p className="ep-text">
          {row.brief ||
            l(
              'External listing — open the original link to read the full description.',
              'Extern annons — öppna originallänken för att läsa hela beskrivningen.',
            )}
        </p>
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
    </EntityPreview>
  )
}
