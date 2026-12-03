/**
 * The frame every observatory report shares: the project's name and the data it shows, three
 * tabs with one question each, what the reader can follow (the slicer), the tab's charts, and
 * the ways further in. A tab is an address of its own.
 */
import type { ReactNode } from 'react'
import './theme.css'
import './longread.css'
import './report.css'

/** The page frame for a report or deep dive outside the politics and jobs products. */
export function ReportFrame({ children }: { children: ReactNode }) {
  return (
    <div className="politik politik-long">
      <div className="politik-body">
        <div className="politik-main">{children}</div>
      </div>
    </div>
  )
}
