import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from '../auth/AuthProvider'
import type { Deal, PipelineGroup, Stage } from '../api/types'
import i18n from '../i18n'
import PipelinePage from '../pages/PipelinePage'

const stages: Stage[] = [
  { key: 'new', label: { en: 'New', es: 'Nueva' }, order: 1, is_won: false, is_lost: false },
  { key: 'won', label: { en: 'Won stage', es: 'Ganada' }, order: 2, is_won: true, is_lost: false },
]
const deal: Deal = { id: 'deal-1', contact_id: 'contact-1', company_id: null, title: 'Demo opportunity', amount_cents: 123456, currency: 'USD', stage_key: 'new', owner_user_id: null, expected_close: '2026-12-15', custom: {}, closed_at: null, outcome: null, created_at: '2026-12-01T00:00:00Z', updated_at: '2026-12-01T00:00:00Z' }
const groups: PipelineGroup[] = [
  { stage: stages[1], deals: [], total_cents: 0 },
  { stage: { ...stages[0], label: { en: 'Old label', es: 'Etiqueta anterior' } }, deals: [deal], total_cents: deal.amount_cents },
]
let move: (init?: RequestInit) => Promise<Response>
let writer: boolean
let fetchMock: ReturnType<typeof vi.fn>

beforeEach(async () => {
  await i18n.changeLanguage('en')
  writer = true
  move = async () => Response.json({ ...deal, stage_key: 'won', outcome: 'won' })
  fetchMock = vi.fn(async (url: URL, init?: RequestInit) => {
    const path = String(url)
    if (path.endsWith('/move')) return move(init)
    if (path.endsWith('/me')) return Response.json({ permissions: writer ? ['deals:write'] : [] })
    if (path.endsWith('/pack')) return Response.json({ pipeline: stages })
    if (path.endsWith('/pipeline')) return Response.json(groups)
    throw new Error('Unexpected request')
  })
  vi.stubGlobal('fetch', fetchMock)
  sessionStorage.setItem('nexo.devToken', 'fixture-token')
})

function mount() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  render(<QueryClientProvider client={client}><AuthProvider><MemoryRouter><PipelinePage /></MemoryRouter></AuthProvider></QueryClientProvider>)
}

test('orders columns and updates pack labels, amounts and dates when language changes', async () => {
  mount()
  await screen.findByText(deal.title)
  expect(screen.getAllByRole('region').map(el => el.getAttribute('aria-label'))).toEqual(['New', 'Won stage'])
  expect(screen.getByRole('link', { name: 'View contact' })).toHaveAttribute('href', '/contacts/contact-1')
  expect(within(screen.getByRole('article')).getByText(new Intl.NumberFormat('en', { style: 'currency', currency: 'USD' }).format(1234.56))).toBeInTheDocument()
  await act(() => i18n.changeLanguage('es'))
  expect(screen.getAllByRole('region').map(el => el.getAttribute('aria-label'))).toEqual(['Nueva', 'Ganada'])
  const card = within(screen.getByRole('article'))
  const spanishAmount = new Intl.NumberFormat('es', { style: 'currency', currency: 'USD' }).format(1234.56)
  expect(card.getByText((_text, element) => element?.textContent === spanishAmount)).toBeInTheDocument()
  expect(card.getByText(new Intl.DateTimeFormat('es').format(new Date(2026, 11, 15)))).toBeInTheDocument()
})

test('select moves optimistically, posts stage_key and displays the server outcome', async () => {
  let resolve!: (value: Response) => void
  move = () => new Promise(r => { resolve = r })
  mount()
  await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Move to' }), 'won')
  expect(within(screen.getByRole('region', { name: 'Won stage' })).getByText(deal.title)).toBeInTheDocument()
  expect(screen.getByRole('combobox')).toBeDisabled()
  expect(within(screen.getByRole('region', { name: 'New' })).getByText('0 deals')).toBeInTheDocument()
  expect(within(screen.getByRole('region', { name: 'Won stage' })).getByText('1 deal')).toBeInTheDocument()
  expect(fetchMock).toHaveBeenCalledWith(expect.any(URL), expect.objectContaining({ method: 'POST', body: JSON.stringify({ stage_key: 'won' }) }))
  await act(async () => resolve(Response.json({ ...deal, stage_key: 'won', outcome: 'won' })))
  expect(await screen.findByText('Won')).toBeInTheDocument()
})

test.each([
  [422, 'Invalid stage', 'Invalid stage'],
  [403, 'ignored', "You don't have permission"],
  [0, '', 'Something went wrong. Please try again.'],
])('rejected move (%s) restores the original column and shows an error', async (status, detail, message) => {
  let rejectMove!: () => void
  move = () => new Promise((resolve, reject) => { rejectMove = () => status ? resolve(Response.json({ detail }, { status })) : reject(new TypeError('network')) })
  mount()
  await userEvent.selectOptions(await screen.findByRole('combobox'), 'won')
  expect(within(screen.getByRole('region', { name: 'Won stage' })).getByText(deal.title)).toBeInTheDocument()
  await act(async () => rejectMove())
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(within(screen.getByRole('region', { name: 'New' })).getByText(deal.title)).toBeInTheDocument()
  await waitFor(() => expect(screen.getByRole('combobox')).toBeEnabled())
  expect(screen.getByRole('combobox')).toHaveValue('new')
  expect(within(screen.getByRole('region', { name: 'New' })).getByText('1 deal')).toBeInTheDocument()
  expect(within(screen.getByRole('region', { name: 'New' })).getAllByText(new Intl.NumberFormat('en', { style: 'currency', currency: 'USD' }).format(1234.56))).toHaveLength(2)
})

test('viewer has no move selector or drag handle', async () => {
  writer = false
  mount()
  await screen.findByText(deal.title)
  expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Drag/ })).not.toBeInTheDocument()
})

test('tide gauges reflect relative lane totals and re-level after an optimistic move', async () => {
  move = () => new Promise(() => {})
  mount()
  await screen.findByText(deal.title)
  const gauge = (name: string) => screen.getByRole('region', { name }).querySelector('.pipeline-tide-fill')
  expect(gauge('New')).toHaveAttribute('height', '100')
  expect(gauge('Won stage')).toHaveAttribute('height', '0')
  await userEvent.selectOptions(screen.getByRole('combobox'), 'won')
  expect(gauge('New')).toHaveAttribute('height', '0')
  expect(gauge('Won stage')).toHaveAttribute('height', '100')
})

test('tide gauge scales against the largest total', async () => {
  const half = { ...deal, id: 'deal-2', title: 'Second opportunity', stage_key: 'won', amount_cents: deal.amount_cents / 2 }
  fetchMock.mockImplementation(async (url: URL) => {
    if (String(url).endsWith('/pipeline')) return Response.json([groups[1], { stage: stages[1], deals: [half], total_cents: half.amount_cents }])
    if (String(url).endsWith('/me')) return Response.json({ permissions: [] })
    return Response.json({ pipeline: stages })
  })
  mount()
  await screen.findByText(deal.title)
  expect(screen.getByRole('region', { name: 'Won stage' }).querySelector('.pipeline-tide-fill')).toHaveAttribute('height', '50')
})

test('commits the moved tile during the view transition snapshot callback', async () => {
  move = () => new Promise(() => {})
  const transition = vi.fn((update: () => void) => {
    update()
    expect(within(screen.getByRole('region', { name: 'Won stage' })).getByText(deal.title)).toBeInTheDocument()
  })
  Object.defineProperty(document, 'startViewTransition', { configurable: true, value: transition })
  try {
    mount()
    await userEvent.selectOptions(await screen.findByRole('combobox'), 'won')
    expect(transition).toHaveBeenCalledOnce()
  } finally {
    Reflect.deleteProperty(document, 'startViewTransition')
  }
})
