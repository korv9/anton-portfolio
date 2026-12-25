import { useEffect, useState } from 'react'
import { l } from '../../i18n'
import DocumentViewer from './DocumentViewer'
import HandwritingGallery from './HandwritingGallery'
import PipelineExplorer from './PipelineExplorer'
import TraceabilityViewer from './TraceabilityViewer'
import ResearchResults from './ResearchResults'
import type { HtrDemoData } from './types'
import './htr-tables.css'

const DEMO_URL = '/projects/htr-tables/data/demo.json'
const REPO_URL = 'https://github.com/korv9/htr-tables'

export default function HtrTablesPage() {
  const [data, setData] = useState<HtrDemoData | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetch(DEMO_URL)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`)
        return res.json() as Promise<HtrDemoData>
      })
      .then((payload) => {
        if (!cancelled) setData(payload)
      })
      .catch((err: unknown) => {
        if (!cancelled)
          setError(err instanceof Error ? err.message : 'Failed to load demo')
      })
    return () => {
      cancelled = true
    }
  }, [])

  return (
    <article className="htr-page" id="htr-tables">
      <div className="htr-wrap">
        <section className="htr-hero" aria-labelledby="htr-title">
          <div className="htr-hero-top">
            <div>
              <p className="htr-eyebrow">
                Python · OpenCV · HTRflow · Arrow · Parquet
              </p>
              <h1 id="htr-title" className="htr-h1">
                HTR Tables
              </h1>
              <p className="htr-lead">
                {l(
                  'From historical handwriting to traceable, structured data.',
                  'Från historisk handskrift till spårbar, strukturerad data.',
                )}
              </p>
            </div>

            <div className="htr-hero-actions">
              <a
                className="htr-link-primary"
                href="#htr-tables"
                onClick={(e) => {
                  e.preventDefault()
                  document
                    .getElementById('htr-document')
                    ?.scrollIntoView({ behavior: 'smooth' })
                }}
              >
                {l('Explore folio', 'Utforska dokumentet')}{' '}
                <span aria-hidden="true">↓</span>
              </a>
              <a
                className="htr-link-quiet"
                href={REPO_URL}
                target="_blank"
                rel="noreferrer"
              >
                GitHub <span aria-hidden="true">↗</span>
              </a>
            </div>
          </div>

          {data && (
            <figure className="htr-hero-frame">
              <img
                src={data.image.src}
                alt={l(
                  'Rotemansarkivet ledger 07393 folio 7',
                  'Rotemansarkivet liggare 07393 folio 7',
                )}
              />
              <figcaption className="htr-caption">
                {data.credit.rotemansarkivet}
              </figcaption>
            </figure>
          )}
        </section>

        {error && (
          <p className="htr-lead" role="alert">
            {l('Could not load demo data:', 'Kunde inte ladda demodata:')}{' '}
            {error}
          </p>
        )}

        {!data && !error && (
          <p className="htr-lead" role="status">
            {l('Loading archival folio…', 'Laddar arkivsida…')}
          </p>
        )}

        {data && (
          <>
            <DocumentViewer data={data} />
            <HandwritingGallery data={data} />
            <PipelineExplorer data={data} />
            <TraceabilityViewer data={data} />
            <ResearchResults data={data} />
          </>
        )}
      </div>
    </article>
  )
}
