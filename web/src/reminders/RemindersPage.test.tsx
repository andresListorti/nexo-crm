import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi, type Mock } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import RemindersPage from './RemindersPage'
import Shell from '../layout/Shell'
import App from '../App'
import i18n from '../i18n'
import type { Reminder } from '../api/types'

vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ status: 'signedIn', getToken: async () => 'test', signOut: vi.fn() }) }))
const item = (id: string, due_on: string): Reminder => ({ id, due_on, kind: 'rule', rule_key: 'follow_up', label: { en: `Follow up ${id}`, es: `Seguimiento ${id}` }, status: 'open', snoozed_until: null, deal: { id: 'd1', title: 'Demo application' }, contact: { id: 'c1', name: 'Sample Contact' }, task_body: null })
let items: Reminder[]
let writable: boolean
let digest: { date: string; body: string; provider: string; model: string } | null
let failWrite: boolean
let fetcher: Mock<(url: URL, init?: RequestInit) => Promise<Response>>
function mount(view = <RemindersPage />) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={['/reminders']}>{view}</MemoryRouter></QueryClientProvider>)
  return client
}
beforeEach(async () => {
  await i18n.changeLanguage('en')
  items = [item('late', '2026-12-04'), item('today', '2026-12-05'), item('soon', '2026-12-12')]
  writable = true; digest = null; failWrite = false
  fetcher = vi.fn(async (url: URL, init?: RequestInit) => {
    const path = url.pathname
    if (init?.method === 'POST') {
      if (failWrite) return new Response(JSON.stringify({ detail: 'Already changed' }), { status: 409 })
      const changed = items.find(row => path.includes(`/${row.id}/`))!
      items = items.filter(row => row.id !== changed.id)
      return new Response(JSON.stringify({ ...changed, status: 'done' }))
    }
    const data = path.endsWith('/me') ? { permissions: writable ? ['reminders:write'] : [] }
      : path.endsWith('/pack') ? { name: { en: 'Demo', es: 'Demo' } }
      : path.endsWith('/count') ? { open: items.length }
      : path.endsWith('/digest') ? digest : { today: '2026-12-05', items }
    return new Response(JSON.stringify(data))
  })
  vi.stubGlobal('fetch', fetcher)
})

test('groups using tenant today and links to the contact', async () => {
  mount()
  for (const name of ['Overdue', 'Today', 'Next 7 days']) expect(await screen.findByRole('heading', { name })).toBeInTheDocument()
  expect(within(screen.getByRole('region', { name: 'Overdue' })).getByText('Follow up late')).toBeInTheDocument()
  expect(screen.getAllByRole('link', { name: 'Demo application' })[0]).toHaveAttribute('href', '/contacts/c1')
})
test('Done removes an item optimistically and refreshes list and count', async () => {
  let finishWrite!: () => void
  const responseReady = new Promise<void>(resolve => { finishWrite = resolve })
  const original = fetcher.getMockImplementation()!
  fetcher.mockImplementation(async (url: URL, init?: RequestInit) => {
    if (init?.method === 'POST') await responseReady
    return original(url, init)
  })
  const client = mount()
  await screen.findByText('Follow up late')
  client.setQueryData(['reminders', 'count'], { open: 3 })
  await userEvent.click(screen.getAllByRole('button', { name: 'Done' })[0])
  await waitFor(() => expect(screen.queryByText('Follow up late')).not.toBeInTheDocument())
  expect(items).toHaveLength(3)
  expect(fetcher.mock.calls.some(([url, init]) => url.pathname.endsWith('/late/done') && init?.method === 'POST')).toBe(true)
  finishWrite()
  await waitFor(() => expect(client.getQueryState(['reminders', 'count'])?.isInvalidated).toBe(true))
})
test('snooze posts three days', async () => {
  mount(); await screen.findByText('Follow up late')
  await userEvent.selectOptions(screen.getAllByRole('combobox', { name: 'Snooze' })[0], '3')
  await waitFor(() => expect(screen.queryByText('Follow up late')).not.toBeInTheDocument())
  expect(fetcher.mock.calls.some(([url, init]) => url.pathname.endsWith('/late/snooze') && init?.body === '{"days":3}')).toBe(true)
})
test('failed writes restore the reminder and display the API error', async () => {
  failWrite = true; mount(); await screen.findByText('Follow up late')
  await userEvent.click(screen.getAllByRole('button', { name: 'Done' })[0])
  expect(await screen.findByRole('alert')).toHaveTextContent('Already changed')
  expect(await screen.findByText('Follow up late')).toBeInTheDocument()
})
test('viewers have no write actions', async () => {
  writable = false; mount(); await screen.findByText('Follow up late')
  expect(screen.queryByRole('button', { name: 'Done' })).not.toBeInTheDocument()
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
})
test('digest is hidden when absent', async () => {
  mount(); await screen.findByText('Follow up late')
  expect(screen.queryByRole('heading', { name: "Today's digest" })).not.toBeInTheDocument()
})
test('digest displays read-only AI text', async () => {
  digest = { date: '2026-12-05', body: 'Review the demo application.', provider: 'fake', model: 'fake' }
  mount()
  expect(await screen.findByRole('heading', { name: "Today's digest" })).toBeInTheDocument()
  expect(screen.getByText('Written by AI from your open reminders.')).toBeInTheDocument()
  expect(screen.getByText(digest.body)).toBeInTheDocument()
})
test('rail count is accessible and the reminders route renders', async () => {
  mount(<App />)
  expect(await screen.findByRole('link', { name: 'Reminders, 3 open' })).toHaveAttribute('href', '/reminders')
  expect(await screen.findByText('Follow up late')).toBeInTheDocument()
})
test('Spanish labels and rail count render', async () => {
  await i18n.changeLanguage('es')
  mount(<><Shell /><RemindersPage /></>)
  expect(await screen.findByRole('link', { name: 'Avisos, 3 pendientes' })).toBeInTheDocument()
  expect(await screen.findByRole('heading', { name: 'Atrasados' })).toBeInTheDocument()
  expect(screen.getByText('Seguimiento late')).toBeInTheDocument()
  expect(screen.getAllByRole('option', { name: '1 día' })).toHaveLength(3)
})
test('tasks use fallback labels and deleted records have no link', async () => {
  items = [{ ...item('task', '2026-12-05'), kind: 'task_due', label: null, deal: null, contact: null, task_body: 'Review fictional notes' }]
  mount()
  expect(await screen.findByRole('heading', { name: 'Task due' })).toBeInTheDocument()
  expect(screen.getByText('Review fictional notes')).toBeInTheDocument()
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})
test('empty state omits empty groups and zero-count pill', async () => {
  items = []; mount(<><Shell /><RemindersPage /></>)
  expect(await screen.findByText('Nothing pending. New reminders appear here as dates come up.')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Reminders' })).toBeInTheDocument()
  expect(screen.queryByRole('heading', { name: 'Overdue' })).not.toBeInTheDocument()
})

test('reminders more than a week out are listed under Later', async () => {
  items = [item('renewal', '2026-12-29')]
  mount()
  expect(within(await screen.findByRole('region', { name: 'Later' })).getByText('Follow up renewal')).toBeInTheDocument()
})
