// The webmail tests of what a message may load: images from the web wait for
// Show images, and the images the message carries itself are shown. The tests
// tagged @engines run in WebKit and Firefox as well (playwright.config.ts).
// Each spec file runs on a backend of its own (freshBackend in support.ts).

import { expect, test, type BrowserContext } from '@playwright/test'
import {
  bodyOf,
  deliver,
  freshBackend,
  openMail,
  PIXEL,
  reader,
  signedIn,
  USER_A,
  waitDrained,
} from './support'

test.beforeAll(() => freshBackend())

const ENGINES = { tag: '@engines' }

// The images the test's sender serves, which the context answers, recording
// each request and its referrer. On the context, which sees the sandboxed
// frame's requests too.
async function imagesServed(context: BrowserContext) {
  const requested: string[] = []
  const referrers: (string | undefined)[] = []
  await context.route(/^https?:\/\/images\.example\.test\//, (route) => {
    requested.push(route.request().url())
    referrers.push(route.request().headers()['referer'])
    return route.fulfill({
      contentType: 'image/png',
      headers: { 'Cache-Control': 'no-store' },
      body: Buffer.from(PIXEL, 'base64'),
    })
  })
  return { requested, referrers }
}

// Images from the sender's servers tell the sender when the message was read:
// blocked until Show images, for that opening only
test(
  'remote images load only after Show images, and only that time',
  ENGINES,
  async ({ browser, browserName }) => {
    const pic = 'https://images.example.test/pic.png'
    const bg = 'https://images.example.test/bg.png'
    // Named with http:, asked for over https:
    const plain = 'images.example.test/plain.png'
    deliver({
      subject: 'Remote razorbill',
      body:
        // Neither may leak: a link that connects ahead, and a looser referrer
        `<link rel="preconnect" href="https://ahead.example.test">` +
        `<meta name="referrer" content="unsafe-url">` +
        `<base href="https://ahead.example.test/">` +
        // with a referrer policy of its own, and a template
        `<p>razorbill</p><img src="${pic}" alt="Remote pic" referrerpolicy="unsafe-url">` +
        `<template><p>kept aside</p></template>` +
        `<model src="https://ahead.example.test/m.usdz"></model>` +
        // A drawing and a formula, with the links of their own kinds: only
        // their text is shown
        `<svg width="10" height="10"><style>text{fill:red}</style><image href="https://images.example.test/svg.png" width="10" height="10"/>` +
        `<a><animateTransform attributeName="href" type="x" values="x;https://ahead.example.test/?" begin="0s" dur="0.1s" fill="freeze"/><text y="9">drawn</text></a></svg>` +
        `<math><mtext href="https://ahead.example.test/formula">formula</mtext></math>` +
        `<div style="background:url(${bg})">x</div>` +
        `<img src="http://${plain}" alt="Plain pic">` +
        // Loaded once the frame has reached past the remote image
        `<img src="data:image/png;base64,${PIXEL}" alt="Local pic">` +
        // A link in a shadow root, and one in a frame's own document
        `<div><template shadowrootmode="open"><link rel="preconnect" href="https://ahead.example.test/shadow"></template></div>` +
        `<iframe srcdoc="<link rel=preconnect href=https://ahead.example.test/nested>"></iframe>`,
    })
    deliver({ subject: 'Local murrelet', body: '<p>murrelet</p>' })
    await waitDrained()
    const { context, page } = await signedIn(browser, USER_A)
    const { requested, referrers } = await imagesServed(context)
    const showImages = reader(page).getByRole('button', { name: 'Show images' })
    const picture = bodyOf(page).getByAltText('Remote pic')
    const local = bodyOf(page).getByAltText('Local pic')

    await openMail(page, 'razorbill')
    await expect(bodyOf(page).getByText('razorbill')).toBeVisible()
    await expect(showImages).toBeVisible()
    // The reader says why they are missing
    const hidden = reader(page).getByText('Images from the web are hidden.')
    await expect(hidden).toBeVisible()
    await expect(local).toHaveJSProperty('naturalWidth', 1)
    expect(requested).toEqual([])
    await expect(picture).toHaveJSProperty('naturalWidth', 0)
    // The whole frame, its head and shadow roots included
    const frame = page.frameLocator('iframe.body')
    await expect(frame.locator('link')).toHaveCount(0)
    await expect(frame.locator('iframe')).toHaveCount(0)
    await expect(frame.locator('template')).toHaveCount(0)
    await expect(frame.locator('base')).toHaveCount(0)
    await expect(frame.locator('model')).toHaveCount(0)
    await expect(frame.locator('svg, math')).toHaveCount(0)
    await expect(bodyOf(page)).toContainText('drawn')
    await expect(bodyOf(page)).toContainText('formula')
    await expect(bodyOf(page)).not.toContainText('fill:red')
    // The frame's requests carry none of the reader's cookies: a request this
    // test answers never reaches the network, where they would be left out.
    // Only Chromium has such frames.
    if (browserName === 'chromium')
      expect(
        await bodyOf(page).evaluate(
          () =>
            (window as unknown as { credentialless?: boolean }).credentialless
        )
      ).toBe(true)
    // The hosts of the message's links are not looked up ahead of a click
    await expect(
      frame.locator('meta[http-equiv="x-dns-prefetch-control"][content="off"]')
    ).toHaveCount(1)
    await expect(frame.locator('[referrerpolicy]')).toHaveCount(0)
    await expect(frame.locator('meta[content="unsafe-url"]')).toHaveCount(0)

    await showImages.click()
    await expect(picture).toHaveJSProperty('naturalWidth', 1)
    // Firefox does not ask for an http: image over https:, so the frame's
    // policy blocks it there, and it is not asked for at all
    const upgraded = browserName !== 'firefox'
    await expect
      .poll(() => requested)
      .toEqual(
        expect.arrayContaining([
          pic,
          bg,
          ...(upgraded ? [`https://${plain}`] : []),
        ])
      )
    // Once the browser is done with the image, loaded or refused
    const plainPic = bodyOf(page).getByAltText('Plain pic')
    await expect(plainPic).toHaveJSProperty('complete', true)
    await expect(plainPic).toHaveJSProperty('naturalWidth', upgraded ? 1 : 0)
    if (!upgraded)
      expect(requested.filter((url) => url.endsWith(plain))).toEqual([])
    await expect(hidden).toHaveCount(0)
    expect(referrers.filter(Boolean)).toEqual([])
    await expect(showImages).toHaveCount(0)

    // A message without remote images has nothing to show
    await openMail(page, 'murrelet')
    await expect(bodyOf(page).getByText('murrelet')).toBeVisible()
    await expect(showImages).toHaveCount(0)

    // Opened again, its images are blocked again
    const before = requested.length
    await openMail(page, 'razorbill')
    await expect(bodyOf(page).getByText('razorbill')).toBeVisible()
    await expect(showImages).toBeVisible()
    await expect(local).toHaveJSProperty('naturalWidth', 1)
    expect(requested).toHaveLength(before)
    await expect(picture).toHaveJSProperty('naturalWidth', 0)
    await context.close()
  }
)

// Show images is offered for an image named in a way the reader must parse to
// see: an escape in a style sheet or in a custom property, or an
// image-set() whose remote candidate comes after one the message carries.
// The remote candidate is the one for this screen, so it loads once shown.
const later = (quote: string, url: string) =>
  `image-set(url(${quote}data:image/png;base64,${PIXEL}${quote}) 2x, ${quote}${url}${quote} 1x)`
for (const [word, body] of [
  [
    'skylark',
    '<style>div.e{background:\\75 rl(\\68ttps://images.example.test/skylark.png)}</style>' +
      '<p>skylark</p><div class="e" style="width:10px;height:10px"></div>',
  ],
  [
    'linnet',
    '<p>linnet</p><div style="width:10px;height:10px;' +
      '--i:\\75rl(https://images.example.test/linnet.png);background-image:var(--i)"></div>',
  ],
  [
    'brambling',
    `<p>brambling</p><div style='width:10px;height:10px;` +
      `--i:${later('"', 'https://images.example.test/brambling.png')};background-image:var(--i)'></div>`,
  ],
  // A control character, as an escape writes it, before the address
  [
    'chaffinch',
    `<p>chaffinch</p><div style="width:10px;height:10px;background:url('\\1 https://images.example.test/chaffinch.png')"></div>`,
  ],
  // A style sheet with an @import, which never loads in the parsed copy the
  // reader checks
  [
    'redpoll',
    '<style>@import "https://ahead.example.test/fonts.css";' +
      'div.r{background:url(https://images.example.test/redpoll.png)}</style>' +
      '<p>redpoll</p><div class="r" style="width:10px;height:10px"></div>',
  ],
  // A function's name in a string, which is none, before one in a custom
  // property, which keeps its text as written
  [
    'goldcrest',
    `<p>goldcrest</p><div style='width:10px;height:10px;content:"image-set(\\"";` +
      `--i:image-set(")" 2x, "https://images.example.test/goldcrest.png" 1x);background-image:var(--i)'></div>`,
  ],
  // The function's name escaped, in a custom property
  [
    'firecrest',
    `<p>firecrest</p><div style='width:10px;height:10px;` +
      `--i:${later('"', 'https://images.example.test/firecrest.png').replace('image-set', '\\69mage-set')};background-image:var(--i)'></div>`,
  ],
  // An escaped quote before an escaped name
  [
    'treecreeper',
    `<p>treecreeper</p><div style='width:10px;height:10px;content:"\\"";` +
      `--i:\\69mage-set("https://images.example.test/treecreeper.png" 1x);background-image:var(--i)'></div>`,
  ],
  // A string a line break ends, in a style sheet read as written: one engine
  // does so for a sheet with an @import
  [
    'nuthatch',
    '<style>@import "https://ahead.example.test/fonts.css";p.x{content:"oops\n}' +
      'div.n{background-image:image-set("https://images.example.test/nuthatch.png" 1x)}</style>' +
      '<p>nuthatch</p><div class="n" style="width:10px;height:10px"></div>',
  ],
  [
    'twite',
    `<p>twite</p><div style='width:10px;height:10px;background-image:${later('"', 'https://images.example.test/twite.png')}'></div>`,
  ],
  [
    'siskin',
    `<style>div.s{background-image:${later("'", 'https://images.example.test/siskin.png')}}</style>` +
      '<p>siskin</p><div class="s" style="width:10px;height:10px"></div>',
  ],
]) {
  test(
    `Show images is offered for an image the style names in a way to parse, ${word}`,
    ENGINES,
    async ({ browser }) => {
      deliver({ subject: `Parsed ${word}`, body })
      await waitDrained()
      const { context, page } = await signedIn(browser, USER_A)
      const { requested } = await imagesServed(context)
      const showImages = reader(page).getByRole('button', {
        name: 'Show images',
      })
      await openMail(page, word)
      await expect(bodyOf(page).getByText(word)).toBeVisible()
      await expect(showImages).toBeVisible()
      expect(requested).toEqual([])
      await showImages.click()
      await expect
        .poll(() => requested)
        .toContain(`https://images.example.test/${word}.png`)
      await context.close()
    }
  )
}

// A function's name is read from the style as written, escapes and all: a
// custom property, which keeps them, of many escapes before many brackets is
// read in time
test('a style of many escaped names does not hold the reader up', async ({
  browser,
}) => {
  deliver({
    subject: 'Escaped pipit',
    body: `<p style="--x:${('\\aaaaaa'.repeat(9) + ',()').repeat(300)}">pipit</p>`,
  })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A)
  await openMail(page, 'pipit')
  await expect(bodyOf(page).getByText('pipit')).toBeVisible()
  await context.close()
})

// A message may name one of its own images many times: each is encoded once,
// and only up to 32 MiB of data: addresses are made, so the tab does not
// freeze. The references past that stay cid: addresses, which show nothing.
test('an inline image named many times is shown without holding the reader up', async ({
  browser,
}) => {
  // A PNG made large by what follows its end, which a browser ignores
  const image = Buffer.concat([
    Buffer.from(PIXEL, 'base64'),
    Buffer.alloc(300_000),
  ]).toString('base64')
  const references = 3000
  const embedded = Math.floor(
    (32 * 1024 * 1024) / `data:image/png;base64,${image}`.length
  )
  deliver({
    subject: 'Repeated wagtail',
    contentType: 'multipart/related; boundary="related"',
    body:
      `--related\r\nContent-Type: text/html; charset=utf-8\r\n\r\n<p>wagtail</p>` +
      '<img src="cid:big@sender.example" alt="">'.repeat(references) +
      `\r\n--related\r\nContent-Type: image/png\r\nContent-Transfer-Encoding: base64\r\n` +
      `Content-ID: <big@sender.example>\r\nContent-Disposition: inline\r\n\r\n` +
      `${image.replace(/.{76}/g, '$&\r\n')}\r\n--related--\r\n`,
  })
  await waitDrained()
  const { context, page } = await signedIn(browser, USER_A)
  await openMail(page, 'wagtail')
  await expect(bodyOf(page).getByText('wagtail')).toBeVisible()
  const images = bodyOf(page).locator('img')
  await expect(images).toHaveCount(references)
  await expect(bodyOf(page).locator('img[src^="data:image/png"]')).toHaveCount(
    embedded
  )
  await expect(images.first()).toHaveJSProperty('naturalWidth', 1)
  await expect(images.last()).toHaveAttribute('src', 'cid:big@sender.example')
  await context.close()
})
