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
import type { BrickGroup } from './mapBricks'
import type { TechEvaluation } from './techMatch'
import { useJsTheme } from './theme'

const CARD_W = 420
const CARD_H = 148
const HEAD_FONT = '800 88px "Space Grotesk", system-ui, sans-serif'
const COUNT_FONT = '600 42px "IBM Plex Mono", monospace'
const CARD_GAP = 16
const BRICK_OFFSET = Math.round((CARD_W + CARD_GAP) / 2)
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
  exiting: CardBox[]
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
  junior: { bg: '#23352c', border: '#355042' },
  mid: { bg: '#382c1f', border: '#544330' },
  senior: { bg: '#3a2425', border: '#573739' },
  none: { bg: '#26211d', border: '#3a322c' },
}

const BADGE_COLOR_DARK: Record<ExpTone, { num: string; unit: string }> = {
  junior: { num: '#8dd6b8', unit: '#679e88' },
  mid: { num: '#e0a96d', unit: '#a88052' },
  senior: { num: '#f28b82', unit: '#b86b65' },
  none: { num: '#7a7169', unit: '#7a7169' },
}

const BADGE_COLOR_LIGHT: Record<ExpTone, { num: string; unit: string }> = {
  junior: { num: '#15803d', unit: '#166534' },
  mid: { num: '#b45309', unit: '#92400e' },
  senior: { num: '#be123c', unit: '#9f1239' },
  none: { num: '#94a3b8', unit: '#94a3b8' },
}

function yearsBadgeOf(
  facts: Row['facts'],
  tone: ExpTone,
): { num: string; unit: string } {
  if (facts?.years_min != null && facts?.years_max != null) {
    return { num: `${facts.years_min}–${facts.years_max}`, unit: 'y' }
  }
  if (facts?.years != null) {
    return { num: `${facts.years}+`, unit: 'y' }
  }
  if (tone === 'junior') return { num: '0–2', unit: 'y' }
  if (tone === 'mid') return { num: '2–4', unit: 'y' }
  if (tone === 'senior') return { num: '5+', unit: 'y' }
  return { num: '—', unit: '' }
}

type CardBox = {
  id: string
  title: string
  subtitle: string
  x: number
  y: number
  w: number
  h: number
  tone: ExpTone
  orgPlace: string
  exp: string
  techLine: string
  skills: { name: string; matched: boolean }[]
  yearsBadge: { num: string; unit: string }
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
  overviewMode = false,
  brickGroups?: BrickGroup[],
): {
  groups: GroupBox[]
  width: number
  height: number
} {
  const sourceLen = brickGroups ? brickGroups.length : groups.length
  if (!sourceLen) return { groups: [], width: 1200, height: 800 }

  // 1. Measure each group's internal card layout.
  const measured = brickGroups
    ? brickGroups.map((g) => {
        const headH = overviewMode ? 0 : 118
        const cols = Math.min(
          18,
          Math.max(1, Math.ceil(Math.sqrt(g.count * 0.95))),
        )
        const hasStagger = g.count > cols
        const cardsW =
          cols * (CARD_W + CARD_GAP) -
          CARD_GAP +
          (hasStagger ? BRICK_OFFSET : 0)
        const headW = overviewMode
          ? 0
          : measureHeadingWidth(g.label, num(g.count))
        const maxW = overviewMode ? cardsW : Math.max(520, cardsW, headW)
        const cards: CardBox[] = []
        let curY = headH
        let col = 0
        let rowIdx = 0
        for (const item of g.items) {
          const staggerX = rowIdx % 2 === 1 ? BRICK_OFFSET : 0
          cards.push({
            id: item.id,
            title: item.title,
            subtitle: item.subtitle,
            x: staggerX + col * (CARD_W + CARD_GAP),
            y: curY,
            w: CARD_W,
            h: CARD_H,
            tone: item.tone,
            orgPlace: item.subtitle,
            exp: '',
            techLine: item.skills.map((s) => s.name).join(' · '),
            skills: item.skills,
            yearsBadge: item.badge,
          })
          col++
          if (col >= cols) {
            col = 0
            rowIdx++
            curY += CARD_H + CARD_GAP
          }
        }
        if (col > 0) curY += CARD_H + CARD_GAP
        const totalH = Math.max(headH + CARD_H, curY)
        return {
          key: g.key,
          label: g.label,
          count: g.count,
          w: maxW,
          h: totalH,
          r: Math.hypot(maxW / 2, totalH / 2),
          headH,
          subHeads: [] as { x: number; y: number; text: string }[],
          cards,
        }
      })
    : groups.map((g) => {
        const headH = overviewMode ? 0 : 118
        const cols = Math.min(
          18,
          Math.max(1, Math.ceil(Math.sqrt(g.count * 0.95))),
        )
        const hasStagger = g.count > cols
        const cardsW =
          cols * (CARD_W + CARD_GAP) -
          CARD_GAP +
          (hasStagger ? BRICK_OFFSET : 0)
        const headW = overviewMode
          ? 0
          : measureHeadingWidth(g.label, num(g.count))
        const maxW = overviewMode ? cardsW : Math.max(520, cardsW, headW)
        const cards: CardBox[] = []
        const subHeads: { x: number; y: number; text: string }[] = []
        let curY = headH

        const placeRows = (rows: Row[]) => {
          let col = 0
          let rowIdx = 0
          for (const r of rows) {
            const tone = expTone(r.facts)
            const place =
              r.ad.municipality ?? r.ad.region ?? l('Sweden', 'Sverige')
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
            const matchedSet = new Set(matched)
            const staggerX = rowIdx % 2 === 1 ? BRICK_OFFSET : 0
            cards.push({
              id: r.ad.id,
              title: r.ad.headline,
              subtitle: r.ad.employer,
              x: staggerX + col * (CARD_W + CARD_GAP),
              y: curY,
              w: CARD_W,
              h: CARD_H,
              tone,
              orgPlace: `${r.ad.employer} · ${place}${modeTag}`,
              exp: expLabel(r.facts),
              techLine: ordered.join(' · '),
              skills: ordered.map((name) => ({
                name,
                matched: matchedSet.has(name),
              })),
              yearsBadge: yearsBadgeOf(r.facts, tone),
            })
            col++
            if (col >= cols) {
              col = 0
              rowIdx++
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

  // 2. Pack groups with a 2D skyline packer so shorter blocks tuck underneath
  //    neighbors beside tall blocks, creating a balanced, slightly organic mosaic.
  const gapX = COL_GAP
  const gapY = overviewMode ? 240 : ROW_GAP
  const totalArea = measured.reduce(
    (s, m) => s + (m.w + gapX) * (m.h + gapY),
    0,
  )
  const widest = Math.max(...measured.map((m) => m.w))
  const binW = Math.max(widest, Math.sqrt(totalArea * 2.35))

  type SkySeg = { x: number; w: number; y: number }
  let skyline: SkySeg[] = [{ x: 0, w: binW, y: 0 }]

  const pad = 120
  let maxRight = pad
  let maxBottom = pad
  const out: GroupBox[] = []

  const spanTopY = (cx: number, w: number): number => {
    const end = cx + w
    let top = 0
    for (const seg of skyline) {
      if (seg.x < end && seg.x + seg.w > cx) {
        if (seg.y > top) top = seg.y
      }
    }
    return top
  }

  for (const m of measured) {
    let bestX = 0
    let bestY = Number.POSITIVE_INFINITY

    for (const seg of skyline) {
      const candidates = [seg.x]
      const rightAligned = seg.x + seg.w - m.w
      if (rightAligned >= 0 && rightAligned !== seg.x) {
        candidates.push(rightAligned)
      }
      for (const cx of candidates) {
        if (cx < 0 || cx + m.w > binW + 0.5) continue
        const cy = spanTopY(cx, m.w)
        if (cy < bestY - 0.5 || (Math.abs(cy - bestY) <= 0.5 && cx < bestX)) {
          bestY = cy
          bestX = cx
        }
      }
    }

    if (!Number.isFinite(bestY)) {
      bestX = 0
      bestY = spanTopY(0, m.w)
    }

    const gx = Math.round(pad + bestX)
    const gy = Math.round(pad + bestY)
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
    maxRight = Math.max(maxRight, gx + m.w)
    maxBottom = Math.max(maxBottom, gy + m.h)

    // Update skyline across [bestX, bestX + m.w + gapX].
    const occStart = bestX
    const occEnd = Math.min(binW, bestX + m.w + gapX)
    const newTop = bestY + m.h + gapY
    const nextSky: SkySeg[] = []
    for (const seg of skyline) {
      const sEnd = seg.x + seg.w
      if (sEnd <= occStart || seg.x >= occEnd) {
        nextSky.push(seg)
      } else {
        if (seg.x < occStart) {
          nextSky.push({ x: seg.x, w: occStart - seg.x, y: seg.y })
        }
        if (sEnd > occEnd) {
          nextSky.push({ x: occEnd, w: sEnd - occEnd, y: seg.y })
        }
      }
    }
    if (occEnd > occStart) {
      nextSky.push({ x: occStart, w: occEnd - occStart, y: newTop })
    }
    nextSky.sort((a, b) => a.x - b.x)
    const merged: SkySeg[] = []
    for (const seg of nextSky) {
      const prev = merged[merged.length - 1]
      if (
        prev &&
        Math.abs(prev.y - seg.y) < 1 &&
        Math.abs(prev.x + prev.w - seg.x) < 1
      ) {
        prev.w += seg.w
      } else {
        merged.push(seg)
      }
    }
    skyline = merged
  }

  return {
    groups: out,
    width: Math.round(maxRight + pad),
    height: Math.round(maxBottom + pad),
  }
}

function truncateToWidth(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxW: number,
): string {
  if (!text) return ''
  if (ctx.measureText(text).width <= maxW) return text
  let lo = 0
  let hi = text.length
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1
    if (ctx.measureText(text.slice(0, mid) + '…').width <= maxW) lo = mid
    else hi = mid - 1
  }
  return text.slice(0, lo) + '…'
}

type CachedCardText = {
  titleFont: string
  titleLines: string[]
  titleFirstOffset: number
  titleLineH: number
  titleBottomOffset: number
  subtitleText: string
  badgeUnitW: number
  badgeNumW: number
  skills: { text: string; offsetX: number; matched: boolean }[]
}

const FONT_FAMILY = '"Space Grotesk", system-ui, sans-serif'
const TITLE_TRIES: { size: number; maxLines: number; lineH: number }[] = [
  { size: 23, maxLines: 1, lineH: 26 },
  { size: 22, maxLines: 2, lineH: 25 },
  { size: 19, maxLines: 2, lineH: 22 },
  { size: 17, maxLines: 2, lineH: 20 },
  { size: 15, maxLines: 3, lineH: 18 },
  { size: 13, maxLines: 3, lineH: 16 },
]

function computeCardText(
  ctx: CanvasRenderingContext2D,
  c: CardBox,
): CachedCardText {
  const maxW = c.w - 36
  let chosen = TITLE_TRIES[TITLE_TRIES.length - 1]
  let lines: string[] = [c.title]
  for (const t of TITLE_TRIES) {
    ctx.font = `700 ${t.size}px ${FONT_FAMILY}`
    const wrapped = wrapTokens(ctx, c.title, maxW)
    lines = wrapped
    chosen = t
    if (wrapped.length <= t.maxLines) break
  }
  const titleFont = `700 ${chosen.size}px ${FONT_FAMILY}`
  const titleFirstOffset =
    lines.length === 1 ? 38 : lines.length === 2 ? 32 : 26
  const titleBottomOffset = titleFirstOffset + (lines.length - 1) * chosen.lineH

  ctx.font = `500 15px ${FONT_FAMILY}`
  const subtitleText = truncateToWidth(ctx, c.subtitle, maxW)

  let badgeUnitW = 0
  let badgeTotalW = 0
  if (c.yearsBadge.unit) {
    ctx.font = `600 18px ${FONT_FAMILY}`
    badgeUnitW = ctx.measureText(c.yearsBadge.unit).width
    badgeTotalW += badgeUnitW + 2
  }
  ctx.font = `600 40px ${FONT_FAMILY}`
  const badgeNumW = ctx.measureText(c.yearsBadge.num).width
  badgeTotalW += badgeNumW

  const skills: CachedCardText['skills'] = []
  if (c.skills.length > 0) {
    ctx.font = `600 18px ${FONT_FAMILY}`
    let tx = 18
    const maxTx = c.w - 18 - badgeTotalW - 14
    for (const sk of c.skills) {
      const sw = ctx.measureText(sk.name).width
      if (tx + sw > maxTx && tx > 18) break
      if (tx + sw > maxTx) {
        skills.push({
          text: truncateToWidth(ctx, sk.name, Math.max(24, maxTx - tx)),
          offsetX: tx,
          matched: sk.matched,
        })
        break
      }
      skills.push({ text: sk.name, offsetX: tx, matched: sk.matched })
      tx += sw + 16
    }
  }

  return {
    titleFont,
    titleLines: lines,
    titleFirstOffset,
    titleLineH: chosen.lineH,
    titleBottomOffset,
    subtitleText,
    badgeUnitW,
    badgeNumW,
    skills,
  }
}

function wrapTokens(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxW: number,
): string[] {
  const rawWords = text.trim().split(/\s+/).filter(Boolean)
  if (!rawWords.length) return ['']
  // Split only oversized single words at natural separators (-, /)
  const tokens: { text: string; joinSpace: boolean }[] = []
  for (let i = 0; i < rawWords.length; i++) {
    const w = rawWords[i]
    if (ctx.measureText(w).width > maxW && /[-/]/.test(w)) {
      const parts = w.split(/(?<=[-/])/)
      parts.forEach((p, idx) =>
        tokens.push({ text: p, joinSpace: i > 0 && idx === 0 }),
      )
    } else {
      tokens.push({ text: w, joinSpace: i > 0 })
    }
  }
  const lines: string[] = []
  let current = ''
  for (const tok of tokens) {
    const candidate = current
      ? tok.joinSpace
        ? `${current} ${tok.text}`
        : `${current}${tok.text}`
      : tok.text
    if (current && ctx.measureText(candidate).width > maxW) {
      lines.push(current)
      current = tok.text
    } else {
      current = candidate
    }
  }
  if (current) lines.push(current)
  return lines
}

type Props = {
  groups: AdGroup[]
  brickGroups?: BrickGroup[]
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
  brickGroups,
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
  const prevCardsRef = useRef<CardBox[]>([])
  const lastSizeRef = useRef<{ w: number; h: number }>({ w: 0, h: 0 })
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
  const pointersRef = useRef<Map<number, { x: number; y: number }>>(new Map())
  const pinchRef = useRef<{
    dist: number
    mx: number
    my: number
    cam: Cam
  } | null>(null)

  const scene = useMemo(
    () => layoutScene(groups, chosenSet, overviewMode, brickGroups),
    [groups, chosenSet, overviewMode, brickGroups],
  )
  const cardTextCacheRef = useRef<Map<string, CachedCardText>>(new Map())
  const headWidthCacheRef = useRef<
    Map<string, { full100: number; label100: number }>
  >(new Map())
  const hoverCheckAtRef = useRef(0)
  useEffect(() => {
    cardTextCacheRef.current.clear()
    headWidthCacheRef.current.clear()
  }, [scene])
  const groupMatchedMap = useMemo(() => {
    const m = new Map<string, number>()
    for (const g of scene.groups) {
      if (hasStack && evalMap) {
        let count = 0
        for (const c of g.cards) {
          if (evalMap.get(c.id)?.eligible) count++
        }
        m.set(g.key, count)
      } else {
        m.set(g.key, g.count)
      }
    }
    return m
  }, [scene, hasStack, evalMap])

  const draw = useCallback(() => {
    rafRef.current = 0
    const canvas = canvasRef.current
    const wrap = wrapRef.current
    if (!canvas || !wrap) return
    const cw = wrap.clientWidth
    const ch = wrap.clientHeight
    if (!cw || !ch) return
    const dpr = Math.min(window.devicePixelRatio || 1, cw < 840 ? 1.5 : 2)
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
      ease = overviewMode ? 1 - Math.pow(1 - t, 4) : 1 - Math.pow(1 - t, 3)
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
    if (isDark) {
      ctx.fillStyle = '#1a1512'
      ctx.fillRect(0, 0, cw, ch)
    } else {
      ctx.clearRect(0, 0, cw, ch)
    }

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

    const showDetails = scale >= 0.34
    const showMeta = scale >= 0.46
    const hoveredId = hoveredRef.current
    const isAnimating = Boolean(anim)
    const cardFill = isDark ? OVERVIEW_DARK_FILL : CARD_FILL
    const titleColor = isDark ? '#f4f2ed' : '#111315'
    const headColor = isDark ? '#f4f2ed' : '#111315'
    const countColor = isDark ? '#9ba6ab' : '#52606d'
    const subColor = isDark ? '#c0c7ca' : '#374151'
    const hoverStroke = isDark ? '#f4f2ed' : '#111315'
    const orgColor = isDark ? '#cbc3ba' : '#4b5563'
    const cardTextCache = cardTextCacheRef.current
    const headWidthCache = headWidthCacheRef.current
    const visibleCards: {
      c: CardBox
      cx: number
      cy: number
      alpha: number
      isSelected: boolean
      isHover: boolean
    }[] = []

    const isDesktop = cw >= 840
    const exposedMinX = isDesktop ? 450 : 0
    const exposedMaxY = isDesktop ? ch : ch * 0.56
    let visibleMatchCount = 0
    const exposedIds: string[] = []

    // Smoothly fade & shrink out cards removed by filtering
    if (anim && anim.exiting.length > 0) {
      const exitFade = Math.max(0, 1 - ease)
      if (exitFade > 0.01) {
        const shrink = 0.86 + 0.14 * exitFade
        const baseExitAlpha = overviewMode ? 0.56 : 0.9
        ctx.globalAlpha = baseExitAlpha * exitFade
        for (const c of anim.exiting) {
          if (
            c.x + c.w < viewL ||
            c.x > viewR ||
            c.y + c.h < viewT ||
            c.y > viewB
          )
            continue
          const colors = cardFill[c.tone]
          const w = c.w * shrink
          const h = c.h * shrink
          const x = c.x + (c.w - w) / 2
          const y = c.y + (c.h - h) / 2
          ctx.fillStyle = colors.bg
          ctx.strokeStyle = colors.border
          ctx.lineWidth = 1.5
          ctx.fillRect(x, y, w, h)
          ctx.strokeRect(x, y, w, h)
        }
        ctx.globalAlpha = 1
      }
    }

    for (const g of scene.groups) {
      const groupVisible = !(
        g.x + g.w < viewL ||
        g.x > viewR ||
        g.y + g.h < viewT ||
        g.y > viewB
      )
      if (!isAnimating && !groupVisible) continue

      const groupMatched = groupMatchedMap.get(g.key) ?? g.count
      const groupDimmed =
        Boolean(focusedGroupKey && focusedGroupKey !== g.key) ||
        Boolean(hasStack && evalMap && groupMatched === 0)

      // Group heading: hidden on Overview unless Step 2 highlights the lead group label; kept on Map tab
      const showOverviewHead =
        overviewMode && highlightGroupHead && g.key === scene.groups[0]?.key
      if (groupVisible && (!overviewMode || showOverviewHead)) {
        const isFirstGroup = g.key === scene.groups[0]?.key
        ctx.globalAlpha = isAnimating ? ease : groupDimmed ? 0.36 : 1
        const countLabel =
          hasStack && evalMap
            ? `${num(groupMatched)} / ${num(g.count)}`
            : num(g.count)
        let headPx = Math.max(
          isDesktop ? 64 : 28,
          Math.round((isDesktop ? 13 : 16) / scale),
        )
        if (overviewMode) headPx = Math.round((isDesktop ? 16 : 14) / scale)
        const cacheKey = `${g.key}\0${countLabel}`
        let hw = headWidthCache.get(cacheKey)
        if (!hw) {
          ctx.font =
            '700 100px "Space Grotesk", "DM Sans", system-ui, sans-serif'
          hw = {
            full100: ctx.measureText(`${g.label} ${countLabel}`).width,
            label100: ctx.measureText(g.label).width,
          }
          headWidthCache.set(cacheKey, hw)
        }
        const rawW = (hw.full100 * headPx) / 100
        const maxHeadW = Math.max(g.w * 1.05, 520)
        if (rawW > maxHeadW && rawW > 0) {
          headPx = Math.max(30, Math.floor((headPx * maxHeadW) / rawW))
        }
        const countPx = Math.round(headPx * 0.56)
        ctx.font = `700 ${headPx}px "Space Grotesk", "DM Sans", system-ui, sans-serif`
        ctx.fillStyle =
          overviewMode && highlightGroupHead && isFirstGroup
            ? isDark
              ? '#83e6bc'
              : '#15803d'
            : headColor
        ctx.textBaseline = 'alphabetic'
        const headY = overviewMode ? g.y - Math.round(headPx * 0.35) : g.y + 84
        ctx.fillText(g.label, g.x, headY)
        const titleW = (hw.label100 * headPx) / 100
        ctx.font = `600 ${countPx}px "IBM Plex Mono", monospace`
        ctx.fillStyle =
          (hasStack && evalMap && groupMatched > 0) || showOverviewHead
            ? isDark
              ? '#83e6bc'
              : '#15803d'
            : countColor
        ctx.fillText(
          countLabel,
          g.x + titleW + Math.round(headPx * 0.28),
          headY - 2,
        )

        if (showDetails && g.subHeads.length && !overviewMode) {
          ctx.font = '700 26px "IBM Plex Mono", monospace'
          ctx.fillStyle = subColor
          for (const sh of g.subHeads) {
            if (sh.y < viewT - 40 || sh.y > viewB + 40) continue
            ctx.fillText(sh.text, sh.x, sh.y)
          }
        }
        ctx.globalAlpha = 1
      }

      // Pass 1: Draw card backgrounds only (with state-change deduplication)
      let lastFill = ''
      let lastAlpha = 1
      for (const c of g.cards) {
        const prevPos = anim ? anim.from.get(c.id) : undefined
        let cx = c.x
        let cy = c.y
        if (anim && prevPos) {
          cx = prevPos.x + (c.x - prevPos.x) * ease
          cy = prevPos.y + (c.y - prevPos.y) * ease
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
        const ev = hasStack && evalMap ? evalMap.get(c.id) : undefined
        const isSelected = selectedAdId === c.id
        const isHover = !isAnimating && pushVal === 0 && hoveredId === c.id

        if (overviewMode) {
          const sx1 = camX + cx * scale
          const sy1 = camY + cy * scale
          const sx2 = sx1 + c.w * scale
          const sy2 = sy1 + c.h * scale
          const inExposed = isDesktop
            ? sx2 > exposedMinX && sx1 < cw && sy2 > 64 && sy1 < exposedMaxY
            : sx1 >= -10 && sx2 <= cw + 10 && sy2 > 80 && sy1 < exposedMaxY
          if (inExposed) {
            if (exposedIds.length < 12) exposedIds.push(c.id)
            if (ev?.eligible) visibleMatchCount++
          }
        }

        const baseAlpha = overviewMode
          ? hasStack && evalMap
            ? ev?.eligible
              ? 0.72
              : 0.14
            : 0.56
          : focusedGroupKey && focusedGroupKey !== g.key
            ? 0.2
            : hasStack && evalMap && !ev?.eligible
              ? 0.3
              : 1
        const enterAlpha = anim && !prevPos ? ease : 1
        const cardAlpha =
          (pushVal > 0.001 ? baseAlpha * (1 - 0.32 * pushVal) : baseAlpha) *
          enterAlpha
        if (cardAlpha !== lastAlpha) {
          ctx.globalAlpha = cardAlpha
          lastAlpha = cardAlpha
        }

        const bg = cardFill[c.tone].bg
        if (bg !== lastFill) {
          ctx.fillStyle = bg
          lastFill = bg
        }

        if (overviewMode) {
          const enterScale = anim && !prevPos ? 0.86 + 0.14 * ease : 1
          const w = c.w * enterScale
          const h = c.h * enterScale
          ctx.fillRect(cx + (c.w - w) / 2, cy + (c.h - h) / 2, w, h)
        } else {
          ctx.fillRect(cx, cy, c.w, c.h)
          if (showDetails || isSelected || isHover) {
            visibleCards.push({
              c,
              cx,
              cy,
              alpha: cardAlpha,
              isSelected,
              isHover,
            })
          }
        }
      }
      if (lastAlpha !== 1) ctx.globalAlpha = 1
    }

    // Pass 2 & 3: Layer-batched text & hover borders on visible cards (minimizes ctx.font changes!)
    if (!overviewMode && visibleCards.length > 0) {
      for (const v of visibleCards) {
        if (v.isSelected || v.isHover) {
          ctx.globalAlpha = v.alpha
          ctx.strokeStyle = hoverStroke
          ctx.lineWidth = v.isSelected
            ? Math.max(4, 2 / scale)
            : Math.max(3, 1.5 / scale)
          ctx.strokeRect(v.cx, v.cy, v.c.w, v.c.h)
        }
      }

      if (showDetails && visibleCards.length <= 240) {
        const layouts: CachedCardText[] = new Array(visibleCards.length)
        for (let i = 0; i < visibleCards.length; i++) {
          const c = visibleCards[i].c
          let layout = cardTextCache.get(c.id)
          if (!layout) {
            layout = computeCardText(ctx, c)
            cardTextCache.set(c.id, layout)
          }
          layouts[i] = layout
        }

        ctx.textBaseline = 'alphabetic'
        let lastFont = ''
        let lastAlpha = -1

        // Titles (crisp offset shadow + foreground)
        if (isDark) {
          ctx.fillStyle = 'rgba(0, 0, 0, 0.52)'
          for (let i = 0; i < visibleCards.length; i++) {
            const v = visibleCards[i]
            const layout = layouts[i]
            if (v.alpha !== lastAlpha) {
              ctx.globalAlpha = v.alpha
              lastAlpha = v.alpha
            }
            if (layout.titleFont !== lastFont) {
              ctx.font = layout.titleFont
              lastFont = layout.titleFont
            }
            const firstY = v.cy + layout.titleFirstOffset + 1.5
            for (let li = 0; li < layout.titleLines.length; li++) {
              ctx.fillText(
                layout.titleLines[li],
                v.cx + 18,
                firstY + li * layout.titleLineH,
              )
            }
          }
        }

        ctx.fillStyle = titleColor
        for (let i = 0; i < visibleCards.length; i++) {
          const v = visibleCards[i]
          const layout = layouts[i]
          if (v.alpha !== lastAlpha) {
            ctx.globalAlpha = v.alpha
            lastAlpha = v.alpha
          }
          if (layout.titleFont !== lastFont) {
            ctx.font = layout.titleFont
            lastFont = layout.titleFont
          }
          const firstY = v.cy + layout.titleFirstOffset
          for (let li = 0; li < layout.titleLines.length; li++) {
            ctx.fillText(
              layout.titleLines[li],
              v.cx + 18,
              firstY + li * layout.titleLineH,
            )
          }
        }

        if (showMeta && visibleCards.length <= 150) {
          // Subtitles — single font & single fillStyle!
          ctx.font = `500 15px ${FONT_FAMILY}`
          ctx.fillStyle = orgColor
          for (let i = 0; i < visibleCards.length; i++) {
            const v = visibleCards[i]
            const layout = layouts[i]
            if (v.alpha !== lastAlpha) {
              ctx.globalAlpha = v.alpha
              lastAlpha = v.alpha
            }
            const orgY = Math.min(
              v.cy + v.c.h - 48,
              v.cy + layout.titleBottomOffset + 22,
            )
            ctx.fillText(layout.subtitleText, v.cx + 18, orgY)
          }

          const badgeMap = isDark ? BADGE_COLOR_DARK : BADGE_COLOR_LIGHT

          // Badge units — single font!
          ctx.font = `600 18px ${FONT_FAMILY}`
          for (let i = 0; i < visibleCards.length; i++) {
            const v = visibleCards[i]
            if (!v.c.yearsBadge.unit) continue
            const layout = layouts[i]
            if (v.alpha !== lastAlpha) {
              ctx.globalAlpha = v.alpha
              lastAlpha = v.alpha
            }
            ctx.fillStyle = badgeMap[v.c.tone].unit
            ctx.fillText(
              v.c.yearsBadge.unit,
              v.cx + v.c.w - 18 - layout.badgeUnitW,
              v.cy + v.c.h - 20,
            )
          }

          // Badge numbers — single font!
          ctx.font = `600 40px ${FONT_FAMILY}`
          for (let i = 0; i < visibleCards.length; i++) {
            const v = visibleCards[i]
            const layout = layouts[i]
            if (v.alpha !== lastAlpha) {
              ctx.globalAlpha = v.alpha
              lastAlpha = v.alpha
            }
            const rightX =
              v.cx +
              v.c.w -
              18 -
              (v.c.yearsBadge.unit ? layout.badgeUnitW + 2 : 0)
            ctx.fillStyle = badgeMap[v.c.tone].num
            ctx.fillText(
              v.c.yearsBadge.num,
              rightX - layout.badgeNumW,
              v.cy + v.c.h - 20,
            )
          }

          // Skills — single font!
          ctx.font = `600 18px ${FONT_FAMILY}`
          const matchedCol = isDark ? '#60a5fa' : '#2563eb'
          const plainCol = isDark ? '#ece6df' : '#1f242b'
          let lastSkillCol = ''
          for (let i = 0; i < visibleCards.length; i++) {
            const v = visibleCards[i]
            const layout = layouts[i]
            if (layout.skills.length === 0) continue
            if (v.alpha !== lastAlpha) {
              ctx.globalAlpha = v.alpha
              lastAlpha = v.alpha
            }
            const bottomY = v.cy + v.c.h - 20
            for (const sk of layout.skills) {
              const col = sk.matched ? matchedCol : plainCol
              if (col !== lastSkillCol) {
                ctx.fillStyle = col
                lastSkillCol = col
              }
              ctx.fillText(sk.text, v.cx + sk.offsetX, bottomY)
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
    groupMatchedMap,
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
    (cw: number, ch: number, _focusKey: string | null): Cam => {
      const pad = overviewMode ? 18 : 28
      const fitAll = Math.min(
        (cw - pad * 2) / scene.width,
        (ch - pad * 2) / scene.height,
      )
      const scale = Math.max(
        overviewMode ? 0.005 : MIN_SCALE,
        Math.min(0.85, fitAll),
      )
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
      const hit = g.cards.find((c) => c.id === navigateToAd.id)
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
        exiting: [],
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
    const nextCards: CardBox[] = []
    for (const g of scene.groups) {
      for (const c of g.cards) {
        nextPos.set(c.id, { x: c.x, y: c.y })
        nextCards.push(c)
      }
    }

    const prefersReduced =
      typeof matchMedia !== 'undefined' &&
      matchMedia('(prefers-reduced-motion: reduce)').matches

    if (prevPosRef.current.size > 0 && !prefersReduced) {
      const exiting = prevCardsRef.current.filter((c) => !nextPos.has(c.id))
      animRef.current = {
        start: performance.now(),
        duration: overviewMode ? 720 : ANIM_MS,
        from: prevPosRef.current,
        exiting,
        fromCam: { ...camRef.current },
        toCam,
        camUserMoved: false,
      }
    } else {
      animRef.current = null
      camRef.current = toCam
    }
    prevPosRef.current = nextPos
    prevCardsRef.current = nextCards
    lastSizeRef.current = { w: cw, h: ch }
    drawRef.current()
  }, [scene, computeOverviewCam, overviewMode])

  const prevFocusRef = useRef(focusedGroupKey)
  // Intentional camera zoom when focusedGroupKey actually changes (never clobbers scene regrouping!)
  useEffect(() => {
    if (!overviewMode || prevFocusRef.current === focusedGroupKey) return
    prevFocusRef.current = focusedGroupKey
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
        duration: 420,
        from: prevPosRef.current,
        exiting: [],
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
    const ro = new ResizeObserver(() => {
      const cw = wrap.clientWidth
      const ch = wrap.clientHeight
      if (
        overviewMode &&
        (cw !== lastSizeRef.current.w || ch !== lastSizeRef.current.h)
      ) {
        fit()
      } else {
        scheduleDraw()
      }
    })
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
          return { type: 'card' as const, id: c.id }
        }
      }
    }
    return null
  }

  const zoomBy = useCallback(
    (factor: number) => {
      const wrap = wrapRef.current
      if (!wrap) return
      const rect = wrap.getBoundingClientRect()
      const px = rect.width / 2
      const py = rect.height / 2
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
    },
    [scheduleDraw],
  )

  return (
    <div
      ref={wrapRef}
      className="jm-stage"
      onPointerDown={(e) => {
        if (overviewMode || (e.pointerType === 'mouse' && e.button !== 0))
          return
        if (
          e.target instanceof Element &&
          (e.target.closest('.nm-panel') ||
            e.target.closest('.nm-chapter-card') ||
            e.target.closest('.nm-filters-popover') ||
            e.target.closest('.nm-top-bar') ||
            e.target.closest('.nm-modal') ||
            e.target.closest('.jb-zoom-controls') ||
            e.target.closest('.jb-mobile-mode-btn') ||
            e.target.closest('.jm-editorial-rail') ||
            e.target.closest('.jm-editorial-collapsed'))
        ) {
          return
        }
        pointersRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
        if (pointersRef.current.size === 2) {
          // Enter 2-finger pinch-to-zoom & pan
          dragRef.current = null
          const pts = Array.from(pointersRef.current.values())
          const dist = Math.max(
            1,
            Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y),
          )
          pinchRef.current = {
            dist,
            mx: (pts[0].x + pts[1].x) / 2,
            my: (pts[0].y + pts[1].y) / 2,
            cam: { ...camRef.current },
          }
          wrapRef.current?.classList.add('is-dragging')
          return
        }
        if (pointersRef.current.size === 1) {
          dragRef.current = {
            id: e.pointerId,
            sx: e.clientX,
            sy: e.clientY,
            ox: camRef.current.x,
            oy: camRef.current.y,
            moved: false,
          }
        }
      }}
      onPointerMove={(e) => {
        if (overviewMode) return
        if (pointersRef.current.has(e.pointerId)) {
          pointersRef.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
        }
        const pinch = pinchRef.current
        if (pinch && pointersRef.current.size >= 2) {
          const wrap = wrapRef.current
          if (!wrap) return
          const rect = wrap.getBoundingClientRect()
          const pts = Array.from(pointersRef.current.values())
          const dist = Math.max(
            1,
            Math.hypot(pts[1].x - pts[0].x, pts[1].y - pts[0].y),
          )
          const mx = (pts[0].x + pts[1].x) / 2
          const my = (pts[0].y + pts[1].y) / 2
          const startPx = pinch.mx - rect.left
          const startPy = pinch.my - rect.top
          const curPx = mx - rect.left
          const curPy = my - rect.top
          if (animRef.current) animRef.current.camUserMoved = true
          const nextScale = Math.max(
            MIN_SCALE,
            Math.min(MAX_SCALE, pinch.cam.scale * (dist / pinch.dist)),
          )
          const ratio = nextScale / pinch.cam.scale
          camRef.current = {
            scale: nextScale,
            x: curPx - (startPx - pinch.cam.x) * ratio,
            y: curPy - (startPy - pinch.cam.y) * ratio,
          }
          scheduleDraw()
          return
        }
        const d = dragRef.current
        if (d && d.id === e.pointerId) {
          const dx = e.clientX - d.sx
          const dy = e.clientY - d.sy
          const threshold = e.pointerType === 'touch' ? 12 : DRAG_THRESHOLD
          if (!d.moved && Math.hypot(dx, dy) >= threshold) {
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
        if (e.pointerType !== 'mouse') return
        const now = performance.now()
        if (now - hoverCheckAtRef.current < 32) return
        hoverCheckAtRef.current = now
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
        if (overviewMode) return
        pointersRef.current.delete(e.pointerId)
        if (pinchRef.current) {
          if (pointersRef.current.size < 2) {
            pinchRef.current = null
            wrapRef.current?.classList.remove('is-dragging')
            if (pointersRef.current.size === 1) {
              const [[remId, remPos]] = Array.from(
                pointersRef.current.entries(),
              )
              dragRef.current = {
                id: remId,
                sx: remPos.x,
                sy: remPos.y,
                ox: camRef.current.x,
                oy: camRef.current.y,
                moved: true,
              }
            }
          }
          return
        }
        const d = dragRef.current
        if (!d || d.id !== e.pointerId) return
        const wasMoved = d.moved
        dragRef.current = null
        wrapRef.current?.classList.remove('is-dragging')
        if (wrapRef.current?.hasPointerCapture(e.pointerId)) {
          wrapRef.current.releasePointerCapture(e.pointerId)
        }
        if (!wasMoved) {
          if (e.pointerType !== 'mouse') return
          const now = performance.now()
          if (now - hoverCheckAtRef.current < 32) return
          hoverCheckAtRef.current = now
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
      onPointerCancel={(e) => {
        pointersRef.current.delete(e.pointerId)
        if (pointersRef.current.size < 2) pinchRef.current = null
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
      {!overviewMode && (
        <div
          className="jb-zoom-controls"
          aria-label={l('Zoom controls', 'Zoomkontroller')}
        >
          <button
            type="button"
            aria-label={l('Zoom in', 'Zooma in')}
            onClick={() => zoomBy(1.45)}
          >
            +
          </button>
          <button
            type="button"
            aria-label={l('Zoom out', 'Zooma ut')}
            onClick={() => zoomBy(1 / 1.45)}
          >
            −
          </button>
          <button
            type="button"
            aria-label={l('Fit all', 'Visa allt')}
            onClick={() => fit()}
          >
            {l('Fit', 'Allt')}
          </button>
        </div>
      )}
      {children}
    </div>
  )
}
