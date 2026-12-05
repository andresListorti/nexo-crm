import { renderHook } from '@testing-library/react'
import { beforeEach, expect, test, vi } from 'vitest'
import { ApiError, useApi } from './client'
const { signOut } = vi.hoisted(() => ({ signOut: vi.fn() }))
vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ getToken: async () => 'fixture-token', signOut }) }))
beforeEach(() => vi.stubGlobal('fetch', vi.fn()))
test('sends bearer token and JSON; omits undefined query values', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{}'))
  const { result } = renderHook(() => useApi())
  await result.current('/api/v1/example', { method: 'POST', body: { title: 'Example' }, query: { q: 'a b', limit: 5, offset: undefined } })
  const [url, init] = vi.mocked(fetch).mock.calls[0]
  expect(String(url)).toContain('q=a+b&limit=5')
  expect(String(url)).not.toContain('offset')
  expect(init?.headers).toMatchObject({ Authorization: 'Bearer fixture-token', 'Content-Type': 'application/json' })
  expect(init?.body).toBe('{"title":"Example"}')
})
test('preserves conflict status and detail', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response(JSON.stringify({ detail: 'No granted consent for channel email' }), { status: 409 }))
  const { result } = renderHook(() => useApi())
  const error = await result.current('/api/v1/example').catch(e => e)
  expect(error).toBeInstanceOf(ApiError)
  expect(error).toMatchObject({ status: 409, detail: 'No granted consent for channel email' })
})
test('204 returns undefined', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 204 }))
  const { result } = renderHook(() => useApi())
  await expect(result.current('/api/v1/example')).resolves.toBeUndefined()
})

test('401 during an API request signs out', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{}', { status: 401 }))
  const { result } = renderHook(() => useApi())
  await expect(result.current('/api/v1/example')).rejects.toMatchObject({ status: 401 })
  expect(signOut).toHaveBeenCalled()
})
