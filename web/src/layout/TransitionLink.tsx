import { NavLink, useLinkClickHandler, type NavLinkProps } from 'react-router-dom'
import { withViewTransition } from '../lib/viewTransition'

/** Preserve native link gestures, downloads and new-tab navigation. */
export default function TransitionLink({ onClick, reloadDocument, ...props }: NavLinkProps) {
  const navigate = useLinkClickHandler(props.to, {
    target: props.target, replace: props.replace, state: props.state,
    relative: props.relative, preventScrollReset: props.preventScrollReset,
  })
  return <NavLink {...props} reloadDocument={reloadDocument} onClick={event => {
    onClick?.(event)
    if (event.defaultPrevented || reloadDocument || props.download
      || event.button !== 0 || event.metaKey || event.altKey || event.ctrlKey || event.shiftKey
      || (props.target && props.target !== '_self')) return
    event.preventDefault()
    withViewTransition(() => navigate(event))
  }} />
}
