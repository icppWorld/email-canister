// Video meetings for calendar events. A meeting room is an OpenChat chat,
// named by its link: a direct chat with a member, a group or a community
// channel. Nothing here can start a call: at meeting time someone opens the
// chat and presses Start, or Join once a call runs. The rooms come from the
// backend: the deployment's, which an admin sets up, and the mailbox's, which
// its members share (meeting_store.h).

import type { MeetingRoom, MeetingRooms } from './api'

// As the backend has them (meeting_store.h)
export const MAX_ROOMS = 20
export const MAX_ROOM_NAME = 64 // bytes
const MAX_ROOM_LINK = 256
const MAX_MEETING_LINK = 512 // as an invitation keeps one (invitation.cpp)

// An OpenChat canister id as text, such as a user's or a group's
const ID = '[a-z0-9]{1,5}(?:-[a-z0-9]{1,5})*'
const OPENCHAT_ID = new RegExp(`^${ID}$`)
const ROOM_LINK = new RegExp(
  `^https://oc\\.app/(?:(?:chats/)?(?:user|group)/${ID}|community/${ID}/channel/[0-9]{1,39})(?:\\?code=[A-Za-z0-9]{1,32})?$`
)
const PROFILE_LINK = new RegExp(`^https://oc\\.app/(?:chats/)?user/(${ID})/?$`)

const bytes = (s: string) => new TextEncoder().encode(s).length

// A room's link as pasted, made plain: OpenChat's invite links end in /
// and ?ref= with the inviter's user id, which guests need not be given. Any
// invite code stays
export function roomLinkOf(pasted: string): string {
  const [path, query = ''] = pasted.trim().split('?', 2)
  const kept = query
    .split('&')
    .filter((p) => p !== '' && !p.startsWith('ref='))
    .join('&')
  return path.replace(/\/$/, '') + (kept ? `?${kept}` : '')
}

// A room's link without its invite code: members only
export const withoutCode = (link: string) => link.replace(/\?code=.*$/, '')
export const hasCode = (link: string) => link.includes('?code=')

// The link that opens a direct chat with the OpenChat user, as OpenChat's
// Copy url gives it
export const directLink = (id: string) => `https://oc.app/chats/user/${id}`

// An OpenChat user id, typed as it is or as the user's profile link, or null
export function openchatIdOf(typed: string): string | null {
  const text = typed.trim()
  const id = PROFILE_LINK.exec(text)?.[1] ?? text
  return OPENCHAT_ID.test(id) && id.length <= 63 ? id : null
}

// Why the room cannot be stored, or ''
export function roomProblem(name: string, link: string): string {
  const trimmed = name.trim()
  if (!trimmed || bytes(trimmed) > MAX_ROOM_NAME)
    return `Give the room a name of at most ${MAX_ROOM_NAME} bytes: fewer letters for letters beyond A to Z.`
  // eslint-disable-next-line no-control-regex -- control characters are the point
  if (/[\u0000-\u001f\u007f"]/.test(trimmed))
    return 'A room’s name has no quotes, tabs or line breaks.'
  if (link.length > MAX_ROOM_LINK || !ROOM_LINK.test(link))
    return 'Paste the OpenChat link of a group, a community channel or a user, as its menu’s Copy url gives it, such as https://oc.app/chats/group/…'
  return ''
}

// A host a browser can open: labels of letters, digits and hyphens, none of
// them empty or starting with a hyphen. A browser reads a host whose last
// label starts with a digit as an IPv4 address, so such a host is one only as
// four numbers of at most 255.
function meetingHost(host: string): boolean {
  const labels = host.split('.')
  if (!labels.every((l) => /^[A-Za-z0-9][A-Za-z0-9-]*$/.test(l))) return false
  if (!/^[0-9]/.test(labels[labels.length - 1])) return true
  return (
    labels.length === 4 &&
    labels.every((l) => /^(?:0|[1-9][0-9]{0,2})$/.test(l) && Number(l) <= 255)
  )
}

// A meeting link a guest may open, as the backend keeps one of a received
// invitation (invitation.cpp): https, a host a browser can open, with an
// optional port but no user name, which could make one site's link look like
// another's, and only the characters a URI has
export function meetingLink(link: string): boolean {
  const found = /^https:\/\/([^/?#:]*)(?::([0-9]{1,5}))?(?:[/?#]|$)/i.exec(link)
  return (
    found !== null &&
    meetingHost(found[1]) &&
    (found[2] === undefined || Number(found[2]) <= 65535) &&
    link.length <= MAX_MEETING_LINK &&
    /^[A-Za-z0-9\-._~:/?#[\]@!$&'()*+,;=%]+$/.test(link) &&
    parses(link)
  )
}

// Whether the browser reads it as a URL, as the Join button does
function parses(link: string): boolean {
  try {
    return new URL(link).protocol === 'https:'
  } catch {
    return false
  }
}

// Where the link goes, as a Join button shows it
export const hostOf = (link: string) => new URL(link).host

// What the Video meeting picker has chosen: none, a direct chat with the
// member, a room by its id, or a link pasted in
export type Choice = 'none' | 'direct' | 'paste' | `room:${string}`

// Every room the mailbox's events can name, the deployment's first
export const roomsOf = (rooms: MeetingRooms | null): MeetingRoom[] =>
  rooms ? [...rooms.deployment, ...rooms.mailbox] : []

export const roomChoice = (room: MeetingRoom): Choice => `room:${room.id}`

// A new event's choice: the mailbox's preset, else its first deployment room,
// else none
export function presetChoice(rooms: MeetingRooms | null): Choice {
  if (!rooms) return 'none'
  const { kind, room } = rooms.preset
  if (kind === 1n) return 'none'
  if (kind === 2n) return rooms.openchat ? 'direct' : 'none'
  const preset = roomsOf(rooms).find((r) => r.id === room)
  if (kind === 3n && preset) return roomChoice(preset)
  const first = rooms.deployment[0]
  return first ? roomChoice(first) : 'none'
}

// A stored event's choice: the room whose link it has, a direct chat with
// the member, or its link as pasted
export function choiceOf(
  link: string | null,
  rooms: MeetingRooms | null
): Choice {
  if (!link) return 'none'
  const room = roomsOf(rooms).find((r) => r.link === link)
  if (room) return roomChoice(room)
  if (rooms?.openchat && link === directLink(rooms.openchat)) return 'direct'
  return 'paste'
}

// The meeting the choice gives, or null; undefined when a pasted link is no
// link a guest may open, or the room or direct chat chosen is gone
export function meetingFor(
  choice: Choice,
  rooms: MeetingRooms | null,
  pasted: string
): { link: string; label: string } | null | undefined {
  if (choice === 'none') return null
  if (choice === 'direct')
    return rooms?.openchat
      ? { link: directLink(rooms.openchat), label: 'OpenChat' }
      : undefined
  if (choice === 'paste') {
    const link = pasted.trim()
    return meetingLink(link) ? { link, label: hostOf(link) } : undefined
  }
  const room = roomsOf(rooms).find((r) => roomChoice(r) === choice)
  return room ? { link: room.link, label: room.name } : undefined
}
