import { useEffect, useMemo, useRef, useState } from 'react'
import { l } from '../i18n'
import { base, useFile } from './model'

export type EmbeddingArtifact = {
  schema_version: number
  model_id: string
  projection: string
  generated_at: string
  n_jobs: number
  families: string[]
  roles: string[]
  methods: string[]
  levels: string[]
  sources: string[]
  /** Compact tuple per canonical job: [id, x, y, famIdx, roleIdx, methodIdx, levelIdx, srcIdx, hdbCluster, kmCluster, title, employer, location, neighbors[[idx, sim], ...]] */
  jobs: [
    string,
    number,
    number,
    number,
    number,
    number,
    number,
    number,
    number,
    number,
    string,
    string,
    string,
    [number, number][],
  ][]
  metrics?: {
    e5_macro_f1_full?: number
    e5_macro_f1_body?: number
    tfidf_macro_f1_full?: number
    umap_n_neighbors?: number
    kmeans_k16_purity?: number
    hdbscan_noise_pct?: number
  }
}

type ColorMode = 'family' | 'cluster' | 'level' | 'status'

const FAMILY_COLORS: Record<string, string> = {
  software_engineering: '#4f86c6',
  data_analytics: '#2da89a',
  ai_ml: '#62b56e',
  cloud_devops: '#d4a843',
  it_operations_support: '#d65a5a',
  it_management_design: '#9b72cf',
  security: '#d97736',
  qa_testing: '#e082a9',
  unknown: '#8a8178',
}

const LEVEL_COLORS: Record<string, string> = {
  junior: '#62b56e',
  mid: '#d4a843',
  senior: '#d65a5a',
  unspecified: '#8a8178',
}

const CLUSTER_PALETTE = [
  '#4f86c6',
  '#2da89a',
  '#62b56e',
  '#d4a843',
  '#d97736',
  '#9b72cf',
  '#e082a9',
  '#d65a5a',
  '#63a375',
  '#7e9cd8',
  '#c98c5b',
  '#b5838d',
  '#56b4e9',
  '#cc79a7',
  '#e69f00',
  '#009e73',
]

function prettyLabel(key: string): string {
  return key
    .replace(/_/g, ' ')
    .replace(/\bai ml\b/i, 'AI / ML')
    .replace(/\bqa\b/i, 'QA')
    .replace(/\bit\b/i, 'IT')
    .replace(/\bbi\b/i, 'BI')
    .replace(/\bux\b/i, 'UX')
    .replace(/\b\w/g, (m) => m.toUpperCase())
}

function isValidArtifact(v: unknown): boolean {
  if (!v || typeof v !== 'object') return false
  const o = v as Partial<EmbeddingArtifact>
  return (
    o.schema_version === 1 &&
    typeof o.n_jobs === 'number' &&
    Array.isArray(o.jobs) &&
    Array.isArray(o.families) &&
    Array.isArray(o.roles) &&
    Array.isArray(o.methods) &&
    Array.isArray(o.levels) &&
    o.jobs.length > 0 &&
    o.jobs.every(
      (j) =>
        Array.isArray(j) &&
        j.length >= 14 &&
        typeof j[0] === 'string' &&
        Number.isFinite(j[1]) &&
        Number.isFinite(j[2]) &&
        Array.isArray(j[13]),
    )
  )
}

export function OccupationalIntelligence() {
  const artifactUrl =
    import.meta.env.VITE_DELIVERY_MODE === 'local'
      ? '/data/platform/occupation-embeddings.json'
      : base + 'occupation-embeddings.json'
  const artifact = useFile<EmbeddingArtifact>(artifactUrl, isValidArtifact)
  const [colorMode, setColorMode] = useState<ColorMode>('family')
  const [familyFilter, setFamilyFilter] = useState<string>('')
  const [onlyUnresolved, setOnlyUnresolved] = useState(false)
  const [search, setSearch] = useState('')
  const [selectedIdx, setSelectedIdx] = useState<number | null>(null)
  const [hoveredIdx, setHoveredIdx] = useState<number | null>(null)
  const [zoom, setZoom] = useState(1)
  const [pan, setPan] = useState({ x: 0, y: 0 })
  const [mobileControlsOpen, setMobileControlsOpen] = useState(false)

  const canvasRef = useRef<HTMLCanvasElement | null>(null)
  const dragRef = useRef<{
    active: boolean
    startX: number
    startY: number
    origX: number
    origY: number
    moved: boolean
  }>({ active: false, startX: 0, startY: 0, origX: 0, origY: 0, moved: false })

  const qLower = search.trim().toLowerCase()

  const visibleMask = useMemo(() => {
    if (!artifact) return []
    return artifact.jobs.map((j) => {
      const fam = artifact.families[j[3]] ?? 'unknown'
      if (onlyUnresolved && fam !== 'unknown') return false
      if (familyFilter && fam !== familyFilter) return false
      if (qLower) {
        const hay =
          `${j[10]} ${j[11]} ${j[12]} ${artifact.roles[j[4]] ?? ''}`.toLowerCase()
        if (!hay.includes(qLower)) return false
      }
      return true
    })
  }, [artifact, familyFilter, onlyUnresolved, qLower])

  const visibleCount = useMemo(
    () => visibleMask.reduce((acc, ok) => acc + (ok ? 1 : 0), 0),
    [visibleMask],
  )

  function pointColor(idx: number): string {
    if (!artifact) return '#8a8178'
    const j = artifact.jobs[idx]
    if (colorMode === 'family') {
      const fam = artifact.families[j[3]] ?? 'unknown'
      return FAMILY_COLORS[fam] ?? '#8a8178'
    }
    if (colorMode === 'cluster') {
      const cid = j[9] // km16 cluster
      return cid < 0
        ? '#8a8178'
        : CLUSTER_PALETTE[Math.abs(cid) % CLUSTER_PALETTE.length]
    }
    if (colorMode === 'level') {
      const lvl = artifact.levels[j[6]] ?? 'unspecified'
      return LEVEL_COLORS[lvl] ?? '#8a8178'
    }
    const fam = artifact.families[j[3]] ?? 'unknown'
    return fam === 'unknown' ? '#d97736' : '#2da89a'
  }

  function toScreen(
    x: number,
    y: number,
    w: number,
    h: number,
  ): [number, number] {
    const pad = 28
    const cx = w / 2 + pan.x
    const cy = h / 2 + pan.y
    const scale = (Math.min(w, h) / 2 - pad) * zoom
    return [cx + x * scale, cy - y * scale]
  }

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || !artifact) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const rect = canvas.getBoundingClientRect()
    const w = Math.max(280, Math.floor(rect.width))
    const h = Math.max(320, Math.floor(rect.height))
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr
      canvas.height = h * dpr
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, w, h)

    const neighborSet = new Set<number>()
    if (selectedIdx !== null && artifact.jobs[selectedIdx]) {
      for (const [nIdx] of artifact.jobs[selectedIdx][13]) {
        neighborSet.add(nIdx)
      }
    }

    // Draw dimmed points first, then highlighted/visible points
    for (let pass = 0; pass < 2; pass++) {
      for (let i = 0; i < artifact.jobs.length; i++) {
        const vis = visibleMask[i]
        if ((pass === 0 && vis) || (pass === 1 && !vis)) continue
        const j = artifact.jobs[i]
        const [sx, sy] = toScreen(j[1], j[2], w, h)
        if (sx < -10 || sx > w + 10 || sy < -10 || sy > h + 10) continue

        ctx.beginPath()
        const isSel = i === selectedIdx
        const isHov = i === hoveredIdx
        const isNbr = neighborSet.has(i)
        const r = isSel ? 6.5 : isHov ? 5.5 : isNbr ? 4.8 : vis ? 3.1 : 2.0
        ctx.arc(sx, sy, r, 0, Math.PI * 2)
        ctx.fillStyle = pointColor(i)
        ctx.globalAlpha = isSel || isHov || isNbr ? 1.0 : vis ? 0.78 : 0.1
        ctx.fill()

        if (isSel || isNbr) {
          const isLight =
            document.documentElement.getAttribute('data-js-theme') === 'light'
          ctx.lineWidth = isSel ? 2 : 1.2
          ctx.strokeStyle = isSel
            ? isLight
              ? '#221e1b'
              : '#ffffff'
            : isLight
              ? '#884c13'
              : '#f5d0a9'
          ctx.stroke()
        }
      }
    }

    // Draw subtle connector lines from selected job to its true 768D cosine neighbors
    if (selectedIdx !== null && artifact.jobs[selectedIdx]) {
      const sel = artifact.jobs[selectedIdx]
      const [x0, y0] = toScreen(sel[1], sel[2], w, h)
      ctx.globalAlpha = 0.45
      ctx.strokeStyle = '#d97736'
      ctx.lineWidth = 1
      for (const [nIdx] of sel[13]) {
        const nb = artifact.jobs[nIdx]
        if (!nb) continue
        const [x1, y1] = toScreen(nb[1], nb[2], w, h)
        ctx.beginPath()
        ctx.moveTo(x0, y0)
        ctx.lineTo(x1, y1)
        ctx.stroke()
      }
    }
    ctx.globalAlpha = 1.0
  }, [artifact, colorMode, visibleMask, selectedIdx, hoveredIdx, zoom, pan])

  function findNearestPoint(clientX: number, clientY: number): number | null {
    const canvas = canvasRef.current
    if (!canvas || !artifact) return null
    const rect = canvas.getBoundingClientRect()
    const mx = clientX - rect.left
    const my = clientY - rect.top
    const w = rect.width
    const h = rect.height
    let best: number | null = null
    let bestD2 = 14 * 14
    for (let i = 0; i < artifact.jobs.length; i++) {
      if (!visibleMask[i]) continue
      const j = artifact.jobs[i]
      const [sx, sy] = toScreen(j[1], j[2], w, h)
      const dx = sx - mx
      const dy = sy - my
      const d2 = dx * dx + dy * dy
      if (d2 < bestD2) {
        bestD2 = d2
        best = i
      }
    }
    return best
  }

  function resetView() {
    setZoom(1)
    setPan({ x: 0, y: 0 })
    setFamilyFilter('')
    setOnlyUnresolved(false)
    setSearch('')
    setSelectedIdx(null)
  }

  if (artifact === undefined) {
    return (
      <section className="dp-occ">
        <h1>{l('Occupational Intelligence', 'Yrkesintelligens')}</h1>
        <p className="dp-muted">
          {l(
            'Loading semantic embedding map…',
            'Laddar semantisk inbäddningskarta…',
          )}
        </p>
      </section>
    )
  }

  if (artifact === null) {
    return (
      <section className="dp-occ">
        <h1>{l('Occupational Intelligence', 'Yrkesintelligens')}</h1>
        <p className="dp-muted">
          {l(
            'Embedding artifact is not published for this snapshot yet.',
            'Inbäddningsartefakten är inte publicerad för den här ögonblicksbilden ännu.',
          )}
        </p>
      </section>
    )
  }

  const selJob = selectedIdx !== null ? artifact.jobs[selectedIdx] : null
  const hovJob = hoveredIdx !== null ? artifact.jobs[hoveredIdx] : null

  return (
    <section className="dp-occ">
      <header className="dp-occ-head">
        <h1>{l('Occupational Intelligence', 'Yrkesintelligens')}</h1>
        <p className="dp-occ-lead">
          {l(
            `Each point is a canonical Swedish Data/IT job positioned by ${artifact.model_id} semantic similarity (${artifact.n_jobs.toLocaleString()} jobs).`,
            `Varje punkt är ett kanoniskt svenskt Data/IT-jobb placerat efter semantisk likhet med ${artifact.model_id} (${artifact.n_jobs.toLocaleString()} jobb).`,
          )}
        </p>
      </header>

      <div className="dp-occ-bar">
        <button
          type="button"
          className="dp-occ-mobile-toggle"
          onClick={() => setMobileControlsOpen((v) => !v)}
          aria-expanded={mobileControlsOpen}
        >
          {mobileControlsOpen
            ? l('Hide filters', 'Dölj filter')
            : l('Filters & colour', 'Filter och färg')}
        </button>

        <div
          className={'dp-occ-controls' + (mobileControlsOpen ? ' is-open' : '')}
        >
          <label>
            <span>{l('Colour', 'Färg')}</span>
            <select
              value={colorMode}
              onChange={(e) => setColorMode(e.target.value as ColorMode)}
            >
              <option value="family">
                {l('Occupational family', 'Yrkesfamilj')}
              </option>
              <option value="cluster">
                {l('Discovered cluster (k=16)', 'Upptäckt kluster (k=16)')}
              </option>
              <option value="level">{l('Seniority', 'Senioritet')}</option>
              <option value="status">
                {l('Classified vs unresolved', 'Klassificerad vs okänd')}
              </option>
            </select>
          </label>

          <label>
            <span>{l('Family', 'Familj')}</span>
            <select
              value={familyFilter}
              onChange={(e) => setFamilyFilter(e.target.value)}
            >
              <option value="">{l('All families', 'Alla familjer')}</option>
              {artifact.families.map((f) => (
                <option key={f} value={f}>
                  {prettyLabel(f)}
                </option>
              ))}
            </select>
          </label>

          <label>
            <span>{l('Search', 'Sök')}</span>
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder={l('Title or employer…', 'Titel eller arbetsgivare…')}
            />
          </label>

          <label className="dp-occ-check">
            <input
              type="checkbox"
              checked={onlyUnresolved}
              onChange={(e) => setOnlyUnresolved(e.target.checked)}
            />
            <span>{l('Unresolved only', 'Endast oklassificerade')}</span>
          </label>

          <div className="dp-occ-zoom">
            <button
              type="button"
              onClick={() => setZoom((z) => Math.min(6, +(z * 1.3).toFixed(2)))}
              aria-label={l('Zoom in', 'Zooma in')}
            >
              +
            </button>
            <button
              type="button"
              onClick={() =>
                setZoom((z) => Math.max(0.7, +(z / 1.3).toFixed(2)))
              }
              aria-label={l('Zoom out', 'Zooma ut')}
            >
              −
            </button>
            <button type="button" onClick={resetView}>
              {l('Reset', 'Återställ')}
            </button>
          </div>
        </div>

        <span className="dp-occ-count">
          {visibleCount.toLocaleString()} / {artifact.n_jobs.toLocaleString()}
        </span>
      </div>

      <div className="dp-occ-stage">
        <canvas
          ref={canvasRef}
          className="dp-occ-canvas"
          role="img"
          aria-label={l(
            'Interactive 2D UMAP projection of job advertisement embeddings',
            'Interaktiv 2D UMAP-projektion av jobbannons-inbäddningar',
          )}
          onWheel={(e) => {
            e.preventDefault()
            const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15
            setZoom((z) => Math.max(0.7, Math.min(8, +(z * factor).toFixed(3))))
          }}
          onPointerDown={(e) => {
            dragRef.current = {
              active: true,
              startX: e.clientX,
              startY: e.clientY,
              origX: pan.x,
              origY: pan.y,
              moved: false,
            }
          }}
          onPointerMove={(e) => {
            if (dragRef.current.active) {
              const dx = e.clientX - dragRef.current.startX
              const dy = e.clientY - dragRef.current.startY
              if (Math.abs(dx) + Math.abs(dy) > 4) {
                dragRef.current.moved = true
                setPan({
                  x: dragRef.current.origX + dx,
                  y: dragRef.current.origY + dy,
                })
              }
              return
            }
            setHoveredIdx(findNearestPoint(e.clientX, e.clientY))
          }}
          onPointerUp={(e) => {
            const wasDrag = dragRef.current.moved
            dragRef.current.active = false
            if (!wasDrag) {
              const hit = findNearestPoint(e.clientX, e.clientY)
              if (hit !== null) setSelectedIdx(hit)
            }
          }}
          onPointerLeave={() => {
            dragRef.current.active = false
            setHoveredIdx(null)
          }}
        />
        {hovJob && hoveredIdx !== selectedIdx && (
          <div className="dp-occ-tip" aria-live="polite">
            <strong>{hovJob[10]}</strong>
            <span>
              {hovJob[11]} ·{' '}
              {prettyLabel(artifact.roles[hovJob[4]] ?? 'unknown')}
            </span>
          </div>
        )}
      </div>

      {colorMode === 'family' && (
        <div className="dp-occ-legend" role="group" aria-label="Legend">
          {artifact.families.map((fam) => {
            const active = familyFilter === fam
            return (
              <button
                key={fam}
                type="button"
                className={active ? 'is-active' : undefined}
                onClick={() => setFamilyFilter(active ? '' : fam)}
              >
                <i style={{ background: FAMILY_COLORS[fam] ?? '#8a8178' }} />
                {prettyLabel(fam)}
              </button>
            )
          })}
        </div>
      )}

      {selJob && (
        <aside className="dp-occ-detail">
          <div className="dp-occ-detail-head">
            <div>
              <h2>{selJob[10]}</h2>
              <p className="dp-muted">
                {selJob[11]} · {selJob[12]} ·{' '}
                {prettyLabel(artifact.families[selJob[3]] ?? 'unknown')} /{' '}
                {prettyLabel(artifact.roles[selJob[4]] ?? 'unknown')} (
                {artifact.methods[selJob[5]] ?? '—'}) · Cluster #{selJob[9]}
              </p>
            </div>
            <a href={`#jobbricks?ad=${encodeURIComponent(selJob[0])}`}>
              {l('Open ad in jobBricks →', 'Öppna annons i jobBricks →')}
            </a>
          </div>
          {selJob[13].length > 0 && (
            <div className="dp-occ-neighbors">
              <span className="dp-muted">
                {l(
                  'Nearest semantic neighbours (768D cosine space):',
                  'Närmaste semantiska grannar (768D kosinusrymd):',
                )}
              </span>
              <ul>
                {selJob[13].map(([nIdx, sim]) => {
                  const nb = artifact.jobs[nIdx]
                  if (!nb) return null
                  return (
                    <li key={nIdx}>
                      <button
                        type="button"
                        onClick={() => setSelectedIdx(nIdx)}
                      >
                        {nb[10]}{' '}
                        <small>
                          ({nb[11]} · {sim.toFixed(2)})
                        </small>
                      </button>
                    </li>
                  )
                })}
              </ul>
            </div>
          )}
        </aside>
      )}

      <details className="dp-occ-method">
        <summary>
          {l(
            'Methodology, limitations & accessible job list',
            'Metodik, begränsningar och tillgänglig jobblista',
          )}
        </summary>
        <p className="dp-muted">
          {l(
            'Coordinates are a 2D UMAP projection of L2-normalised intfloat/multilingual-e5-base embeddings (768 dimensions) computed on boilerplate-reduced CC0 Platsbanken job descriptions. Clustering is evaluated in 32-dimensional PCA space, and semantic neighbours are computed strictly in the original 768-dimensional cosine space — never from 2D visual distances. Coordinate shifts between releases reflect projection refitting, not labour-market movement.',
            'Koordinaterna är en 2D UMAP-projektion av L2-normaliserade intfloat/multilingual-e5-base-inbäddningar (768 dimensioner) beräknade på boilerplate-reducerade CC0-beskrivningar från Platsbanken. Klustring utvärderas i 32-dimensionell PCA-rymd och semantiska grannar beräknas strikt i den ursprungliga 768-dimensionella kosinusrymden — aldrig från visuella 2D-avstånd. Koordinatförskjutningar mellan releaser speglar omprojicering, inte arbetsmarknadsrörelser.',
          )}
        </p>
        {artifact.metrics && (
          <p className="dp-muted">
            {l(
              'Employer-disjoint benchmark:',
              'Arbetsgivardisjunkt benchmark:',
            )}{' '}
            E5 Macro-F1 = {artifact.metrics.e5_macro_f1_full ?? '—'} (body-only{' '}
            {artifact.metrics.e5_macro_f1_body ?? '—'}) vs TF-IDF{' '}
            {artifact.metrics.tfidf_macro_f1_full ?? '—'} · KMeans k=16 purity{' '}
            {artifact.metrics.kmeans_k16_purity ?? '—'} · HDBSCAN noise{' '}
            {artifact.metrics.hdbscan_noise_pct ?? '—'}%.
          </p>
        )}
        <div className="dp-occ-list">
          {artifact.jobs.slice(0, 30).map((j, i) =>
            visibleMask[i] ? (
              <button
                key={j[0]}
                type="button"
                onClick={() => setSelectedIdx(i)}
              >
                {j[10]} · {j[11]} (
                {prettyLabel(artifact.roles[j[4]] ?? 'unknown')})
              </button>
            ) : null,
          )}
        </div>
      </details>
    </section>
  )
}
