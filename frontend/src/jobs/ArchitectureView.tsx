/**
 * Full Bronze -> Silver -> Gold -> Publish & D1 Entity-Relationship & Lineage Diagram.
 * Built in the sharp Warm Espresso jobBricks aesthetic with real SVG relation arrows
 * computed dynamically from card anchors, full column lists (PK/FK badges), and
 * click/hover lineage highlighting.
 */
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react'
import { l } from '../i18n'
import type { Delivered } from './data'
import Sections from './Sections'
import './architecture-er.css'

type LayerKey = 'bronze' | 'silver' | 'gold' | 'publish'
type BrickTone = 'junior' | 'mid' | 'senior' | 'none'

type ColumnDef = {
  name: string
  type: string
  key?: 'PK' | 'FK' | 'PK/FK'
}

type TableNode = {
  id: string
  layer: LayerKey
  tone: BrickTone
  name: string
  source: string
  columns: ColumnDef[]
}

type RelationEdge = {
  from: string
  to: string
  label: string
  kind: 'lineage' | 'fk'
}

const LAYERS: { key: LayerKey; title: [string, string]; tone: BrickTone }[] = [
  {
    key: 'bronze',
    title: ['Bronze · Ingestion', 'Bronze · Inläsning'],
    tone: 'junior',
  },
  {
    key: 'silver',
    title: ['Silver · Canonical', 'Silver · Modellering'],
    tone: 'mid',
  },
  {
    key: 'gold',
    title: ['Gold · Star Schema', 'Gold · Stjärnschema'],
    tone: 'senior',
  },
  {
    key: 'publish',
    title: ['Publish · R2 & D1', 'Publish · R2 & D1'],
    tone: 'none',
  },
]

const TABLES: TableNode[] = [
  // ---------- BRONZE ----------
  {
    id: 'stg_job_assistant_ads',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_job_assistant_ads',
    source: 'JobStream API · hourly',
    columns: [
      { name: 'id', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'FK' },
      { name: 'headline', type: 'varchar' },
      { name: 'employer', type: 'varchar' },
      { name: 'municipality', type: 'varchar' },
      { name: 'published_at', type: 'timestamp' },
      { name: 'application_deadline', type: 'date' },
      { name: 'removed_at', type: 'timestamp' },
      { name: 'content_hash', type: 'varchar' },
    ],
  },
  {
    id: 'stg_job_links_snapshots',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_job_links_snapshots',
    source: 'JobAd Links · daily',
    columns: [
      { name: 'link_id', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'FK' },
      { name: 'headline', type: 'varchar' },
      { name: 'employer', type: 'varchar' },
      { name: 'links', type: 'json[]' },
      { name: 'published', type: 'date' },
      { name: 'first_seen', type: 'date' },
    ],
  },
  {
    id: 'stg_ats_positions',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_ats_positions',
    source: '3,000+ ATS boards · ETag 304',
    columns: [
      { name: 'position_id', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'FK' },
      { name: 'provider', type: 'varchar' },
      { name: 'title', type: 'varchar' },
      { name: 'url', type: 'varchar' },
      { name: 'location', type: 'varchar' },
      { name: 'first_seen', type: 'date' },
    ],
  },
  {
    id: 'stg_company_register',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_company_register',
    source: 'SCB + Varsel · daily',
    columns: [
      { name: 'organisation_number', type: 'varchar', key: 'PK' },
      { name: 'legal_name', type: 'varchar' },
      { name: 'sector', type: 'varchar' },
      { name: 'sni_code', type: 'varchar' },
      { name: 'sni_section', type: 'varchar' },
      { name: 'hq_municipality', type: 'varchar' },
      { name: 'domain', type: 'varchar' },
    ],
  },
  {
    id: 'stg_company_annual_reports',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_company_annual_reports',
    source: 'Bolagsverket iXBRL · 2023–26',
    columns: [
      { name: 'organisation_number', type: 'varchar', key: 'PK/FK' },
      { name: 'fiscal_year', type: 'int', key: 'PK' },
      { name: 'revenue_sek', type: 'double' },
      { name: 'profit_sek', type: 'double' },
      { name: 'avg_employees', type: 'int' },
      { name: 'insolvency_flag', type: 'boolean' },
    ],
  },
  {
    id: 'stg_ted_awards',
    layer: 'bronze',
    tone: 'junior',
    name: 'stg_ted_awards',
    source: 'TED / eForms XML · daily',
    columns: [
      { name: 'publication_number', type: 'varchar', key: 'PK' },
      { name: 'winner_raw', type: 'varchar', key: 'PK' },
      { name: 'buyer_raw', type: 'varchar', key: 'FK' },
      { name: 'buyer_name', type: 'varchar' },
      { name: 'cpv_codes', type: 'varchar[]' },
      { name: 'notice_value', type: 'double' },
      { name: 'currency', type: 'varchar' },
      { name: 'published_date', type: 'date' },
    ],
  },

  // ---------- SILVER ----------
  {
    id: 'int_canonical_jobs',
    layer: 'silver',
    tone: 'mid',
    name: 'int_canonical_jobs',
    source: 'dbt + job_roles + Gemma AI',
    columns: [
      { name: 'canonical_job_id', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'FK' },
      { name: 'merged_source_ids', type: 'varchar[]' },
      { name: 'role_family', type: 'varchar' },
      { name: 'experience_level', type: 'varchar' },
      { name: 'years_min', type: 'int' },
      { name: 'years_max', type: 'int' },
      { name: 'work_mode', type: 'varchar' },
      { name: 'required_skills', type: 'varchar[]' },
      { name: 'preferred_skills', type: 'varchar[]' },
      { name: 'team_signal', type: 'varchar' },
    ],
  },
  {
    id: 'int_organisation_resolved',
    layer: 'silver',
    tone: 'mid',
    name: 'int_organisation_resolved',
    source: 'dbt + industry.py',
    columns: [
      { name: 'organisation_number', type: 'varchar', key: 'PK' },
      { name: 'display_name', type: 'varchar' },
      { name: 'legal_name', type: 'varchar' },
      { name: 'sector', type: 'varchar' },
      { name: 'sni_code', type: 'varchar' },
      { name: 'intermediary', type: 'boolean' },
      { name: 'career_board_urls', type: 'varchar[]' },
    ],
  },
  {
    id: 'int_org_ted_awards',
    layer: 'silver',
    tone: 'mid',
    name: 'int_org_ted_awards',
    source: 'dbt + eForms parser',
    columns: [
      { name: 'publication_number', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'PK/FK' },
      { name: 'buyer_number', type: 'varchar', key: 'FK' },
      { name: 'awarded_value', type: 'double' },
      { name: 'currency', type: 'varchar' },
      { name: 'kind', type: 'varchar' },
      { name: 'cpv_codes', type: 'varchar[]' },
      { name: 'signed_date', type: 'date' },
    ],
  },

  // ---------- GOLD ----------
  {
    id: 'dim_organisation',
    layer: 'gold',
    tone: 'senior',
    name: 'dim_organisation',
    source: 'Gold · Hub dimension (contract)',
    columns: [
      { name: 'organisation_sk', type: 'varchar', key: 'PK' },
      { name: 'organisation_number', type: 'varchar', key: 'NK' },
      { name: 'name', type: 'varchar' },
      { name: 'sector', type: 'varchar' },
      { name: 'section_code', type: 'varchar' },
      { name: 'is_intermediary', type: 'boolean' },
      { name: 'revenue', type: 'double' },
      { name: 'employees', type: 'double' },
    ],
  },
  {
    id: 'fact_job_ad',
    layer: 'gold',
    tone: 'senior',
    name: 'fact_job_ad',
    source: 'Gold · Unified ad fact (contract)',
    columns: [
      { name: 'job_ad_sk', type: 'varchar', key: 'PK' },
      { name: 'canonical_job_id', type: 'varchar', key: 'FK' },
      { name: 'organisation_sk', type: 'varchar', key: 'FK' },
      { name: 'location_sk', type: 'varchar', key: 'FK' },
      { name: 'source', type: 'varchar' },
      { name: 'title', type: 'varchar' },
      { name: 'is_open', type: 'boolean' },
      { name: 'is_duplicate', type: 'boolean' },
      { name: 'published_date', type: 'date' },
      { name: 'removed_date', type: 'date' },
    ],
  },
  {
    id: 'fact_ted_award',
    layer: 'gold',
    tone: 'senior',
    name: 'fact_ted_award',
    source: 'Gold · Fact (contract)',
    columns: [
      { name: 'publication_number', type: 'varchar', key: 'PK' },
      { name: 'organisation_sk', type: 'varchar', key: 'FK' },
      { name: 'organisation_number', type: 'varchar', key: 'PK/FK' },
      { name: 'buyer_organisation_number', type: 'varchar', key: 'FK' },
      { name: 'awarded_value', type: 'double' },
      { name: 'cpv_codes', type: 'varchar[]' },
      { name: 'published_date', type: 'date' },
    ],
  },
  {
    id: 'fact_contract_job_match',
    layer: 'gold',
    tone: 'senior',
    name: 'fact_contract_job_match',
    source: 'Gold · Match fact (contract)',
    columns: [
      { name: 'match_sk', type: 'varchar', key: 'PK' },
      { name: 'canonical_job_id', type: 'varchar', key: 'FK' },
      { name: 'publication_number', type: 'varchar', key: 'FK' },
      { name: 'organisation_sk', type: 'varchar', key: 'FK' },
      { name: 'match_score', type: 'double' },
      { name: 'evidence_tier', type: 'varchar' },
      { name: 'matched_skills_json', type: 'varchar' },
    ],
  },

  // ---------- PUBLISH & EDGE ----------
  {
    id: 'r2_delivery_bundle',
    layer: 'publish',
    tone: 'none',
    name: 'R2 Versioned Snapshot',
    source: '275 dbt tests + dq_gate',
    columns: [
      { name: 'snapshot_sha', type: 'varchar', key: 'PK' },
      { name: 'current.json', type: 'manifest' },
      { name: 'ads.json', type: 'delivery' },
      { name: 'features.json', type: 'delivery' },
      { name: 'links.json', type: 'delivery' },
      { name: 'employers.json', type: 'delivery' },
      { name: 'organisations.json', type: 'delivery' },
      { name: 'signals.json', type: 'delivery' },
    ],
  },
  {
    id: 'd1_users',
    layer: 'publish',
    tone: 'none',
    name: 'd1_users & sessions',
    source: 'Cloudflare D1 · Google PKCE',
    columns: [
      { name: 'id', type: 'text', key: 'PK' },
      { name: 'email', type: 'text' },
      { name: 'name', type: 'text' },
      { name: 'avatar_url', type: 'text' },
      { name: 'session_hash', type: 'text', key: 'FK' },
      { name: 'expires_at', type: 'text' },
    ],
  },
  {
    id: 'd1_user_job_reviews',
    layer: 'publish',
    tone: 'none',
    name: 'd1_user_job_reviews',
    source: 'Cloudflare D1 · ON DELETE CASCADE',
    columns: [
      { name: 'user_id', type: 'text', key: 'PK/FK' },
      { name: 'job_id', type: 'text', key: 'PK/FK' },
      { name: 'status', type: 'text' },
      { name: 'note', type: 'text' },
      { name: 'updated_at', type: 'text' },
    ],
  },
  {
    id: 'd1_user_cvs',
    layer: 'publish',
    tone: 'none',
    name: 'd1_user_cvs',
    source: 'Cloudflare D1 · Client PDF parse',
    columns: [
      { name: 'user_id', type: 'text', key: 'PK/FK' },
      { name: 'filename', type: 'text' },
      { name: 'profile_json', type: 'json' },
      { name: 'extracted_text', type: 'text?' },
      { name: 'updated_at', type: 'text' },
    ],
  },
]

const EDGES: RelationEdge[] = [
  // Bronze -> Silver
  {
    from: 'stg_job_assistant_ads',
    to: 'int_canonical_jobs',
    label: '1:1',
    kind: 'lineage',
  },
  {
    from: 'stg_job_links_snapshots',
    to: 'int_canonical_jobs',
    label: 'N:1',
    kind: 'lineage',
  },
  {
    from: 'stg_ats_positions',
    to: 'int_canonical_jobs',
    label: 'N:1',
    kind: 'lineage',
  },
  {
    from: 'stg_company_register',
    to: 'int_organisation_resolved',
    label: '1:1',
    kind: 'lineage',
  },
  {
    from: 'stg_company_annual_reports',
    to: 'int_organisation_resolved',
    label: 'N:1',
    kind: 'lineage',
  },
  {
    from: 'stg_ted_awards',
    to: 'int_org_ted_awards',
    label: '1:1',
    kind: 'lineage',
  },

  // Silver -> Gold
  {
    from: 'int_organisation_resolved',
    to: 'dim_organisation',
    label: '1:1',
    kind: 'lineage',
  },
  {
    from: 'int_canonical_jobs',
    to: 'fact_job_ad',
    label: '1:N',
    kind: 'lineage',
  },
  {
    from: 'int_org_ted_awards',
    to: 'fact_ted_award',
    label: '1:1',
    kind: 'lineage',
  },
  {
    from: 'int_canonical_jobs',
    to: 'fact_contract_job_match',
    label: '1:N',
    kind: 'fk',
  },
  {
    from: 'int_org_ted_awards',
    to: 'fact_contract_job_match',
    label: '1:N',
    kind: 'fk',
  },

  // Gold -> Publish & D1
  {
    from: 'dim_organisation',
    to: 'r2_delivery_bundle',
    label: '1:N',
    kind: 'lineage',
  },
  {
    from: 'fact_job_ad',
    to: 'r2_delivery_bundle',
    label: 'export',
    kind: 'lineage',
  },
  {
    from: 'fact_ted_award',
    to: 'r2_delivery_bundle',
    label: 'export',
    kind: 'lineage',
  },
  {
    from: 'fact_contract_job_match',
    to: 'r2_delivery_bundle',
    label: 'export',
    kind: 'lineage',
  },
  { from: 'fact_job_ad', to: 'd1_user_job_reviews', label: '1:N', kind: 'fk' },
  { from: 'd1_users', to: 'd1_user_job_reviews', label: '1:N', kind: 'fk' },
  { from: 'd1_users', to: 'd1_user_cvs', label: '1:1', kind: 'fk' },
]

type EdgePath = {
  id: string
  from: string
  to: string
  label: string
  kind: 'lineage' | 'fk'
  d: string
  lx: number
  ly: number
}

export default function ArchitectureView({ data }: { data?: Delivered }) {
  const boardRef = useRef<HTMLDivElement>(null)
  const cardRefs = useRef<Map<string, HTMLElement>>(new Map())
  const [paths, setPaths] = useState<EdgePath[]>([])
  const [svgSize, setSvgSize] = useState({ w: 0, h: 0 })
  const [activeId, setActiveId] = useState<string | null>(null)

  const measure = useCallback(() => {
    const board = boardRef.current
    if (!board) return
    const br = board.getBoundingClientRect()
    const w = board.scrollWidth
    const h = board.scrollHeight
    setSvgSize({ w, h })

    const next: EdgePath[] = []
    for (const e of EDGES) {
      const src = cardRefs.current.get(e.from)
      const dst = cardRefs.current.get(e.to)
      if (!src || !dst) continue
      const sr = src.getBoundingClientRect()
      const dr = dst.getBoundingClientRect()

      const sameCol = Math.abs(sr.left - dr.left) < 40
      let x1: number
      let y1: number
      let x2: number
      let y2: number
      let d: string
      let lx: number
      let ly: number

      if (sameCol) {
        // Vertical same-column FK connector along the right edge
        x1 = sr.right - br.left + board.scrollLeft
        y1 = sr.top - br.top + sr.height * 0.55 + board.scrollTop
        x2 = dr.right - br.left + board.scrollLeft
        y2 = dr.top - br.top + dr.height * 0.45 + board.scrollTop
        const bend = Math.max(x1, x2) + 28
        d = `M ${x1} ${y1} C ${bend} ${y1}, ${bend} ${y2}, ${x2} ${y2}`
        lx = bend + 4
        ly = (y1 + y2) / 2
      } else {
        // Horizontal cross-layer relation arrow
        x1 = sr.right - br.left + board.scrollLeft
        y1 = sr.top - br.top + sr.height / 2 + board.scrollTop
        x2 = dr.left - br.left + board.scrollLeft
        y2 = dr.top - br.top + dr.height / 2 + board.scrollTop
        const dx = Math.max(36, (x2 - x1) * 0.48)
        d = `M ${x1} ${y1} C ${x1 + dx} ${y1}, ${x2 - dx} ${y2}, ${x2} ${y2}`
        lx = (x1 + x2) / 2
        ly = (y1 + y2) / 2 - 6
      }

      next.push({
        id: `${e.from}->${e.to}`,
        from: e.from,
        to: e.to,
        label: e.label,
        kind: e.kind,
        d,
        lx,
        ly,
      })
    }
    setPaths(next)
  }, [])

  useLayoutEffect(() => {
    measure()
  }, [measure])

  useEffect(() => {
    const board = boardRef.current
    if (!board) return
    const ro = new ResizeObserver(measure)
    ro.observe(board)
    window.addEventListener('resize', measure)
    return () => {
      ro.disconnect()
      window.removeEventListener('resize', measure)
    }
  }, [measure])

  const relatedSet = new Set<string>()
  if (activeId) {
    relatedSet.add(activeId)
    for (const e of EDGES) {
      if (e.from === activeId || e.to === activeId) {
        relatedSet.add(e.from)
        relatedSet.add(e.to)
      }
    }
  }

  return (
    <section
      className="er-page"
      aria-label={l('Data model and ER diagram', 'Datamodell och ER-diagram')}
    >
      <div className="er-topbar">
        <div className="er-legend">
          <span className="er-legend-item" data-brick="junior">
            {l('Bronze · Raw & Staging', 'Bronze · Rådata')}
          </span>
          <span className="er-legend-item" data-brick="mid">
            {l('Silver · Canonical', 'Silver · Kanonisk')}
          </span>
          <span className="er-legend-item" data-brick="senior">
            {l('Gold · Star Schema', 'Gold · Stjärnschema')}
          </span>
          <span className="er-legend-item" data-brick="none">
            {l('Publish · R2 & D1', 'Publish · R2 & D1')}
          </span>
        </div>
        {activeId && (
          <button
            type="button"
            className="er-clear-btn"
            onClick={() => setActiveId(null)}
          >
            {l('Show all relations', 'Visa alla relationer')}
          </button>
        )}
      </div>

      <div className="er-scroll">
        <div className="er-board" ref={boardRef}>
          {/* Dynamic SVG relation arrows between bricks */}
          <svg
            className="er-edges"
            width={svgSize.w}
            height={svgSize.h}
            aria-hidden="true"
          >
            <defs>
              <marker
                id="er-arrow"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="6"
                markerHeight="6"
                orient="auto"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="rgba(203,195,186,0.45)" />
              </marker>
              <marker
                id="er-arrow-hi"
                viewBox="0 0 10 10"
                refX="8"
                refY="5"
                markerWidth="7"
                markerHeight="7"
                orient="auto"
              >
                <path d="M 0 1 L 10 5 L 0 9 z" fill="#8dd6b8" />
              </marker>
            </defs>
            {paths.map((p) => {
              const isHi =
                activeId !== null && (p.from === activeId || p.to === activeId)
              const isDim = activeId !== null && !isHi
              return (
                <g
                  key={p.id}
                  className={
                    isHi
                      ? 'er-edge is-hi'
                      : isDim
                        ? 'er-edge is-dim'
                        : 'er-edge'
                  }
                >
                  <path
                    d={p.d}
                    fill="none"
                    strokeDasharray={p.kind === 'fk' ? '5 4' : undefined}
                    markerEnd={isHi ? 'url(#er-arrow-hi)' : 'url(#er-arrow)'}
                  />
                  {(isHi || !activeId) && (
                    <text x={p.lx} y={p.ly} textAnchor="middle">
                      {p.label}
                    </text>
                  )}
                </g>
              )
            })}
          </svg>

          {/* 4 Layer Columns: Bronze -> Silver -> Gold -> Publish */}
          {LAYERS.map((layer) => {
            const layerTables = TABLES.filter((t) => t.layer === layer.key)
            return (
              <div key={layer.key} className="er-col">
                <h2 className="er-col-head">
                  {l(...layer.title)}{' '}
                  <span className="jb-cluster-count">{layerTables.length}</span>
                </h2>
                <div className="er-col-stack">
                  {layerTables.map((tbl) => {
                    const isSelected = activeId === tbl.id
                    const isDim = activeId !== null && !relatedSet.has(tbl.id)
                    return (
                      <article
                        key={tbl.id}
                        ref={(el) => {
                          if (el) cardRefs.current.set(tbl.id, el)
                          else cardRefs.current.delete(tbl.id)
                        }}
                        className={
                          isSelected
                            ? 'er-table is-selected'
                            : isDim
                              ? 'er-table is-dim'
                              : 'er-table'
                        }
                        data-brick={tbl.tone}
                        tabIndex={0}
                        onClick={() =>
                          setActiveId((prev) =>
                            prev === tbl.id ? null : tbl.id,
                          )
                        }
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault()
                            setActiveId((prev) =>
                              prev === tbl.id ? null : tbl.id,
                            )
                          }
                        }}
                      >
                        <header className="er-table-head">
                          <h3 className="er-table-name">{tbl.name}</h3>
                          <span className="er-table-src">{tbl.source}</span>
                        </header>
                        <ul className="er-cols">
                          {tbl.columns.map((col) => (
                            <li key={col.name} className="er-col-row">
                              <span className="er-col-left">
                                {col.key && (
                                  <span
                                    className={
                                      col.key.includes('PK')
                                        ? 'er-key er-key-pk'
                                        : 'er-key er-key-fk'
                                    }
                                  >
                                    {col.key}
                                  </span>
                                )}
                                <span
                                  className={
                                    col.key
                                      ? 'er-col-name is-key'
                                      : 'er-col-name'
                                  }
                                >
                                  {col.name}
                                </span>
                              </span>
                              <span className="er-col-type">{col.type}</span>
                            </li>
                          ))}
                        </ul>
                      </article>
                    )
                  })}
                </div>
              </div>
            )
          })}
        </div>
      </div>
      {data && (
        <details className="ja-card ja-status-fold">
          <summary className="ja-label">
            {l('Live pipeline status', 'Live driftstatus')}
          </summary>
          <Sections data={data} />
        </details>
      )}
    </section>
  )
}
