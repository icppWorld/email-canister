// The webmail tests of what shows while a change is under way: the spinner in
// the button clicked, and the bar at the top where that button is gone.
// Each spec file runs on a backend of its own (freshBackend in support.ts).

import { expect, type Locator, type Page, test } from '@playwright/test'
import {
  ADMIN,
  answer,
  compose,
  deliver,
  endSignIn,
  freshBackend,
  hold,
  menuItem,
  messageRow,
  navItem,
  openMail,
  principalOf,
  accountItem,
  reader,
  rowAction,
  searchShows,
  send,
  signedIn,
  signInAgain,
  swipeRow,
  undo,
  USER_A,
  USER_D,
  waitDrained,
  watch,
} from './support'

test.beforeAll(() => freshBackend())

const bar = (page: Page) => page.getByTestId('busy-bar')
const note = (page: Page | Locator) => page.getByTestId('busy-note')

const isBusy = (button: Locator) =>
  expect(button).toHaveAttribute('aria-busy', 'true')
const isIdle = (button: Locator) =>
  expect(button).not.toHaveAttribute('aria-busy')

test('a button whose change is under way shows a spinner in place of its icon, takes no second click, and is itself again once the change is made or refused', async ({
  browser,
}) => {
  deliver({ subject: 'Busy bittern', body: '<p>A bittern.</p>' })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A)
  await searchShows(page, 'bittern', 'Busy bittern', 1)
  const calls = watch(page, 'mail_set_flags')
  const starring = await hold(page, 'mail_set_flags')
  const star = page.getByRole('button', { name: 'Star Busy bittern' })
  const unstar = page.getByRole('button', { name: 'Unstar Busy bittern' })
  const size = async () => {
    const box = await star.boundingBox()
    return [box?.width, box?.height]
  }
  const before = await size()

  await star.click()
  await isBusy(star)
  await expect(star.locator('.spinner')).toBeVisible()
  expect(await size()).toEqual(before)
  await expect(note(page)).toHaveText('Working…')
  // The button shows it, so the bar does not
  await expect(bar(page)).toHaveCount(0)
  await star.click()
  await starring.seen
  // Not shown as done before the canister has answered
  await expect(star).toHaveAttribute('aria-pressed', 'false')
  starring.release()
  await expect(unstar).toBeVisible()
  await isIdle(unstar)
  await expect(note(page)).toHaveText('')
  expect(calls).toHaveLength(1)

  // Refused: the error shows, and the button can be tried again
  const refusing = await hold(page, 'mail_set_flags', { refuse: true })
  await unstar.click()
  await isBusy(unstar)
  // The ring stays open: the star's own fill is not for it
  await expect(unstar.locator('.spinner')).toHaveCSS('fill', 'none')
  refusing.release()
  await expect(page.getByRole('alert')).toBeVisible()
  await isIdle(unstar)
  await expect(unstar.locator('.spinner')).toHaveCount(0)
  await context.close()
})

test("a row's action stays in sight while it is under way, also once the pointer has left the row", async ({
  browser,
}) => {
  deliver({ subject: 'Busy bullfinch', body: '<p>A bullfinch.</p>' })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A)
  await searchShows(page, 'bullfinch', 'Busy bullfinch', 1)
  const moving = await hold(page, 'mail_move')
  await rowAction(page, 'Busy bullfinch', 'Delete')
  const button = page.getByRole('button', { name: 'Delete: Busy bullfinch' })
  await isBusy(button)
  await page.mouse.move(0, 0)
  await expect(button.locator('.spinner')).toBeVisible()
  moving.release()
  await expect(messageRow(page, 'Busy bullfinch')).toHaveCount(0)
  await context.close()
})

test('a change whose button is gone, as Undo, a menu item or a swipe, shows on a bar at the top until it ends; a message marked read as it opens shows nothing', async ({
  browser,
}) => {
  deliver({ subject: 'Busy bustard', body: '<p>A bustard.</p>' })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A, { hasTouch: true })
  await searchShows(page, 'bustard', 'Busy bustard', 1)

  // Opened: marked read by the page itself
  const marking = await hold(page, 'mail_set_flags')
  await messageRow(page, 'Busy bustard').click()
  await marking.seen
  // Longer than a change waits to show
  await page.waitForTimeout(500)
  await expect(bar(page)).toHaveCount(0)
  await expect(note(page)).toHaveText('')
  await expect(page.locator('[aria-busy]')).toHaveCount(0)
  marking.release()

  // A menu item, whose menu closes
  await expect(page.locator('button.message.unread')).toHaveCount(0)
  const unreading = await hold(page, 'mail_set_flags')
  await menuItem(page, 'More actions', 'Mark unread')
  await expect(bar(page)).toBeVisible()
  await expect(note(page)).toHaveText('Working…')
  unreading.release()
  await expect(bar(page)).toHaveCount(0)
  await expect(note(page)).toHaveText('')

  // A swipe, whose row closes, and then Undo, whose note does
  const swiping = await hold(page, 'mail_move')
  await swipeRow(page, 'Busy bustard', -0.6)
  await expect(bar(page)).toBeVisible()
  swiping.release()
  await expect(bar(page)).toHaveCount(0)
  const undoing = await hold(page, 'mail_move')
  await undo(page)
  await expect(bar(page)).toBeVisible()
  undoing.release()
  await expect(messageRow(page, 'Busy bustard')).toHaveCount(1)
  await expect(bar(page)).toHaveCount(0)

  // Refused, it ends too
  const refusing = await hold(page, 'mail_move', { refuse: true })
  await swipeRow(page, 'Busy bustard', -0.6)
  await expect(bar(page)).toBeVisible()
  refusing.release()
  await expect(page.getByRole('alert')).toBeVisible()
  await expect(bar(page)).toHaveCount(0)
  await context.close()
})

test('while a change of ticked messages is under way, the same one is taken for others', async ({
  browser,
}) => {
  for (const n of [1, 2])
    deliver({ subject: `Busy brant ${n}`, body: '<p>A brant.</p>' })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A)
  await searchShows(page, 'brant', 'Busy brant', 2)
  const calls = watch(page, 'mail_set_flags')
  const marking = await hold(page, 'mail_set_flags')
  const markRead = page
    .getByRole('toolbar', { name: 'Selected messages' })
    .getByRole('button', { name: 'Mark read' })
  const box = (n: number) => page.getByLabel(`Select Busy brant ${n}`)
  await box(1).check()
  await markRead.click()
  await isBusy(markRead)
  await box(1).uncheck()
  await box(2).check()
  await isIdle(markRead)
  // The first has lost its button
  await expect(bar(page)).toBeVisible()
  await markRead.click()
  await isBusy(markRead)
  await expect.poll(() => calls.length).toBe(2)
  marking.release()
  await expect(page.locator('button.message.unread')).toHaveCount(0)
  await isIdle(markRead)
  await expect(bar(page)).toHaveCount(0)
  await context.close()
})

test('Send is busy while a message goes out, and once its window closes the bar shows it', async ({
  browser,
}) => {
  const { context, page } = await signedIn(browser, USER_A)
  await compose(page, 'Busy buzzard')
  const sending = await hold(page, 'mail_send')
  await send(page)
  const button = page.getByRole('button', { name: 'Sending…' })
  await isBusy(button)
  await expect(button).toHaveCSS('opacity', '1')
  await page
    .getByRole('dialog', { name: 'New message' })
    .getByRole('button', { name: 'Close' })
    .click()
  await expect(bar(page)).toBeVisible()
  sending.release()
  await expect(bar(page)).toHaveCount(0)
  await context.close()
})

test('Retention and Swipe actions show that they are saving', async ({
  browser,
}) => {
  const { context, page } = await signedIn(browser, USER_A)
  await navItem(page, 'Retention')
  const keeping = await hold(page, 'mail_retention_set')
  await page.getByLabel('Spam', { exact: true }).selectOption('7')
  const save = page.getByRole('button', { name: 'Save', exact: true })
  await save.click()
  await isBusy(save)
  keeping.release()
  await expect(page.getByText('Saved.')).toBeVisible()
  await isIdle(save)

  const storing = await hold(page, 'mail_swipes_set')
  await accountItem(page, 'Swipe actions…')
  const dialog = page.getByRole('dialog', { name: 'Swipe actions' })
  await dialog.getByLabel('Swipe left').selectOption('keep')
  await expect(dialog.locator('.spinner')).toBeVisible()
  // The page behind a dialog is not read out, so the dialog says it too
  await expect(dialog.getByTestId('busy-note')).toHaveText('Working…')
  storing.release()
  await expect(dialog.locator('.spinner')).toHaveCount(0)
  await context.close()
})

test('on the Admin page the button of each action is busy until it ends, also that of a form submitted with Enter, and only the line at the top says what is done', async ({
  browser,
}) => {
  const { context, page } = await signedIn(browser, ADMIN)
  answer(page, true)
  const entry = page.getByTestId('entry-bob')
  const disabling = await hold(page, 'admin_set_disabled')
  const disable = entry.getByRole('button', { name: 'Disable' })
  await disable.click()
  await isBusy(disable)
  await expect(disable).toHaveCSS('opacity', '1')
  // The others wait, as before, and show nothing
  await isIdle(entry.getByRole('button', { name: 'Quota' }))
  await expect(page.getByText('Saving…')).toBeVisible()
  await expect(note(page)).toHaveCount(0)
  disabling.release()
  const enable = entry.getByRole('button', { name: 'Enable' })
  await expect(enable).toBeEnabled()
  await isIdle(enable)

  // Refused, it ends too
  const creating = await hold(page, 'admin_create_mailbox', { refuse: true })
  await page.getByLabel('Address', { exact: true }).fill('busybody')
  await page.getByLabel('Address', { exact: true }).press('Enter')
  const create = page.getByRole('button', { name: 'Create', exact: true })
  await isBusy(create)
  creating.release()
  await expect(page.getByRole('alert')).toBeVisible()
  await isIdle(create)

  // Its dialog closes on the confirmation, so the bar shows it
  const adding = await hold(page, 'admin_add_member')
  await entry.getByRole('button', { name: 'Add member' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Person').selectOption('other')
  await dialog.getByLabel('User ID').fill(principalOf(USER_D))
  await dialog.getByRole('button', { name: 'Give access' }).click()
  await expect(bar(page)).toBeVisible()
  adding.release()
  await expect(bar(page)).toHaveCount(0)
  await context.close()
})

test('in the calendar the button of a change is busy, also once its confirmation has closed, and its dialog says so', async ({
  browser,
}) => {
  const { context, page } = await signedIn(browser, USER_A)
  await navItem(page, 'Calendar')
  await page.getByRole('button', { name: 'New event', exact: true }).click()
  const dialog = page.getByRole('dialog')
  const button = (name: string) =>
    dialog.getByRole('button', { name, exact: true })

  // Refused, the form stays and can be saved again
  const refused = await hold(page, 'mail_cal_put', { refuse: true })
  await dialog.getByLabel('Title').fill('Busy bunting')
  await button('Save').click()
  await isBusy(button('Save'))
  await isIdle(button('Close'))
  await expect(note(dialog)).toHaveText('Working…')
  refused.release()
  await expect(dialog.getByRole('alert')).toBeVisible()
  await isIdle(button('Save'))

  const saving = await hold(page, 'mail_cal_put')
  await button('Save').click()
  await isBusy(button('Save'))
  saving.release()
  await expect(dialog).toHaveCount(0)

  const deleting = await hold(page, 'mail_cal_delete')
  await page.getByRole('button', { name: /Busy bunting/ }).click()
  await button('Delete').click()
  await isBusy(button('Delete'))
  await isIdle(button('Save'))
  // Longer than the bar takes to show
  await page.waitForTimeout(500)
  await expect(bar(page)).toHaveCount(0)
  deleting.release()
  await expect(dialog).toHaveCount(0)

  // The private link: the button that asked shows it, not the bar behind
  await page.getByRole('button', { name: 'Show in a calendar app' }).click()
  const linking = await hold(page, 'mail_cal_feed_reset')
  await button('Create link').click()
  await button('Create the link').click()
  await isBusy(button('Create link'))
  await page.waitForTimeout(500)
  await expect(bar(page)).toHaveCount(0)
  linking.release()
  await expect(dialog.getByLabel('Private link')).toBeVisible()
  await button('Close').click()

  // A choice without a button: beside its name
  await page.getByRole('button', { name: 'Meeting rooms' }).click()
  const choosing = await hold(page, 'mail_meeting_preset_set')
  await dialog.getByLabel('New events start with').selectOption('2:0')
  await expect(dialog.locator('.spinner')).toBeVisible()
  await expect(note(dialog)).toHaveText('Working…')
  choosing.release()
  await expect(dialog.locator('.spinner')).toHaveCount(0)
  await context.close()
})

test('a change under way as the sign-in ends does not show in the next session, and with reduced motion the spinner stands still', async ({
  browser,
}) => {
  deliver({ subject: 'Busy brambling', body: '<p>A brambling.</p>' })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A, {
    reducedMotion: 'reduce',
  })
  await openMail(page, 'Busy brambling')
  const keeping = await hold(page, 'mail_keep')
  const keep = reader(page).getByRole('button', { name: 'Keep for ever' })
  await keep.click()
  await isBusy(keep)
  await expect(keep.locator('.spinner')).toHaveCSS('animation-name', 'none')
  await expect(keep.locator('.spinner-still')).toBeVisible()
  await expect(keep.locator('.spinner-ring')).toBeHidden()
  // Its button gone with the page shown, the bar has it
  await navItem(page, 'Sent')
  await expect(bar(page)).toBeVisible()
  // And another, whose button is there until the session ends
  await navItem(page, 'Inbox')
  const starring = await hold(page, 'mail_set_flags')
  const star = page.getByRole('button', { name: 'Star Busy brambling' })
  await star.click()
  await isBusy(star)
  await endSignIn(page)
  await signInAgain(page, USER_A)
  await expect(page.getByTestId('address')).toBeVisible()
  await page.waitForTimeout(500)
  await expect(bar(page)).toHaveCount(0)
  await expect(note(page)).toHaveText('')
  keeping.release()
  starring.release()
  await context.close()
})
