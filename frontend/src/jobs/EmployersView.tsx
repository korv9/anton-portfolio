/**
 * Employers view: searchable directory on the left edge + tabbed Company Dossier on the right.
 */
import { useMemo, useState } from 'react'
import { l } from '../i18n'
import { loaded, useJson } from '../useJson'
import type { Row } from './data'
import EmployerDossier from './EmployerDossier'
import type { Employers, Organisations, Signals } from './model'

type FilterMode = 'all' | 'open' | 'contracts'

type Props = {
  selectedOrg?: string
  rows: Row[]
  onSelectOrg: (orgNumber: string) => void
  onOpenAd: (id: string) => void
  onSkill: (skill: string) => void
  onBack?: () => void
}

export default function EmployersView({
  selectedOrg,
  rows,
  onSelectOrg,
  onOpenAd,
  onSkill,
  onBack,
}: Props) {
  const employersFile = loaded(
    useJson<Employers>('job-assistant/employers.json'),
  )
  const orgsFile = loaded(
    useJson<Organisations>('job-assistant/organisations.json'),
  )
  const signalsFile = loaded(useJson<Signals>('job-assistant/signals.json'))

  const [q, setQ] = useState('')
  const [mode, setMode] = useState<FilterMode>('all')
  const [limit, setLimit] = useState(60)

  const entries = useMemo(() => {
    const map = new Map<
      string,
      {
        num: string
        name: string
        open: number
        awards: number
        chance: number
        city: string
      }
    >()
    if (orgsFile) {
      for (const [num, o] of Object.entries(orgsFile.organisations)) {
        map.set(num, {
          num,
          name: o.name,
          open: (o.open?.ads ?? 0) + (o.positions?.length ?? 0),
          awards: o.awards?.length ?? 0,
          chance: signalsFile?.employers[num]?.percent ?? 0,
          city: o.hq_city ?? '',
        })
      }
    }
    if (employersFile) {
      for (const [num, e] of Object.entries(employersFile.employers)) {
        const cur = map.get(num)
        if (cur) {
          cur.open = Math.max(cur.open, e.open)
          if (!cur.city && e.municipalities[0])
            cur.city = e.municipalities[0][0]
        } else {
          map.set(num, {
            num,
            name: e.name,
            open: e.open,
            awards: 0,
            chance: signalsFile?.employers[num]?.percent ?? 0,
            city: e.municipalities[0]?.[0] ?? '',
          })
        }
      }
    }
    const needle = q.trim().toLowerCase()
    return [...map.values()]
      .filter((item) => {
        if (mode === 'open' && item.open === 0) return false
        if (mode === 'contracts' && item.awards === 0) return false
        if (needle && !item.name.toLowerCase().includes(needle)) return false
        return true
      })
      .sort(
        (a, b) =>
          b.open - a.open ||
          b.awards - a.awards ||
          b.chance - a.chance ||
          a.name.localeCompare(b.name, 'sv'),
      )
  }, [orgsFile, employersFile, signalsFile, q, mode])

  const activeNum = selectedOrg || entries[0]?.num
  const openAdsForOrg = useMemo(
    () =>
      activeNum
        ? rows.filter(
            (r) => !r.ad.removed_at && r.ad.organisation_number === activeNum,
          )
        : [],
    [rows, activeNum],
  )

  if (!orgsFile && !employersFile) {
    return (
      <p className="ja-empty" role="status">
        {l('Loading employers…', 'Laddar arbetsgivare…')}
      </p>
    )
  }

  return (
    <div
      className="ja-desk ja-employers-desk"
      data-open={selectedOrg ? 'true' : 'false'}
    >
      <div className="ja-list-pane">
        <div className="ja-emp-controls">
          <input
            type="search"
            value={q}
            onChange={(e) => {
              setQ(e.target.value)
              setLimit(60)
            }}
            placeholder={l('Search employer…', 'Sök arbetsgivare…')}
            aria-label={l('Search employer', 'Sök arbetsgivare')}
          />
          <div className="ja-emp-modes">
            {(
              [
                ['all', ['All', 'Alla']],
                ['open', ['Open ads', 'Öppna annonser']],
                ['contracts', ['Contracts', 'Kontrakt']],
              ] as [FilterMode, [string, string]][]
            ).map(([m, label]) => (
              <button
                key={m}
                type="button"
                className="ja-tab"
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
              >
                {l(...label)}
              </button>
            ))}
          </div>
        </div>
        <ol className="ja-items">
          {entries.slice(0, limit).map((item) => (
            <li key={item.num}>
              <button
                type="button"
                className="ja-item ja-item-btn"
                aria-current={item.num === activeNum ? 'true' : undefined}
                onClick={() => onSelectOrg(item.num)}
              >
                <span className="ja-item-title">{item.name}</span>
                <span className="ja-item-days">
                  {item.open > 0
                    ? `${item.open}`
                    : item.awards > 0
                      ? `${item.awards} TED`
                      : ''}
                </span>
                <span className="ja-item-sub">
                  {[
                    item.city,
                    item.chance > 0 ? `${item.chance}%` : '',
                    item.awards > 0
                      ? l(`${item.awards} contracts`, `${item.awards} kontrakt`)
                      : '',
                  ]
                    .filter(Boolean)
                    .join(' · ')}
                </span>
              </button>
            </li>
          ))}
        </ol>
        {entries.length > limit && (
          <button
            type="button"
            className="btn-quiet ja-more"
            onClick={() => setLimit((n) => n + 60)}
          >
            {l(
              `Show more (${entries.length - limit} left)`,
              `Visa fler (${entries.length - limit} kvar)`,
            )}
          </button>
        )}
      </div>

      {activeNum && (
        <EmployerDossier
          key={activeNum}
          orgNumber={activeNum}
          org={orgsFile?.organisations[activeNum]}
          emp={employersFile?.employers[activeNum]}
          employersFile={employersFile ?? undefined}
          orgsFile={orgsFile ?? undefined}
          signal={signalsFile?.employers[activeNum]}
          openAds={openAdsForOrg}
          onOpenAd={onOpenAd}
          onSkill={onSkill}
          onBack={onBack}
        />
      )}
    </div>
  )
}
