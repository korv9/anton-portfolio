import { useEffect, useState } from 'react'
import { l } from '../../i18n'
import type { HtrDemoData, HtrFigure } from './types'

const FINNISH_LABELS: Record<string, [string, string]> = {
  given_cells: [
    'Digits right with given cells',
    'Rätt siffror med givna celler',
  ],
  auto_seg: [
    'Digits right with automatic segmentation',
    'Rätt siffror med automatisk segmentering',
  ],
  right_person_var: [
    'Right digits, person and variable',
    'Rätt siffror, person och variabel',
  ],
}

const DARE_LABELS: Record<string, [string, string]> = {
  plain: ['Unconstrained decoding', 'Fri avkodning'],
  calendar_guided: ['Calendar-guided decoding', 'Kalenderstyrd avkodning'],
}

export default function ResearchResults({ data }: { data: HtrDemoData }) {
  const [openFig, setOpenFig] = useState<HtrFigure | null>(null)

  useEffect(() => {
    if (!openFig) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpenFig(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [openFig])

  return (
    <section
      className="htr-section"
      id="htr-evaluation"
      aria-labelledby="htr-eval-heading"
    >
      <p className="htr-eyebrow">06</p>
      <h2 id="htr-eval-heading" className="htr-h2">
        {l('Evaluation & figures', 'Utvärdering & exempelbilder')}
      </h2>
      <p className="htr-lead">
        {l(
          'Published benchmark results across Finnish migration records (n = 4,063) and Swedish DARE dates (n = 1,775).',
          'Publicerade mätningar på finska migrationsregister (n = 4 063) och svenska DARE-datum (n = 1 775).',
        )}
      </p>

      <div className="htr-eval-grid">
        <div>
          <p className="htr-eyebrow">
            {l('Finnish migration records', 'Finska migrationsregister')}
          </p>
          <div className="htr-bars">
            {data.evaluation.finnish_cascade.map((item, idx) => (
              <div key={item.key} className="htr-bar-row">
                <div className="htr-bar-head">
                  <span>{l(...FINNISH_LABELS[item.key])}</span>
                  <span className="htr-mono">{item.pct.toFixed(1)}%</span>
                </div>
                <div className="htr-bar-track">
                  <div
                    className={`htr-bar-fill${
                      idx === 1
                        ? ' htr-bar-fill-amber'
                        : idx === 2
                          ? ' htr-bar-fill-rose'
                          : ''
                    }`}
                    style={{ width: `${item.pct}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>

        <div>
          <p className="htr-eyebrow">
            {l('Swedish DARE dates', 'Svenska DARE-datum')}
          </p>
          <div className="htr-bars">
            {data.evaluation.swedish_dare.map((item) => (
              <div key={item.key} className="htr-bar-row">
                <div className="htr-bar-head">
                  <span>{l(...DARE_LABELS[item.key])}</span>
                  <span className="htr-mono">{item.pct.toFixed(1)}%</span>
                </div>
                <div className="htr-bar-track">
                  <div
                    className="htr-bar-fill"
                    style={{ width: `${item.pct}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      <div className="htr-figures">
        {data.figures.map((fig) => (
          <button
            key={fig.file}
            type="button"
            className="htr-figure-btn"
            onClick={() => setOpenFig(fig)}
          >
            <img
              src={fig.src}
              alt={l(fig.title_en, fig.title_sv)}
              loading="lazy"
            />
            <span className="htr-figure-title">
              {l(fig.title_en, fig.title_sv)}
            </span>
            <span className="htr-caption" style={{ marginTop: 0 }}>
              {fig.license}
            </span>
          </button>
        ))}
      </div>

      {openFig && (
        <div
          className="htr-lightbox"
          role="dialog"
          aria-modal="true"
          aria-label={l(openFig.title_en, openFig.title_sv)}
          onClick={() => setOpenFig(null)}
        >
          <div
            className="htr-lightbox-inner"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="htr-lightbox-head">
              <strong>{l(openFig.title_en, openFig.title_sv)}</strong>
              <button
                type="button"
                className="htr-tab"
                onClick={() => setOpenFig(null)}
              >
                {l('Close', 'Stäng')}
              </button>
            </div>
            <img
              src={openFig.src}
              alt={l(openFig.title_en, openFig.title_sv)}
            />
            <p className="htr-caption" style={{ marginTop: 0 }}>
              {openFig.credit}
            </p>
          </div>
        </div>
      )}

      <footer className="htr-footer">
        <span>{data.credit.rotemansarkivet}</span>
        <span>{data.credit.dare}</span>
        <span>
          {data.credit.disclaimer} · {data.credit.license} · htr-tables{' '}
          {data.library_version} ({data.library_commit})
        </span>
      </footer>
    </section>
  )
}
