// Only in `npm run dev:mock` (vite.mock.config.ts): a fake backend and
// sign-in, so the webmail shows mailboxes and mail without a replica. A call
// it does not answer returns null.

import { AnonymousIdentity } from '@icp-sdk/core/agent'

import type {
  Backend,
  MeetingRooms,
  MailboxInfo,
  StoredBackground,
  Summary,
} from '../src/api'
import type { Session } from '../src/auth'

const now = BigInt(Date.now()) * 1_000_000n
const day = 86_400n * 1_000_000_000n

const messages: [string, string, string, string, boolean][] = [
  [
    'Ada Lovelace',
    'ada@example.org',
    'Notes on the analytical engine',
    'I have been thinking about the engine again',
    false,
  ],
  [
    'Grace Hopper',
    'grace@example.org',
    'Compiler meeting moved to Thursday',
    'The room was taken, so we meet on Thursday',
    false,
  ],
  [
    'Alan Turing',
    'alan@example.org',
    'Re: the paper draft',
    'Thanks for the comments, I changed section 3',
    true,
  ],
  [
    'Edsger Dijkstra',
    'ewd@example.org',
    'On the cruelty of teaching',
    'A short note on what we discussed',
    true,
  ],
  [
    'Barbara Liskov',
    'barbara@example.org',
    'Substitution, once more',
    'A subtype should be usable wherever',
    false,
  ],
  [
    'Donald Knuth',
    'dek@example.org',
    'Cheque for a typo',
    'You found an error on page 42, so',
    true,
  ],
  [
    'Margaret Hamilton',
    'mh@example.org',
    'Priority displays',
    'The alarms during the landing were',
    true,
  ],
]

const items: Summary[] = messages.map(
  ([name, address, subject, preview, seen], i) => ({
    uid: BigInt(100 - i),
    state: 1n,
    flags: seen ? 1n : 0n,
    modseq: 1n,
    received_ns: now - (BigInt(i) * day) / 3n,
    sent_at: 0n,
    envelope_from: address,
    subject,
    sender: `${name} <${address}>`,
    attachments: 0n,
    preview,
    raw_bytes: 1000n,
    folder: 0n,
    sender_address: address,
    expires_ns: [],
    kept: false,
  })
)

const box = (local: string, members: bigint): MailboxInfo => ({
  local,
  address: `${local}@example.com`,
  members,
  message_count: BigInt(items.length),
  // In the Inbox, as they are now
  unseen: BigInt(
    items.filter((m) => m.folder === 0n && (m.flags & 1n) === 0n).length
  ),
  used_bytes: 12_400_000n,
  quota_bytes: 1_000_000_000n,
  uidvalidity: 1n,
})

// The messages start in the Inbox (folder 0), and move between folders,
// for a swipe and its Undo: in all three mailboxes at once, which share them
const page = async (_local: string, request: { folder: bigint }) => ({
  items: items.filter((item) => item.folder === request.folder),
  cursor: [] as [],
})
const these = (uids: bigint[]) => items.filter((m) => uids.includes(m.uid))

// The background chosen since the page loaded: the default at first
let background: StoredBackground = { kind: 0n, mime: '', data: [] }
// The theme chosen since the page loaded: the system's at first
let theme = 0n
// The swipe actions chosen since the page loaded: Trash and Spam at first
let swipes = { left: 0n, right: 1n }
// The meeting rooms set up since the page loaded, one of everyone's at first,
// shared by the three mailboxes, no preset chosen, and the member's OpenChat
// user id
let rooms: MeetingRooms = {
  openchat: '',
  deployment: [
    {
      id: 1n,
      name: 'Team channel',
      link: 'https://oc.app/community/dgegb-daaaa-aaaar-arlhq-cai/channel/1',
    },
  ],
  mailbox: [],
  preset: { kind: 0n, room: 0n },
}
let nextRoom = 2n

const answers: Partial<Backend> = {
  mail_me: async () => ({
    principal: new AnonymousIdentity().getPrincipal(),
    name: [],
    is_controller: false,
    mailboxes: [box('alex', 1n), box('team', 3n), box('dmarc-reports', 2n)],
  }),
  // A message opens as plain text: its preview as the body
  mail_get: async (local, uid) => {
    const summary = items.find((item) => item.uid === uid) ?? items[0]
    const raw = [
      `From: ${summary.sender}`,
      `To: ${local}@example.com`,
      `Subject: ${summary.subject}`,
      `Date: ${new Date(Number(summary.received_ns / 1_000_000n)).toUTCString()}`,
      'Content-Type: text/plain; charset=utf-8',
      '',
      `${summary.preview}.`,
      '',
    ].join('\r\n')
    return { summary, raw: new TextEncoder().encode(raw), seen_by: [] }
  },
  mail_list: page,
  mail_search: page,
  mail_outbox_list: async () => ({ items: [], cursor: [] }),
  mail_retention: async () => ({
    inbox_days: 0n,
    sent_days: 0n,
    spam_days: 30n,
    trash_days: 30n,
  }),
  mail_blocked: async () => [],
  // As the canister: mail kept for ever is kept no more once it leaves the
  // Inbox
  mail_move: async (_local, uids, folder) => {
    const moved = these(uids)
    const ended = moved.filter((m) => m.kept && folder !== 0n)
    moved.forEach((m) => (m.folder = folder))
    ended.forEach((m) => (m.kept = false))
    const uidsOf = (list: Summary[]) =>
      BigUint64Array.from(list.map((m) => m.uid))
    return [
      BigInt(moved.length),
      uidsOf(moved),
      new BigUint64Array(),
      uidsOf(ended),
    ]
  },
  mail_set_flags: async (_local, uids, set, clear) => {
    these(uids).forEach((m) => (m.flags = (m.flags | set) & ~clear))
  },
  mail_keep: async (_local, uids, kept) => {
    // Only Inbox mail, as the canister
    const changed = these(uids).filter((m) => m.folder === 0n)
    changed.forEach((m) => (m.kept = kept))
    return BigUint64Array.from(changed.map((m) => m.uid))
  },
  mail_block: async () => true,
  mail_unblock: async () => true,
  mail_cal_list: async () => ({ items: [], cursor: [] }),
  mail_background: async () => background,
  mail_background_set: async (chosen) => {
    background = chosen
  },
  mail_theme: async () => theme,
  mail_swipes: async () => swipes,
  mail_swipes_set: async (chosen) => {
    swipes = chosen
  },
  mail_theme_set: async (chosen) => {
    theme = chosen
  },
  mail_meeting_rooms: async () => rooms,
  mail_meeting_room_put: async (_local, room) => {
    const id = room.id === 0n ? nextRoom++ : room.id
    const others = rooms.mailbox.filter((r) => r.id !== id)
    rooms = { ...rooms, mailbox: [...others, { ...room, id }] }
    return id
  },
  mail_meeting_room_delete: async (_local, id) => {
    // As the backend: a preset that named it starts with no meeting
    const named = rooms.preset.kind === 3n && rooms.preset.room === id
    rooms = {
      ...rooms,
      mailbox: rooms.mailbox.filter((r) => r.id !== id),
      preset: named ? { kind: 1n, room: 0n } : rooms.preset,
    }
  },
  mail_meeting_preset_set: async (_local, preset) => {
    rooms = { ...rooms, preset }
  },
  mail_openchat_set: async (openchat) => {
    rooms = { ...rooms, openchat }
  },
}

export function createBackend(): Backend {
  return new Proxy({} as Backend, {
    // Only the backend's methods: not `then`, so it is never taken for a promise
    get: (_, name) =>
      typeof name === 'string' && /^(mail|admin)_/.test(name)
        ? (Reflect.get(answers, name) ?? (async (): Promise<null> => null))
        : undefined,
  })
}

export async function createSession(): Promise<Session> {
  const identity = new AnonymousIdentity()
  return {
    current: async () => identity,
    signIn: async () => identity,
    signOut: async () => {},
    watch: () => () => {},
  }
}
