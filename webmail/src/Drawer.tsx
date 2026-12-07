// The ☰ drawer: the navigation as a modal dialog along the left edge, at
// phone width; wider, the navigation is beside the page. The focus moves into
// it as it opens, and back to where it was when it closes,
// or, when it went to a page of its own, to that page's ☰.
// Escape, a click on the backdrop beside it, and choosing one of its buttons
// close it.

import { useRef, type ReactNode } from 'react'

import { useModal } from './modal'

// The ☰ of the page shown, as the one the drawer was opened from left with
// its page; wider than a phone, where there is no ☰, the account menu at the
// navigation's foot, which opens the dialogs that come back here
export const focusMenu = () =>
  document
    .querySelector<HTMLElement>(
      '.appbar [aria-label="Menu"], nav.navigation .account summary'
    )
    ?.focus()

export function Drawer({
  onClose,
  foot,
  children,
}: {
  onClose: () => void
  foot: ReactNode // below the navigation, which scrolls above it
  children: ReactNode
}) {
  const box = useRef<HTMLDialogElement>(null)
  useModal(box, focusMenu)
  return (
    <dialog
      ref={box}
      className="drawer"
      aria-label="Navigation"
      // Escape: the browser closes it, and the page follows
      onClose={onClose}
      onClick={(e) => {
        // A click on the backdrop reaches the dialog itself, as its content
        // fills it
        const target = e.target as Element
        if (target === e.currentTarget || target.closest('button')) onClose()
      }}
    >
      <div className="navigation-body">{children}</div>
      {foot}
    </dialog>
  )
}
