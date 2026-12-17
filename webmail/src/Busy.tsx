// Shows that a change the person asked for is under way: a call that changes
// something takes seconds, as the canister's replicas agree on it first. The
// button clicked shows it in place of its icon (Buttons.tsx). Where that
// button is gone, as with its menu, its note or a swiped row, one slim bar at
// the top of the page does. What the page does by itself, such as a refresh or
// marking an opened message read, shows nothing, and neither does a change
// that shows as made at once (Instant.ts).

import {
  createContext,
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type FormHTMLAttributes,
} from 'react'

// A change that ends before this shows nothing, and one that shows stays as
// long as this at least, so that a fast answer does not flash
const SHOW_MS = 80
const HOLD_MS = 400

// The changes under way, and whether the bar shows each
const running = new Map<Promise<unknown>, boolean>()
const listeners = new Set<() => void>()
const changed = () => listeners.forEach((listener) => listener())
const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

// Counts a change as under way until it ends, refused or not: a refusal is
// shown by the caller
function add(change: Promise<unknown>, onBar: boolean): void {
  const known = running.has(change)
  running.set(change, onBar || running.get(change) === true)
  changed()
  if (known) return
  const end = () => {
    running.delete(change)
    changed()
  }
  change.then(end, end)
}

// Shows a change on the page's bar until it ends, and returns it; anything but
// a promise is no change
export function showOnPage<T>(change: T): T {
  if (change instanceof Promise) add(change, true)
  return change
}

// As a session ends, and as the next begins: the calls of the one before are
// no longer the page's
export function forgetChanges(): void {
  running.clear()
  changed()
}

// Whether to show `busy`, by the times above
export function useSteady(busy: boolean): boolean {
  const [shown, setShown] = useState(false)
  const since = useRef(0)
  useEffect(() => {
    if (busy === shown) return
    const wait = busy
      ? SHOW_MS
      : Math.max(0, since.current + HOLD_MS - performance.now())
    const timer = window.setTimeout(() => {
      since.current = performance.now()
      setShown(busy)
    }, wait)
    return () => window.clearTimeout(timer)
  }, [busy, shown])
  return shown
}

// Whether a change that this component started and shows is under way, and
// the way to hand it one, which returns it. If the component goes first, the
// bar takes over.
export function useChange(): [boolean, <T>(change: T) => T] {
  const [busy, setBusy] = useState(false)
  const own = useRef(new Set<Promise<unknown>>())
  useEffect(() => {
    const mine = own.current
    return () =>
      mine.forEach((change) => {
        // Not one of a session that ended, which took the component with it
        if (running.has(change)) showOnPage(change)
      })
  }, [])
  const track = useCallback(<T,>(change: T): T => {
    if (!(change instanceof Promise)) return change
    add(change, false)
    own.current.add(change)
    setBusy(true)
    const end = () => {
      own.current.delete(change)
      setBusy(own.current.size > 0)
    }
    change.then(end, end)
    return change
  }, [])
  return [busy, track]
}

// For a button: whether to show it busy, and its click, which does nothing
// while the change of the last one is under way
export function useBusyClick<A extends unknown[]>(
  onClick: ((...args: A) => unknown) | undefined,
  busy = false // also while the caller says so, as for a form's button
): [boolean, (...args: A) => void] {
  const [changing, track] = useChange()
  const shown = useSteady(changing || busy)
  return [
    shown,
    (...args) => {
      if (!changing) track(onClick?.(...args))
    },
  ]
}

// A form whose onSubmit returns the change it makes: its submit button shows
// it, also when Enter in a field submitted it
export const FormBusy = createContext(false)

export function ChangeForm({
  onSubmit,
  ...props
}: { onSubmit: () => unknown } & Omit<
  FormHTMLAttributes<HTMLFormElement>,
  'onSubmit'
>) {
  const [busy, track] = useChange()
  return (
    <FormBusy value={busy}>
      <form
        {...props}
        onSubmit={(e) => {
          e.preventDefault()
          track(onSubmit())
        }}
      />
    </FormBusy>
  )
}

// Of an icon's size, so it takes the place of one and nothing moves: an open
// ring that turns, or, with reduced motion, an hourglass
export function Spinner() {
  return (
    <svg
      className="icon spinner"
      viewBox="0 0 24 24"
      width="18"
      height="18"
      fill="none"
      stroke="currentColor"
      strokeWidth={2.5}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path className="spinner-ring" d="M12 3a9 9 0 1 0 9 9" />
      <path
        className="spinner-still"
        d="M5 22h14M5 2h14M17 22v-4l-5-6-5 6v4M7 2v4l5 6 5-6V2"
      />
    </svg>
  )
}

// The bar, over the top edge of the page
export function BusyBar() {
  const busy = useSyncExternalStore(subscribe, () =>
    [...running.values()].includes(true)
  )
  return useSteady(busy) ? (
    <div className="busy-bar" data-testid="busy-bar" aria-hidden="true" />
  ) : null
}

// Says once to a screen reader that changes are under way, however many.
// On the page, and in each dialog that makes changes: while a dialog is open,
// the page behind it is not read.
export function BusyNote() {
  const busy = useSyncExternalStore(subscribe, () => running.size > 0)
  return (
    <span className="busy-note" aria-live="polite" data-testid="busy-note">
      {useSteady(busy) ? 'Working…' : ''}
    </span>
  )
}
