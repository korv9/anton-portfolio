/**
 * My choices: role, level and location above the phone's jobs. It edits the filters in the address
 * at once, like every other filter; only the final action saves them for the next visit.
 */
import { l } from '../i18n'
import { BrickArrow, Chevron } from './BrickMarks'
import {
  anyFilter,
  MainRows,
  summary,
  useOneOpen,
  type Counts,
} from './FilterRows'
import { num } from './labels'
import type { Query } from './query'

type Props = {
  query: Query
  onQuery: (q: Query) => void
  counts: Counts
  /** None while the ads load. */
  total: number | null
  open: boolean
  /** Folds the rows in or out without saving. */
  onToggle: () => void
  /** Saves the choices and folds the rows in. */
  onDone: () => void
  /** Clears the filters and what is saved. */
  onClear: () => void
}

export const showJobs = (total: number | null) =>
  total == null
    ? l('Show jobs', 'Visa jobb')
    : l(
        `Show ${num(total)} ${total === 1 ? 'job' : 'jobs'}`,
        `Visa ${num(total)} jobb`,
      )

export default function QuickSetup({
  query,
  onQuery,
  counts,
  total,
  open,
  onToggle,
  onDone,
  onClear,
}: Props) {
  const row = useOneOpen()
  const chosen = summary(query)
  const title = l('My choices', 'Mina val')
  return (
    <section className="mm-setup" aria-label={title}>
      <h2>
        <button
          type="button"
          className="mm-setup-head"
          aria-expanded={open}
          onClick={onToggle}
        >
          {open ? (
            <span>{title}</span>
          ) : (
            <span className="mm-setup-sum">
              {chosen && <span className="visually-hidden">{title}: </span>}
              {chosen || title}
            </span>
          )}
          <Chevron />
        </button>
      </h2>
      {open && (
        <>
          <MainRows query={query} onQuery={onQuery} counts={counts} row={row} />
          <div className="mm-setup-foot">
            <button type="button" className="mm-go" onClick={onDone}>
              {showJobs(total)} <BrickArrow step={total} />
            </button>
            {anyFilter(query) ? (
              <button type="button" className="mm-text" onClick={onClear}>
                {l('Clear', 'Rensa')}
              </button>
            ) : (
              <button type="button" className="mm-text" onClick={onToggle}>
                {l('Not now', 'Inte nu')}
              </button>
            )}
          </div>
        </>
      )}
    </section>
  )
}
