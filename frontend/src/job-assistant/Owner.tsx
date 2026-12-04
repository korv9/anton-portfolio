/**
 * The owner's tools: the token that lets the owner's marks (saved, applied, closed) be kept in the
 * owner store as well as on this device. The Worker checks it on every write.
 */
import { useState } from 'react'
import { l } from '../i18n'
import { recordsNote, setOwnerToken, type Records } from './data'

type Props = {
  owner: boolean
  available: boolean
  problem?: Records['problem']
  defaultOpen?: boolean
  onOwner: (o: boolean) => void
}

export default function Owner({
  owner,
  available,
  problem,
  defaultOpen,
  onOwner,
}: Props) {
  const [token, setToken] = useState('')
  return (
    <details className="ja-owner" open={defaultOpen || undefined}>
      <summary>{l('Owner tools', 'Ägarens verktyg')}</summary>
      {owner && !available && problem && (
        <p className="ja-muted" role="status">
          {l(...recordsNote(problem))}
        </p>
      )}
      {!owner ? (
        <form
          className="ja-owner-row"
          onSubmit={(e) => {
            e.preventDefault()
            setOwnerToken(token.trim())
            onOwner(Boolean(token.trim()))
          }}
        >
          <label>
            <span>{l('Owner token', 'Ägartoken')}</span>
            <input
              type="password"
              autoComplete="current-password"
              value={token}
              onChange={(e) => setToken(e.target.value)}
            />
          </label>
          <button className="btn-quiet" type="submit">
            {l('Keep on this device', 'Spara på den här enheten')}
          </button>
        </form>
      ) : (
        <p className="ja-owner-row">
          {l(
            'The token is kept on this device until you forget it.',
            'Token sparas på den här enheten tills du glömmer den.',
          )}
          <button
            className="btn-text"
            type="button"
            onClick={() => {
              setOwnerToken('')
              onOwner(false)
            }}
          >
            {l('Forget the token', 'Glöm token')}
          </button>
        </p>
      )}
    </details>
  )
}
