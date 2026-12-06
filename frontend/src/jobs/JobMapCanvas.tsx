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
import type { TechEvaluation } from './techMatch'
import { useJsTheme } from './theme'

const CARD_W = 340
const CARD_H = 182
const CARD_RADIUS = 8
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

const OVERVIEW_DARK_FILL: Record<ExpTone, { bg: string; border: string }> = {
  junior: { bg: '#1b4738', border: '#3c7a62' },
  mid: { bg: '#473620', border: '#7a5f38' },
  senior: { bg: '#4a2632', border: '#7d4456' },
  none: { bg: '#21272d', border: '#36404a' },
}

const MATCH_ACCENT_DARK = {
  strong: '#83e6bc',
  partial: '#e5b77a',
  preferred: '#83bfff',
  outside: '#343b3f',
}

const MATCH_ACCENT_LIGHT = {
  strong: '#15803d',
  partial: '#b45309',
  preferred: '#0284c7',
  outside: '#cbd5e1',
}

function drawRoundRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number,
) {
  const rad = Math.min(r, w / 2, h / 2)
  ctx.beginPath()
  ctx.moveTo(x + rad, y)
  ctx.lineTo(x + w - rad, y)
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad)
  ctx.lineTo(x + w, y + h - rad)
  ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h)
  ctx.lineTo(x + rad, y + h)
  ctx.quadraticCurveTo(x, y + h, x, y + h - rad)
  ctx.lineTo(x, y + rad)
  ctx.quadraticCurveTo(x, y, x + rad, y)
  ctx.closePath()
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
        const wm = r.work_mode ?? r.facts?.work_mode
        const modeTag =
          wm === 'remote'
            ? l(' · Remote', ' · Distans')
            : wm === 'hybrid'
              ? l(' · Hybrid', ' · Hybrid')
              : ''
        const skills = r.features ?? []
        const matched = skills.filter((f) => chosenSet.has(f))
        const ordered = [
          ...matched,
          ...skills.filter((f) => !chosenSet.has(f)),
        ].slice(0, 3)
        cards.push({
          x: col * (CARD_W + CARD_GAP),
          y: curY,
          w: CARD_W,
          h: CARD_H,
          row: r,
          tone,
          orgPlace: `${r.ad.employer} · ${place}${modeTag}`,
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
  evalMap?: Map<string, TechEvaluation>
  hasStack?: boolean
  focusedGroupKey?: string | null
  selectedAdId?: string | null
  overviewMode?: boolean
  highlightGroupHead?: boolean
  navigateToAd?: { id: string; nonce: number } | null
  onViewportMatches?: (visibleMatchCount: number, exposedIds: string[]) => void
  children?: ReactNode
}

export default function JobMapCanvas({
  groups,
  chosenSet,
  hasPopup,
  onOpenCard,
  onCloseCard,
  onFocusGroup,
  evalMap,
  hasStack = false,
  focusedGroupKey = null,
  selectedAdId = null,
  overviewMode = false,
  highlightGroupHead = false,
  navigateToAd = null,
  onViewportMatches,
  children,
}: Props) {
  const [jsTheme] = useJsTheme()
  const isDark = jsTheme === 'dark'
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
    const cardFill = isDark ? OVERVIEW_DARK_FILL : CARD_FILL
    const matchAccent = isDark ? MATCH_ACCENT_DARK : MATCH_ACCENT_LIGHT
    const neutralBg = isDark ? '#191d20' : '#ffffff'
    const neutralHoverBg = isDark ? '#23292d' : '#f1f5f9'
    const neutralBorder = isDark ? '#343b3f' : '#cbd5e1'
    const titleColor = isDark ? '#f4f2ed' : '#111315'
    const headColor = isDark ? '#f4f2ed' : '#111315'
    const countColor = isDark ? '#9ba6ab' : '#52606d'
    const subColor = isDark ? '#c0c7ca' : '#374151'
    const hoverStroke = isDark ? '#f4f2ed' : '#111315'
    const orgColor = isDark ? '#c0c7ca' : '#374151'
    const expColor = isDark ? '#9ba6ab' : '#52606d'
    const techColor = isDark ? '#9ba6ab' : '#374151'

    const isDesktop = cw >= 840
    const exposedMinX = isDesktop ? 450 : 0
    const exposedMaxY = isDesktop ? ch : ch * 0.56
    let visibleMatchCount = 0
    const exposedIds: string[] = []

    if (isDark) {
      ctx.save()
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.fillStyle = '#101214'
      ctx.fillRect(0, 0, cw, ch)
      ctx.restore()
    }

    for (const g of scene.groups) {
      const groupVisible = !(
        g.x + g.w < viewL ||
        g.x > viewR ||
        g.y + g.h < viewT ||
        g.y > viewB
      )
      if (!isAnimating && !groupVisible) continue

      const groupMatched =
        hasStack && evalMap
          ? g.cards.reduce(
              (acc, c) => acc + (evalMap.get(c.row.ad.id)?.eligible ? 1 : 0),
              0,
            )
          : g.count
      const groupDimmed =
        Boolean(focusedGroupKey && focusedGroupKey !== g.key) ||
        Boolean(hasStack && evalMap && groupMatched === 0)

      // Group heading: quiet on Section 1, brought into focus on Section 2 ("Each card is an open role")
      if (groupVisible) {
        const isFirstGroup = g.key === scene.groups[0]?.key
        ctx.globalAlpha = isAnimating
          ? ease
          : overviewMode && highlightGroupHead && isFirstGroup
            ? 1
            : overviewMode && !highlightGroupHead && !hasStack
              ? 0.55
              : groupDimmed
                ? 0.36
                : 1
        const countLabel =
          hasStack && evalMap
            ? `${num(groupMatched)} / ${num(g.count)}`
            : num(g.count)
        let headPx = Math.max(
          isDesktop ? 64 : 28,
          Math.round((isDesktop ? 15 : 18) / scale),
        )
        if (overviewMode && !isDesktop) headPx = Math.min(headPx, 32)
        ctx.font = `700 ${headPx}px "Space Grotesk", "DM Sans", system-ui, sans-serif`
        const rawW = ctx.measureText(`${g.label} ${countLabel}`).width
        const maxHeadW = Math.max(g.w * 1.05, 520)
        if (rawW > maxHeadW && rawW > 0) {
          headPx = Math.max(30, Math.floor((headPx * maxHeadW) / rawW))
        }
        const countPx = Math.round(headPx * 0.48)
        ctx.font = `700 ${headPx}px "Space Grotesk", "DM Sans", system-ui, sans-serif`
        ctx.fillStyle =
          overviewMode && highlightGroupHead && isFirstGroup
            ? isDark
              ? '#83e6bc'
              : '#15803d'
            : headColor
        ctx.textBaseline = 'alphabetic'
        ctx.fillText(g.label, g.x, g.y + 84)
        const titleW = ctx.measureText(g.label).width
        ctx.font = `600 ${countPx}px "IBM Plex Mono", monospace`
        ctx.fillStyle =
          (hasStack && evalMap && groupMatched > 0) ||
          (overviewMode && highlightGroupHead && isFirstGroup)
            ? isDark
              ? '#83e6bc'
              : '#15803d'
            : countColor
        ctx.fillText(
          countLabel,
          g.x + titleW + Math.round(headPx * 0.22),
          g.y + 82,
        )

        if (showDetails && g.subHeads.length) {
          ctx.font = '700 26px "IBM Plex Mono", monospace'
          ctx.fillStyle = subColor
          for (const sh of g.subHeads) {
            if (sh.y < viewT - 40 || sh.y > viewB + 40) continue
            ctx.fillText(sh.text, sh.x, sh.y)
          }
        }
        ctx.globalAlpha = 1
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
        const ev = hasStack && evalMap ? evalMap.get(c.row.ad.id) : undefined
        const isSelected = selectedAdId === c.row.ad.id
        const isHover =
          !isAnimating && pushVal === 0 && hoveredId === c.row.ad.id

        // Track exposed cards and exposed matches for "Go to a match" and test introspection
        const sx1 = camX + cx * scale
        const sy1 = camY + cy * scale
        const sx2 = sx1 + c.w * scale
        const sy2 = sy1 + c.h * scale
        const inExposed = isDesktop
          ? sx2 > exposedMinX && sx1 < cw && sy2 > 64 && sy1 < exposedMaxY
          : sx1 >= -10 && sx2 <= cw + 10 && sy2 > 80 && sy1 < exposedMaxY
        if (inExposed) {
          if (exposedIds.length < 12) exposedIds.push(c.row.ad.id)
          if (ev?.eligible) visibleMatchCount++
        }

        const baseAlpha =
          focusedGroupKey && focusedGroupKey !== g.key
            ? 0.2
            : hasStack && evalMap && !ev?.eligible
              ? 0.3
              : 1
        ctx.globalAlpha =
          pushVal > 0.001 ? baseAlpha * (1 - 0.32 * pushVal) : baseAlpha

        if (overviewMode) {
          // Real advertisement cards: neutral during intro; match border + strip + reason once stack is chosen
          const accent =
            hasStack && ev?.eligible ? matchAccent[ev.tier] : neutralBorder
          ctx.fillStyle = isHover ? neutralHoverBg : neutralBg
          ctx.strokeStyle = isHover ? hoverStroke : accent
          ctx.lineWidth =
            hasStack && ev?.eligible
              ? Math.max(2.2, 2 / scale)
              : isHover
                ? Math.max(2, 1.5 / scale)
                : Math.max(1.2, 1 / scale)
          drawRoundRect(ctx, cx, cy, c.w, c.h, CARD_RADIUS)
          ctx.fill()
          ctx.stroke()

          if (hasStack && ev?.eligible) {
            ctx.fillStyle = accent
            drawRoundRect(ctx, cx + 1, cy + 1, 6, c.h - 2, 3)
            ctx.fill()
          }

          if (isSelected) {
            const ringPad = Math.max(6, 4 / scale)
            ctx.globalAlpha = 1
            ctx.strokeStyle = hoverStroke
            ctx.lineWidth = Math.max(2.6, 2 / scale)
            drawRoundRect(
              ctx,
              cx - ringPad,
              cy - ringPad,
              c.w + ringPad * 2,
              c.h + ringPad * 2,
              CARD_RADIUS + 4,
            )
            ctx.stroke()
          }

          if (showDetails) {
            const padL = hasStack && ev?.eligible ? 20 : 16
            ctx.font =
              '600 21px "Space Grotesk", "DM Sans", system-ui, sans-serif'
            ctx.fillStyle = titleColor
            drawWrapped2(
              ctx,
              c.row.ad.headline,
              cx + padL,
              cy + 34,
              c.w - padL - 14,
              26,
            )
          }
          if (showMeta) {
            const padL = hasStack && ev?.eligible ? 20 : 16
            const innerW = c.w - padL - 14
            ctx.fillStyle = orgColor
            drawFitLine(
              ctx,
              c.orgPlace,
              cx + padL,
              cy + 94,
              innerW,
              500,
              15,
              12,
              '"Space Grotesk", "DM Sans", system-ui, sans-serif',
            )
            if (c.techLine) {
              ctx.font = '500 13.5px "IBM Plex Mono", monospace'
              ctx.fillStyle = techColor
              drawTruncated(ctx, c.techLine, cx + padL, cy + 122, innerW)
            }
            if (hasStack && ev?.eligible) {
              ctx.font =
                '600 13.5px "Space Grotesk", "DM Sans", system-ui, sans-serif'
              ctx.fillStyle = matchAccent[ev.tier]
              drawTruncated(ctx, ev.explanation, cx + padL, cy + 154, innerW)
            } else {
              ctx.font = '500 13px "IBM Plex Mono", monospace'
              ctx.fillStyle = expColor
              drawTruncated(ctx, c.exp, cx + padL, cy + 154, innerW)
            }
          }
        } else {
          // Regular Map tab keeps seniority fills
          const colors = cardFill[c.tone]
          ctx.fillStyle = colors.bg
          ctx.strokeStyle = isSelected || isHover ? hoverStroke : colors.border
          ctx.lineWidth = isSelected
            ? Math.max(4, 2 / scale)
            : isHover
              ? Math.max(3, 1.5 / scale)
              : 1.5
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
        }
        ctx.globalAlpha = 1
      }
    }

    ctx.restore()

    if (overviewMode) {
      wrap.dataset.visibleCards = exposedIds.join(',')
      wrap.dataset.visibleMatches = String(visibleMatchCount)
      if (onViewportMatches) onViewportMatches(visibleMatchCount, exposedIds)
    }

    if (animRef.current || pushRef.current.active) {
      rafRef.current = requestAnimationFrame(draw)
    }
  }, [
    scene,
    isDark,
    evalMap,
    hasStack,
    focusedGroupKey,
    selectedAdId,
    overviewMode,
    highlightGroupHead,
    onViewportMatches,
  ])

  const scheduleDraw = useCallback(() => {
    if (!rafRef.current) rafRef.current = requestAnimationFrame(draw)
  }, [draw])

  // Auto-fit & smoothly animate cards to their new positions whenever grouping/filters change
  // Note: uses a ref to draw so evalMap/stack color updates NEVER trigger camera fit or movement!
  const drawRef = useRef(draw)
  drawRef.current = draw

  const computeOverviewCam = useCallback(
    (cw: number, ch: number, focusKey: string | null): Cam => {
      const isDesktop = cw >= 840
      const target =
        (focusKey ? scene.groups.find((g) => g.key === focusKey) : null) ??
        scene.groups[0] ??
        null
      if (overviewMode && target) {
        const scale = isDesktop
          ? Math.max(0.74, Math.min(0.84, cw / 1780))
          : Math.max(0.76, Math.min(0.86, (cw - 44) / CARD_W))
        if (isDesktop) {
          const targetLeft = focusKey ? 470 : 300
          const targetTop = 82
          return {
            scale,
            x: targetLeft - target.x * scale,
            y: targetTop - target.y * scale,
          }
        }
        const firstCard = target.cards[0]
        const cardX = firstCard ? firstCard.x : target.x
        const cardY = firstCard ? firstCard.y : target.y + target.headH
        return {
          scale,
          x: (cw - CARD_W * scale) / 2 - cardX * scale,
          y: 126 - cardY * scale,
        }
      }
      const pad = 28
      const fitAll = Math.min(
        (cw - pad * 2) / scene.width,
        (ch - pad * 2) / scene.height,
      )
      const scale = Math.max(MIN_SCALE, Math.min(0.85, fitAll))
      return {
        scale,
        x: (cw - scene.width * scale) / 2,
        y: (ch - scene.height * scale) / 2,
      }
    },
    [scene, overviewMode],
  )

  // Deliberate "Go to a match" navigation: glide to frame a specific card in the exposed region
  useEffect(() => {
    if (!overviewMode || !navigateToAd) return
    const wrap = wrapRef.current
    if (!wrap) return
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch) return
    let found: CardBox | null = null
    for (const g of scene.groups) {
      const hit = g.cards.find((c) => c.row.ad.id === navigateToAd.id)
      if (hit) {
        found = hit
        break
      }
    }
    if (!found) return
    const isDesktop = cw >= 840
    const scale = isDesktop
      ? Math.max(0.76, Math.min(0.86, camRef.current.scale))
      : Math.max(0.78, Math.min(0.88, (cw - 40) / CARD_W))
    const anchorX = isDesktop ? cw * 0.65 : cw * 0.5
    const anchorY = isDesktop ? ch * 0.44 : 200
    const toCam: Cam = {
      scale,
      x: anchorX - (found.x + found.w / 2) * scale,
      y: anchorY - (found.y + found.h / 2) * scale,
    }
    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) {
      animRef.current = null
      camRef.current = toCam
      drawRef.current()
    } else {
      animRef.current = {
        start: performance.now(),
        duration: 320,
        from: prevPosRef.current,
        fromCam: { ...camRef.current },
        toCam,
        camUserMoved: false,
      }
      scheduleDraw()
    }
  }, [navigateToAd, overviewMode, scene, scheduleDraw])

  const focusKeyRef = useRef(focusedGroupKey)
  focusKeyRef.current = focusedGroupKey

  const fit = useCallback(() => {
    const wrap = wrapRef.current
    if (!wrap) return
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch || !scene.width || !scene.height) return

    const toCam = computeOverviewCam(cw, ch, focusKeyRef.current)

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
    drawRef.current()
  }, [scene, computeOverviewCam])

  // Intentional camera zoom when focusedGroupKey changes (never triggered by stack edits!)
  useEffect(() => {
    if (!overviewMode) return
    const wrap = wrapRef.current
    if (!wrap) return
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch || !scene.width || !scene.height) return

    const toCam = computeOverviewCam(cw, ch, focusedGroupKey)

    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches
    if (prefersReduced) {
      animRef.current = null
      camRef.current = toCam
      drawRef.current()
    } else {
      animRef.current = {
        start: performance.now(),
        duration: 360,
        from: prevPosRef.current,
        fromCam: { ...camRef.current },
        toCam,
        camUserMoved: false,
      }
      scheduleDraw()
    }
  }, [focusedGroupKey, overviewMode, scene, computeOverviewCam, scheduleDraw])

  // Redraw immediately when stack colors, theme, heading highlight, or selected card change (camera stays frozen!)
  useEffect(() => {
    scheduleDraw()
  }, [
    evalMap,
    hasStack,
    selectedAdId,
    highlightGroupHead,
    isDark,
    scheduleDraw,
  ])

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
    if (overviewMode) return
    const wrap = wrapRef.current
    if (!wrap) return
    const onWheel = (e: WheelEvent) => {
      if (
        e.target instanceof Element &&
        (e.target.closest('.jm-popup-backdrop') ||
          e.target.closest('.nm-panel') ||
          e.target.closest('.nm-filters-popover') ||
          e.target.closest('.nm-top-bar'))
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
        if (
          e.target instanceof Element &&
          (e.target.closest('.nm-panel') ||
            e.target.closest('.nm-chapter-card') ||
            e.target.closest('.nm-filters-popover') ||
            e.target.closest('.nm-top-bar') ||
            e.target.closest('.nm-modal'))
        ) {
          return
        }
        if (overviewMode) {
          // On Overview, exposed cards are clickable without hijacking native page scroll
          dragRef.current = {
            id: e.pointerId,
            sx: e.clientX,
            sy: e.clientY,
            ox: camRef.current.x,
            oy: camRef.current.y,
            moved: false,
          }
          return
        }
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
            if (!overviewMode) {
              wrapRef.current?.classList.add('is-dragging')
              wrapRef.current?.setPointerCapture(e.pointerId)
            }
          }
          if (d.moved && !overviewMode) {
            if (animRef.current) animRef.current.camUserMoved = true
            camRef.current = { ...camRef.current, x: d.ox + dx, y: d.oy + dy }
            scheduleDraw()
          }
          return
        }
        const hit = hitTest(e.clientX, e.clientY)
        const nextHover = hit?.type === 'card' ? hit.id : null
        if (wrapRef.current) {
          wrapRef.current.style.cursor = hit
            ? 'pointer'
            : overviewMode
              ? 'default'
              : 'grab'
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
