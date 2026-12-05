import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { Auth0Provider, useAuth0 } from '@auth0/auth0-react'
import { ApiError, request } from '../api/client'
export type Auth = { error?: unknown; status: 'loading' | 'signedOut' | 'signedIn'; getToken(): Promise<string>; signIn(devToken?: string): Promise<void>; signOut(expired?: boolean): void; mode: 'auth0' | 'dev' }
const Context = createContext<Auth | null>(null)
export function useAuth(): Auth { const value = useContext(Context); if (!value) throw new Error('AuthProvider required'); return value }
function DevProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<Auth['status']>(() => sessionStorage.getItem('nexo.devToken') ? 'loading' : 'signedOut')
  const [error, setError] = useState<unknown>()
  const signOut = useCallback((expired = false) => { sessionStorage.removeItem('nexo.devToken'); setError(expired ? new ApiError(401) : undefined); setStatus('signedOut') }, [])
  const getToken = useCallback(async () => { const token = sessionStorage.getItem('nexo.devToken'); if (!token) throw new ApiError(401); return token }, [])
  const signIn = useCallback(async (token = '') => {
    try { await request(token.trim(), '/api/v1/me'); sessionStorage.setItem('nexo.devToken', token.trim()); setError(undefined); setStatus('signedIn') }
    catch (error) { signOut(true); setError(error); throw error }
  }, [signOut])
  useEffect(() => {
    const token = sessionStorage.getItem('nexo.devToken')
    if (token) {
      // Validate restored session credentials before exposing the authenticated app.
      void Promise.resolve().then(() => signIn(token)).catch(() => {})
    }
  }, [signIn])
  const value = useMemo<Auth>(() => ({ status, error, getToken, signIn, signOut, mode: 'dev' }), [status, error, getToken, signIn, signOut])
  return <Context.Provider value={value}>{children}</Context.Provider>
}
function Auth0Bridge({ children }: { children: ReactNode }) {
  const { isLoading, isAuthenticated, getAccessTokenSilently, loginWithRedirect, logout } = useAuth0()
  const [signedOut, setSignedOut] = useState(false)
  const getToken = useCallback(async () => {
    try { const token = await getAccessTokenSilently(); if (!token) throw new ApiError(401); return token }
    catch { setSignedOut(true); throw new ApiError(401) }
  }, [getAccessTokenSilently])
  const signIn = useCallback(async () => { await loginWithRedirect() }, [loginWithRedirect])
  const signOut = useCallback(() => { setSignedOut(true); void logout({ logoutParams: { returnTo: window.location.origin } }) }, [logout])
  const value = useMemo<Auth>(() => ({ status: isLoading ? 'loading' : isAuthenticated && !signedOut ? 'signedIn' : 'signedOut', getToken, signIn, signOut, mode: 'auth0' }), [isLoading, isAuthenticated, signedOut, getToken, signIn, signOut])
  return <Context.Provider value={value}>{children}</Context.Provider>
}
export function AuthProvider({ children }: { children: ReactNode }) {
  const domain = import.meta.env.VITE_AUTH0_DOMAIN
  return domain ? <Auth0Provider domain={domain} clientId={import.meta.env.VITE_AUTH0_CLIENT_ID || ''} cacheLocation="memory" authorizationParams={{ audience: import.meta.env.VITE_AUTH0_AUDIENCE, redirect_uri: window.location.origin }}><Auth0Bridge>{children}</Auth0Bridge></Auth0Provider> : <DevProvider>{children}</DevProvider>
}
