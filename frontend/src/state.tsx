import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react'
import { api, ApiError, SessionExpiredError, type Meta, type User } from './api'

interface AppState {
  meta: Meta | null
  user: User | null
  users: User[]
  loading: boolean
  sessionExpired: boolean
  refresh: () => Promise<void>
  reloadUsers: () => Promise<void>
  setUser: (u: User | null) => void
  isParent: boolean
  categoryLabel: (key: string | null) => string
  userById: (id: number | null) => User | undefined
}

const Ctx = createContext<AppState | null>(null)

export function AppProvider({ children }: { children: ReactNode }) {
  const [meta, setMeta] = useState<Meta | null>(null)
  const [user, setUser] = useState<User | null>(null)
  const [users, setUsers] = useState<User[]>([])
  const [loading, setLoading] = useState(true)
  const [sessionExpired, setSessionExpired] = useState(false)

  const refresh = useCallback(async () => {
    const m = await api.meta()
    setMeta(m)
    if (m.needs_setup) {
      setUser(null)
      return
    }
    try {
      setUser(await api.me())
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setUser(null)
      else throw e
    }
  }, [])

  const reloadUsers = useCallback(async () => {
    setUsers(await api.users())
  }, [])

  useEffect(() => {
    refresh()
      .catch((e) => {
        if (e instanceof SessionExpiredError) setSessionExpired(true)
      })
      .finally(() => setLoading(false))
  }, [refresh])

  useEffect(() => {
    if (user) reloadUsers().catch(() => undefined)
    else setUsers([])
  }, [user, reloadUsers])

  const categoryLabel = useCallback(
    (key: string | null) => meta?.categories.find((c) => c.key === key)?.label ?? 'Sonstiges',
    [meta],
  )
  const userById = useCallback((id: number | null) => users.find((u) => u.id === id), [users])

  return (
    <Ctx.Provider
      value={{
        meta,
        user,
        users,
        loading,
        sessionExpired,
        refresh,
        reloadUsers,
        setUser,
        isParent: user?.role === 'parent',
        categoryLabel,
        userById,
      }}
    >
      {children}
    </Ctx.Provider>
  )
}

export function useApp(): AppState {
  const ctx = useContext(Ctx)
  if (!ctx) throw new Error('AppProvider fehlt')
  return ctx
}
