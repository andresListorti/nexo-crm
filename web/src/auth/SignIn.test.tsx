import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { AuthProvider, useAuth } from './AuthProvider'
import SignIn from './SignIn'
import i18n from '../i18n'
function Harness() { const auth = useAuth(); return auth.status === 'signedIn' ? <p>Authenticated</p> : <SignIn /> }
beforeEach(async () => { vi.stubGlobal('fetch', vi.fn()); await i18n.changeLanguage('en') })
async function submit() {
  render(<AuthProvider><Harness /></AuthProvider>)
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Development token'), 'fixture-token')
  await user.click(screen.getByRole('button', { name: 'Sign in' }))
}

test('hero is decorative and keeps the product heading and sign-in form accessible', () => {
  const { container } = render(<AuthProvider><SignIn /></AuthProvider>)
  expect(screen.getByRole('heading', { level: 1, name: i18n.t('common.product') })).toBeInTheDocument()
  expect(container.querySelector('.sign-in-hero img')).toHaveAttribute('alt', '')
  expect(screen.getByLabelText('Development token')).toBeRequired()
  expect(screen.getByRole('button', { name: 'Sign in' })).toBeEnabled()
  expect(container.querySelector('[style]')).toBeNull()
})
test('validates token with me before storing in session', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{}'))
  await submit()
  expect(await screen.findByText('Authenticated')).toBeInTheDocument()
  expect(String(vi.mocked(fetch).mock.calls[0][0])).toContain('/api/v1/me')
  expect(sessionStorage.getItem('nexo.devToken')).toBe('fixture-token')
})
test('invalid token clears session and explains the failure', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{}', { status: 401 }))
  await submit()
  expect(await screen.findByRole('alert')).toHaveTextContent(i18n.t('auth.invalidToken'))
  expect(sessionStorage.getItem('nexo.devToken')).toBeNull()
})
test('non-401 errors show a safe translated message', async () => {
  vi.mocked(fetch).mockResolvedValue(new Response('{}', { status: 403 }))
  await submit()
  expect(await screen.findByRole('alert')).toHaveTextContent(i18n.t('errors.forbidden'))
})

test('expired restored token returns to sign-in with a message', async () => {
  sessionStorage.setItem('nexo.devToken', 'expired-fixture')
  vi.mocked(fetch).mockResolvedValue(new Response('{}', { status: 401 }))
  render(<AuthProvider><Harness /></AuthProvider>)
  expect(await screen.findByRole('alert')).toHaveTextContent(i18n.t('auth.invalidToken'))
  expect(sessionStorage.getItem('nexo.devToken')).toBeNull()
})
