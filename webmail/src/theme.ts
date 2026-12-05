// Whether the webmail is light or dark: as the system is set, the default,
// or the member's own choice, which the canister keeps for them (mail_theme).
// A choice is set on the root element as data-theme, which brand.css and
// styles.css follow; without one they follow prefers-color-scheme. This
// browser keeps a copy of the last choice, set at start-up so that the page
// does not first show the other theme; the stored choice wins once read.

import { useCallback, useEffect, useRef, useSyncExternalStore } from 'react'

import type { Backend } from './api'
import { store, stored } from './storage'

export type Theme = 'system' | 'light' | 'dark'

// In the canister's numbering: 0 the system's, 1 light, 2 dark
export const THEMES: readonly Theme[] = ['system', 'light', 'dark']

const KEY = 'theme'

const systemDark = () => window.matchMedia('(prefers-color-scheme: dark)')
const changed = new Set<() => void>()
let current: Theme = 'system'

export function applyTheme(theme: Theme): void {
  current = theme
  const root = document.documentElement
  if (theme === 'system') delete root.dataset.theme
  else root.dataset.theme = theme
  store(KEY, theme)
  changed.forEach((listener) => listener())
}

const kept = stored(KEY)
applyTheme(kept === 'light' || kept === 'dark' ? kept : 'system')

// Whether the page shows its dark theme now
export function isDark(): boolean {
  return current === 'dark' || (current === 'system' && systemDark().matches)
}

const subscribe = (listener: () => void) => {
  const media = systemDark()
  media.addEventListener('change', listener)
  changed.add(listener)
  return () => {
    media.removeEventListener('change', listener)
    changed.delete(listener)
  }
}

// Whether the page shows its dark theme, rendered again as that changes,
// by the member's choice or the system's setting
export function useDark(): boolean {
  return useSyncExternalStore(subscribe, isDark)
}

// The signed-in member's choice, read once per sign-in, and the way to change
// it: shown at once, then stored. A choice made before the first read
// arrives wins over that read, and choices are stored one after another, so
// that the last one made is the one kept. The promise fails when it could not
// be stored; the page keeps showing it until the next load.
export function useThemeChoice(
  backend: Backend | null
): [Theme, (next: Theme) => Promise<void>] {
  const theme = useSyncExternalStore(subscribe, () => current)
  const sessions = useRef(
    new WeakMap<Backend, { made: number; queue: Promise<void> }>()
  )
  const session = useCallback((of: Backend) => {
    let found = sessions.current.get(of)
    if (!found) {
      found = { made: 0, queue: Promise.resolve() }
      sessions.current.set(of, found)
    }
    return found
  }, [])
  useEffect(() => {
    if (!backend) return
    let live = true
    const before = session(backend).made
    backend.mail_theme().then(
      (number) => {
        if (live && session(backend).made === before)
          applyTheme(THEMES[Number(number)] ?? 'system')
      },
      () => {} // this browser's copy stays
    )
    return () => {
      live = false
    }
  }, [backend, session])
  const choose = useCallback(
    (next: Theme) => {
      if (!backend) return Promise.resolve()
      const own = session(backend)
      own.made += 1
      applyTheme(next)
      const saved = own.queue.then(() =>
        backend.mail_theme_set(BigInt(THEMES.indexOf(next)))
      )
      own.queue = saved.catch(() => {})
      return saved
    },
    [backend, session]
  )
  return [theme, choose]
}
