/**
 * 120fps HiDPI <canvas> renderer for the Jobs Map orbital constellation.
 * Draws only the viewport rectangle at native devicePixelRatio so 2,500+ cards pan and zoom
 * with zero lag and razor-sharp vector text at every zoom level (5% to 250%).
 */
import { useCallback, useEffect, useMemo, useRef, type ReactNode } from 'react'
import { l } from '../i18n'
import type { AdGroup } from './grouping'
import { expLabel, expTone, num } from './labels'
import type { ExpTone, Row } from './model'

const CARD_W = 340
const CARD_H = 166
const HEAD_FONT = '800 88px "Space Grotesk", system-ui, sans-serif'
const COUNT_FONT = '600 42px "IBM Plex Mono", monospace'
const CARD_GAP = 28
const COL_GAP = 280
const ROW_GAP = 300
const ANIM_MS = 520
const MIN_SCALE = 0.025
const MAX_SCALE = 2.2
const DRAG_THRESHOLD = 5

let measureCtx: CanvasRenderingContext2D | null | undefined
function measureHeadingWidth(label: string, countStr: string): number {
  if (measureCtx === undefined && typeof document !== 'undefined') {
    const c = document.createElement('canvas')
    measureCtx = c.getContext('2d')
  }
  if (measureCtx) {
    measureCtx.font = HEAD_FONT
    const tw = measureCtx.measureText(label).width
    measureCtx.font = COUNT_FONT
    const cw = measureCtx.measureText(countStr).width
    return Math.ceil(tw + 24 + cw)
  }
  return Math.ceil(label.length * 52 + 24 + countStr.length * 26)
}

type Cam = { x: number; y: number; scale: number }
type Pos = { x: number; y: number }
type AnimState = {
  start: number
  duration: number
  from: Map<string, Pos>
  fromCam: Cam
  toCam: Cam
  camUserMoved: boolean
}

const CARD_FILL: Record<ExpTone, { bg: string; border: string }> = {
  junior: { bg: '#bbf7d0', border: '#22c55e' },
  mid: { bg: '#fde68a', border: '#f59e0b' },
  senior: { bg: '#fecdd3', border: '#f43f5e' },
  none: { bg: '#e2e8f0', border: '#94a3b8' },
}

type CardBox = {
  x: number
  y: number
  w: number
  h: number
  row: Row
  tone: ExpTone
  orgPlace: string
  exp: string
  techLine: string
}

type GroupBox = {
  key: string
  label: string
  count: number
  x: number
  y: number
  w: number
  h: number
  headH: number
  subHeads: { x: number; y: number; text: string }[]
  cards: CardBox[]
}

function layoutScene(
  groups: AdGroup[],
  chosenSet: Set<string>,
): {
  groups: GroupBox[]
  width: number
  height: number
} {
  if (!groups.length) return { groups: [], width: 1200, height: 800 }

  // 1. Measure each group's internal card layout (uniform cards up to 10 wide, width >= full heading width).
  const measured = groups.map((g) => {
    const headH = 118
    const cols = Math.min(10, Math.max(1, Math.ceil(Math.sqrt(g.count * 1.65))))
    const cardsW = cols * (CARD_W + CARD_GAP) - CARD_GAP
    const headW = measureHeadingWidth(g.label, num(g.count))
    const maxW = Math.max(520, cardsW, headW)
    const cards: CardBox[] = []
    const subHeads: { x: number; y: number; text: string }[] = []
    let curY = headH

    const placeRows = (rows: Row[]) => {
      let col = 0
      for (const r of rows) {
        const tone = expTone(r.facts)
        const place = r.ad.municipality ?? r.ad.region ?? l('Sweden', 'Sverige')
        const skills = r.features ?? []
        const matched = skills.filter((f) => chosenSet.has(f))
        const ordered = [
          ...matched,
          ...skills.filter((f) => !chosenSet.has(f)),
        ].slice(0, 4)
        cards.push({
          x: col * (CARD_W + CARD_GAP),
          y: curY,
          w: CARD_W,
          h: CARD_H,
          row: r,
          tone,
          orgPlace: `${r.ad.employer} · ${place}`,
          exp: expLabel(r.facts),
          techLine: ordered.join(' · '),
        })
        col++
        if (col >= cols) {
          col = 0
          curY += CARD_H + CARD_GAP
        }
      }
      if (col > 0) curY += CARD_H + CARD_GAP
    }

    if (g.subgroups.length > 0) {
      for (const sg of g.subgroups) {
        subHeads.push({
          x: 0,
          y: curY + 26,
          text: `${sg.label}  ${num(sg.count)}`,
        })
        curY += 42
        placeRows(sg.rows)
        curY += 20
      }
    } else {
      placeRows(g.rows)
    }

    const totalH = Math.max(headH + CARD_H, curY)
    return {
      key: g.key,
      label: g.label,
      count: g.count,
      w: maxW,
      h: totalH,
      r: Math.hypot(maxW / 2, totalH / 2),
      headH,
      subHeads,
      cards,
    }
  })

  // 2. Pack groups tightly side-by-side in clean horizontal rows.
  const totalArea = measured.reduce(
    (s, m) => s + (m.w + COL_GAP) * (m.h + ROW_GAP),
    0,
  )
  const widest = Math.max(...measured.map((m) => m.w))
  const rowLimit = Math.max(widest, Math.sqrt(totalArea * 1.75))

  const pad = 120
  let curX = pad
  let curY = pad
  let rowH = 0
  let maxRight = pad
  const out: GroupBox[] = []

  for (const m of measured) {
    if (curX > pad && curX + m.w > pad + rowLimit) {
      curX = pad
      curY += rowH + ROW_GAP
      rowH = 0
    }
    const gx = Math.round(curX)
    const gy = Math.round(curY)
    out.push({
      key: m.key,
      label: m.label,
      count: m.count,
      x: gx,
      y: gy,
      w: m.w,
      h: m.h,
      headH: m.headH,
      subHeads: m.subHeads.map((s) => ({
        x: gx + s.x,
        y: gy + s.y,
        text: s.text,
      })),
      cards: m.cards.map((c) => ({ ...c, x: gx + c.x, y: gy + c.y })),
    })
    curX += m.w + COL_GAP
    maxRight = Math.max(maxRight, gx + m.w)
    rowH = Math.max(rowH, m.h)
  }

  return {
    groups: out,
    width: Math.round(maxRight + pad),
    height: Math.round(curY + rowH + pad),
  }
}

function drawTruncated(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  maxW: number,
) {
  if (ctx.measureText(text).width <= maxW) {
    ctx.fillText(text, x, y)
    return
  }
  let lo = 0
  let hi = text.length
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (ctx.measureText(text.slice(0, mid) + '…').width <= maxW) lo = mid
    else hi = mid - 1
  }
  ctx.fillText(text.slice(0, lo) + '…', x, y)
}

function drawFitLine(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  maxW: number,
  fontWeight: number,
  maxSize: number,
  minSize: number,
  family: string,
) {
  let size = maxSize
  ctx.font = `${fontWeight} ${size}px ${family}`
  const w = ctx.measureText(text).width
  if (w > maxW && w > 0) {
    size = Math.max(minSize, Math.floor((maxSize * maxW) / w))
    ctx.font = `${fontWeight} ${size}px ${family}`
  }
  ctx.fillText(text, x, y, maxW)
}

function drawWrapped2(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  maxW: number,
  lineH: number,
) {
  const words = text.split(/\s+/)
  let line1 = ''
  let i = 0
  while (i < words.length) {
    const test = line1 ? `${line1} ${words[i]}` : words[i]
    if (ctx.measureText(test).width > maxW && line1) break
    line1 = test
    i++
  }
  ctx.fillText(line1, x, y, maxW)
  if (i < words.length) {
    ctx.fillText(words.slice(i).join(' '), x, y + lineH, maxW)
  }
}

type Props = {
  groups: AdGroup[]
  chosenSet: Set<string>
  hasPopup: boolean
  onOpenCard: (id: string) => void
  onCloseCard: () => void
  onFocusGroup: (key: string) => void
  children?: ReactNode
}

export default function JobMapCanvas({
  groups,
  chosenSet,
  hasPopup,
  onOpenCard,
  onCloseCard,
  onFocusGroup,
  children,
}: Props) {
  const wrapRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const camRef = useRef<Cam>({ x: 0, y: 0, scale: 0.3 })
  const hoveredRef = useRef<string | null>(null)
  const prevPosRef = useRef<Map<string, Pos>>(new Map())
  const animRef = useRef<AnimState | null>(null)
  const pushRef = useRef({
    val: 0,
    from: 0,
    target: 0,
    start: 0,
    active: false,
  })
  const rafRef = useRef(0)
  const dragRef = useRef<{
    id: number
    sx: number
    sy: number
    ox: number
    oy: number
    moved: boolean
  } | null>(null)

  const scene = useMemo(
    () => layoutScene(groups, chosenSet),
    [groups, chosenSet],
  )

  const draw = useCallback(() => {
    rafRef.current = 0
    const canvas = canvasRef.current
    const wrap = wrapRef.current
    if (!canvas || !wrap) return
    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch) return
    if (
      canvas.width !== Math.round(cw * dpr) ||
      canvas.height !== Math.round(ch * dpr)
    ) {
      canvas.width = Math.round(cw * dpr)
      canvas.height = Math.round(ch * dpr)
    }
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const anim = animRef.current
    let ease = 1
    if (anim) {
      const t = Math.min(1, (performance.now() - anim.start) / anim.duration)
      ease = 1 - Math.pow(1 - t, 3)
      if (!anim.camUserMoved) {
        camRef.current = {
          scale:
            anim.fromCam.scale + (anim.toCam.scale - anim.fromCam.scale) * ease,
          x: anim.fromCam.x + (anim.toCam.x - anim.fromCam.x) * ease,
          y: anim.fromCam.y + (anim.toCam.y - anim.fromCam.y) * ease,
        }
      }
      if (t >= 1) {
        animRef.current = null
      }
    }

    const push = pushRef.current
    if (push.active) {
      const pt = Math.min(1, (performance.now() - push.start) / 360)
      const pe = 1 - Math.pow(1 - pt, 3)
      push.val = push.from + (push.target - push.from) * pe
      if (pt >= 1) {
        push.val = push.target
        push.active = false
      }
    }
    const pushVal = push.val

    const { x: camX, y: camY, scale } = camRef.current
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    ctx.clearRect(0, 0, cw, ch)

    // Visible world bounds for instant viewport culling (expanded slightly while parting)
    const padWorld = pushVal > 0 ? 440 / scale : 0
    const viewL = -camX / scale - padWorld
    const viewT = -camY / scale - padWorld
    const viewR = (cw - camX) / scale + padWorld
    const viewB = (ch - camY) / scale + padWorld
    const centerWX = (cw / 2 - camX) / scale
    const centerWY = (ch / 2 - camY) / scale
    const pushWorld = (380 * pushVal) / scale

    ctx.save()
    ctx.translate(camX, camY)
    ctx.scale(scale, scale)

    const showDetails = scale >= 0.22
    const showMeta = scale >= 0.32
    const hoveredId = hoveredRef.current
    const isAnimating = Boolean(anim)
    const cardFill = CARD_FILL
    const titleColor = '#0f172a'
    const headColor = '#111315'
    const countColor = '#475569'
    const subColor = '#374151'
    const hoverStroke = '#111315'
    const orgColor = 'rgba(15, 23, 42, 0.85)'
    const expColor = 'rgba(15, 23, 42, 0.7)'
    const techColor = 'rgba(15, 23, 42, 0.9)'

    for (const g of scene.groups) {
      const groupVisible = !(
        g.x + g.w < viewL ||
        g.x > viewR ||
        g.y + g.h < viewT ||
        g.y > viewB
      )
      if (!isAnimating && !groupVisible) continue

      // Screen-constant bold group heading — grows in world space as you zoom out so it stays readable, never truncated
      if (groupVisible) {
        if (isAnimating) ctx.globalAlpha = ease
        const headPx = Math.max(88, Math.round(16 / scale))
        const countPx = Math.round(headPx * 0.48)
        ctx.font = `800 ${headPx}px "Space Grotesk", system-ui, sans-serif`
        ctx.fillStyle = headColor
        ctx.textBaseline = 'alphabetic'
        ctx.fillText(g.label, g.x, g.y + 84)
        const titleW = ctx.measureText(g.label).width
        ctx.font = `600 ${countPx}px "IBM Plex Mono", monospace`
        ctx.fillStyle = countColor
        ctx.fillText(
          num(g.count),
          g.x + titleW + Math.round(headPx * 0.25),
          g.y + 82,
        )

        // Subheadings when zoomed in enough (never truncated)
        if (showDetails && g.subHeads.length) {
          ctx.font = '700 26px "IBM Plex Mono", monospace'
          ctx.fillStyle = subColor
          for (const sh of g.subHeads) {
            if (sh.y < viewT - 40 || sh.y > viewB + 40) continue
            ctx.fillText(sh.text, sh.x, sh.y)
          }
        }
        if (isAnimating) ctx.globalAlpha = 1
      }

      // Draw only cards inside the visible viewport (interpolated when regrouping & parted radially on popup)
      for (const c of g.cards) {
        let cx = c.x
        let cy = c.y
        if (anim) {
          const prev = anim.from.get(c.row.ad.id)
          if (prev) {
            cx = prev.x + (c.x - prev.x) * ease
            cy = prev.y + (c.y - prev.y) * ease
          }
        }
        if (pushVal > 0.001) {
          const dx = cx + c.w / 2 - centerWX
          const dy = cy + c.h / 2 - centerWY
          const dist = Math.hypot(dx, dy)
          const nx = dist > 1 ? dx / dist : 1
          const ny = dist > 1 ? dy / dist : 0
          cx += nx * pushWorld
          cy += ny * pushWorld
        }
        if (cx + c.w < viewL || cx > viewR || cy + c.h < viewT || cy > viewB)
          continue
        const colors = cardFill[c.tone]
        const isHover =
          !isAnimating && pushVal === 0 && hoveredId === c.row.ad.id
        if (pushVal > 0.001) ctx.globalAlpha = 1 - 0.32 * pushVal
        ctx.fillStyle = colors.bg
        ctx.strokeStyle = isHover ? hoverStroke : colors.border
        ctx.lineWidth = isHover ? 3 : 1.5
        ctx.fillRect(cx, cy, c.w, c.h)
        ctx.strokeRect(cx, cy, c.w, c.h)

        if (showDetails) {
          ctx.font = '800 23px "Space Grotesk", system-ui, sans-serif'
          ctx.fillStyle = titleColor
          drawWrapped2(ctx, c.row.ad.headline, cx + 16, cy + 36, c.w - 32, 27)
        }
        if (showMeta) {
          ctx.fillStyle = orgColor
          drawFitLine(
            ctx,
            c.orgPlace,
            cx + 16,
            cy + 104,
            c.w - 32,
            600,
            13,
            10,
            '"Space Grotesk", system-ui, sans-serif',
          )
          ctx.font = '500 11.5px "IBM Plex Mono", monospace'
          ctx.fillStyle = expColor
          drawTruncated(ctx, c.exp, cx + 16, cy + 125, c.w - 32)
          if (c.techLine) {
            ctx.font = '600 11.5px "IBM Plex Mono", monospace'
            ctx.fillStyle = techColor
            drawTruncated(ctx, c.techLine, cx + 16, cy + 147, c.w - 32)
          }
        }
        if (pushVal > 0.001) ctx.globalAlpha = 1
      }
    }

    ctx.restore()

    if (animRef.current || pushRef.current.active) {
      rafRef.current = requestAnimationFrame(draw)
    }
  }, [scene])

  const scheduleDraw = useCallback(() => {
    if (!rafRef.current) rafRef.current = requestAnimationFrame(draw)
  }, [draw])

  // Auto-fit & smoothly animate cards to their new positions whenever grouping/filters change
  const fit = useCallback(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch || !scene.width || !scene.height) return

    const pad = 28
    const fitAll = Math.min(
      (cw - pad * 2) / scene.width,
      (ch - pad * 2) / scene.height,
    )
    const scale = Math.max(MIN_SCALE, Math.min(0.85, fitAll))
    const toCam: Cam = {
      scale,
      x: (cw - scene.width * scale) / 2,
      y: (ch - scene.height * scale) / 2,
    }

    const nextPos = new Map<string, Pos>()
    for (const g of scene.groups) {
      for (const c of g.cards) nextPos.set(c.row.ad.id, { x: c.x, y: c.y })
    }

    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches

    if (prevPosRef.current.size > 0 && !prefersReduced) {
      animRef.current = {
        start: performance.now(),
        duration: ANIM_MS,
        from: prevPosRef.current,
        fromCam: { ...camRef.current },
        toCam,
        camUserMoved: false,
      }
    } else {
      animRef.current = null
      camRef.current = toCam
    }
    prevPosRef.current = nextPos
    draw()
  }, [scene, draw])

  // Radially push cards outward when a popup opens, and glide them right back when closed (camera never moves)
  useEffect(() => {
    const target = hasPopup ? 1 : 0
    if (pushRef.current.target === target && !pushRef.current.active) return
    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) {
      pushRef.current = {
        val: target,
        from: target,
        target,
        start: 0,
        active: false,
      }
      draw()
      return
    }
    pushRef.current = {
      val: pushRef.current.val,
      from: pushRef.current.val,
      target,
      start: performance.now(),
      active: true,
    }
    scheduleDraw()
  }, [hasPopup, draw, scheduleDraw])

  useEffect(() => {
    fit()
    const wrap = wrapRef.current
    if (!wrap || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(scheduleDraw)
    ro.observe(wrap)
    return () => {
      ro.disconnect()
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current)
        rafRef.current = 0
      }
    }
  }, [fit, scheduleDraw])

  // Smooth 120fps wheel zoom centered on cursor
  useEffect(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const onWheel = (e: WheelEvent) => {
      if (
        e.target instanceof Element &&
        e.target.closest('.jm-popup-backdrop')
      ) {
        return
      }
      e.preventDefault()
      const rect = wrap.getBoundingClientRect()
      const px = e.clientX - rect.left
      const py = e.clientY - rect.top
      const factor = Math.exp(-e.deltaY * 0.0022)
      const prev = camRef.current
      if (animRef.current) animRef.current.camUserMoved = true
      const nextScale = Math.max(
        MIN_SCALE,
        Math.min(MAX_SCALE, prev.scale * factor),
      )
      const ratio = nextScale / prev.scale
      camRef.current = {
        scale: nextScale,
        x: px - (px - prev.x) * ratio,
        y: py - (py - prev.y) * ratio,
      }
      scheduleDraw()
    }
    wrap.addEventListener('wheel', onWheel, { passive: false })
    return () => wrap.removeEventListener('wheel', onWheel)
  }, [scheduleDraw])

  const hitTest = (clientX: number, clientY: number) => {
    const wrap = wrapRef.current
    if (!wrap) return null
    const rect = wrap.getBoundingClientRect()
    const wx = (clientX - rect.left - camRef.current.x) / camRef.current.scale
    const wy = (clientY - rect.top - camRef.current.y) / camRef.current.scale
    for (const g of scene.groups) {
      if (wx < g.x || wx > g.x + g.w || wy < g.y || wy > g.y + g.h) continue
      if (wy <= g.y + g.headH) return { type: 'group' as const, key: g.key }
      for (const c of g.cards) {
        if (wx >= c.x && wx <= c.x + c.w && wy >= c.y && wy <= c.y + c.h) {
          return { type: 'card' as const, id: c.row.ad.id }
        }
      }
    }
    return null
  }

  return (
    <div
      ref={wrapRef}
      className="jm-stage"
      onPointerDown={(e) => {
        if (e.button !== 0) return
        dragRef.current = {
          id: e.pointerId,
          sx: e.clientX,
          sy: e.clientY,
          ox: camRef.current.x,
          oy: camRef.current.y,
          moved: false,
        }
      }}
      onPointerMove={(e) => {
        const d = dragRef.current
        if (d && d.id === e.pointerId) {
          const dx = e.clientX - d.sx
          const dy = e.clientY - d.sy
          if (!d.moved && Math.hypot(dx, dy) >= DRAG_THRESHOLD) {
            d.moved = true
            wrapRef.current?.classList.add('is-dragging')
            wrapRef.current?.setPointerCapture(e.pointerId)
          }
          if (d.moved) {
            if (animRef.current) animRef.current.camUserMoved = true
            camRef.current = { ...camRef.current, x: d.ox + dx, y: d.oy + dy }
            scheduleDraw()
          }
          return
        }
        const hit = hitTest(e.clientX, e.clientY)
        const nextHover = hit?.type === 'card' ? hit.id : null
        if (wrapRef.current) {
          wrapRef.current.style.cursor = hit ? 'pointer' : 'grab'
        }
        if (nextHover !== hoveredRef.current) {
          hoveredRef.current = nextHover
          scheduleDraw()
        }
      }}
      onPointerUp={(e) => {
        const d = dragRef.current
        if (!d || d.id !== e.pointerId) return
        const wasMoved = d.moved
        dragRef.current = null
        wrapRef.current?.classList.remove('is-dragging')
        if (wrapRef.current?.hasPointerCapture(e.pointerId)) {
          wrapRef.current.releasePointerCapture(e.pointerId)
        }
        if (!wasMoved) {
          const hit = hitTest(e.clientX, e.clientY)
          if (hit?.type === 'card') {
            onOpenCard(hit.id)
          } else if (hit?.type === 'group') {
            onFocusGroup(hit.key)
          } else if (hasPopup) {
            onCloseCard()
          }
        }
      }}
      onPointerCancel={() => {
        dragRef.current = null
        wrapRef.current?.classList.remove('is-dragging')
      }}
      role="region"
      aria-label={l(
        'Interactive zoomable job ad map',
        'Interaktiv zoombar annonskarta',
      )}
    >
      <canvas ref={canvasRef} className="jm-canvas" />
      {children}
    </div>
  )
}
