// A list of video meeting rooms that can be added to, changed and deleted:
// the deployment's on the Admin page, a mailbox's in its calendar
// (meetings.ts). A room's invite code goes into its stored link only when the
// room gives it to guests: members only is the default.

import { useState } from 'react'

import { type MeetingRoom } from './api'
import { attempt } from './batch'
import { useChange } from './Busy'
import { IconButton } from './Buttons'
import {
  hasCode,
  MAX_ROOMS,
  roomLinkOf,
  roomProblem,
  withoutCode,
} from './meetings'

// What a room's invite code does once guests get it
export const INVITE_WARNING =
  'Anyone the invitation reaches can then join the group, also someone it is passed on to.'

// A room's link as a list shows it, without its invite code
const shownLink = (link: string) => withoutCode(link).replace(/^https:\/\//, '')

export function RoomEditor({
  label,
  rooms,
  failed,
  put,
  remove,
  onChanged,
  onBusy,
}: {
  label: string // the list's name
  rooms: MeetingRoom[] | null // null while they load, or when they failed
  failed: boolean // they failed to load: the error shows elsewhere
  put: (room: MeetingRoom) => Promise<unknown>
  remove: (id: bigint) => Promise<unknown>
  // After a change, also one refused: the rooms read again, which the
  // editor waits for, so that no list from before it is used meanwhile
  onChanged: () => Promise<unknown>
  onBusy?: (busy: boolean) => void // while a change and its reload run
}) {
  // The room in the form, id 0 for a new one
  const [editing, setEditing] = useState<MeetingRoom | null>(null)
  const [name, setName] = useState('')
  const [link, setLink] = useState('')
  const [invite, setInvite] = useState(false)
  const [busy, setBusy] = useState(false)
  const [saving, track] = useChange()
  const [error, setError] = useState('')

  const start = (room: MeetingRoom) => {
    setEditing(room)
    setName(room.name)
    setLink(room.link)
    setInvite(hasCode(room.link))
    setError('')
  }

  const run = async (change: () => Promise<unknown>) => {
    setBusy(true)
    onBusy?.(true)
    let done = false
    await attempt(async () => {
      await change()
      done = true
    }, setError)
    await onChanged()
    setBusy(false)
    onBusy?.(false)
    return done
  }

  const save = async () => {
    if (!editing) return
    const typed = roomLinkOf(link)
    // Members only: the link without its invite code
    const stored = invite ? typed : withoutCode(typed)
    const why = roomProblem(name, stored)
    if (why) {
      setError(why)
      return
    }
    const room = { id: editing.id, name: name.trim(), link: stored }
    if (await run(() => put(room))) setEditing(null)
  }

  const coded = hasCode(roomLinkOf(link))
  return (
    <div className="meeting-rooms">
      {rooms === null ? (
        !failed && <p className="hint">Loading the rooms…</p>
      ) : rooms.length === 0 ? (
        <p className="hint">No rooms yet.</p>
      ) : (
        <ul className="room-list" aria-label={label}>
          {rooms.map((room) => (
            <li key={String(room.id)}>
              <span className="room-name">{room.name}</span>
              <span className="room-link">{shownLink(room.link)}</span>
              <span className="room-access">
                {hasCode(room.link) ? 'invite link' : 'members only'}
              </span>
              <IconButton
                className="bare"
                label="Edit room"
                name={room.name}
                icon="compose"
                disabled={busy}
                onClick={() => start(room)}
              />
              <IconButton
                className="bare"
                label="Delete room"
                name={room.name}
                icon="trash"
                disabled={busy}
                onClick={() => run(() => remove(room.id))}
              />
            </li>
          ))}
        </ul>
      )}
      {editing ? (
        <form
          className="room-form"
          onSubmit={(e) => {
            e.preventDefault()
            track(save())
          }}
        >
          <label>
            Name
            <input
              aria-label="Room name"
              disabled={busy}
              value={name}
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            OpenChat link
            <input
              aria-label="Room link"
              placeholder="https://oc.app/chats/group/…"
              disabled={busy}
              value={link}
              onChange={(e) => {
                const next = e.target.value
                // A link pasted or changed with an invite code starts as
                // members only: giving out a code is chosen for that code
                if (hasCode(roomLinkOf(next))) setInvite(false)
                setLink(next)
              }}
            />
          </label>
          {coded && (
            <label className="check">
              <input
                type="checkbox"
                checked={invite}
                disabled={busy}
                onChange={(e) => setInvite(e.target.checked)}
              />
              Give guests the invite code
            </label>
          )}
          {coded && (
            <p className={invite ? 'warning' : 'hint'}>
              {invite
                ? INVITE_WARNING
                : 'Members only: invitations carry the link without its invite code, so only members of the chat can join.'}
            </p>
          )}
          <div className="toolbar">
            <IconButton
              type="submit"
              variant="primary"
              label="Save room"
              icon="check"
              busy={saving}
              disabled={busy}
            />
            <IconButton
              label="Cancel"
              icon="close"
              disabled={busy}
              onClick={() => {
                setEditing(null)
                setError('')
              }}
            />
          </div>
        </form>
      ) : (
        rooms !== null &&
        rooms.length < MAX_ROOMS && (
          <div className="toolbar">
            <IconButton
              label="Add room"
              icon="plus"
              disabled={busy}
              onClick={() => start({ id: 0n, name: '', link: '' })}
            />
          </div>
        )
      )}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </div>
  )
}
