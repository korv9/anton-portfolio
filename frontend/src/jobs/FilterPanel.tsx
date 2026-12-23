/** Every filter on a phone, in the same unfolding rows as My choices. */
import type { RefObject } from 'react'
import { useState } from 'react'
import { l } from '../i18n'
import { BrickArrow } from './BrickMarks'
import {
  anyFilter,
  ChoiceRow,
  flip,
  MainRows,
  Option,
  useOneOpen,
  withoutFilters,
  type Counts,
} from './FilterRows'
import { WORK_SHORT } from './GroupBar'
import type { GroupOption } from './grouping'
import { DEFAULT_QUERY, WORKS, type Facet, type Query } from './query'
import { showJobs } from './QuickSetup'
import { stackOf } from './stack'
import { useSearchText } from './useSearchText'

type Choice = [string, [string, string]]
const PUBLISHED: Choice[] = [
  ['', ['Any time', 'När som helst']],
  ['1', ['Today', 'I dag']],
  ['7', ['Last 7 days', 'Senaste 7 dagarna']],
  ['30', ['Last 30 days', 'Senaste 30 dagarna']],
]
const HIRE: Choice[] = [
  ['', ['Any type', 'Alla typer']],
  ['direct', ['Direct employer', 'Direkt arbetsgivare']],
  ['intermediary', ['Consultancy or staffing', 'Konsult eller bemanning']],
]
const WORK: Choice[] = [
  ['', ['Any', 'Alla']],
  ...WORKS.map((w): Choice => [w, WORK_SHORT[w]]),
]
const SHOW: Choice[] = [
  ['', ['Jobs', 'Jobb']],
  ['contracts', ['Public contracts', 'Offentliga kontrakt']],
]
const STRENGTH: Choice[] = [
  ['', ['Named anywhere', 'Nämns någonstans']],
  ['required', ['As a requirement', 'Som krav']],
  ['preferred', ['As a merit', 'Som meriterande']],
]

type Props = {
  panel: RefObject<HTMLDialogElement | null>
  query: Query
  onQuery: (q: Query) => void
  counts: Counts
  industries: GroupOption[]
  orgName?: string
  stack: string[]
  total: number | null
  hasSaved: boolean
  onUseSaved: () => void
  onSave: () => void
}

export default function FilterPanel({
  panel,
  query,
  onQuery,
  counts,
  industries,
  orgName,
  stack,
  total,
  hasSaved,
  onUseSaved,
  onSave,
}: Props) {
  const row = useOneOpen()
  const [text, setText] = useSearchText(query.q, (q) =>
    onQuery({ ...query, q }),
  )
  const [findTech, setFindTech] = useState('')
  const set = (patch: Partial<Query>) => onQuery({ ...query, ...patch })
  const contracts = query.map === 'contracts'
  const skills = stackOf(query.skill)
  const wanted = findTech.trim().toLowerCase()
  const techs = [...(counts?.skill ?? [])]
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .map(([s]) => s)
    .filter((s) => !skills.includes(s) && s.toLowerCase().includes(wanted))
    .slice(0, 14)

  /** A row with one answer, which folds in once it is given. */
  const one = (
    key: 'pub' | 'work' | 'hire' | 'map' | 'skill_strength',
    label: string,
    choices: Choice[],
    pick = (v: string): Partial<Query> => ({ [key]: v }),
  ) => {
    const at = row(key)
    const now = choices.find(([k]) => k === query[key]) ?? choices[0]
    const facet = key === 'work' || key === 'hire' ? (key as Facet) : null
    return (
      <ChoiceRow
        label={label}
        value={l(...now[1])}
        chosen={query[key] !== DEFAULT_QUERY[key]}
        {...at}
      >
        {choices.map(([k, name]) => (
          <Option
            key={k}
            on={now[0] === k}
            count={
              facet && k && counts ? (counts[facet].get(k) ?? 0) : undefined
            }
            onClick={() => {
              set(pick(k))
              at.onToggle()
            }}
          >
            {l(...name)}
          </Option>
        ))}
      </ChoiceRow>
    )
  }
  const industry = row('industry')
  const other = [query.has_contract, query.no_clearance, query.match].filter(
    Boolean,
  ).length
  const flag = (
    key: 'has_contract' | 'no_clearance' | 'match',
    name: string,
    extra: Partial<Query> = {},
  ) => (
    <Option
      on={query[key] === '1'}
      onClick={() => set({ [key]: query[key] ? '' : '1', ...extra })}
    >
      {name}
    </Option>
  )

  return (
    <dialog
      ref={panel}
      className="mm-panel"
      aria-label={l('Filters', 'Filter')}
      // The form fills the dialog box, so a click on the dialog itself is on its backdrop.
      onClick={(e) => e.target === e.currentTarget && panel.current?.close()}
    >
      <header className="mm-panel-head">
        <h2>{l('Filters', 'Filter')}</h2>
        <button
          type="button"
          className="mm-icon"
          aria-label={l('Close filters', 'Stäng filter')}
          onClick={() => panel.current?.close()}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M5 5l14 14M19 5L5 19" />
          </svg>
        </button>
      </header>
      <div className="mm-panel-body">
        <input
          type="search"
          className="mm-find"
          aria-label={l('Search jobs', 'Sök jobb')}
          placeholder={l(
            'Title, employer or technology…',
            'Titel, arbetsgivare eller teknik…',
          )}
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        {query.org && (
          <div className="mm-choice">
            <button type="button" onClick={() => set({ org: '' })}>
              <span>{l('Employer', 'Arbetsgivare')}</span>
              <span className="mm-choice-value" data-chosen>
                {orgName ?? query.org}
              </span>
              <span>{l('Remove', 'Ta bort')}</span>
            </button>
          </div>
        )}
        <MainRows
          query={query}
          onQuery={onQuery}
          counts={counts}
          row={row}
          every
        />
        {!contracts && (
          <>
            <ChoiceRow
              label={l('Technology', 'Teknik')}
              value={
                skills.length > 2
                  ? `${skills[0]} +${skills.length - 1}`
                  : skills.join(', ') || l('Any', 'Alla')
              }
              chosen={skills.length > 0}
              {...row('skill')}
            >
              {skills.map((s) => (
                <Option
                  key={s}
                  on
                  onClick={() => set({ skill: flip(skills, s) })}
                >
                  {s}
                </Option>
              ))}
              {skills.length > 1 && (
                <Option
                  on={query.skill_mode === 'any'}
                  onClick={() =>
                    set({ skill_mode: query.skill_mode ? '' : 'any' })
                  }
                >
                  {l('One of these is enough', 'Det räcker med en av dessa')}
                </Option>
              )}
              <input
                type="search"
                className="mm-find"
                aria-label={l('Find a technology', 'Hitta en teknik')}
                placeholder={l('Find a technology…', 'Hitta en teknik…')}
                value={findTech}
                onChange={(e) => setFindTech(e.target.value)}
              />
              {techs.map((s) => (
                <Option
                  key={s}
                  on={false}
                  count={counts?.skill.get(s)}
                  onClick={() => set({ skill: flip(skills, s) })}
                >
                  {s}
                </Option>
              ))}
            </ChoiceRow>
            {skills.length > 0 &&
              one(
                'skill_strength',
                l('Technology is named', 'Tekniken nämns'),
                STRENGTH,
              )}
            {one('work', l('Work form', 'Arbetsform'), WORK)}
            {query.view !== 'new' &&
              one('pub', l('Published', 'Publicerad'), PUBLISHED)}
            {(industries.length > 0 || query.industry) && (
              <ChoiceRow
                label={l('Industry', 'Bransch')}
                value={
                  query.industry
                    ? (industries.find((o) => o.key === query.industry)
                        ?.label ?? query.industry)
                    : l('Every industry', 'Alla branscher')
                }
                chosen={Boolean(query.industry)}
                {...industry}
              >
                {[{ key: '', label: '', count: 0 }, ...industries].map((o) => (
                  <Option
                    key={o.key}
                    on={query.industry === o.key}
                    count={o.key ? o.count : undefined}
                    onClick={() => {
                      set({ industry: o.key })
                      industry.onToggle()
                    }}
                  >
                    {o.label || l('Every industry', 'Alla branscher')}
                  </Option>
                ))}
              </ChoiceRow>
            )}
            {one('hire', l('Employer type', 'Arbetsgivartyp'), HIRE)}
            <ChoiceRow
              label={l('Requirements', 'Krav')}
              value={
                other
                  ? l(`${other} chosen`, `${other} valda`)
                  : l('None', 'Inga')
              }
              chosen={other > 0}
              {...row('other')}
            >
              {stack.length > 0 &&
                flag('match', l('Matches my stack', 'Matchar min techstack'), {
                  stack: stack.join(','),
                })}
              {flag(
                'no_clearance',
                l('No security clearance', 'Utan säkerhetsprövning'),
              )}
              {flag(
                'has_contract',
                l('Won a public contract', 'Vunnit offentligt kontrakt'),
              )}
            </ChoiceRow>
          </>
        )}
        {one('map', l('Show', 'Visa'), SHOW, (map) => ({
          map,
          view: '',
          group: '',
          sub: '',
          groups: '',
          sort: '',
          open: '',
        }))}
        <div className="mm-panel-saved">
          {anyFilter(query) && (
            <button type="button" className="mm-text" onClick={onSave}>
              {l('Save as my choices', 'Spara som mina val')}
            </button>
          )}
          {hasSaved && (
            <button type="button" className="mm-text" onClick={onUseSaved}>
              {l('Use my saved choices', 'Använd mina sparade val')}
            </button>
          )}
        </div>
      </div>
      <div className="mm-panel-foot">
        <button
          type="button"
          className="mm-go"
          onClick={() => panel.current?.close()}
        >
          {contracts ? l('Show contracts', 'Visa kontrakt') : showJobs(total)}{' '}
          <BrickArrow step={total} />
        </button>
        {anyFilter(query) && (
          <button
            type="button"
            className="mm-text"
            onClick={() => onQuery(withoutFilters(query))}
          >
            {l('Clear all', 'Rensa alla')}
          </button>
        )}
      </div>
    </dialog>
  )
}
