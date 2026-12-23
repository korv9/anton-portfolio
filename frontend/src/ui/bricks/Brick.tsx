/**
 * Canonical jobBricks card primitive matching the Map canvas brick anatomy:
 * sharp borderless tinted surface, bold shadowed title, muted subtitle,
 * monospace tech/meta tags bottom-left, and an accent-colored metric bottom-right.
 */
import type { MouseEvent } from 'react'

export type BrickTone = 'junior' | 'mid' | 'senior' | 'student' | 'none'

export type BrickProps = {
  tone: BrickTone
  title: string
  subtitle?: string
  tags?: string[]
  matchedTags?: Set<string>
  meta?: string
  metric?: string
  metricUnit?: string
  href?: string
  external?: boolean
  active?: boolean
  onClick?: (e: MouseEvent<HTMLElement>) => void
}

export default function Brick({
  tone,
  title,
  subtitle,
  tags,
  matchedTags,
  meta,
  metric,
  metricUnit,
  href,
  external,
  active,
  onClick,
}: BrickProps) {
  const inner = (
    <>
      <span className="jb-card-top">
        <span className="jb-card-title">{title}</span>
        {subtitle && <span className="jb-card-sub">{subtitle}</span>}
      </span>
      <span className="jb-card-bottom">
        <span className="jb-card-left">
          {tags && tags.length > 0 && (
            <span className="jb-card-tags">
              {tags.slice(0, 4).map((t, idx) => {
                const isMatched =
                  matchedTags && matchedTags.size > 0
                    ? matchedTags.has(t) || matchedTags.has(t.toLowerCase())
                    : idx < 2
                return (
                  <span
                    key={`${t}-${idx}`}
                    className={isMatched ? 'jb-tag-hi' : 'jb-tag-lo'}
                  >
                    {t}
                  </span>
                )
              })}
            </span>
          )}
          {meta && <span className="jb-card-meta">{meta}</span>}
        </span>
        {metric && (
          <span className="jb-card-metric" data-tone={tone}>
            {metric}
            {metricUnit && (
              <span className="jb-card-unit" aria-hidden="true">
                {metricUnit}
              </span>
            )}
          </span>
        )}
      </span>
    </>
  )

  if (href) {
    return (
      <a
        className="jb-card"
        data-brick={tone}
        href={href}
        target={external ? '_blank' : undefined}
        rel={external ? 'noreferrer' : undefined}
        aria-current={active ? 'true' : undefined}
        onClick={onClick}
      >
        {inner}
      </a>
    )
  }

  return (
    <button
      type="button"
      className="jb-card"
      data-brick={tone}
      aria-current={active ? 'true' : undefined}
      onClick={onClick}
    >
      {inner}
    </button>
  )
}
