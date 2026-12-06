/**
 * Focused reading-scale group view for the Jobs Map collection: shows original ad titles,
 * employers, locations, seniority badges, and matching technologies.
 */
import { l } from '../i18n'
import type { AdGroup, AdSubgroup } from './grouping'
import { expLabel, expTone, markLabel, num } from './labels'
import type { Row } from './model'
import { daysBetween } from './query'

type FocusProps = {
  group: AdGroup
  onBack: () => void
  href: (id: string) => string
  onOpen: (id: string) => void
  day: string
  chosenSet: Set<string>
}

function SeniorityStrip({ group }: { group: AdGroup }) {
  if (group.count === 0) return null
  const pct = (n: number) => `${(n / group.count) * 100}%`
  return (
    <div className="jm-strip" aria-hidden="true">
      {group.tones.junior > 0 && (
        <span
          className="jm-strip-seg"
          data-exp="junior"
          style={{ width: pct(group.tones.junior) }}
        />
      )}
      {group.tones.mid > 0 && (
        <span
          className="jm-strip-seg"
          data-exp="mid"
          style={{ width: pct(group.tones.mid) }}
        />
      )}
      {group.tones.senior > 0 && (
        <span
          className="jm-strip-seg"
          data-exp="senior"
          style={{ width: pct(group.tones.senior) }}
        />
      )}
      {group.tones.none > 0 && (
        <span
          className="jm-strip-seg"
          data-exp="none"
          style={{ width: pct(group.tones.none) }}
        />
      )}
    </div>
  )
}

function ReadingCard({
  row,
  href,
  onOpen,
  day,
  chosenSet,
}: {
  row: Row
  href: string
  onOpen: (id: string) => void
  day: string
  chosenSet: Set<string>
}) {
  const { ad, facts, mine } = row
  const tone = expTone(facts)
  const place =
    [ad.municipality, ad.region].filter(Boolean).join(', ') ||
    l('Place not stated', 'Ort ej angiven')
  const days = daysBetween(day, ad.application_deadline)
  const skills = row.features ?? []
  const matched = skills.filter((s) => chosenSet.has(s))
  const rest = skills.filter((s) => !chosenSet.has(s))
  const shownTech = [...matched, ...rest].slice(0, 6)
  const extraCount = Math.max(0, skills.length - shownTech.length)

  return (
    <a
      className="jm-card"
      href={href}
      data-ad-id={ad.id}
      data-exp={tone}
      onClick={(e) => {
        if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return
        e.preventDefault()
        onOpen(ad.id)
      }}
    >
      <div className="jm-card-top">
        <span className="ja-exp-tag" data-exp={tone}>
          {expLabel(facts)}
        </span>
        <span
          className="jm-card-days"
          data-soon={days != null && days >= 0 && days < 7 ? '' : undefined}
        >
          {days != null && days >= 0 ? `${days}d` : '–'}
        </span>
      </div>
      <h4 className="jm-card-title">{ad.headline}</h4>
      <p className="jm-card-employer">{ad.employer}</p>
      <p className="jm-card-place">
        {place}
        {mine && (
          <>
            {' · '}
            <span className="ja-mark" data-mark={mine}>
              {markLabel(mine)}
            </span>
          </>
        )}
      </p>
      {shownTech.length > 0 && (
        <ul className="jm-card-techs">
          {shownTech.map((t) => (
            <li key={t} data-match={chosenSet.has(t) || undefined}>
              {t}
            </li>
          ))}
          {extraCount > 0 && <li className="jm-card-more">+{extraCount}</li>}
        </ul>
      )}
    </a>
  )
}

/** Focused reading-scale view of one group, with subgroup sections and readable document cards. */
export default function JobMapFocus({
  group,
  onBack,
  href,
  onOpen,
  day,
  chosenSet,
}: FocusProps) {
  const renderSection = (sg: AdSubgroup) => (
    <section
      key={sg.key}
      className="jm-focus-sub"
      data-subgroup-key={sg.key}
      data-subgroup-count={sg.count}
    >
      <h3 className="jm-focus-sub-head">
        {sg.label} <span className="ja-count">{num(sg.count)}</span>
      </h3>
      <div className="jm-card-grid">
        {sg.rows.map((r) => (
          <ReadingCard
            key={r.ad.id}
            row={r}
            href={href(r.ad.id)}
            onOpen={onOpen}
            day={day}
            chosenSet={chosenSet}
          />
        ))}
      </div>
    </section>
  )

  return (
    <section
      className="jm-focus"
      data-group-key={group.key}
      data-group-count={group.count}
      aria-labelledby="jm-focus-title"
    >
      <header className="jm-focus-head">
        <button
          type="button"
          className="btn-quiet jm-focus-back"
          onClick={onBack}
        >
          ← {l('All groups', 'Alla grupper')}
        </button>
        <h2 id="jm-focus-title" className="jm-focus-title">
          {group.label} <span className="ja-count">{num(group.count)}</span>
        </h2>
      </header>
      <SeniorityStrip group={group} />
      {group.subgroups.length > 0 ? (
        <div className="jm-focus-subs">
          {group.subgroups.map(renderSection)}
        </div>
      ) : (
        <div className="jm-card-grid">
          {group.rows.map((r) => (
            <ReadingCard
              key={r.ad.id}
              row={r}
              href={href(r.ad.id)}
              onOpen={onOpen}
              day={day}
              chosenSet={chosenSet}
            />
          ))}
        </div>
      )}
    </section>
  )
}
