import { useEffect, useRef, type ReactNode } from 'react'
import { isLongRead, type Route } from '../router'
import { projectForRoute } from './projectRegistry'
import { scrollToElement } from '../ui/scrollTo'
import './projectStructure.css'

export default function ProjectStructure({
  route,
  children,
}: {
  route: Route
  children: ReactNode
}) {
  const project = projectForRoute(route)
  // Another section of the page the reader is on glides; a page opened on a section jumps.
  const last = useRef<{ path: string; hash: string } | null>(null)
  useEffect(() => {
    const glide =
      last.current?.path === route.path && last.current.hash !== route.hash
    last.current = { path: route.path, hash: route.hash }
    const section = route.params.get('section')
    // A long read lands on its own chapters (PoliticsProduct).
    if (!project || isLongRead(route.path)) return
    if (!section && route.path === project.href) return
    const id =
      section === 'depth'
        ? `project-${project.id}-depth`
        : section
          ? `${project.id}-${section}`
          : route.path.slice(1)
    const land = () => scrollToElement(document.getElementById(id), { glide })
    const frame = requestAnimationFrame(land)
    const observer = new MutationObserver(land)
    const resize = new ResizeObserver(land)
    const main = document.getElementById('main')!
    observer.observe(main, { childList: true, subtree: true })
    resize.observe(main)
    const stop = () => {
      observer.disconnect()
      resize.disconnect()
    }
    const events = ['wheel', 'touchstart', 'keydown', 'pointerdown']
    events.forEach((event) =>
      window.addEventListener(event, stop, { passive: true }),
    )
    return () => {
      cancelAnimationFrame(frame)
      stop()
      events.forEach((event) => window.removeEventListener(event, stop))
    }
  }, [route.hash, project?.id])
  if (!project || isLongRead(route.path)) return children
  return <div className="project-structure">{children}</div>
}
