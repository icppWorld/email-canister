// The picture behind the panels: the one the person chose, or else the
// deployment's (brand.json's "background"). With one, the navigation and the
// bar along the top lie on it with no surface of their own, and the page is
// a rounded, see-through panel over it (styles.css, .app.wallpaper).

import {
  useCallback,
  useEffect,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from 'react'

import type { Backend, StoredBackground } from './api'
import { deployment, type Background } from './settings'

// What the person chose: the deployment's picture, none, or their own image,
// shown from a URL of this page (a blob: URL of the image's checked bytes)
export type Choice =
  | { kind: 'default' }
  | { kind: 'none' }
  | { kind: 'image'; url: string }

export function backgroundOf(choice: Choice): Background | null {
  if (choice.kind === 'none') return null
  if (choice.kind === 'image')
    return { light: choice.url, dark: choice.url, fit: 'cover' }
  return deployment().brand.background
}

let scheme: MediaQueryList | undefined
const darkScheme = () =>
  (scheme ??= window.matchMedia('(prefers-color-scheme: dark)'))
const watchScheme = (changed: () => void) => {
  darkScheme().addEventListener('change', changed)
  return () => darkScheme().removeEventListener('change', changed)
}

// Below this mean luminance, white text reads better on the picture than
// black: where the two have the same contrast, about 4.6:1
const DARK = 0.18

// Whether the picture is dark where the navigation lies on it, its left
// part, which decides the text drawn straight on it: light on a dark
// picture, the brand's ink on a light one. Null until known, and for a
// picture shown whole, which lies on the brand's own surface.
function useDarkPicture(url: string | undefined): boolean | null {
  const [dark, setDark] = useState<{ url: string; dark: boolean } | null>(null)
  useEffect(() => {
    if (!url) return
    let current = true
    const image = new Image()
    image.onload = () => {
      if (current) setDark({ url, dark: luminance(image) < DARK })
    }
    image.src = url
    return () => {
      current = false
    }
  }, [url])
  return dark && dark.url === url ? dark.dark : null
}

// The mean relative luminance of the picture's left quarter, from a copy a
// few pixels across. The picture comes from this page's own origin (the
// brand's files, or a blob: URL), so its pixels can be read.
function luminance(image: HTMLImageElement): number {
  const canvas = document.createElement('canvas')
  canvas.width = 16
  canvas.height = 16
  const context = canvas.getContext('2d')
  if (!context || !image.naturalWidth) return 1
  try {
    const width = image.naturalWidth / 4
    context.drawImage(image, 0, 0, width, image.naturalHeight, 0, 0, 16, 16)
    const { data } = context.getImageData(0, 0, 16, 16)
    let sum = 0
    for (let i = 0; i < data.length; i += 4) {
      const [r, g, b] = [data[i], data[i + 1], data[i + 2]].map((c) => {
        const v = c / 255
        return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
      })
      sum += 0.2126 * r + 0.7152 * g + 0.0722 * b
    }
    return sum / (data.length / 4)
  } catch {
    return 1
  }
}

// The class and variables .app takes for a background, or none without one.
// The URLs are the brand's own paths, which brand.mjs allows only in plain
// characters, or blob: URLs, so a quote cannot end the url() early.
export function useWallpaper(background: Background | null): {
  className: string
  style?: CSSProperties
  // The picture's tone where the navigation lies on it, once known
  tone?: 'dark' | 'light'
} {
  const dark = useSyncExternalStore(watchScheme, () => darkScheme().matches)
  const shown = background && (dark ? background.dark : background.light)
  const darkPicture = useDarkPicture(
    background?.fit === 'cover' ? (shown ?? undefined) : undefined
  )
  if (!background) return { className: '' }
  return {
    tone: darkPicture === null ? undefined : darkPicture ? 'dark' : 'light',
    className: [
      'wallpaper',
      background.fit,
      darkPicture === true && 'on-dark',
      darkPicture === false && 'on-light',
    ]
      .filter(Boolean)
      .join(' '),
    style: {
      '--wallpaper-light': `url("${background.light}")`,
      '--wallpaper-dark': `url("${background.dark}")`,
    } as CSSProperties,
  }
}

// The pictures a person can upload, and the most the canister keeps of one
export const UPLOAD_TYPES = ['image/jpeg', 'image/png', 'image/webp']
export const MAX_BYTES = 1024 * 1024
// The longest side kept: enough for a large screen
const MAX_SIDE = 2560
// A file larger than this is not even decoded
const MAX_FILE = 40 * 1024 * 1024

// The picture as it is stored: scaled to at most MAX_SIDE on its longest
// side and encoded again as JPEG, which also leaves out what the file says
// besides its pixels, such as where a photo was taken. Lower qualities are
// tried until it fits in MAX_BYTES.
export async function prepareImage(file: File): Promise<Blob> {
  if (!UPLOAD_TYPES.includes(file.type))
    throw new Error('Choose a JPEG, PNG or WebP picture.')
  if (file.size > MAX_FILE)
    throw new Error('This picture is too large: choose one under 40 MB.')
  let bitmap: ImageBitmap
  try {
    bitmap = await createImageBitmap(file)
  } catch {
    throw new Error('This file could not be read as a picture.')
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(bitmap.width * scale))
  canvas.height = Math.max(1, Math.round(bitmap.height * scale))
  const context = canvas.getContext('2d')
  if (!context) throw new Error('This browser cannot prepare the picture.')
  // A transparent picture lies on white, as JPEG has no transparency
  context.fillStyle = '#fff'
  context.fillRect(0, 0, canvas.width, canvas.height)
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height)
  bitmap.close()
  for (const quality of [0.85, 0.75, 0.6, 0.45]) {
    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, 'image/jpeg', quality)
    )
    if (blob && blob.size <= MAX_BYTES) return blob
  }
  throw new Error('This picture could not be made small enough to keep.')
}

// What a choice saves: a picture of their own is the prepared image
export type NewChoice =
  | { kind: 'default' }
  | { kind: 'none' }
  | { kind: 'image'; image: Blob }

const KINDS = { default: 0n, none: 1n, image: 2n } as const

// The stored choice as the webmail shows it. A picture is shown only as one
// of the types the canister takes, from its own bytes.
function shownChoice(stored: StoredBackground): Choice {
  if (stored.kind === KINDS.none) return { kind: 'none' }
  if (stored.kind === KINDS.image && UPLOAD_TYPES.includes(stored.mime)) {
    const image = new Blob([new Uint8Array(stored.data)], { type: stored.mime })
    return { kind: 'image', url: URL.createObjectURL(image) }
  }
  return { kind: 'default' }
}

// The signed-in person's choice, read once per sign-in, the default until it
// is read or when it cannot be; and the way to change it, which stores it
// first. The URL of their own picture lasts while it is shown.
export function useBackgroundChoice(
  backend: Backend | null
): [Choice, (next: NewChoice) => Promise<void>] {
  const [shown, setShown] = useState<{
    backend: Backend | null
    choice: Choice
  }>({ backend, choice: { kind: 'default' } })
  // Another sign-in starts from the default, rather than the last person's
  if (shown.backend !== backend)
    setShown({ backend, choice: { kind: 'default' } })
  useEffect(() => {
    if (!backend) return
    let current = true
    backend.mail_background().then(
      (stored) => {
        const choice = shownChoice(stored)
        if (current) setShown({ backend, choice })
        else if (choice.kind === 'image') URL.revokeObjectURL(choice.url)
      },
      () => {} // the default stays
    )
    return () => {
      current = false
    }
  }, [backend])
  const choice = shown.choice
  useEffect(() => {
    if (choice.kind !== 'image') return
    const url = choice.url
    return () => URL.revokeObjectURL(url)
  }, [choice])
  const choose = useCallback(
    async (next: NewChoice) => {
      if (!backend) return
      const image =
        next.kind === 'image'
          ? new Uint8Array(await next.image.arrayBuffer())
          : new Uint8Array()
      await backend.mail_background_set({
        kind: KINDS[next.kind],
        mime: next.kind === 'image' ? next.image.type : '',
        data: image,
      })
      setShown((now) =>
        now.backend === backend
          ? {
              backend,
              choice:
                next.kind === 'image'
                  ? { kind: 'image', url: URL.createObjectURL(next.image) }
                  : next,
            }
          : now
      )
    },
    [backend]
  )
  return [choice, choose]
}
