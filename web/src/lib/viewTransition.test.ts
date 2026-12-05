import { afterEach, expect, test, vi } from 'vitest'
import { withViewTransition } from './viewTransition'

afterEach(() => { vi.unstubAllGlobals(); Reflect.deleteProperty(document, 'startViewTransition') })

test('runs the update directly when View Transitions are unavailable', () => {
  const update = vi.fn()
  withViewTransition(update)
  expect(update).toHaveBeenCalledExactlyOnceWith()
})

test('wraps updates in a supported View Transition', () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: false })))
  const transition = vi.fn((update: () => void) => update())
  Object.defineProperty(document, 'startViewTransition', { configurable: true, value: transition })
  const update = vi.fn()
  withViewTransition(update)
  expect(transition).toHaveBeenCalledOnce()
  expect(update).toHaveBeenCalledExactlyOnceWith()
})

test('respects reduced motion even when View Transitions are supported', () => {
  vi.stubGlobal('matchMedia', vi.fn(() => ({ matches: true })))
  const transition = vi.fn()
  Object.defineProperty(document, 'startViewTransition', { configurable: true, value: transition })
  const update = vi.fn()
  withViewTransition(update)
  expect(transition).not.toHaveBeenCalled()
  expect(update).toHaveBeenCalledOnce()
})
