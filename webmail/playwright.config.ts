import { defineConfig, type Project } from '@playwright/test'

// Every test in the runner's own Google Chrome. With E2E_ENGINES=1, only the
// tests tagged @engines, those that check what a message may load, in WebKit
// and Firefox instead: `npx playwright install webkit firefox` first.
const engines: Project[] = ['webkit', 'firefox'].map((name) => ({
  name,
  use: { browserName: name as 'webkit' | 'firefox' },
  grep: /@engines/,
}))

export default defineConfig({
  testDir: 'e2e',
  workers: 1,
  // Each test with its time, on CI too
  reporter: 'list',
  timeout: 120_000,
  expect: { timeout: 30_000 },
  use: { headless: true, acceptDownloads: true },
  projects:
    process.env.E2E_ENGINES === '1'
      ? engines
      : [{ name: 'chrome', use: { channel: 'chrome' } }],
})
