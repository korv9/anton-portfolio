/**
 * Playful kinetic typographic backdrop for #jobs: a subtle grid of repeated "job" words across the
 * canvas that gently scatter and dodge away from the cursor with spring-back physics. Runs on a
 * single <canvas> and sleeps when idle or when prefers-reduced-motion is enabled.
 */
import { useEffect, useRef } from 'react'

type Particle = {
  ox: number
  oy: number
  x: number
  y: number
  vx: number
  vy: number
  rot: number
  vrot: number
  accent: boolean
}

const RADIUS = 380
const FORCE = 2.4
const SPRING = 0.008
const DAMP = 0.94

export default function JobBackdrop() {
  const ref = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = ref.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches
    let width = 0
    let height = 0
    let dpr = 1
    let particles: Particle[] = []
    let mx = -9999
    let my = -9999
    let raf = 0
    let awake = false

    const buildGrid = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2)
      width = window.innerWidth
      height = window.innerHeight
      canvas.width = Math.round(width * dpr)
      canvas.height = Math.round(height * dpr)
      canvas.style.width = `${width}px`
      canvas.style.height = `${height}px`

      const stepX = 148
      const stepY = 96
      const next: Particle[] = []
      let idx = 0
      for (let y = 24; y < height + stepY; y += stepY) {
        const offset = Math.floor(y / stepY) % 2 === 0 ? 0 : stepX / 2
        for (let x = -stepX / 2 + offset; x < width + stepX; x += stepX) {
          next.push({
            ox: x,
            oy: y,
            x,
            y,
            vx: 0,
            vy: 0,
            rot: 0,
            vrot: 0,
            accent: idx % 17 === 0,
          })
          idx++
        }
      }
      particles = next
    }

    const draw = () => {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, width, height)
      ctx.font = '600 15px "Space Grotesk", sans-serif'
      ctx.textAlign = 'center'
      ctx.textBaseline = 'middle'

      let moving = false
      for (const p of particles) {
        if (!reduced) {
          const dx = p.x - mx
          const dy = p.y - my
          const distSq = dx * dx + dy * dy
          if (distSq < RADIUS * RADIUS && distSq > 0.01) {
            const dist = Math.sqrt(distSq)
            const push = ((RADIUS - dist) / RADIUS) ** 1.2 * FORCE
            p.vx += (dx / dist) * push
            p.vy += (dy / dist) * push
            p.vrot += (dx > 0 ? 1 : -1) * push * 0.003
          }
          p.vx += (p.ox - p.x) * SPRING
          p.vy += (p.oy - p.y) * SPRING
          p.vrot += (0 - p.rot) * SPRING
          p.vx *= DAMP
          p.vy *= DAMP
          p.vrot *= DAMP
          p.x += p.vx
          p.y += p.vy
          p.rot += p.vrot
          if (
            Math.abs(p.vx) > 0.04 ||
            Math.abs(p.vy) > 0.04 ||
            Math.abs(p.x - p.ox) > 0.1 ||
            Math.abs(p.y - p.oy) > 0.1
          ) {
            moving = true
          }
        }

        const displaced = Math.hypot(p.x - p.ox, p.y - p.oy)
        const alpha = p.accent
          ? Math.min(0.28, 0.13 + displaced * 0.002)
          : Math.min(0.22, 0.085 + displaced * 0.0018)

        ctx.save()
        ctx.translate(p.x, p.y)
        if (Math.abs(p.rot) > 0.002) ctx.rotate(p.rot)
        ctx.fillStyle = p.accent
          ? `rgba(22, 163, 74, ${alpha.toFixed(3)})`
          : `rgba(17, 19, 21, ${alpha.toFixed(3)})`
        ctx.fillText('job', 0, 0)
        ctx.restore()
      }

      if (moving && !document.hidden) {
        raf = requestAnimationFrame(draw)
      } else {
        awake = false
      }
    }

    const wake = () => {
      if (reduced || awake || document.hidden) return
      awake = true
      raf = requestAnimationFrame(draw)
    }

    const onMove = (e: PointerEvent) => {
      mx = e.clientX
      my = e.clientY
      wake()
    }
    const onLeave = () => {
      mx = -9999
      my = -9999
      wake()
    }
    const onResize = () => {
      buildGrid()
      draw()
    }

    buildGrid()
    draw()
    window.addEventListener('pointermove', onMove, { passive: true })
    window.addEventListener('pointerleave', onLeave)
    window.addEventListener('resize', onResize)
    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('pointermove', onMove)
      window.removeEventListener('pointerleave', onLeave)
      window.removeEventListener('resize', onResize)
    }
  }, [])

  return <canvas ref={ref} className="ja-backdrop" aria-hidden="true" />
}
