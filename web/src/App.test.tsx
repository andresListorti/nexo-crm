import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { AuthProvider } from './auth/AuthProvider'
import App from './App'
import i18n from './i18n'
test('signed-in chrome switches language without reload', async () => {
  await i18n.changeLanguage('en')
  sessionStorage.setItem('nexo.devToken', 'fixture-token')
  vi.stubGlobal('fetch', vi.fn(async (url) => new Response(JSON.stringify(String(url).endsWith('/pack') ? { name: { en: 'Demo', es: 'Demostración' } } : { permissions: [] }))))
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><AuthProvider><MemoryRouter><App /></MemoryRouter></AuthProvider></QueryClientProvider>)
  expect(await screen.findByRole('link', { name: 'Pipeline' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Contacts' })).toBeInTheDocument()
  await userEvent.click(screen.getByRole('button', { name: 'Español' }))
  expect(screen.getByRole('link', { name: 'Contactos' })).toBeInTheDocument()
})
