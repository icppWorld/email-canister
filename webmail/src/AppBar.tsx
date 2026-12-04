// Each page's bar along the top: ☰ for the navigation, which opens the
// drawer (Drawer.tsx) at phone width, or folds the one beside the page to its
// rail of folder icons and back, then the page's
// title over the open mailbox's address, then the page's own actions. A mode,
// such as selecting messages, puts its own title in their place, and its own
// button after ☰, or in ☰'s place at phone width where room is short; or, as
// the search field does at phone width, it takes the whole bar. Every
// bar is drawn in App's place for it, above the page, so a list's spans the
// list and the reader beside it as any other page's does.

import {
  createContext,
  useContext,
  useSyncExternalStore,
  type ReactNode,
  type Ref,
} from 'react'
import { createPortal } from 'react-dom'

import { IconButton } from './Buttons'

// A hook for whether a media query matches, rendered again as that changes.
// The query is made on first use.
export function mediaQueryHook(text: string): () => boolean {
  let query: MediaQueryList | undefined
  const list = () => (query ??= window.matchMedia(text))
  const watch = (changed: () => void) => {
    const media = list()
    media.addEventListener('change', changed)
    return () => media.removeEventListener('change', changed)
  }
  return function useMediaQuery() {
    return useSyncExternalStore(watch, () => list().matches)
  }
}

// Whether the page is at phone width, the breakpoint in styles.css
export const usePhone = mediaQueryHook('(max-width: 760px)')

// What App gives every page's bar
export const PageBar = createContext<{
  title: string
  address: string
  menu: () => void // what ☰ does
  expanded?: boolean // the navigation beside the page: open or folded
  slot: HTMLElement | null // where the bar is drawn
}>({ title: '', address: '', menu: () => {}, slot: null })

// ☰, for the navigation
function MenuButton() {
  const page = useContext(PageBar)
  return (
    <IconButton
      label="Menu"
      icon="menu"
      aria-expanded={page.expanded}
      onClick={page.menu}
    />
  )
}

export function AppBar({
  lead,
  title,
  bare = false,
  label,
  ref,
  children,
}: {
  lead?: ReactNode // a mode's button: after ☰, or at phone width in its place
  title?: string // a mode's own, in place of the page's title and address
  bare?: boolean // only the children, with no ☰ or title
  label?: string // a mode's bar is a toolbar of that name
  ref?: Ref<HTMLDivElement>
  children?: ReactNode
}) {
  const page = useContext(PageBar)
  const phone = usePhone()
  if (!page.slot) return null
  return createPortal(
    <div
      className="appbar"
      role={label ? 'toolbar' : undefined}
      aria-label={label}
      ref={ref}
    >
      {!bare && (
        <>
          {(lead === undefined || !phone) && <MenuButton />}
          {lead}
          <div className="appbar-title">
            <strong>{title ?? page.title}</strong>
            {title === undefined && (
              <span data-testid="address">{page.address}</span>
            )}
          </div>
        </>
      )}
      {children}
    </div>,
    page.slot
  )
}
