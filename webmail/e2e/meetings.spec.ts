// What a new event's Video meeting starts with (meetings.ts). Needs no
// replica.

import { expect, test } from '@playwright/test'
import type { MeetingRooms } from '../src/api'
import { presetChoice } from '../src/meetings'

const team = { id: 1n, name: 'Team channel', link: 'https://oc.app/group/a' }
const tower = { id: 2n, name: 'Tower', link: 'https://oc.app/group/b' }

const rooms = (kind: bigint, room = 0n, openchat = ''): MeetingRooms => ({
  openchat,
  deployment: [team],
  mailbox: [tower],
  preset: { kind, room },
})

test('a mailbox that chose nothing starts new events with no meeting', () => {
  expect(presetChoice(rooms(0n))).toBe('none')
  expect(presetChoice(null)).toBe('none')
})

test('a chosen preset is kept, and a room that is gone gives none', () => {
  expect(presetChoice(rooms(1n))).toBe('none')
  expect(presetChoice(rooms(3n, team.id))).toBe(`room:${team.id}`)
  expect(presetChoice(rooms(3n, tower.id))).toBe(`room:${tower.id}`)
  expect(presetChoice(rooms(3n, 9n))).toBe('none')
  expect(presetChoice(rooms(2n, 0n, 'abcde-cai'))).toBe('direct')
  expect(presetChoice(rooms(2n))).toBe('none')
})
