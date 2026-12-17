// Choosing who gets access in the Admin panel: a person by name, or someone
// by their User ID, which a person not in People yet can send

import { useEffect, useRef, useState, type FormEvent, type Ref } from 'react'

import { IconButton } from './Buttons'
import { useModal } from './modal'

// Someone with a name, by principal. The label tells two of one name apart.
export interface Named {
  principal: string
  name: string
  label: string
}

// Who is picked: a person of the list, or with `other` a User ID as typed
export type Picked = { other: boolean; id: string }
export const NOBODY: Picked = { other: false, id: '' }

// Who can be chosen by name
const listed = (people: Named[]) => people.filter((p) => p.name !== '')

// The User ID picked, or '' for nobody: also when the person left the list
// since, or lost their name, as the list then shows nobody picked
export const pickedId = (picked: Picked, people: Named[]): string =>
  picked.other || listed(people).some((p) => p.principal === picked.id)
    ? picked.id.trim()
    : ''

// The option after the people; no principal reads so
const OTHER = 'other'

// Where a User ID is typed or pasted
export function UserIdInput({
  label,
  value,
  onChange,
}: {
  label: string
  value: string
  onChange: (text: string) => void
}) {
  return (
    <input
      aria-label={label}
      placeholder="Their User ID"
      autoCapitalize="none"
      autoCorrect="off"
      spellCheck={false}
      value={value}
      onChange={(e) => onChange(e.target.value)}
      pattern=".*\S.*"
      required
    />
  )
}

export function PersonPicker({
  people,
  label,
  none,
  picked,
  onPick,
  ref,
}: {
  people: Named[] // to choose from; those without a name are left out
  label: string
  none: string // what the list says while nobody is picked
  picked: Picked
  onPick: (picked: Picked) => void
  ref?: Ref<HTMLSelectElement>
}) {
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
        {listed(people).map((p) => (
          <option key={p.principal} value={p.principal}>
            {p.label}
          </option>
        ))}
        <option value={OTHER}>Someone else, by User ID…</option>
      </select>
      {picked.other && (
        <UserIdInput
          label="User ID"
          value={picked.id}
          onChange={(id) => onPick({ other: true, id })}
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
  onAdd,
  onClose,
}: {
  address: string
  people: Named[] // who is not a member yet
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
