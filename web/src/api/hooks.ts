import { useQuery } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { ApiError, useApi } from './client'
import { useAuth } from '../auth/AuthProvider'
import type { Me, Pack } from './types'
export function useMe() {
  const api = useApi(); const { status } = useAuth()
  return useQuery({ queryKey: ['me'], queryFn: () => api<Me>('/api/v1/me'), enabled: status === 'signedIn', staleTime: Infinity, retry: false })
}
export function usePack() {
  const api = useApi(); const { status } = useAuth()
  return useQuery({ queryKey: ['pack'], queryFn: () => api<Pack>('/api/v1/pack'), enabled: status === 'signedIn', staleTime: Infinity, retry: false })
}
export function useCan(permission: string): boolean { return useMe().data?.permissions.includes(permission) ?? false }
export function errorMessage(err: unknown, t: TFunction): string {
  if (err instanceof ApiError) {
    if (err.status === 401) return t('auth.invalidToken')
    if (err.status === 403) return t('errors.forbidden')
    if (err.status === 404) return t('errors.notFound')
    if ((err.status === 409 || err.status === 422) && err.detail) return err.detail
    if (err.status === 429) return t('errors.rateLimited')
  }
  return t('errors.generic')
}
