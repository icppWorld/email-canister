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
  // Once the canister has answered each change of `field` on these messages,
  // refused or not
  const settled = (ids: bigint[], field: Field) =>
    Promise.allSettled(
      running.current
        .filter((c) => c.field === field && ids.some((id) => c.ids.has(id)))
        .map((c) => c.ended)
    )
  const change = async (
    ids: bigint[],
    field: Field,
    apply: (message: T) => T,
    call: () => Promise<void>
  ): Promise<void> => {
    const ended = settled(ids, field).then(call)
    const mine = { ids: new Set(ids), field, apply, ended }
    update([...running.current, mine])
    try {
      await ended
    } finally {
      update(running.current.filter((c) => c !== mine))
    }
  }
  const show = (message: T): T =>
    changes.reduce(
      (now, c) => (c.ids.has(idOf(now)) ? c.apply(now) : now),
      message
    )
  return { show, change, settled }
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

// The same for a list: in a note once its page was left, and while `hidden`, as
// an open message hides the list and its error at phone width
export function useListRefusal(
  hidden: boolean,
  here: (text: string) => void,
  notify: (toast: { text: string }) => void
): (text: string) => void {
  const lost = (text: string) =>
    notify({ text: `A change was not saved: ${text}` })
  return useRefusal((text) => (text && hidden ? lost(text) : here(text)), lost)
}
