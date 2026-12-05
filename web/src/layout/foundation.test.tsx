import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, expect, test, vi } from 'vitest'
import PageHeader from './PageHeader'
import TransitionLink from './TransitionLink'

afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(document, 'startViewTransition') })

test('page header keeps the title as its sole accessible heading', () => {
  const { container } = render(<PageHeader title="Oportunidades" />)
  expect(screen.getByRole('heading', { level: 1, name: 'Oportunidades' })).toBeInTheDocument()
  expect(container.querySelector('.page-header-band')).toHaveAttribute('aria-hidden', 'true')
  expect(container.querySelector('[style]')).toBeNull()
})

test('navigation transitions preserve the route and active accessible state', async () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })))
  const transition = vi.fn((update: () => void) => update())
  Object.defineProperty(document, 'startViewTransition', { configurable: true, value: transition })
  render(<MemoryRouter initialEntries={['/pipeline']}><TransitionLink to="/contacts">Contacts</TransitionLink><Routes><Route path="pipeline" element={<p>Board</p>} /><Route path="contacts" element={<p>Contact list</p>} /></Routes></MemoryRouter>)
  await userEvent.click(screen.getByRole('link', { name: 'Contacts' }))
  expect(screen.getByText('Contact list')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Contacts' })).toHaveAttribute('aria-current', 'page')
  expect(transition).toHaveBeenCalledOnce()
})

test('modified and new-tab clicks preserve native navigation without transitions', () => {
  const transition = vi.fn()
  Object.defineProperty(document, 'startViewTransition', { configurable: true, value: transition })
  render(<MemoryRouter initialEntries={['/pipeline']}><TransitionLink to="/contacts" target="_blank">Contacts</TransitionLink></MemoryRouter>)
  fireEvent.click(screen.getByRole('link', { name: 'Contacts' }), { ctrlKey: true })
  fireEvent.click(screen.getByRole('link', { name: 'Contacts' }))
  expect(transition).not.toHaveBeenCalled()
  expect(screen.getByRole('link', { name: 'Contacts' })).not.toHaveAttribute('aria-current')
})
