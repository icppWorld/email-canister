// Changes to messages that show at once, before the canister has made them: a
// star, Keep for ever, read and unread. Each can be taken back as easily, so
// one that is refused goes back as it was, and the page says why.

import { useCallback, useEffect, useRef, useState } from 'react'

// What a change sets. Two of the same on one message reach the canister in
// the order made; others do not wait for each other.
type Field = 'star' | 'seen' | 'kept'

interface Change<T> {
  ids: ReadonlySet<bigint>
  field: Field
  apply: (message: T) => T
  sent: Promise<unknown> // it waits for none before it any more
  ended: Promise<unknown>
}

// The changes under way, over the messages as the canister last gave them:
// `show` gives a message with them, and `change` makes one and shows it until
// `call` ends. `call` sets what the canister changed on the page's own
// messages itself, before it ends, so nothing flickers.
export function useInstant<T>(idOf: (message: T) => bigint) {
  const [changes, setChanges] = useState<Change<T>[]>([])
  const running = useRef<Change<T>[]>([])
  const update = (next: Change<T>[]) => {
    running.current = next
    setChanges(next)
  }
  const change = async (
    ids: bigint[],
    field: Field,
    apply: (message: T) => T,
    call: () => Promise<void>
  ): Promise<void> => {
    const before = running.current
      .filter((c) => c.field === field && ids.some((id) => c.ids.has(id)))
      .map((c) => c.ended)
    // Refused or not, what went before has its answer first
    const sent = Promise.allSettled(before)
    const ended = sent.then(call)
    const mine = { ids: new Set(ids), field, apply, sent, ended }
    update([...running.current, mine])
    try {
      await ended
    } finally {
      update(running.current.filter((c) => c !== mine))
    }
  }
  // Once every change of these messages is on its way, for a change that must
  // not overtake one
  const sent = (ids: bigint[]) =>
    Promise.all(
      running.current
        .filter((c) => ids.some((id) => c.ids.has(id)))
        .map((c) => c.sent)
    )
  const show = (message: T): T =>
    changes.reduce(
      (now, c) => (c.ids.has(idOf(now)) ? c.apply(now) : now),
      message
    )
  return { show, change, sent }
}

// Shows a refusal `here`, or `elsewhere` once this part of the page is gone,
// as a change shown at once may be refused after the member went on
export function useRefusal(
  here: (text: string) => void,
  elsewhere: (text: string) => void
): (text: string) => void {
  const live = useRef(true)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])
  const to = useRef({ here, elsewhere })
  useEffect(() => {
    to.current = { here, elsewhere }
  })
  return useCallback(
    (text) =>
      live.current ? to.current.here(text) : to.current.elsewhere(text),
    []
  )
}

// What the note says of a change refused after its page was left
export const lostText = (text: string) => `A change was not saved: ${text}`
