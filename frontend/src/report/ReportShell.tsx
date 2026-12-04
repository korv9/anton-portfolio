/**
 * Frame for Allegora (#fraga-lagen): provides the wide layout canvas and loading padding shared
 * with the editorial theme rules.
 */
import type { ReactNode } from 'react'
import './theme.css'
import './longread.css'
import './report.css'

/** The page frame for Allegora. */
export function ReportFrame({ children }: { children: ReactNode }) {
  return (
    <div className="politik politik-long">
      <div className="politik-body">
        <div className="politik-main">{children}</div>
      </div>
    </div>
  )
}
