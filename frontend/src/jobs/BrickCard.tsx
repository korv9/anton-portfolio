/**
 * Reusable jobBricks card matching the Map canvas brick anatomy:
 * sharp borderless tinted surface, bold shadowed title (never truncated with "..."),
 * muted subtitle, prominent monospace tech/meta tags bottom-left, and a large editorial
 * metric bottom-right. Used across Ads, Employers, Upcoming, and Contracts.
 */
import type { MouseEvent } from 'react'

export type BrickTone = 'junior' | 'mid' | 'senior' | 'none'

export type BrickCardProps = {
  tone: BrickTone
  title: string
  subtitle?: string
  tags?: string[]
  meta?: string
  metric?: string
  metricUnit?: string
  href?: string
  external?: boolean
  active?: boolean
  onClick?: (e: MouseEvent<HTMLElement>) => void
}

export default function BrickCard({
  tone,
  title,
  subtitle,
  tags,
  meta,
  metric,
  metricUnit,
  href,
  external,
  active,
  onClick,
}: BrickCardProps) {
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
              {tags.slice(0, 4).map((t, idx) => (
                <span
                  key={`${t}-${idx}`}
                  className={idx < 2 ? 'jb-tag-hi' : 'jb-tag-lo'}
                >
                  {t}
                </span>
              ))}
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

  const cls = 'jb-card'
  if (href) {
    return (
      <a
        className={cls}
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
      className={cls}
      data-brick={tone}
      aria-current={active ? 'true' : undefined}
      onClick={onClick}
    >
      {inner}
    </button>
  )
}
