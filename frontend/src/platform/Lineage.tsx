import { useLayoutEffect, useRef, useState } from 'react'
import { l } from '../i18n'
import { Badge, Inspect, Models, Missing } from './parts'
import {
  fmt,
  quality,
  related,
  type Catalog,
  type Navigate,
  type Table,
} from './model'

export default function Lineage({
  cat,
  go,
  params,
  filtered,
}: {
  cat: Catalog
  go: Navigate
  params: URLSearchParams
  filtered: Table[]
}) {
  const [zoom, set] = useState(1)
  const pan = useRef<{ x: number; y: number } | undefined>(undefined)
  const map = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = map.current
    if (el) el.scrollLeft = Math.max(0, (900 * zoom - el.clientWidth) / 2)
  }, [zoom, params.get('table')])
  const focus =
    cat.tables.find((t) => t.name === params.get('node')) ??
    filtered.find(
      (t) =>
        t.name ===
        (params.get('node') || params.get('table') || 'int_canonical_jobs'),
    ) ??
    filtered[0]
  if (!focus) return <Missing />
  const up = cat.tables.filter((t) => focus.upstream.includes(t.name)),
    down = cat.tables.filter((t) => t.upstream.includes(focus.name))
  const columns = [up, [focus], down]
  const height = Math.max(2, ...columns.map((a) => a.length)) * 110
  const y = (col: number, i: number) =>
    i * 110 + (col === 1 ? Math.min(110, (height - 110) / 2) : 0)
  const node = params.get('node') === focus.name
  return (
    <>
      <p>
        {l(
          'Direct dbt dependencies. Publication links are declared export inputs. No column mappings or foreign keys are inferred.',
          'Direkta dbt-beroenden. Publiceringslänkar visar deklarerade exportindata. Inga antagna kolumnkopplingar eller främmande nycklar.',
        )}
      </p>
      <div className="dp-tools">
        <button
          aria-label={l('Zoom out', 'Zooma ut')}
          onClick={() => set(Math.max(0.5, zoom - 0.15))}
        >
          −
        </button>
        <button onClick={() => set(1)}>{Math.round(zoom * 100)}%</button>
        <button
          aria-label={l('Zoom in', 'Zooma in')}
          onClick={() => set(Math.min(2, zoom + 0.15))}
        >
          +
        </button>
        <button onClick={() => go({ view: 'catalog', table: focus.name })}>
          {l('Open in catalog', 'Öppna i katalogen')} →
        </button>
      </div>
      <div
        ref={map}
        className="dp-map"
        tabIndex={0}
        onPointerDown={(e) => {
          if (
            e.pointerType === 'touch' ||
            (e.target as Element).closest('button')
          )
            return
          e.currentTarget.setPointerCapture(e.pointerId)
          pan.current = {
            x: e.clientX + e.currentTarget.scrollLeft,
            y: e.clientY + e.currentTarget.scrollTop,
          }
        }}
        onPointerMove={(e) => {
          if (pan.current && e.buttons)
            e.currentTarget.scrollTo(
              pan.current.x - e.clientX,
              pan.current.y - e.clientY,
            )
        }}
        onLostPointerCapture={() => (pan.current = undefined)}
      >
        <div style={{ width: 900 * zoom, height: (height + 40) * zoom }}>
          <div
            className="dp-net"
            style={{
              width: 900,
              height: height + 40,
              transform: 'scale(' + zoom + ')',
            }}
          >
            <svg aria-hidden="true" width="900" height={height + 40}>
              {columns.map((col, i) =>
                i === 1
                  ? null
                  : col.map((t, r) => {
                      const x = i === 0 ? 265 : 580,
                        a = (i === 0 ? y(i, r) : y(1, 0)) + 85,
                        b = (i === 0 ? y(1, 0) : y(i, r)) + 85
                      return (
                        <path
                          key={t.name}
                          d={`M${x} ${a} C${x + 30} ${a} ${x + 20} ${b} ${x + 50} ${b} m-6 -4 l6 4 -6 4`}
                          stroke="currentColor"
                          fill="none"
                          strokeDasharray={
                            t.layer === 'published' ||
                            focus.layer === 'published'
                              ? '5 3'
                              : undefined
                          }
                        />
                      )
                    }),
              )}
            </svg>
            {columns.map((col, i) => (
              <div
                key={i}
                style={{
                  position: 'absolute',
                  top: 0,
                  left: i * 315,
                  width: 265,
                }}
              >
                <h3>
                  {
                    [
                      l('Upstream', 'Indata'),
                      l('Selected', 'Vald'),
                      l('Downstream', 'Utdata'),
                    ][i]
                  }{' '}
                  · {col.length}
                </h3>
                {col.map((t, r) => (
                  <button
                    key={t.name}
                    className={'dp-node ' + t.layer}
                    style={{ top: y(i, r) + 35 }}
                    aria-pressed={i === 1}
                    onClick={() => go({ node: t.name })}
                  >
                    <small>
                      {t.layer} · {fmt(t.rows)}
                    </small>
                    <code>{t.name}</code>
                    <Badge
                      value={quality(
                        cat.tests.filter((c) => c.table === t.name),
                      )}
                    />
                  </button>
                ))}
              </div>
            ))}
          </div>
        </div>
      </div>
      {node && (
        <Inspect
          title={focus.name}
          close={() =>
            go(
              params.get('tab') === 'lineage'
                ? { node: '' }
                : { node: '', table: focus.name },
              true,
            )
          }
        >
          <p>{focus.description}</p>
          <p>{focus.sources.join(' · ')}</p>
          <button onClick={() => go({ view: 'catalog', table: focus.name })}>
            {l('Open in catalog', 'Öppna i katalogen')} →
          </button>
          <h3>{l('All upstream models', 'Alla indatamodeller')}</h3>
          <Models names={related(cat.tables, focus.name, true)} go={go} />
          <h3>{l('All downstream models', 'Alla utdatamodeller')}</h3>
          <Models names={related(cat.tables, focus.name, false)} go={go} />
        </Inspect>
      )}
    </>
  )
}
