/**
 * Map-style brick cluster: crisp group heading + monospace count above
 * running-bond staggered rows of <Brick /> items.
 */
import type { ReactNode } from 'react'

export type BrickClusterProps = {
  id?: string
  title: string
  count?: number | string
  /** Bricks grouped into visual rows; odd-indexed rows automatically stagger right. */
  rows: ReactNode[][]
}

export default function BrickCluster({
  id,
  title,
  count,
  rows,
}: BrickClusterProps) {
  return (
    <section className="jb-cluster" id={id} aria-label={title}>
      <h2 className="jb-cluster-head">
        {title}{' '}
        {count !== undefined && (
          <span className="jb-cluster-count">{count}</span>
        )}
      </h2>
      <div className="jb-brick-rows">
        {rows.map((row, idx) => (
          <div
            key={idx}
            className={
              idx % 2 === 1
                ? 'jb-brick-row jb-brick-row-stagger'
                : 'jb-brick-row'
            }
          >
            {row}
          </div>
        ))}
      </div>
    </section>
  )
}
