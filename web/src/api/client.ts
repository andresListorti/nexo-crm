import { useCallback } from 'react'
import { useAuth } from '../auth/AuthProvider'
export class ApiError extends Error {
  status: number
  detail: string | null
  constructor(status: number, detail: string | null = null) { super(`API error ${status}`); this.status = status; this.detail = detail }
}
export type ApiInit = { method?: string; body?: unknown; query?: Record<string, string | number | undefined> }
export async function request<T>(token: string, path: string, init: ApiInit = {}): Promise<T> {
  const url = new URL(`${(import.meta.env.VITE_API_URL || 'http://localhost:8000').replace(/\/$/, '')}${path}`)
  for (const [key, value] of Object.entries(init.query || {})) if (value !== undefined) url.searchParams.set(key, String(value))
  const response = await fetch(url, { method: init.method || 'GET', headers: { Authorization: `Bearer ${token}`, ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}) }, ...(init.body !== undefined ? { body: JSON.stringify(init.body) } : {}) })
  if (!response.ok) {
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, typeof data?.detail === 'string' ? data.detail : null)
  }
  return response.status === 204 ? undefined as T : response.json()
}
export function useApi() {
  const { getToken, signOut } = useAuth()
  return useCallback(async <T,>(path: string, init?: ApiInit): Promise<T> => {
    try { return await request<T>(await getToken(), path, init) }
    catch (error) { if (error instanceof ApiError && error.status === 401) signOut(true); throw error }
  }, [getToken, signOut])
}
