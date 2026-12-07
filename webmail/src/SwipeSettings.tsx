// What a swipe to each side does in a mail list, as each member chooses in
// the account menu's "Swipe actions…". Each folder applies the choice where
// it can: in Spam, Spam is "Not spam"; Keep for ever only where retention
// allows it, the Inbox and Sent; Sent has no Spam or Mark read. Trash and the
// calendar have no swipes.

import { useCallback, useEffect, useRef, useState } from 'react'

import { errorText } from './api'
import { IconButton } from './Buttons'
import { focusMenu } from './Drawer'
import { useModal } from './modal'
import { store, stored } from './storage'

export type SwipeChoice = 'trash' | 'spam' | 'keep' | 'read' | 'none'
export type Swipes = { left: SwipeChoice; right: SwipeChoice }

export const DEFAULT_SWIPES: Swipes = { left: 'trash', right: 'spam' }

export const SWIPE_CHOICES: [SwipeChoice, string][] = [
  ['trash', 'Trash'],
  ['spam', 'Spam'],
  ['keep', 'Keep for ever'],
  ['read', 'Mark read or unread'],
  ['none', 'None'],
]

const isChoice = (value: unknown): value is SwipeChoice =>
  SWIPE_CHOICES.some(([choice]) => choice === value)

// A stored pair, or the default for anything else
export function swipesOf(left: unknown, right: unknown): Swipes {
  return {
    left: isChoice(left) ? left : DEFAULT_SWIPES.left,
    right: isChoice(right) ? right : DEFAULT_SWIPES.right,
  }
}

// The signed-in member's choice, kept in this browser for them, and the way
// to change it
export function useSwipes(
  principal: string | undefined
): [Swipes, (next: Swipes) => Promise<void>] {
  const key = principal ? `swipes:${principal}` : null
  const read = useCallback(() => {
    try {
      const kept = JSON.parse((key && stored(key)) || '{}')
      return swipesOf(kept?.left, kept?.right)
    } catch {
      return DEFAULT_SWIPES
    }
  }, [key])
  const [swipes, setSwipes] = useState(read)
  useEffect(() => setSwipes(read()), [read])
  const choose = useCallback(
    async (next: Swipes) => {
      setSwipes(next)
      if (key) store(key, JSON.stringify(next))
    },
    [key]
  )
  return [swipes, choose]
}

export function SwipeDialog({
  swipes,
  onChoose,
  onClose,
}: {
  swipes: Swipes
  onChoose: (next: Swipes) => Promise<void>
  onClose: () => void
}) {
  const box = useRef<HTMLDialogElement>(null)
  useModal(box, focusMenu)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const choose = async (next: Swipes) => {
    setError('')
    setBusy(true)
    try {
      await onChoose(next)
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy(false)
    }
  }

  const side = (key: keyof Swipes, label: string) => (
    <label>
      {label}
      <select
        value={swipes[key]}
        disabled={busy}
        onChange={(e) =>
          choose({ ...swipes, [key]: e.target.value as SwipeChoice })
        }
      >
        {SWIPE_CHOICES.map(([value, name]) => (
          <option key={value} value={value}>
            {name}
          </option>
        ))}
      </select>
    </label>
  )

  return (
    <dialog
      ref={box}
      className="export-dialog swipe-dialog"
      aria-label="Swipe actions"
      onClose={onClose}
    >
      <div className="compose-bar">
        <h2>Swipe actions</h2>
        <IconButton
          className="bare"
          label="Close"
          icon="close"
          onClick={onClose}
        />
      </div>
      <div className="export-body">
        <p className="hint">
          On a touch screen, swipe a message in a list to the left or right. In
          Spam, Spam takes it back to the Inbox. Keep for ever works in the
          Inbox and Sent.
        </p>
        {side('left', 'Swipe left')}
        {side('right', 'Swipe right')}
        {busy && (
          <p className="hint" role="status">
            Saving…
          </p>
        )}
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
      </div>
    </dialog>
  )
}
