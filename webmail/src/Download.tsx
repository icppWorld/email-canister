// A copy of the whole mailbox, as the SQLite file the backend keeps it in,
// asked for in a dialog first.
// The download freezes the file, so its chunks fit together; while it runs,
// new mail waits and changes to the mailbox are paused.

import { useEffect, useRef, useState } from 'react'

import { errorText, type Mailbox } from './api'
import { IconButton } from './Buttons'
import { focusMenu } from './Drawer'
import { formatBytes } from './format'
import { saveFile } from './mime'
import { useModal } from './modal'

const CHUNK = 1_900_000n // the most the backend returns at once
const PARALLEL = 4
const READ_TRIES = 3
const RETRY_MS = 1_000

const INTERRUPTED = 'The download was interrupted. Please start it again.'

// The download of the mailbox shown: start() and what to show while it runs.
// A new session, as at sign-out, ends it, and so does losing every mailbox;
// another mailbox opening does not.
export function useDownload(
  backend: Mailbox | null,
  address: string,
  session: unknown
) {
  const [progress, setProgress] = useState('')
  const [error, setError] = useState('')
  // Raised when the session ends or no mailbox is left, which ends the
  // download under way
  const generation = useRef(0)
  const hasMailbox = backend !== null
  useEffect(
    () => () => {
      generation.current += 1
      setProgress('')
      setError('')
    },
    [session, hasMailbox]
  )

  const start = async () => {
    if (!backend) return
    setError('')
    // A download keeps the mailbox it started in when another one opens, and
    // says which it is
    setProgress(`Starting the download of ${address}…`)
    // The download this button holds, which the thaw names
    let held: bigint | null = null
    // Set when the download fails, so that every reader stops
    let stopped = false
    // This download's own, so that its end leaves a later one's alone
    let renew: ReturnType<typeof setInterval> | undefined
    const mine = generation.current
    const halted = () => stopped || generation.current !== mine
    try {
      const info = await backend.mail_export_freeze([])
      held = info.started_ns
      // Renewed when two fifths of the hold have passed, so that a renewal
      // that fails leaves time for the next. A download that lapses fails its
      // next chunk. The download starts now, as none other may run, so
      // until_ns - started_ns is the whole hold.
      const renewMs = Number((info.until_ns - info.started_ns) / 2_500_000n)
      // Each goes out on its own, so that one that hangs does not hold up the
      // next. One that lands after the thaw is refused: it names this download.
      // It stops itself once the session ends, also while a chunk hangs
      renew = setInterval(() => {
        if (halted()) return clearInterval(renew)
        backend.mail_export_freeze([info.started_ns]).catch(() => undefined)
      }, renewMs)

      // A query may reach a replica that has not seen the freeze yet, or fail
      // on its way, so a chunk is read a few times before the download gives
      // up. null once the download has stopped.
      const readChunk = async (offset: bigint, length: bigint) => {
        for (let tries = 1; ; tries++) {
          const chunk = await backend
            .mail_export_chunk({ offset, length })
            .catch(() => null)
          if (halted()) return null
          if (
            chunk !== null &&
            chunk.started_ns === info.started_ns &&
            chunk.size === info.size &&
            BigInt(chunk.data.length) === length
          ) {
            return chunk
          }
          if (tries === READ_TRIES) throw new Error(INTERRUPTED)
          await new Promise((resolve) => setTimeout(resolve, RETRY_MS))
          if (halted()) return null
        }
      }

      // As Blobs, which the browser may keep outside the page's memory
      const parts: Blob[] = []
      let next = 0n
      let received = 0
      const read = async () => {
        while (next < info.size && !halted()) {
          const offset = next
          next += CHUNK
          const length = info.size - offset < CHUNK ? info.size - offset : CHUNK
          const chunk = await readChunk(offset, length)
          if (chunk === null) return
          const data =
            chunk.data instanceof Uint8Array
              ? chunk.data
              : Uint8Array.from(chunk.data)
          parts[Number(offset / CHUNK)] = new Blob([data as BlobPart])
          received += chunk.data.length
          setProgress(
            `Downloading ${address}… ${Math.floor((received * 100) / Number(info.size))}%`
          )
        }
      }
      await Promise.all(Array.from({ length: PARALLEL }, read))
      if (halted()) throw new Error(INTERRUPTED)
      const date = new Date().toISOString().slice(0, 10)
      saveFile(`${address}-${date}.sqlite`, parts)
    } catch (e) {
      stopped = true
      // One the session ended says nothing to the next
      if (generation.current === mine) setError(`${address}: ${errorText(e)}`)
    } finally {
      clearInterval(renew)
      // Lets new mail in at once; otherwise the freeze lapses by itself. The
      // button waits for it, so a new download does not start before it lands.
      if (held !== null) {
        await backend.mail_export_thaw(held).catch(() => undefined)
      }
      if (generation.current === mine) setProgress('')
    }
  }

  return { start, busy: progress !== '', progress, error }
}

// Asked before a download starts: what the file is, and what waits while it
// runs. Escape, Cancel and ✕ close it; Download starts it and closes it.
export function ExportDialog({
  address,
  size,
  onDownload,
  onClose,
}: {
  address: string
  size: bigint // the mailbox's usage, which the file is about as large as
  onDownload: () => void
  onClose: () => void
}) {
  const box = useRef<HTMLDialogElement>(null)
  const download = useRef<HTMLButtonElement>(null)
  // Opened from the ☰ drawer, which closed as it did, the focus goes to ☰,
  // or wider than a phone, should its opener be gone, to the navigation's
  // toggle
  useModal(box, focusMenu)
  // Download has the focus, so Enter starts it: after the dialog opened, which
  // focuses its first button, ✕
  useEffect(() => download.current?.focus(), [])
  return (
    <dialog
      ref={box}
      className="export-dialog"
      aria-label="Export mailbox"
      // Escape: the browser closes it, and the page follows
      onClose={onClose}
    >
      <div className="compose-bar">
        <h2>Export mailbox</h2>
        <IconButton
          className="bare"
          label="Close"
          icon="close"
          onClick={onClose}
        />
      </div>
      <div className="export-body">
        <p>
          Downloads the whole mailbox <strong>{address}</strong> as one SQLite
          database file, about {formatBytes(size)}: a backup of its mail, to
          keep or to open with SQLite tools.
        </p>
        <p className="hint">
          New mail waits, and changes to the mailbox pause, until the download
          is done.
        </p>
        <div className="toolbar">
          <IconButton
            variant="primary"
            label="Download"
            icon="download"
            ref={download}
            onClick={() => {
              onClose()
              onDownload()
            }}
          />
          <IconButton label="Cancel" icon="close" onClick={onClose} />
        </div>
      </div>
    </dialog>
  )
}
