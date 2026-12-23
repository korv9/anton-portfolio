/**
 * The Overview's wall: one canvas of small bricks in towers that rearrange when the data they show
 * changes. The names and exact numbers are text below each tower.
 */
import { useEffect, useRef, useState } from 'react'
import { num } from './labels'
import { bricksOf, type Fill, type Tower } from './overviewData'
import type { JsTheme } from './theme'

export type Scene = {
  towers: Tower[]
  /** How many jobs one brick stands for. */
  per: number
  /** Bricks across one tower. */
  columns: number
  /** The part of the stage the towers stand on, as shares of its width. */
  from: number
  to: number
  /** The most of the height the tallest tower may use. */
  height: number
}

type Brick = { x: number; y: number; w: number; h: number; a: number; c: Rgb }
type Rgb = [number, number, number]

const LABELS = 72
const MOVE = 800

const rgb = (hex: string): Rgb => {
  const n = parseInt(hex.trim().slice(1), 16)
  return [n >> 16, (n >> 8) & 255, n & 255]
}

/** Each tower's left edge and width, shared by the bricks and the text below them. */
export function towerBoxes(scene: Scene, width: number) {
  const n = Math.max(1, scene.towers.length)
  const x0 = width * scene.from
  const pitch = (width * scene.to - x0) / n
  const gap = Math.min(pitch * 0.14, 28)
  return scene.towers.map((_, i) => ({
    x: x0 + i * pitch + gap / 2,
    w: pitch - gap,
  }))
}

function lay(
  scene: Scene,
  width: number,
  height: number,
  floor: number,
  colour: (f: Fill) => Rgb,
): Brick[] {
  const boxes = towerBoxes(scene, width)
  const walls = scene.towers.map((t) => bricksOf(t, scene.per))
  const tallest = Math.max(
    1,
    ...walls.map((w) =>
      Math.ceil(w.reduce((s, [, n]) => s + n, 0) / scene.columns),
    ),
  )
  const out: Brick[] = []
  walls.forEach((parts, i) => {
    const { x, w } = boxes[i]
    // Odd rows start half a brick in, so a row is half a brick narrower than the tower.
    const pitch = w / (scene.columns + 0.5)
    const gap = Math.min(2, pitch * 0.16)
    const rowH = Math.min(pitch * 0.42, (height * scene.height) / tallest, 11)
    const gapY = Math.min(2, rowH * 0.28)
    let at = 0
    for (const [fill, n] of parts)
      for (let k = 0; k < n; k++, at++) {
        const row = Math.floor(at / scene.columns)
        out.push({
          x: x + ((at % scene.columns) + (row % 2) / 2) * pitch,
          y: floor - (row + 1) * rowH,
          w: pitch - gap,
          h: rowH - gapY,
          a: 1,
          c: colour(fill),
        })
      }
  })
  return out
}

export default function BrickStage({
  scene,
  theme,
  labels = true,
  className = '',
}: {
  scene: Scene
  theme: JsTheme
  labels?: boolean
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const canvas = useRef<HTMLCanvasElement>(null)
  const shown = useRef<Brick[]>([])
  const [size, setSize] = useState({ w: 0, h: 0 })

  useEffect(() => {
    const el = box.current!
    const observer = new ResizeObserver(() =>
      setSize({ w: el.clientWidth, h: el.clientHeight }),
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const drawn = useRef({ w: 0, h: 0, theme })
  useEffect(() => {
    const el = canvas.current!
    const ctx = el.getContext('2d')
    if (!size.w || !ctx) return
    const dpr = Math.min(devicePixelRatio || 1, 2)
    const css = getComputedStyle(el)
    const colours = new Map<Fill, Rgb>()
    const colour = (f: Fill) => {
      let c = colours.get(f)
      if (!c)
        colours.set(
          f,
          (c = rgb(css.getPropertyValue(`--ov-${f}`) || '#888888')),
        )
      return c
    }
    const floor = size.h - (labels ? LABELS : 1)
    const target = lay(scene, size.w, size.h, floor, colour)
    // Only new data moves. A new size or theme is drawn at once.
    const last = drawn.current
    const still =
      last.w !== size.w ||
      last.h !== size.h ||
      last.theme !== theme ||
      matchMedia('(prefers-reduced-motion: reduce)').matches
    drawn.current = { ...size, theme }
    const start = shown.current
    const count = Math.max(start.length, target.length)
    const from: Brick[] = []
    const to: Brick[] = []
    for (let i = 0; i < count; i++) {
      // Bricks are paired across both walls, so all of them travel when their number changes.
      const t = target[i] ?? {
        ...target[Math.floor((i / count) * target.length)],
        a: 0,
      }
      to.push(t)
      from.push(start[i] ?? { ...t, y: t.y - 24, a: 0 })
    }
    if (!target.length) {
      // No job matches: an empty floor above the names, which all say 0.
      shown.current = []
      ctx.clearRect(0, 0, el.width, el.height)
      return
    }
    if (el.width !== Math.round(size.w * dpr)) el.width = size.w * dpr
    if (el.height !== Math.round(size.h * dpr)) el.height = size.h * dpr
    let frame = 0
    const began = performance.now()
    const draw = (now: number) => {
      const t = still ? 1 : Math.min(1, Math.max(0, now - began) / MOVE)
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, size.w, size.h)
      const next: Brick[] = new Array(count)
      let style = ''
      for (let i = 0; i < count; i++) {
        const a = from[i]
        const b = to[i]
        const own = Math.min(1, Math.max(0, t * 1.35 - (i / count) * 0.35))
        const e = 1 - (1 - own) ** 3
        const mix = (p: number, q: number) => p + (q - p) * e
        const n: Brick = {
          x: mix(a.x, b.x),
          y: mix(a.y, b.y),
          w: mix(a.w, b.w),
          h: mix(a.h, b.h),
          a: mix(a.a, b.a),
          c: [mix(a.c[0], b.c[0]), mix(a.c[1], b.c[1]), mix(a.c[2], b.c[2])],
        }
        next[i] = n
        if (n.a < 0.01) continue
        const fill = `rgb(${n.c.map(Math.round).join(' ')} / ${n.a.toFixed(2)})`
        if (fill !== style) ctx.fillStyle = style = fill
        ctx.fillRect(n.x, n.y, n.w, n.h)
      }
      shown.current = next
      if (t < 1) frame = requestAnimationFrame(draw)
      else shown.current = target
    }
    draw(began)
    return () => cancelAnimationFrame(frame)
  }, [scene, size, theme, labels])

  const boxes = towerBoxes(scene, size.w)
  return (
    <div ref={box} className={`ov-stage ${className}`}>
      <canvas ref={canvas} aria-hidden="true" />
      {labels && size.w > 0 && (
        <ul className="ov-tower-names">
          {scene.towers.map((t, i) => (
            <li key={t.key} style={{ left: boxes[i].x, width: boxes[i].w }}>
              <span>{t.label}</span> <b>{num(t.count)}</b>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}
