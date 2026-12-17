// A list row that a finger swipes sideways, on a touch screen only: the row
// follows the finger over a coloured strip with the action's icon, and a
// swipe past 40% of its width, or a flick, does the action; a shorter one
// springs back. The direction locks after 10px, and a move that starts
// upright is the list's scroll. A swipe that starts at either edge of the
// screen is the system's own back gesture, and is left to it. An action that
// takes the message out of the list slides the row out and closes the list
// up; the others spring back as they run.

import {
  useEffect,
  useRef,
  useState,
  type MouseEvent,
  type PointerEvent,
  type ReactNode,
} from 'react'

import { LONG_PRESS_SLOP } from './Bulk'
import { showOnPage } from './Busy'
import { Icon, type IconName } from './Icon'

export type SwipeAction = {
  label: string
  icon: IconName
  tone: 'danger' | 'warning' | 'accent'
  leaves: boolean // the message leaves the list
  ask?: string // asked first, for what cannot be undone
  // Whether the message left the list, for one that leaves: when it did not,
  // as on a refusal, the row comes back
  run: () => Promise<boolean>
}

const EDGE_PX = 20
const COMMIT_SHARE = 0.4
// A flick: this fast over the last moves, and this far
const FLICK_PX_PER_MS = 0.5
const FLICK_MIN_PX = 40
const FLICK_WINDOW_MS = 100
const SLIDE_MS = 200
const CLOSE_MS = 150
// A click this soon after a swipe is the swipe's own, and opens nothing
const CLICK_AFTER_MS = 400

type Gesture = {
  id: number
  x: number
  y: number
  lock: 'x' | null
  moves: { x: number; t: number }[]
}

const reduced = () =>
  window.matchMedia('(prefers-reduced-motion: reduce)').matches

// The time a motion takes, none when motion is reduced
const motion = (ms: number) => (reduced() ? 0 : ms)

export function SwipeRow({
  className,
  left,
  right,
  children,
}: {
  className: string
  left?: SwipeAction // a swipe to the left
  right?: SwipeAction // a swipe to the right
  children: ReactNode
}) {
  const row = useRef<HTMLLIElement>(null)
  const gesture = useRef<Gesture | null>(null)
  const swipedAt = useRef(-Infinity)
  const live = useRef(true)
  // An action under way: a swipe meanwhile would act on the row as it was
  const busy = useRef(false)
  const [dx, setDx] = useState(0)
  // Following the finger, or moving by itself
  const [moving, setMoving] = useState<'drag' | 'settle' | null>(null)
  useEffect(() => {
    live.current = true
    return () => {
      live.current = false
    }
  }, [])

  // Back in place: moving by itself, unless it is there already or motion
  // is reduced, when no transition ends
  const reset = () => {
    gesture.current = null
    setMoving(dx === 0 || reduced() ? null : 'settle')
    setDx(0)
  }

  const commit = async (action: SwipeAction, side: number) => {
    busy.current = true
    try {
      await commitOnce(action, side)
    } finally {
      busy.current = false
    }
  }

  const commitOnce = async (action: SwipeAction, side: number) => {
    const li = row.current
    if (!li) return
    if (action.ask && !window.confirm(action.ask)) {
      reset()
      return
    }
    // The row springs back or closes, so the page's bar shows it under way
    const run = () => {
      const change = action.run()
      showOnPage(change)
      return change
    }
    if (!action.leaves) {
      reset()
      await run()
      return
    }
    setMoving('settle')
    setDx(side * li.offsetWidth)
    await new Promise((resolve) => window.setTimeout(resolve, motion(SLIDE_MS)))
    // Gone meanwhile, as when the member opened another folder: the action
    // still runs, without the row to close
    if (!live.current) {
      await run()
      return
    }
    // Closed, its divider too, and out of reach, until the list drops the
    // row, which may wait for a reload
    const closing = li.animate(
      [
        {
          height: `${li.offsetHeight}px`,
          borderBottomWidth: getComputedStyle(li).borderBottomWidth,
        },
        { height: '0px', borderBottomWidth: '0px' },
      ],
      { duration: motion(CLOSE_MS), fill: 'forwards' }
    )
    li.inert = true
    let left = false
    try {
      left = await run()
    } finally {
      if (!left && live.current) {
        closing.cancel()
        li.inert = false
        reset()
      }
    }
  }

  const onPointerDown = (e: PointerEvent<HTMLLIElement>) => {
    if (e.pointerType !== 'touch' || !e.isPrimary || (!left && !right)) return
    if (busy.current) return
    if (moving === 'settle' && dx !== 0) return
    // Either edge: some systems go back from the right one too
    if (e.clientX < EDGE_PX || e.clientX > window.innerWidth - EDGE_PX) return
    gesture.current = {
      id: e.pointerId,
      x: e.clientX,
      y: e.clientY,
      lock: null,
      moves: [{ x: e.clientX, t: e.timeStamp }],
    }
  }

  const onPointerMove = (e: PointerEvent<HTMLLIElement>) => {
    const g = gesture.current
    if (!g || e.pointerId !== g.id) return
    const across = e.clientX - g.x
    const down = e.clientY - g.y
    if (!g.lock) {
      // As far as a long press may move, so that the move that locks the
      // direction also ends its wait, before the row takes the pointer
      if (Math.hypot(across, down) <= LONG_PRESS_SLOP) return
      if (Math.abs(down) >= Math.abs(across)) {
        gesture.current = null // a scroll
        return
      }
      g.lock = 'x'
      try {
        e.currentTarget.setPointerCapture(e.pointerId)
      } catch {
        // The pointer ended meanwhile: its up or cancel ends the swipe
      }
      setMoving('drag')
    }
    g.moves = [
      ...g.moves.filter((m) => e.timeStamp - m.t <= FLICK_WINDOW_MS),
      { x: e.clientX, t: e.timeStamp },
    ]
    // Only towards a side with an action
    const action = across < 0 ? left : right
    setDx(action ? across : 0)
  }

  const onPointerUp = (e: PointerEvent<HTMLLIElement>) => {
    const g = gesture.current
    if (!g || e.pointerId !== g.id) return
    gesture.current = null
    if (!g.lock) return
    swipedAt.current = e.timeStamp
    const across = e.clientX - g.x
    const action = across < 0 ? left : right
    const first = g.moves[0]
    const speed =
      e.timeStamp > first.t
        ? (e.clientX - first.x) / (e.timeStamp - first.t)
        : 0
    const width = e.currentTarget.offsetWidth
    const far = Math.abs(across) >= width * COMMIT_SHARE
    const flick =
      Math.abs(across) >= FLICK_MIN_PX &&
      Math.abs(speed) >= FLICK_PX_PER_MS &&
      Math.sign(speed) === Math.sign(across)
    if (action && (far || flick)) commit(action, Math.sign(across))
    else reset()
  }

  const onPointerCancel = () => {
    if (gesture.current?.lock) reset()
    gesture.current = null
  }

  // The click that ends a swipe opens nothing
  const onClickCapture = (e: MouseEvent) => {
    if (e.timeStamp - swipedAt.current > CLICK_AFTER_MS) return
    e.preventDefault()
    e.stopPropagation()
  }

  const shown = dx < 0 ? left : dx > 0 ? right : undefined
  // Swiped until the row is home again, after its spring back too
  const classes = [className, (dx !== 0 || moving) && 'swiping']
    .filter(Boolean)
    .join(' ')
  return (
    <li
      ref={row}
      className={classes}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerCancel}
      onClickCapture={onClickCapture}
    >
      {shown && (
        <span
          className={`swipe-strip ${shown.tone} ${dx < 0 ? 'from-right' : 'from-left'}`}
          aria-hidden="true"
        >
          <Icon name={shown.icon} />
          {shown.label}
        </span>
      )}
      <div
        className="row-face"
        style={
          dx !== 0 || moving
            ? {
                transform: `translateX(${dx}px)`,
                transition:
                  moving === 'settle'
                    ? `transform ${SLIDE_MS}ms ease-out`
                    : 'none',
              }
            : undefined
        }
        onTransitionEnd={(e) => {
          // The row's own move, not a button's colour inside it
          if (e.target !== e.currentTarget || e.propertyName !== 'transform')
            return
          if (dx === 0) setMoving(null)
        }}
      >
        {children}
      </div>
    </li>
  )
}
