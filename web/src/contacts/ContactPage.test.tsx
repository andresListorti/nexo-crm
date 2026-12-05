import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import ContactPage from '../pages/ContactPage'
import i18n from '../i18n'

const state = vi.hoisted(() => ({ writable: true }))
vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ getToken: async () => 'test', signOut: vi.fn() }) }))
vi.mock('../api/hooks', async (original) => ({ ...await original<typeof import('../api/hooks')>(), useCan: () => state.writable, usePack: () => ({ data: { fields: { contact: [{ key: 'role', label: { en: 'Role', es: 'Puesto' } }] }, pipeline: [] } }) }))
vi.mock('../components/AIPanel', () => ({ default: ({ contactId }: { contactId: string }) => <section aria-label="AI panel">{contactId}</section> }))
const contact = { id: 'c1', first_name: 'Sample', last_name: 'Contact', email: 'sample@example.test', phone: '+123', preferred_language: 'es', custom: { role: 'Tester' } }
const note = { id: 'a1', type: 'note', body: 'Older note', created_at: '2026-12-01T10:00:00Z', consent_warning: true }
let granted = false
let added = false
let fetcher: ReturnType<typeof vi.fn<(url: URL, init: RequestInit) => Promise<Response>>>
function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/contacts/c1']}><Routes><Route path="/contacts/:id" element={<ContactPage />} /></Routes></MemoryRouter></QueryClientProvider>)
  return client
}
beforeEach(async () => {
  await i18n.changeLanguage('en'); state.writable = true; granted = false; added = false
  fetcher = vi.fn(async (url: URL, init: RequestInit) => {
    if (url.pathname.endsWith('/consents')) {
      if (init.method === 'POST') { granted = true; return new Response('{}') }
      return new Response(JSON.stringify({ current: { email: 'none', sms: 'none', call: granted ? 'granted' : 'none' }, history: [] }))
    }
    if (url.pathname.endsWith('/activities')) { added = true; return new Response(JSON.stringify({ ...note, id: 'a2', body: 'New note', created_at: '2026-12-02T10:00:00Z' })) }
    if (url.pathname.endsWith('/timeline')) return new Response(JSON.stringify({ items: added ? [{ ...note, id: 'a2', body: 'New note', created_at: '2026-12-02T10:00:00Z' }, note] : [note], total: added ? 2 : 1 }))
    if (url.pathname.endsWith('/deals')) return new Response(JSON.stringify({ items: [], total: 0 }))
    return new Response(JSON.stringify(contact))
  })
  vi.stubGlobal('fetch', fetcher)
})
test('404 shows Not found', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"detail":"missing"}', { status: 404 })))
  mount()
  expect(await screen.findByRole('alert')).toHaveTextContent('Not found')
})
test('consent submission uses call channel and refetches current status', async () => {
  mount()
  expect(await screen.findByText('Tester')).toBeInTheDocument()
  expect(screen.getByRole('region', { name: 'AI panel' })).toHaveTextContent('c1')
  await userEvent.selectOptions(await screen.findByLabelText('Channel'), 'call')
  await userEvent.type(screen.getByLabelText('Source'), 'Written authorization')
  await userEvent.click(screen.getByRole('button', { name: 'Save consent' }))
  expect(await screen.findByText('Granted', { selector: 'dd' })).toBeInTheDocument()
  expect(fetcher.mock.calls.some(([, init]) => init.body === JSON.stringify({ channel: 'call', status: 'granted', source: 'Written authorization' }))).toBe(true)
  expect(fetcher.mock.calls.filter(([url, init]) => url.pathname.endsWith('/consents') && init.method === 'GET')).toHaveLength(2)
})
test('adding a note prepends it, shows warning and uses shared timeline key', async () => {
  const client = mount()
  expect(await screen.findByText('Older note')).toBeInTheDocument()
  expect(screen.getByText('Consent warning')).toBeInTheDocument()
  await userEvent.type(screen.getByLabelText('Note'), 'New note')
  await userEvent.click(screen.getByRole('button', { name: 'Add note' }))
  await screen.findByText('New note')
  await waitFor(() => expect(within(screen.getByRole('list', { name: 'Timeline' })).getAllByRole('listitem')[0]).toHaveTextContent('New note'))
  expect(client.getQueryData(['timeline', 'c1'])).toBeDefined()
  expect(fetcher.mock.calls.some(([, init]) => init.body === JSON.stringify({ type: 'note', contact_id: 'c1', body: 'New note' }))).toBe(true)
})
test('viewer sees statuses and timeline without write forms', async () => {
  state.writable = false; mount()
  await screen.findByText('Older note')
  expect(screen.queryByRole('button', { name: 'Save consent' })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Add note' })).not.toBeInTheDocument()
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
})
test('timeline loads older pages, keeps newest first and refetches through shared key', async () => {
  const original = fetcher.getMockImplementation()!
  fetcher.mockImplementation(async (url: URL, init: RequestInit) => {
    if (url.pathname.endsWith('/timeline')) return new Response(JSON.stringify({ items: url.searchParams.get('offset') === '0' ? [note] : [{ ...note, id: 'a0', body: 'Oldest note', created_at: '2026-11-01T10:00:00Z' }], total: 2 }))
    return original(url, init)
  })
  const client = mount()
  await screen.findByText('Older note')
  await userEvent.click(screen.getByRole('button', { name: 'Load more' }))
  expect(await screen.findByText('Oldest note')).toBeInTheDocument()
  expect(within(screen.getByRole('list', { name: 'Timeline' })).getAllByRole('listitem')[0]).toHaveTextContent('Older note')
  expect(screen.queryByRole('button', { name: 'Load more' })).not.toBeInTheDocument()
  const requestsBefore = fetcher.mock.calls.filter(([url]) => url.pathname.endsWith('/timeline')).length
  await act(async () => { await client.invalidateQueries({ queryKey: ['timeline', 'c1'] }) })
  expect(fetcher.mock.calls.filter(([url]) => url.pathname.endsWith('/timeline')).length).toBeGreaterThan(requestsBefore)
})
test('failed note keeps text and displays API detail so the user can retry', async () => {
  const original = fetcher.getMockImplementation()!
  fetcher.mockImplementation(async (url: URL, init: RequestInit) => url.pathname.endsWith('/activities') ? new Response('{"detail":"Note was rejected"}', { status: 422 }) : original(url, init))
  mount()
  await screen.findByText('Older note')
  await userEvent.type(screen.getByLabelText('Note'), 'Retry this note')
  await userEvent.click(screen.getByRole('button', { name: 'Add note' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Note was rejected')
  expect(screen.getByLabelText('Note')).toHaveValue('Retry this note')
  expect(screen.getByRole('button', { name: 'Add note' })).toBeEnabled()
})
test('switching language refreshes pack labels and timeline dates', async () => {
  mount()
  await screen.findByText('Older note')
  const before = screen.getByText('Older note').parentElement!.querySelector('time')!.textContent
  await act(async () => { await i18n.changeLanguage('es') })
  expect(screen.getByText('Puesto')).toBeInTheDocument()
  expect(screen.getByText('Older note').parentElement!.querySelector('time')!.textContent).not.toBe(before)
  expect(screen.getByLabelText('Canal')).toBeInTheDocument()
})


test('identity groups details and consent; timeline exposes activity markers without inline styles', async () => {
  mount()
  await screen.findByText('Older note')
  const identity = screen.getByRole('heading', { name: 'Sample Contact' }).closest('.contact-identity')
  expect(identity).not.toBeNull()
  expect(identity).toContainElement(screen.getByText('Tester'))
  expect(identity).toContainElement(screen.getByRole('region', { name: 'Consent' }))
  const item = within(screen.getByRole('list', { name: 'Timeline' })).getAllByRole('listitem')[0]
  expect(item).toHaveAttribute('data-activity-type', 'note')
  expect(document.querySelectorAll('.consent-chip[data-status="none"]')).toHaveLength(3)
  expect(document.querySelector('.contacts-page [style]')).toBeNull()
})
