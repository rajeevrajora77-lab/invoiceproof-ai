import { createContext, useCallback, useContext, useMemo, useState } from 'react'

import { apiRequest } from '../api/client'

// sessionStorage keeps the sign-in through a refresh and clears it when the tab closes.
const STORAGE_KEY = 'invoiceproof.session'
const AuthContext = createContext(null)

function readStoredSession() {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY))
  } catch {
    return null
  }
}

export function AuthProvider({ children }) {
  const [session, setSession] = useState(readStoredSession)
  const [expired, setExpired] = useState(false)

  const clear = useCallback((hasExpired) => {
    sessionStorage.removeItem(STORAGE_KEY)
    setSession(null)
    setExpired(hasExpired)
  }, [])

  const signIn = useCallback(async (path, body) => {
    const { access_token: token, user, organisation } = await apiRequest(path, {
      method: 'POST',
      body,
    })
    const next = { token, user, organisation }
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(next))
    setExpired(false)
    setSession(next)
  }, [])

  const token = session?.token
  // For signed-in requests. A rejected token ends the session.
  const request = useCallback(
    async (path, options) => {
      try {
        return await apiRequest(path, { ...options, token })
      } catch (error) {
        if (error.status === 401) clear(true)
        throw error
      }
    },
    [token, clear],
  )

  const value = useMemo(
    () => ({
      session,
      expired,
      request,
      login: (body) => signIn('/auth/login', body),
      register: (body) => signIn('/auth/register', body),
      logout: () => clear(false),
    }),
    [session, expired, request, signIn, clear],
  )
  return <AuthContext value={value}>{children}</AuthContext>
}

export function useAuth() {
  return useContext(AuthContext)
}
