/**
 * Minimalist centered popup for the interactive Map space: displays role title, company, clean
 * metadata line, monochrome tech stack, and structured vertical sections (Description,
 * Responsibilities, Requirements, Nice to have, Offer & practical).
 */
import { useEffect, useMemo } from 'react'
import { l } from '../i18n'
import { parseAdSections } from './adSections'
import { https, type Mine, type Row } from './data'
import { expLabel, expTone } from './labels'
import { useAdText } from './useJobData'

type Props = {
  row: Row
  chosenSet: Set<string>
  onClose: () => void
  onOpenInList: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
}

export default function JobMapLightbox({
  row,
  chosenSet,
  onClose,
  onOpenInList,
  onMark,
}: Props) {
  const { ad, facts, mine } = row
  const { text, loading } = useAdText(ad.id, !row.external)
  const tone = expTone(facts)
  const place = ad.municipality ?? ad.region ?? ''
  const apply = https(ad.application_url) ?? https(ad.source_url)
  const skills = row.features ?? []
  const saved = mine === 'saved'
  const sections = useMemo(() => (text ? parseAdSections(text) : []), [text])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <div
      className="jm-popup-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label={ad.headline}
      onPointerDown={(e) => e.stopPropagation()}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose()
      }}
    >
      <article className="jm-expanded-card" data-exp={tone}>
        <header className="jm-expanded-head">
          <div className="jm-expanded-titles">
            <h2 className="jm-expanded-title">{ad.headline}</h2>
            <p className="jm-expanded-company">{ad.employer}</p>
            {place && <p className="jm-expanded-place">{place}</p>}
            <p className="jm-expanded-seniority" data-exp={tone}>
              {expLabel(facts)}
            </p>
          </div>
          <button
            type="button"
            className="jm-expanded-close"
            aria-label={l('Close ad', 'Stäng annons')}
            onClick={onClose}
          >
            ×
          </button>
        </header>

        {skills.length > 0 && (
          <ul className="jm-expanded-techs">
            {skills.slice(0, 14).map((s) => (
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
          {row.external ? (
            <p className="jm-ad-p">
              {row.brief ||
                l(
                  'External listing — open the original link to read the full description.',
                  'Extern annons — öppna originallänken för att läsa hela beskrivningen.',
                )}
            </p>
          ) : loading ? (
            <p className="jm-expanded-muted">
              {l('Loading description…', 'Laddar beskrivning…')}
            </p>
          ) : sections.length > 0 ? (
            <div className="jm-sections-stack">
              {sections.map((sec) => (
                <section
                  key={sec.key}
                  className="jm-ad-section"
                  data-sec={sec.key}
                >
                  <h3 className="jm-ad-section-title">{sec.title}</h3>
                  {sec.blocks.map((b, bi) =>
                    b.kind === 'ul' ? (
                      <ul key={bi} className="jm-ad-list">
                        {b.items.map((item, ii) => (
                          <li key={ii}>{item}</li>
                        ))}
                      </ul>
                    ) : (
                      <p key={bi} className="jm-ad-p">
                        {b.text}
                      </p>
                    ),
                  )}
                </section>
              ))}
            </div>
          ) : (
            <p className="jm-expanded-muted">
              {l(
                'Full description is available on the original ad.',
                'Hela beskrivningen finns på originalannonsen.',
              )}
            </p>
          )}
        </div>

        <footer className="jm-expanded-actions">
          <a
            className="btn-quiet"
            href={'#platform?view=inspect&id=' + encodeURIComponent(ad.id)}
          >
            {l('How was this job processed?', 'Hur behandlades annonsen?')}
          </a>
          {apply && (
            <a className="btn" href={apply} target="_blank" rel="noreferrer">
              {l('Apply / Original ad ↗', 'Ansök / Originalannons ↗')}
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
            onClick={() => onOpenInList(ad.id)}
          >
            {l('Open in List →', 'Öppna i listan →')}
          </button>
        </footer>
      </article>
    </div>
  )
}
