/**
 * First section on Overview: "New jobs matching your stack" / "Nya jobb som matchar din stack".
 * Uses the exact same matching eligibility, Europe/Stockholm calendar window, cross-posting
 * deduplication, and ordering as the full filtered Ads view.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import type { Delivered, Mine, Row } from './data'
import { clock, day as fmtDay, expTone, num } from './labels'
import { inPublishedWindow, matchReason, sourceSummary } from './newMatches'
import {
  demoPreferences,
  MATCH_WINDOWS,
  type MatchWindow,
  type UserPreferences,
} from './preferences'
import {
  DEFAULT_QUERY,
  freshnessAt,
  LEVELS,
  search as searchRows,
} from './query'
import { ALL_SWEDEN, DEFAULT_PLACE } from './scope'
import './new-matches.css'

const WINDOW_LABELS: Record<MatchWindow, [string, string]> = {
  '1': ['Today', 'I dag'],
  '7': ['Last 7 days', 'Senaste 7 dagarna'],
  '30': ['Last 30 days', 'Senaste 30 dagarna'],
}

const WINDOW_PHRASE: Record<MatchWindow, [string, string]> = {
  '1': ['today', 'i dag'],
  '7': ['in the last 7 days', 'senaste 7 dagarna'],
  '30': ['in the last 30 days', 'senaste 30 dagarna'],
}

const LEVEL_NAMES: Record<string, [string, string]> = {
  early_career: ['Junior (0–2 yrs)', 'Junior (0–2 år)'],
  up_to_3: ['0–3 years', '0–3 år'],
  junior: ['Says junior', 'Nämner junior'],
  not_senior: ['Not senior', 'Inte senior'],
}

type Props = {
  data: Delivered
  rows: Row[]
  day: string
  prefs: UserPreferences
  onPrefs: (next: UserPreferences) => void
  prefsSynced: boolean
  owner: boolean
  onOpenAd: (id: string) => void
  onMark: (id: string, mark: Mine | undefined) => void
  onViewAll: () => void
  onSignIn: () => void
}

export default function NewMatchesHero({
  data,
  rows,
  day,
  prefs,
  onPrefs,
  prefsSynced,
  owner,
  onOpenAd,
  onMark,
  onViewAll,
  onSignIn,
}: Props) {
  const [editing, setEditing] = useState(false)
  const [skillInput, setSkillInput] = useState('')

  const featuresUnavailable =
    data.missing.includes('features') || data.features.features.length === 0
  const catalogue = data.features.features

  const matches = useMemo(() => {
    if (featuresUnavailable || !prefs.stack.length) return []
    return searchRows(
      rows,
      {
        ...DEFAULT_QUERY,
        stack: prefs.stack.join(','),
        place: prefs.place,
        level: prefs.level,
        role: prefs.role,
        work: prefs.work,
        no_clearance: prefs.no_clearance,
        pub: prefs.window,
        match: '1',
      },
      day,
    )
  }, [rows, prefs, day, featuresUnavailable])

  // Open matching vacancies with no reliable publication date, discovered within the selected window.
  const newlyDiscovered = useMemo(() => {
    if (featuresUnavailable || !prefs.stack.length) return []
    return searchRows(
      rows,
      {
        ...DEFAULT_QUERY,
        stack: prefs.stack.join(','),
        place: prefs.place,
        level: prefs.level,
        role: prefs.role,
        work: prefs.work,
        no_clearance: prefs.no_clearance,
        match: '1',
      },
      day,
    ).filter(
      (r) =>
        !r.ad.published &&
        inPublishedWindow(r.ad.first_seen, prefs.window, day),
    )
  }, [rows, prefs, day, featuresUnavailable])

  const preview = matches.slice(0, 5)
  const total = matches.length

  const placeOptions = useMemo(() => {
    const counties = new Set<string>()
    const cities = new Set<string>()
    for (const r of rows) {
      if (r.ad.region) counties.add(r.ad.region)
      if (r.ad.municipality) cities.add(r.ad.municipality)
    }
    return {
      counties: [...counties].sort((a, b) => a.localeCompare(b, 'sv')),
      cities: [...cities].sort((a, b) => a.localeCompare(b, 'sv')),
    }
  }, [rows])

  const addSkill = (name: string) => {
    const hit = catalogue.find(
      (f) => f.name.toLowerCase() === name.trim().toLowerCase(),
    )
    const canonical = hit?.name ?? name.trim()
    if (!canonical || prefs.stack.includes(canonical)) {
      setSkillInput('')
      return
    }
    onPrefs({ ...prefs, stack: [...prefs.stack, canonical] })
    setSkillInput('')
  }

  const toggleSkill = (name: string) => {
    const next = prefs.stack.includes(name)
      ? prefs.stack.filter((s) => s !== name)
      : [...prefs.stack, name]
    onPrefs({ ...prefs, stack: next })
  }

  const placeLabel =
    prefs.place === ALL_SWEDEN
      ? l('All of Sweden', 'Hela Sverige')
      : prefs.place || DEFAULT_PLACE
  const levelLabel = prefs.level
    ? l(...(LEVEL_NAMES[prefs.level] ?? [prefs.level, prefs.level]))
    : ''
  const scopeParts = [
    placeLabel,
    ...(levelLabel ? [levelLabel] : []),
    ...(prefs.stack.length ? [prefs.stack.join(', ')] : []),
  ]
  const refreshedAt = clock(freshnessAt(data), day)
  const topCatalogue = catalogue.slice(0, 12)

  return (
    <section
      className="nm-hero"
      aria-labelledby="nm-hero-heading"
      data-match-total={prefs.stack.length && !featuresUnavailable ? total : ''}
      data-newly-discovered={
        prefs.stack.length && !featuresUnavailable ? newlyDiscovered.length : ''
      }
    >
      <div className="nm-head">
        <div>
          <h2 id="nm-hero-heading" className="nm-title">
            {l(
              'New jobs matching your stack',
              'Nya jobb som matchar din stack',
            )}
          </h2>
          <p className="nm-refresh">
            {l(
              `Last refresh ${refreshedAt}`,
              `Senaste uppdatering ${refreshedAt}`,
            )}
            {' · '}
            {owner && prefsSynced
              ? l('Synced to account', 'Synkad till konto')
              : l('Saved in this browser', 'Sparat i webbläsaren')}
          </p>
        </div>

        <div className="nm-head-actions">
          <div
            className="ja-seg"
            role="group"
            aria-label={l('Time window', 'Tidsperiod')}
          >
            {MATCH_WINDOWS.map((w) => (
              <button
                key={w}
                type="button"
                className="ja-seg-btn"
                aria-pressed={prefs.window === w}
                onClick={() => onPrefs({ ...prefs, window: w })}
              >
                {l(...WINDOW_LABELS[w])}
              </button>
            ))}
          </div>
          {prefs.stack.length > 0 && (
            <button
              type="button"
              className="btn-quiet nm-edit-btn"
              aria-expanded={editing}
              onClick={() => setEditing((v) => !v)}
            >
              {editing
                ? l('Done', 'Klar')
                : l('Edit preferences', 'Ändra inställningar')}
            </button>
          )}
        </div>
      </div>

      {featuresUnavailable ? (
        <div className="nm-state" role="status">
          <p>
            {l(
              'Technology matching data is temporarily unavailable for this release.',
              'Teknikdata för matchning är tillfälligt otillgänglig i den här publiceringen.',
            )}
          </p>
        </div>
      ) : prefs.stack.length === 0 ? (
        <div className="nm-onboard">
          <p className="nm-onboard-lead">
            {l(
              'Pick your technologies to see newly published vacancies that match your stack, or try the demo profile.',
              'Välj dina tekniker för att se nyöppnade jobb som matchar din stack, eller testa demoprofilen.',
            )}
          </p>
          <div className="nm-picker-row">
            <input
              type="search"
              className="nm-skill-input"
              list="nm-skill-catalogue"
              value={skillInput}
              placeholder={l('Add a technology…', 'Lägg till teknik…')}
              aria-label={l('Add a technology', 'Lägg till teknik')}
              onChange={(e) => {
                const val = e.target.value
                if (
                  catalogue.some(
                    (f) => f.name.toLowerCase() === val.toLowerCase(),
                  )
                ) {
                  addSkill(val)
                } else {
                  setSkillInput(val)
                }
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && skillInput.trim()) {
                  e.preventDefault()
                  addSkill(skillInput)
                }
              }}
            />
            <datalist id="nm-skill-catalogue">
              {catalogue.map((f) => (
                <option key={f.name} value={f.name} />
              ))}
            </datalist>
            <button
              type="button"
              className="btn-quiet"
              onClick={() => onPrefs(demoPreferences(catalogue))}
            >
              {l('Try demo profile', 'Testa demoprofil')}
            </button>
          </div>
          <ul
            className="ja-tags nm-quick-tags"
            aria-label={l('Common technologies', 'Vanliga tekniker')}
          >
            {topCatalogue.map((f) => (
              <li key={f.name}>
                <button type="button" onClick={() => toggleSkill(f.name)}>
                  + {f.name}
                </button>
              </li>
            ))}
          </ul>
        </div>
      ) : (
        <>
          <div className="nm-lead-row">
            <p className="nm-lead">
              <button
                type="button"
                className="nm-count-link"
                onClick={onViewAll}
              >
                {num(total)}
              </button>{' '}
              {total === 1
                ? l(
                    `new job matching your stack ${WINDOW_PHRASE[prefs.window][0]}`,
                    `nytt jobb som matchar din stack ${WINDOW_PHRASE[prefs.window][1]}`,
                  )
                : l(
                    `new jobs matching your stack ${WINDOW_PHRASE[prefs.window][0]}`,
                    `nya jobb som matchar din stack ${WINDOW_PHRASE[prefs.window][1]}`,
                  )}
            </p>
            <p className="nm-scope">
              {scopeParts.join(' · ')}
              {newlyDiscovered.length > 0 && (
                <>
                  {' · '}
                  <span className="nm-discovered-note">
                    {l(
                      `+${num(newlyDiscovered.length)} newly discovered (no pub date)`,
                      `+${num(newlyDiscovered.length)} nyligen upptäckta (utan publiceringsdatum)`,
                    )}
                  </span>
                </>
              )}
            </p>
          </div>

          {editing && (
            <div
              className="nm-editor"
              role="region"
              aria-label={l('Match preferences', 'Matchningsinställningar')}
            >
              <div className="nm-editor-grid">
                <label className="nm-editor-field">
                  <span className="ja-label">{l('Location', 'Plats')}</span>
                  <select
                    aria-label={l('Preferred location', 'Önskad plats')}
                    value={prefs.place}
                    onChange={(e) =>
                      onPrefs({ ...prefs, place: e.target.value })
                    }
                  >
                    <option value="">
                      {DEFAULT_PLACE} ({l('default', 'standard')})
                    </option>
                    <option value={ALL_SWEDEN}>
                      {l('All of Sweden', 'Hela Sverige')}
                    </option>
                    <optgroup label={l('Counties', 'Län')}>
                      {placeOptions.counties.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </optgroup>
                    <optgroup label={l('Municipalities', 'Kommuner')}>
                      {placeOptions.cities.map((c) => (
                        <option key={c} value={c}>
                          {c}
                        </option>
                      ))}
                    </optgroup>
                  </select>
                </label>

                <label className="nm-editor-field">
                  <span className="ja-label">
                    {l('Experience level', 'Erfarenhetsnivå')}
                  </span>
                  <select
                    aria-label={l('Preferred experience', 'Önskad erfarenhet')}
                    value={prefs.level}
                    onChange={(e) =>
                      onPrefs({ ...prefs, level: e.target.value })
                    }
                  >
                    <option value="">{l('Any level', 'Alla nivåer')}</option>
                    {LEVELS.map((lv) => (
                      <option key={lv} value={lv}>
                        {l(...(LEVEL_NAMES[lv] ?? [lv, lv]))}
                      </option>
                    ))}
                  </select>
                </label>

                <label className="nm-editor-field">
                  <span className="ja-label">
                    {l('Add technology', 'Lägg till teknik')}
                  </span>
                  <input
                    type="search"
                    list="nm-edit-catalogue"
                    value={skillInput}
                    placeholder={l('Python, SQL…', 'Python, SQL…')}
                    onChange={(e) => {
                      const val = e.target.value
                      if (
                        catalogue.some(
                          (f) => f.name.toLowerCase() === val.toLowerCase(),
                        )
                      ) {
                        addSkill(val)
                      } else {
                        setSkillInput(val)
                      }
                    }}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && skillInput.trim()) {
                        e.preventDefault()
                        addSkill(skillInput)
                      }
                    }}
                  />
                  <datalist id="nm-edit-catalogue">
                    {catalogue
                      .filter((f) => !prefs.stack.includes(f.name))
                      .map((f) => (
                        <option key={f.name} value={f.name} />
                      ))}
                  </datalist>
                </label>
              </div>

              <div className="nm-editor-stack">
                <ul className="ja-tags">
                  {prefs.stack.map((s) => (
                    <li key={s}>
                      <button
                        type="button"
                        aria-label={l(`Remove ${s}`, `Ta bort ${s}`)}
                        onClick={() => toggleSkill(s)}
                      >
                        {s} <span aria-hidden="true">×</span>
                      </button>
                    </li>
                  ))}
                </ul>
                <div className="nm-editor-foot">
                  <button
                    type="button"
                    className="btn-text"
                    onClick={() => onPrefs({ ...prefs, stack: [] })}
                  >
                    {l('Clear stack', 'Rensa stack')}
                  </button>
                  {!owner && (
                    <button
                      type="button"
                      className="btn-text"
                      onClick={onSignIn}
                    >
                      {l('Sign in to sync across devices', 'Logga in för synk')}
                    </button>
                  )}
                </div>
              </div>
            </div>
          )}

          {total === 0 ? (
            <div className="nm-zero">
              <p>
                {l(
                  'No newly published open vacancies match these preferences in this period.',
                  'Inga nyöppnade annonser matchar dessa inställningar under den här perioden.',
                )}
              </p>
              <div className="nm-zero-actions">
                {prefs.window !== '30' && (
                  <button
                    type="button"
                    className="btn-quiet"
                    onClick={() => onPrefs({ ...prefs, window: '30' })}
                  >
                    {l('Widen to last 30 days', 'Utöka till 30 dagar')}
                  </button>
                )}
                <button
                  type="button"
                  className="btn-quiet"
                  onClick={() => setEditing(true)}
                >
                  {l('Edit preferences', 'Ändra inställningar')}
                </button>
              </div>
            </div>
          ) : (
            <>
              <ul
                className="nm-cards"
                aria-label={l('Top matching new jobs', 'Bästa nya matchningar')}
              >
                {preview.map((r) => {
                  const { ad, mine, facts } = r
                  const place =
                    ad.municipality ?? ad.region ?? l('Sweden', 'Sverige')
                  const reason = matchReason(r, prefs.stack)
                  const saved = mine === 'saved'
                  const pubLabel = ad.published
                    ? fmtDay(ad.published)
                    : `${l('Newly discovered', 'Nyligen upptäckt')} ${fmtDay(ad.first_seen)}`
                  const srcLabel = sourceSummary(r)
                  return (
                    <li
                      key={ad.id}
                      className="nm-card"
                      data-ad-id={ad.id}
                      data-exp={expTone(facts)}
                    >
                      <div className="nm-card-main">
                        <button
                          type="button"
                          className="nm-card-title"
                          onClick={() => onOpenAd(ad.id)}
                        >
                          {ad.headline}
                        </button>
                        <p className="nm-card-meta">
                          <span>{ad.employer}</span>
                          {' · '}
                          <span>{place}</span>
                          {' · '}
                          <span>{pubLabel}</span>
                          {srcLabel && (
                            <>
                              {' · '}
                              <span className="nm-card-source">{srcLabel}</span>
                            </>
                          )}
                        </p>
                        {reason && <p className="nm-card-reason">{reason}</p>}
                      </div>
                      <button
                        type="button"
                        className="btn-quiet nm-save-btn"
                        aria-pressed={saved}
                        onClick={() =>
                          onMark(ad.id, saved ? undefined : 'saved')
                        }
                      >
                        {saved ? l('Saved', 'Sparad') : l('Save', 'Spara')}
                      </button>
                    </li>
                  )
                })}
              </ul>
              <div className="nm-foot">
                <button
                  type="button"
                  className="btn-quiet nm-view-all"
                  onClick={onViewAll}
                >
                  {l(
                    `View all matches (${num(total)})`,
                    `Visa alla matchningar (${num(total)})`,
                  )}
                </button>
              </div>
            </>
          )}
        </>
      )}
    </section>
  )
}
