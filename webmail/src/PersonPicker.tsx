// Choosing who gets access in the Admin panel: a person by name, or someone
// by their User ID, which a person not in People yet can send

import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react'

import { IconButton } from './Buttons'
import { shortId } from './format'
import { useModal } from './modal'

// Someone with a name, by principal
export interface Named {
  principal: string
  name: string
}

// Who is picked: a person of the list, or with `other` a User ID as typed
export type Picked = { other: boolean; id: string }
export const NOBODY: Picked = { other: false, id: '' }

// The User ID picked, or '' for nobody: also when the person left the list
// since, as the list then shows nobody picked
export const pickedId = (picked: Picked, people: Named[]): string =>
  picked.other || people.some((p) => p.principal === picked.id)
    ? picked.id.trim()
    : ''

// The option after the people; no principal reads so
const OTHER = 'other'

export function PersonPicker({
  people,
  everyone,
  label,
  none,
  picked,
  onPick,
  ref,
}: {
  people: Named[] // to choose from; those without a name are left out
  everyone: Named[] // a name two of them have is shown with the start of its ID
  label: string
  none: string // what the list says while nobody is picked
  picked: Picked
  onPick: (picked: Picked) => void
  ref?: Ref<HTMLSelectElement>
}) {
  const shared = (name: string) =>
    everyone.filter((p) => p.name === name).length > 1
  return (
    <>
      <select
        ref={ref}
        aria-label={label}
        value={picked.other ? OTHER : pickedId(picked, people)}
        onChange={(e) =>
          onPick(
            e.target.value === OTHER
              ? { other: true, id: '' }
              : { other: false, id: e.target.value }
          )
        }
      >
        <option value="">{none}</option>
        {people
          .filter((p) => p.name !== '')
          .map((p) => (
            <option key={p.principal} value={p.principal}>
              {shared(p.name) ? `${p.name} (${shortId(p.principal)})` : p.name}
            </option>
          ))}
        <option value={OTHER}>Someone else, by User ID…</option>
      </select>
      {picked.other && (
        <input
          aria-label="User ID"
          placeholder="Their User ID"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          value={picked.id}
          onChange={(e) => onPick({ other: true, id: e.target.value })}
          required
        />
      )}
    </>
  )
}

// Asks who to give access to a mailbox. `onAdd` confirms it with the admin,
// and returns why it could not go on, or nothing.
export function MemberDialog({
  address,
  people,
  everyone,
  onAdd,
  onClose,
}: {
  address: string
  people: Named[] // who is not a member yet
  everyone: Named[]
  onAdd: (id: string) => string | undefined
  onClose: () => void
}) {
  const box = useRef<HTMLDialogElement>(null)
  useModal(box)
  // The list first, not the Close button, which the dialog would focus
  const list = useRef<HTMLSelectElement>(null)
  useEffect(() => list.current?.focus(), [])
  const [picked, setPicked] = useState(NOBODY)
  const [error, setError] = useState('')

  const add = (event: FormEvent) => {
    event.preventDefault()
    const id = pickedId(picked, people)
    setError(
      id === '' ? 'Choose who to add.' : (onAdd(id) ?? '') // '' while declined
    )
  }

  return (
    <dialog
      ref={box}
      className="export-dialog"
      aria-label={`Add a member to ${address}`}
      onClose={onClose}
    >
      <div className="compose-bar">
        <h2>Add a member to {address}</h2>
        <IconButton
          className="bare"
          label="Close"
          icon="close"
          onClick={onClose}
        />
      </div>
      <form className="export-body person-form" onSubmit={add}>
        <p className="hint">
          A member can read, delete and send from all mail in {address}.
        </p>
        <PersonPicker
          ref={list}
          people={people}
          everyone={everyone}
          label="Person"
          none="Choose a person"
          picked={picked}
          onPick={(next) => {
            setPicked(next)
            setError('')
          }}
        />
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div>
          <IconButton
            variant="primary"
            type="submit"
            label="Give access"
            icon="check"
          />
        </div>
      </form>
    </dialog>
  )
}
