// Calendar events as standard iCalendar (RFC 5545) VEVENT blocks, which the
// backend stores as they are and serves in the calendar's feed. The form
// writes one-off events only: a timed one in UTC, which every calendar app
// shows in its own time zone, or an all-day one as dates. An event another
// app wrote with more than that, such as a repeat, a time zone or an alarm,
// shows once, at its start, and can be deleted but not changed. So can an
// invitation, whose block the backend writes from mail, in its sender's zone;
// one that repeats shows on each of its dates.

import ICAL from 'ical.js'

import type { CalendarEvent, EventRequest, ZoneBlock } from './api'
import { shown } from './format'
import { meetingLink } from './meetings'

// A guest's answer: their PARTSTAT (RFC 5545 3.2.12), in lower case
export type Answer = 'accepted' | 'declined' | 'tentative' | 'needs-action'

// Someone a member's event invites: an address, in lower case
export type Guest = { address: string; answer: Answer }

// The event's video meeting (RFC 7986 5.11): the link a guest opens, and the
// room's name, which may be ''
export type Meeting = { link: string; label: string }

const ANSWERED = ['accepted', 'declined', 'tentative']

function answerOf(partstat: unknown): Answer {
  const answer = String(partstat ?? '').toLowerCase()
  return ANSWERED.includes(answer) ? (answer as Answer) : 'needs-action'
}

// mailto:Someone@example.org as someone@example.org (RFC 5545 3.3.3)
const addressOf = (value: unknown) =>
  String(value ?? '')
    .replace(/^mailto:/i, '')
    .toLowerCase()

// What the event form edits. Dates are YYYY-MM-DD and times HH:MM, in the
// browser's time zone; an all-day event's end date is its last day.
export type EventFields = {
  uid: string
  title: string
  location: string
  notes: string
  allDay: boolean
  startDate: string
  startTime: string
  endDate: string
  endTime: string
  sequence: number // raised on each change, so subscribers take the new one
  created: string // as written first, or ''
  // Whom its guests' invitations come from, the mailbox's address, once it
  // has had guests; else ''
  organizer: string
  guests: Guest[]
  // Written as CONFERENCE, as LOCATION when Where is empty, and as a Join
  // line first in DESCRIPTION; read back without the two
  meeting: Meeting | null
  // A stored timed event's start and end, in ms: kept where the form's date
  // and time still name them, as a local time the clocks go back over names
  // two instants
  stored: { start: number; end: number } | null
  // Written by another app with more than the form shows: it can be deleted
  // here, not changed
  readOnly: boolean
  // When it came by mail: whose, and what became of it
  invitation: {
    sender: string
    state: 'unanswered' | 'accepted'
    repeats: boolean
    organizer: string | null // whom an answer goes to, when it can be sent
  } | null
}

// The properties the form writes. An event with any other, or with a
// component inside it such as an alarm, is read-only.
const WRITTEN = new Set([
  'uid',
  'dtstamp',
  'created',
  'last-modified',
  'sequence',
  'dtstart',
  'dtend',
  'summary',
  'location',
  'description',
  'organizer',
  'attendee',
  'conference',
])

// The parameters it writes on a guest's line, where the backend writes a
// guest's answer into PARTSTAT, and on a meeting's; on any other line, a
// date's VALUE=DATE
const PARAMETERS: Record<string, Set<string>> = {
  attendee: new Set(['partstat', 'rsvp']),
  conference: new Set(['value', 'feature', 'label']),
}
const VALUE_ONLY = new Set(['value'])

// The first line of an event's DESCRIPTION when it has a meeting
const joinLine = (link: string) => `Join: ${link}`

export type Occurrence = {
  fields: EventFields
  start: Date
  end: Date
}

// An all-day event's day is midnight to midnight wherever it is seen: its
// span takes in the widest offsets, so a window's list finds it
const DAY_MARGIN = 14 * 3600

export const pad = (n: number) => String(n).padStart(2, '0')

// A local day as YYYY-MM-DD, as the form and the grid name days: the year in
// four digits, as a date input gives it
export const dayKey = (d: Date) =>
  `${String(d.getFullYear()).padStart(4, '0')}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`

const timeKey = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`

// A local Date at a form's date, and time if given. The year is set on its
// own: the Date constructor reads 0 to 99 as 1900 to 1999.
export function localDate(date: string, time = '00:00'): Date {
  const [year, month, day] = date.split('-').map(Number)
  const [hour, minute] = time.split(':').map(Number)
  const d = new Date(2000, 0, 1, hour, minute)
  d.setFullYear(year, month - 1, day)
  return d
}

// A day later or earlier, as YYYY-MM-DD
export function addDays(date: string, days: number): string {
  const d = localDate(date)
  d.setDate(d.getDate() + days)
  return dayKey(d)
}

// The stored instant if the form's date and time still name it, else the
// local time
function instant(date: string, time: string, stored?: number): Date {
  if (stored !== undefined) {
    const d = new Date(stored)
    if (dayKey(d) === date && timeKey(d) === time) return d
  }
  return localDate(date, time)
}

// The event's start and end: local times, or midnights of an all-day
// event's first day and of the day after its last
function spanOf(f: EventFields): { start: Date; end: Date } {
  return f.allDay
    ? { start: localDate(f.startDate), end: localDate(addDays(f.endDate, 1)) }
    : {
        start: instant(f.startDate, f.startTime, f.stored?.start),
        end: instant(f.endDate, f.endTime, f.stored?.end),
      }
}

// Why the form cannot be saved, or ''
export function invalidFields(f: EventFields): string {
  if (!f.title.trim()) return 'Give the event a title.'
  if (!f.startDate || !f.endDate) return 'Give the event a date.'
  if (!f.allDay && (!f.startTime || !f.endTime)) return 'Give the event a time.'
  const { start, end } = spanOf(f)
  // A time the clocks skip, going forward, would be saved as another
  if (
    !f.allDay &&
    (dayKey(start) !== f.startDate ||
      timeKey(start) !== f.startTime ||
      dayKey(end) !== f.endDate ||
      timeKey(end) !== f.endTime)
  )
    return 'That time does not exist on that day here: the clocks skip it.'
  // A timed event ends after it starts (RFC 5545 3.6.1); an all-day one
  // ends the day after its last
  if (end <= start) return 'The event must end after it starts.'
  // By the date for an all-day event, whose midnight may fall before 1970 in
  // UTC; the backend counts its span from 1970
  if (f.allDay ? f.startDate < '1970-01-01' : start.getTime() < 0)
    return 'The calendar holds events from 1970 on.'
  return ''
}

// Text as the backend takes it: no control characters but line breaks, which
// iCalendar escapes, in notes; none at all in a one-line field
// eslint-disable-next-line no-control-regex -- control characters are the point
const CONTROLS = /[\u0000-\u001f\u007f]+/g
// eslint-disable-next-line no-control-regex -- the same, but a line break
const CONTROLS_BUT_LF = /[\u0000-\u0009\u000b-\u001f\u007f]+/g
const oneLine = (s: string) => s.replace(CONTROLS, ' ').trim()
const multiLine = (s: string) =>
  s.replace(/\r\n?/g, '\n').replace(CONTROLS_BUT_LF, ' ').trim()

const utc = (d: Date) => ICAL.Time.fromJSDate(d, true)
const date = (d: Date) =>
  ICAL.Time.fromData({
    year: d.getFullYear(),
    month: d.getMonth() + 1,
    day: d.getDate(),
    isDate: true,
  })

// The block the backend stores, and the span it covers in UTC seconds: a
// VEVENT with UID, DTSTAMP, DTSTART and DTEND (RFC 5545 3.6.1), the mailbox
// as ORGANIZER when the form names one, and each guest as an ATTENDEE
// (3.8.4.3, 3.8.4.1). ical.js writes it, escaped (3.3.11) and folded (3.1),
// but a continuation line at 76 octets: docs/protocols.md, D6.
export function buildEvent(f: EventFields): EventRequest {
  const { start, end } = spanOf(f)
  const now = new Date()
  const event = new ICAL.Component('vevent')
  event.addPropertyWithValue('uid', f.uid)
  event.addPropertyWithValue('dtstamp', utc(now))
  event.addPropertyWithValue(
    'created',
    f.created ? ICAL.Time.fromDateTimeString(f.created) : utc(now)
  )
  event.addPropertyWithValue('last-modified', utc(now))
  event.addPropertyWithValue('sequence', f.sequence)
  event.addPropertyWithValue('dtstart', f.allDay ? date(start) : utc(start))
  event.addPropertyWithValue('dtend', f.allDay ? date(end) : utc(end))
  event.addPropertyWithValue('summary', oneLine(f.title))
  const link = f.meeting?.link ?? ''
  const location = oneLine(f.location) || link
  if (location) event.addPropertyWithValue('location', location)
  const notes = [link && joinLine(link), multiLine(f.notes)]
  const description = notes.filter(Boolean).join('\n\n')
  if (description) event.addPropertyWithValue('description', description)
  if (f.meeting) {
    // A URI, which ical.js writes with VALUE=URI and leaves unescaped
    const conference = new ICAL.Property('conference', event)
    conference.resetType('uri')
    conference.setParameter('feature', 'VIDEO')
    // A quoted parameter value has no quote or control character (RFC 5545
    // 3.1)
    const label = oneLine(f.meeting.label).replace(/"/g, "'")
    if (label) conference.setParameter('label', label)
    conference.setValue(f.meeting.link)
    event.addProperty(conference)
  }
  if (f.organizer)
    event.addPropertyWithValue('organizer', `mailto:${f.organizer}`)
  for (const guest of f.guests) {
    const line = event.addPropertyWithValue(
      'attendee',
      `mailto:${guest.address}`
    )
    line.setParameter('partstat', guest.answer.toUpperCase())
    line.setParameter('rsvp', 'TRUE')
  }
  const margin = f.allDay ? DAY_MARGIN : 0
  return {
    uid: f.uid,
    vevent: event.toString(),
    starts: BigInt(Math.max(0, Math.floor(start.getTime() / 1000) - margin)),
    ends: BigInt(Math.floor(end.getTime() / 1000) + margin),
    vtimezones: [],
  }
}

// Only what the form writes, as it writes it: each property once, but a
// guest, and without parameters, but a guest's, a start and an end both in
// UTC or both dates, and a created time in UTC
function editable(event: ICAL.Event): boolean {
  const component = event.component
  if (component.getAllSubcomponents().length > 0) return false
  const seen = new Set<string>()
  for (const p of component.getAllProperties()) {
    const guest = p.name === 'attendee'
    const meeting = p.name === 'conference'
    if (!WRITTEN.has(p.name) || (seen.has(p.name) && !guest)) return false
    seen.add(p.name)
    // ical.js gives a property as jCal (RFC 7265 3.4): name, parameters,
    // type, value
    const parameters = Object.keys(p.toJSON()[1] as object)
    const allowed = PARAMETERS[p.name] ?? VALUE_ONLY
    if (!parameters.every((name) => allowed.has(name))) return false
    // A meeting the form can show: an https link it would write again, and
    // a video one, as it writes FEATURE
    if (meeting && !meetingOf(component)) return false
    const feature = meeting ? p.getParameter('feature') : undefined
    if (feature !== undefined && String(feature).toUpperCase() !== 'VIDEO')
      return false
  }
  if (!seen.has('dtend')) return false
  const created = component.getFirstPropertyValue('created') as ICAL.Time | null
  if (created && (created.isDate || created.zone?.tzid !== 'UTC')) return false
  return [event.startDate, event.endDate].every(
    (t) =>
      (t.isDate || (t.zone?.tzid === 'UTC' && t.second === 0)) &&
      t.isDate === event.startDate.isDate
  )
}

// The event's meeting: its first CONFERENCE, when that is a link a guest may
// open, as meetingLink takes them
export function meetingOf(component: ICAL.Component): Meeting | null {
  const p = component.getFirstProperty('conference')
  if (!p || p.type !== 'uri') return null
  const link = String(p.getFirstValue() ?? '')
  if (!meetingLink(link)) return null
  const label = p.getParameter('label')
  return { link, label: typeof label === 'string' ? label : '' }
}

// The event's own text, without what buildEvent added for its meeting
function withoutMeeting(
  location: string,
  notes: string,
  meeting: Meeting | null
): { location: string; notes: string } {
  if (!meeting) return { location, notes }
  const join = joinLine(meeting.link)
  return {
    location: location === meeting.link ? '' : location,
    notes:
      notes === join
        ? ''
        : notes.startsWith(`${join}\n\n`)
          ? notes.slice(join.length + 2)
          : notes,
  }
}

// A local Date at the time, or at local midnight of an all-day date. A time
// in a zone the event defines nowhere here reads as the browser's own.
function shownDate(t: ICAL.Time): Date {
  return t.isDate ? new Date(t.year, t.month - 1, t.day) : t.toJSDate()
}

function calendarOf(blocks: string[]): ICAL.Component {
  return new ICAL.Component(
    ICAL.parse(`BEGIN:VCALENDAR\r\n${blocks.join('\r\n')}\r\nEND:VCALENDAR`)
  )
}

// Calendars of time zones only, by the zones' blocks. Working out a zone's
// changes takes milliseconds, so events in the same zones share them.
const zoneCalendars = new Map<string, ICAL.Component>()

function zonesOf(zones: ZoneBlock[]): ICAL.Component {
  const blocks = zones.map((zone) => zone.block)
  const key = blocks.join('\r\n')
  let calendar = zoneCalendars.get(key)
  if (!calendar) {
    calendar = calendarOf(blocks)
    zoneCalendars.set(key, calendar)
  }
  calendar.removeAllSubcomponents('vevent') // the event read before
  return calendar
}

// The steps a repeat is followed for, about 13 years of days, and the time the
// repeats of one view take together, in ms: a stranger's rule can be costly
const MAX_STEPS = 5000
const MAX_REPEAT_MS = 1000

// The events as they show in [from, to): an event once, an invitation that
// repeats on each of its dates (RFC 5545 3.3.10, 3.8.5.3), but those its
// EXDATEs take out (3.8.5.1). An event that cannot be read is left out
// alone. The repeats come last, accepted ones first, and once they have taken
// too long, `cut` says that the rest are not all here.
export function occurrences(
  events: CalendarEvent[],
  from: Date,
  to: Date
): { items: Occurrence[]; cut: boolean } {
  const repeats = (e: CalendarEvent) =>
    e.invitation.length > 0 && /^RRULE:/m.test(e.vevent)
  const items = events
    .filter((e) => !repeats(e))
    .flatMap((e) => occurrencesOf(e, from, to, Infinity) ?? [])
  const later = events
    .filter(repeats)
    .sort(
      (a, b) =>
        Number(b.invitation[0]?.accepted) - Number(a.invitation[0]?.accepted)
    )
  const deadline = performance.now() + MAX_REPEAT_MS
  let cut = false
  for (const e of later) {
    const found =
      performance.now() < deadline
        ? occurrencesOf(e, from, to, deadline)
        : undefined
    if (found) items.push(...found)
    else cut = true
  }
  return { items, cut }
}

// One event's, or undefined when its repeat took until `deadline`
function occurrencesOf(
  stored: CalendarEvent,
  from: Date,
  to: Date,
  deadline: number
): Occurrence[] | undefined {
  try {
    const invitation = stored.invitation[0]
    const component = calendarOf([stored.vevent]).getFirstSubcomponent('vevent')
    if (!component) return []
    if (invitation?.vtimezones.length)
      zonesOf(invitation.vtimezones).addSubcomponent(component)
    const event = new ICAL.Event(component)
    if (!event.startDate) return []
    const within = ({ start, end }: { start: Date; end: Date }) =>
      overlaps(start, end, from, to)
    if (!invitation || !event.isRecurring()) {
      const span = shownSpan(event.startDate, event.endDate)
      return within(span) ? [shownAs(stored, event, event.startDate, span)] : []
    }
    // ical.js reads exceptions in order and misses one after another it does
    // not come to
    const out = new Set(
      component.getAllProperties('exdate').map((p) => {
        return shownDate(p.getFirstValue() as ICAL.Time).getTime()
      })
    )
    component.removeAllProperties('exdate')
    const found: Occurrence[] = []
    const dates = event.iterator()
    for (let steps = 0; ; steps++) {
      if (steps >= MAX_STEPS || performance.now() > deadline) return undefined
      const next = dates.next()
      if (!next) return found
      const { startDate, endDate } = event.getOccurrenceDetails(next)
      const span = shownSpan(startDate, endDate)
      if (span.start >= to) return found
      if (within(span) && !out.has(span.start.getTime()))
        found.push(shownAs(stored, event, startDate, span))
    }
  } catch {
    return []
  }
}

// An event with no length still shows on its day
function overlaps(start: Date, end: Date, from: Date, to: Date): boolean {
  const last = end > start ? end : new Date(start.getTime() + 1)
  return start < to && last > from
}

function shownSpan(startDate: ICAL.Time, endDate: ICAL.Time | null) {
  return { start: shownDate(startDate), end: shownDate(endDate ?? startDate) }
}

function shownAs(
  stored: CalendarEvent,
  event: ICAL.Event,
  startDate: ICAL.Time,
  { start, end }: { start: Date; end: Date }
): Occurrence {
  const { component } = event
  const invitation = stored.invitation[0]
  // The form's end date is an all-day event's last day
  const lastDay = startDate.isDate
    ? new Date(end.getFullYear(), end.getMonth(), end.getDate() - 1)
    : end
  const created = component.getFirstPropertyValue('created') as ICAL.Time | null
  const allDay = startDate.isDate
  // An invitation's text is a stranger's
  const text = (s: string | null) => (invitation ? shown(s ?? '') : (s ?? ''))
  const meeting = meetingOf(component)
  // A member's own event shows its text as typed; an invitation's as it came
  const own = invitation
    ? { location: text(event.location), notes: text(event.description) }
    : withoutMeeting(text(event.location), text(event.description), meeting)
  return {
    start,
    end,
    fields: {
      uid: event.uid,
      title: text(event.summary),
      location: own.location,
      notes: own.notes,
      allDay,
      startDate: dayKey(start),
      startTime: allDay ? '' : timeKey(start),
      endDate: dayKey(lastDay > start ? lastDay : start),
      endTime: allDay ? '' : timeKey(end),
      sequence: event.sequence ?? 0,
      created: created ? created.toString() : '',
      organizer: addressOf(component.getFirstPropertyValue('organizer') ?? ''),
      guests: component.getAllProperties('attendee').map((p) => ({
        address: addressOf(p.getFirstValue()),
        answer: answerOf(p.getParameter('partstat')),
      })),
      meeting: meeting && {
        link: meeting.link,
        label: text(meeting.label),
      },
      stored: allDay ? null : { start: start.getTime(), end: end.getTime() },
      readOnly: invitation !== undefined || !editable(event),
      invitation: invitation
        ? {
            sender: shown(invitation.sender),
            state: invitation.accepted ? 'accepted' : 'unanswered',
            repeats: event.isRecurring(),
            organizer: invitation.organizer[0] ?? null,
          }
        : null,
    },
  }
}

// A new event's uid: letters, digits and - only, as the backend takes them
export function newUid(): string {
  return crypto.randomUUID()
}

// The address of a calendar's feed on the backend canister
export function feedUrl(backend: string, network: string, token: string) {
  if (network === 'ic') return `https://${backend}.icp0.io/cal/${token}.ics`
  const { protocol, port } = window.location
  return `${protocol}//${backend}.localhost${port ? `:${port}` : ''}/cal/${token}.ics`
}
