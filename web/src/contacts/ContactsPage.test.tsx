import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import ContactsPage from '../pages/ContactsPage'
import i18n from '../i18n'

vi.mock('../auth/AuthProvider', () => ({ useAuth: () => ({ getToken: async () => 'test', signOut: vi.fn() }) }))
function Location() { return <output aria-label="Location">{useLocation().search}</output> }
function mount(entry = '/contacts') {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter initialEntries={[entry]}><ContactsPage /><Location /></MemoryRouter></QueryClientProvider>)
}
beforeEach(async () => { await i18n.changeLanguage('en') })
test('debounced search updates URL, resets offset and renders matching contacts', async () => {
  const fetcher = vi.fn(async (url: URL) => new Response(JSON.stringify({ items: url.searchParams.get('q') === 'Sample' ? [{ id: 'c1', first_name: 'Sample', last_name: 'Contact', email: 'sample@example.test', phone: null, preferred_language: 'en' }] : [], total: url.searchParams.get('q') === 'Sample' ? 1 : 0 })))
  vi.stubGlobal('fetch', fetcher)
  mount('/contacts?offset=25')
  await userEvent.type(screen.getByRole('searchbox', { name: 'Search contacts' }), 'Sample')
  expect(screen.getByLabelText('Location')).not.toHaveTextContent('q=Sample')
  expect(await screen.findByRole('link', { name: 'Sample Contact' })).toHaveAttribute('href', '/contacts/c1')
  expect(screen.getByLabelText('Location')).toHaveTextContent('q=Sample&offset=0')
  expect(fetcher.mock.calls.some(([url]) => url.searchParams.get('limit') === '25')).toBe(true)
})
test('empty list and pagination reflect URL state', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [], total: 0 }))))
  mount()
  expect(await screen.findByText('No contacts found.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
})
test('next and previous request pages of 25 and preserve search', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({ items: [{ id: 'c1', first_name: 'Sample', last_name: 'Contact', preferred_language: 'en' }], total: 51 }))))
  mount('/contacts?q=Sample&offset=0')
  await screen.findByRole('link', { name: 'Sample Contact' })
  await userEvent.click(screen.getByRole('button', { name: 'Next' }))
  await waitFor(() => expect(screen.getByLabelText('Location')).toHaveTextContent('q=Sample&offset=25'))
  await userEvent.click(screen.getByRole('button', { name: 'Previous' }))
  expect(screen.getByLabelText('Location')).toHaveTextContent('offset=0')
})
