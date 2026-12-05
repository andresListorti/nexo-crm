import { flushSync } from 'react-dom'

/** Commit React updates inside the browser's snapshot callback. */
export function withViewTransition(update: () => void): void {
  if (typeof document.startViewTransition === 'function'
    && !window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
    document.startViewTransition(() => { flushSync(update) })
  } else {
    update()
  }
}
