/**
 * Lightweight Google session auth hook for jobBricks:
 * fetches GET /api/auth/me once on load and exposes loginWithGoogle() / logout().
 * Falls back cleanly to guest mode (user = null) when offline or running without the Worker.
 */
import { useCallback, useEffect, useState } from 'react'

export type AuthUser = {
  id: string
  email: string
  name: string | null
  avatar_url: string | null
}

export type AuthState = {
  user: AuthUser | null
  loading: boolean
  loginWithGoogle: (next?: string) => void
  logout: () => Promise<void>
  deleteAccount: () => Promise<boolean>
  refresh: () => Promise<void>
}

export function useAuth(): AuthState {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)

  const refresh = useCallback(async () => {
    try {
      const r = await fetch('/api/auth/me', {
        credentials: 'same-origin',
        cache: 'no-store',
      })
      if (!r.ok) {
        setUser(null)
        return
      }
      const data = (await r.json()) as { user?: AuthUser | null }
      setUser(data.user ?? null)
    } catch {
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void refresh()
  }, [refresh])

  const loginWithGoogle = useCallback((next?: string) => {
    const target = next ?? `/${window.location.hash || '#jobbricks'}`
    window.location.assign(
      `/api/auth/google/login?next=${encodeURIComponent(target)}`,
    )
  }, [])

  const logout = useCallback(async () => {
    try {
      await fetch('/api/auth/logout', {
        method: 'POST',
        credentials: 'same-origin',
      })
    } finally {
      setUser(null)
    }
  }, [])

  const deleteAccount = useCallback(async () => {
    const r = await fetch('/api/auth/account', {
      method: 'DELETE',
      credentials: 'same-origin',
    })
    if (!r.ok) return false
    setUser(null)
    return true
  }, [])

  return { user, loading, loginWithGoogle, logout, deleteAccount, refresh }
}
