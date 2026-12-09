/**
 * Clean, Warm Espresso Editorial account card for jobBricks:
 * - Guest: "Sign in with Google" CTA + short explanation that marks & filters stay local until sign-in.
 * - Signed in: user avatar/initials, name & email, tracked jobs count, sync status, and "Sign out".
 */
import { l } from '../i18n'
import type { AuthState } from './useAuth'

type Props = {
  auth: AuthState
  trackedCount: number
  synced: boolean
  unsynced: boolean
}

function initialsOf(name: string | null, email: string): string {
  const src = (name || email).trim()
  const parts = src.split(/\s+/).filter(Boolean)
  if (parts.length >= 2)
    return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase()
  return src.slice(0, 2).toUpperCase()
}

export default function AccountCard({
  auth,
  trackedCount,
  synced,
  unsynced,
}: Props) {
  const { user, loading, loginWithGoogle, logout } = auth

  if (loading) {
    return (
      <section className="ja-card ja-account-card" aria-busy="true">
        <p className="ja-muted">
          {l('Checking account…', 'Kontrollerar konto…')}
        </p>
      </section>
    )
  }

  if (!user) {
    return (
      <section
        className="ja-card ja-account-card"
        aria-labelledby="ja-account-heading"
      >
        <div className="ja-account-row">
          <div className="ja-account-copy">
            <h2 id="ja-account-heading" className="ja-account-title">
              {l('Sync across devices', 'Synka mellan enheter')}
            </h2>
            <p className="ja-muted">
              {l(
                'Saved jobs, notes and filters stay locally in this browser until you sign in.',
                'Sparade jobb, anteckningar och filter sparas lokalt i webbläsaren tills du loggar in.',
              )}
            </p>
          </div>
          <button
            type="button"
            className="ja-google-btn"
            onClick={() => loginWithGoogle()}
          >
            <svg
              className="ja-google-icon"
              viewBox="0 0 24 24"
              width="18"
              height="18"
              aria-hidden="true"
            >
              <path
                fill="#4285F4"
                d="M23.49 12.27c0-.79-.07-1.55-.2-2.27H12v4.3h6.45a5.52 5.52 0 0 1-2.39 3.62v3h3.87c2.26-2.08 3.56-5.15 3.56-8.65z"
              />
              <path
                fill="#34A853"
                d="M12 24c3.24 0 5.95-1.07 7.93-2.9l-3.87-3a7.17 7.17 0 0 1-10.67-3.76H1.4v3.09A12 12 0 0 0 12 24z"
              />
              <path
                fill="#FBBC05"
                d="M5.39 14.34A7.2 7.2 0 0 1 5 12c0-.81.14-1.6.39-2.34V6.57H1.4A12 12 0 0 0 0 12c0 1.94.46 3.77 1.4 5.43l3.99-3.09z"
              />
              <path
                fill="#EA4335"
                d="M12 4.77c1.76 0 3.34.61 4.58 1.8l3.43-3.43C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.4 6.57l3.99 3.09A7.16 7.16 0 0 1 12 4.77z"
              />
            </svg>
            <span>{l('Sign in with Google', 'Logga in med Google')}</span>
          </button>
        </div>
      </section>
    )
  }

  return (
    <section
      className="ja-card ja-account-card"
      aria-labelledby="ja-account-heading"
    >
      <div className="ja-account-row">
        <div className="ja-account-identity">
          {user.avatar_url ? (
            <img
              className="ja-account-avatar"
              src={user.avatar_url}
              alt=""
              width={40}
              height={40}
              referrerPolicy="no-referrer"
            />
          ) : (
            <span
              className="ja-account-avatar ja-account-initials"
              aria-hidden="true"
            >
              {initialsOf(user.name, user.email)}
            </span>
          )}
          <div className="ja-account-copy">
            <h2 id="ja-account-heading" className="ja-account-title">
              {user.name || user.email}
            </h2>
            <p className="ja-muted">
              {user.email} ·{' '}
              {l(
                `${trackedCount} tracked jobs`,
                `${trackedCount} sparade jobb`,
              )}{' '}
              ·{' '}
              <span className={unsynced ? 'ja-sync-warn' : 'ja-sync-ok'}>
                {unsynced
                  ? l('Local changes pending', 'Lokala ändringar väntar')
                  : synced
                    ? l('Synced to account', 'Synkad till konto')
                    : l('Connected', 'Ansluten')}
              </span>
            </p>
          </div>
        </div>
        <button
          type="button"
          className="btn-quiet"
          onClick={() => void logout()}
        >
          {l('Sign out', 'Logga ut')}
        </button>
      </div>
    </section>
  )
}
