'use client'
import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, tokenStore } from '@/lib/api'

type User = { id: string; email: string; ai_consent: boolean }
type Ctx = { user: User | null; ready: boolean; signIn: (e: string, p: string, register: boolean) => Promise<void>; signOut: () => void; setConsent: (v: boolean) => Promise<void> }
const C = createContext<Ctx>(null as any)
export const useAuth = () => useContext(C)

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null), [ready, setReady] = useState(false)
  useEffect(() => { (tokenStore.get() ? api<User>('/api/auth/me').then(setUser).catch(() => tokenStore.set(null)) : Promise.resolve()).finally(() => setReady(true)) }, [])
  const signIn = useCallback(async (email: string, password: string, register: boolean) => {
    const r = await api<{ access_token: string; user: User }>(`/api/auth/${register ? 'register' : 'login'}`, { body: { email, password } })
    tokenStore.set(r.access_token); setUser(r.user)
  }, [])
  const signOut = useCallback(() => { tokenStore.set(null); setUser(null) }, [])
  const setConsent = useCallback(async (v: boolean) => setUser(await api<User>('/api/auth/consent', { method: 'PUT', body: { ai_consent: v } })), [])
  return <C.Provider value={{ user, ready, signIn, signOut, setConsent }}>{children}</C.Provider>
}
