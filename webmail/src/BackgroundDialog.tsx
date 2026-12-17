// Where a person chooses the picture behind their webmail: the deployment's,
// none, or one of their own, uploaded from this device. A choice applies at
// once. Escape and ✕ close it.

import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from 'react'

import { errorText } from './api'
import {
  prepareImage,
  UPLOAD_TYPES,
  type Choice,
  type NewChoice,
} from './Background'
import { Spinner, useChange } from './Busy'
import { IconButton } from './Buttons'
import { focusMenu } from './Drawer'
import { Icon } from './Icon'
import { useModal } from './modal'
import { deployment } from './settings'
import { useDark } from './theme'

export function BackgroundDialog({
  choice,
  onChoose,
  onClose,
}: {
  choice: Choice
  onChoose: (next: NewChoice) => Promise<void>
  onClose: () => void
}) {
  const box = useRef<HTMLDialogElement>(null)
  const file = useRef<HTMLInputElement>(null)
  const [busy, setBusy] = useState('')
  const [, track] = useChange()
  const [error, setError] = useState('')
  // Opened from the ☰ drawer, which closed as it did, the focus goes to ☰,
  // or wider than a phone, should its opener be gone, to the account menu
  useModal(box, focusMenu)
  // The focus on the choice in use, after the dialog focused its first button
  const chosen = useRef<HTMLButtonElement>(null)
  useEffect(() => chosen.current?.focus(), [])
  // Whether the dialog is still open: a picture still being prepared when it
  // closes is not saved, over a choice made since
  const open = useRef(false)
  useEffect(() => {
    open.current = true
    return () => {
      open.current = false
    }
  }, [])

  const brand = deployment().brand.background
  const dark = useDark()
  // Without the deployment's picture, the default is none
  const pressed = choice.kind === 'default' && !brand ? 'none' : choice.kind
  // Does the work with what it is doing shown, and its error if it fails
  const run = async (doing: string, work: () => Promise<void>) => {
    setError('')
    setBusy(doing)
    try {
      const change = work()
      // Closed before it ends, the page's bar shows it
      track(change)
      await change
    } catch (e) {
      setError(errorText(e))
    } finally {
      setBusy('')
    }
  }
  const choose = (next: NewChoice, doing: string) =>
    run(doing, () => onChoose(next))
  const upload = async (picked: File | undefined) => {
    if (!picked) return
    await run('Preparing the picture…', async () => {
      const image = await prepareImage(picked)
      if (!open.current) return
      setBusy('Saving the picture…')
      await onChoose({ kind: 'image', image })
    })
  }

  const tile = (
    kind: Choice['kind'],
    label: string,
    preview: CSSProperties,
    onClick: () => void,
    inside?: ReactNode
  ) => (
    <button
      className="background-choice"
      aria-pressed={kind === pressed}
      ref={kind === pressed ? chosen : undefined}
      disabled={busy !== ''}
      // The choice in use stays as it is: the default kept as the default
      // when it shows as None, for a picture the deployment adds later
      onClick={kind === pressed ? undefined : onClick}
    >
      <span className="background-preview" style={preview}>
        {inside}
      </span>
      {label}
    </button>
  )

  return (
    <dialog
      ref={box}
      className="export-dialog"
      aria-label="Background"
      // Escape: the browser closes it, and the page follows
      onClose={onClose}
    >
      <div className="compose-bar">
        <h2>Background</h2>
        <IconButton
          className="bare"
          label="Close"
          icon="close"
          onClick={onClose}
        />
      </div>
      <div className="export-body">
        <p className="hint">
          The picture behind your mail, in every mailbox you open. It is yours
          alone: other members choose their own.
        </p>
        <div className="background-choices">
          {brand &&
            tile(
              'default',
              'Default',
              {
                // In the page's theme, as it would show
                backgroundImage: `url("${dark ? brand.dark : brand.light}")`,
                backgroundSize: brand.fit,
              },
              () => choose({ kind: 'default' }, 'Saving…')
            )}
          {tile('none', 'None', {}, () => choose({ kind: 'none' }, 'Saving…'))}
          {/* Their own picture; without one, the way to upload it */}
          {tile(
            'image',
            'Your picture',
            choice.kind === 'image'
              ? { backgroundImage: `url("${choice.url}")` }
              : {},
            // Chosen, it changes through the buttons below
            () => choice.kind !== 'image' && file.current?.click(),
            choice.kind !== 'image' && <Icon name="image" />
          )}
        </div>
        <input
          ref={file}
          type="file"
          accept={UPLOAD_TYPES.join(',')}
          hidden
          onChange={(e) => {
            upload(e.target.files?.[0])
            e.target.value = ''
          }}
        />
        {choice.kind === 'image' && (
          <div className="toolbar">
            <IconButton
              label="Upload another picture"
              icon="image"
              disabled={busy !== ''}
              onClick={() => file.current?.click()}
            />
            <IconButton
              label="Remove your picture"
              icon="trash"
              disabled={busy !== ''}
              onClick={() =>
                choose({ kind: 'default' }, 'Removing the picture…')
              }
            />
          </div>
        )}
        <p className="hint">
          JPEG, PNG or WebP. It is kept at up to 2560 pixels on its longest
          side.
        </p>
        {busy && (
          <p className="hint" role="status">
            <Spinner /> {busy}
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
