/**
 * Personal workspace for Job search: Saved / Applied / Closed tracker (with .ics calendar export),
 * My Stack (powers match sorting and "Learn next" recommendations), and collapsible pipeline status.
 */
import { useState } from 'react'
import { l } from '../i18n'
import AccountCard from './AccountCard'
import BrickCard from './BrickCard'
import CvPanel from './CvPanel'
import type { CvProfile, StoredCv } from './cvParser'
import type { Delivered, Mine, Records, Row } from './data'
import { deadlines } from './ics'
import { day, expTone } from './labels'
import StackPicker from './StackPicker'
import type { AuthState } from './useAuth'

type Props = {
  data: Delivered
  rows: Row[]
  stack: string[]
  onStack: (stack: string[]) => void
  onOpenAd: (id: string) => void
  auth: AuthState
  cv: StoredCv | null
  onSaveCv: (payload: {
    filename: string | null
    profile: CvProfile
    store_text: boolean
    extracted_text?: string
  }) => Promise<void>
  onDeleteCv: () => Promise<void>
  onAccountDeleted: () => void
  available: boolean
  unsynced: boolean
  problem?: Records['problem']
  ownerOpen?: boolean
}

const BUCKETS: [Mine, [string, string]][] = [
  ['saved', ['Saved', 'Sparade']],
  ['applied', ['Applied', 'Sökta']],
  ['closed', ['Closed', 'Stängda']],
]

export default function ProfileView({
  data,
  rows,
  stack,
  onStack,
  onOpenAd,
  auth,
  cv,
  onSaveCv,
  onDeleteCv,
  onAccountDeleted,
  available,
  unsynced,
}: Props) {
  const [bucket, setBucket] = useState<Mine>('saved')
  const byBucket = {
    saved: rows.filter((r) => r.mine === 'saved'),
    applied: rows.filter((r) => r.mine === 'applied'),
    closed: rows.filter((r) => r.mine === 'closed'),
  }
  const activeRows = byBucket[bucket]
  const trackedCount =
    byBucket.saved.length + byBucket.applied.length + byBucket.closed.length

  return (
    <div className="ja-profile">
      <AccountCard
        auth={auth}
        trackedCount={trackedCount}
        synced={available}
        unsynced={unsynced}
      />
      <CvPanel
        auth={auth}
        cv={cv}
        onSaveCv={onSaveCv}
        onDeleteCv={onDeleteCv}
        onAccountDeleted={onAccountDeleted}
      />
      <div className="ja-overview-grid">
        <section className="ja-card" aria-labelledby="ja-profile-tracker">
          <div className="ja-card-head">
            <h2 id="ja-profile-tracker">
              {l('Tracked jobs', 'Sparade & sökta jobb')}
            </h2>
            {bucket === 'saved' &&
              activeRows.some((r) => r.ad.application_deadline) && (
                <button
                  type="button"
                  className="btn-text"
                  onClick={() => {
                    const file = new Blob(
                      [
                        deadlines(
                          activeRows,
                          location.origin + '/',
                          new Date(),
                        ),
                      ],
                      { type: 'text/calendar' },
                    )
                    const a = document.createElement('a')
                    const url = URL.createObjectURL(file)
                    a.href = url
                    a.download = 'ansokningsdagar.ics'
                    a.click()
                    setTimeout(() => URL.revokeObjectURL(url), 1000)
                  }}
                >
                  {l('Export deadlines (.ics)', 'Exportera datum (.ics)')}
                </button>
              )}
          </div>
          <nav
            className="ja-dossier-tabs"
            aria-label={l('Tracked job lists', 'Jobblistor')}
          >
            {BUCKETS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                className="ja-tab"
                aria-pressed={bucket === key}
                onClick={() => setBucket(key)}
              >
                {l(...label)}{' '}
                <span className="ja-count">{byBucket[key].length}</span>
              </button>
            ))}
          </nav>
          {activeRows.length === 0 ? (
            <p className="ja-muted">
              {l(
                'Nothing marked here yet. Open any ad and save or mark it as applied.',
                'Inget markerat här ännu. Öppna valfri annons och spara eller markera som sökt.',
              )}
            </p>
          ) : (
            <ul className="jb-brick-wall">
              {activeRows.map((r) => (
                <li key={r.ad.id}>
                  <BrickCard
                    tone={expTone(r.facts)}
                    title={r.ad.headline}
                    subtitle={[r.ad.employer, r.ad.municipality]
                      .filter(Boolean)
                      .join(' · ')}
                    tags={r.features?.slice(0, 3)}
                    metric={day(r.ad.application_deadline) || '↗'}
                    onClick={() => onOpenAd(r.ad.id)}
                  />
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="ja-card" aria-labelledby="ja-profile-stack">
          <div className="ja-card-head">
            <h2 id="ja-profile-stack">
              {l('Quick map stack', 'Snabb tech-stack för kartan')}
            </h2>
            {cv && cv.profile.skills.length > 0 && (
              <button
                type="button"
                className="btn-text"
                onClick={() =>
                  onStack([...new Set([...stack, ...cv.profile.skills])])
                }
              >
                {l('Copy from CV', 'Kopiera från CV')}
              </button>
            )}
          </div>
          <p className="ja-muted">
            {l(
              'Highlights matching skills on the Map even without a CV uploaded. Your CV profile above drives full 0–100% CV match scoring.',
              'Markerar matchande tekniker på kartan även utan uppladdat CV. Din CV-profil ovan styr den fulla 0–100%-matchningen.',
            )}
          </p>
          <StackPicker
            catalogue={data.features.features}
            stack={stack}
            rows={rows}
            onStack={onStack}
            defaultOpen
          />
        </section>
      </div>
    </div>
  )
}
