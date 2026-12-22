import { test, expect, type Page } from '@playwright/test'

const names = ['Camping/Vol 1.mp4', 'Camping/Vol 2.mp4', 'Other/Drill.mp4']
const videos = names.map((name, i) => ({
  id: String(i + 1).repeat(64),
  name,
  folder: name.split('/')[0],
  mode: 'transcript-only',
  modeFrom: null,
  status: null,
}))
const entries = videos.map((v) => ({
  id: v.id,
  name: v.name,
  status: 'completed',
  stage: '',
  error: null,
  durationMs: 90000,
  revision: 1,
  edited: false,
  review: false,
  profile: null,
  candidates: [],
  chapters: [
    { title: 'Opening', startMs: 0, origin: 'Owner' },
    { title: 'Pressure pass', startMs: 5000, origin: 'Owner' },
    { title: 'Finish', startMs: 60000, origin: 'Owner' },
  ],
}))

async function open(page: Page, gone: string[] = []) {
  await page.route('**/api/indexing', (r) => r.fulfill({ json: entries }))
  await page.route('**/api/videos', (r) =>
    r.fulfill({ json: videos.filter((v) => !gone.includes(v.name)) }),
  )
  await page.route('**/api/chapter-analyses', (r) =>
    r.fulfill({
      json: [
        {
          videoId: videos[0].id,
          startMs: 5000,
          endMs: 60000,
          status: 'done',
          drafts: [],
        },
      ],
    }),
  )
  await page.route('**/api/instructionals', (r) =>
    r.request().method() === 'GET'
      ? r.fulfill({ json: [] })
      : r.fulfill({ status: 201, json: { id: 'new-id' } }),
  )
  await page.goto('/?view=chapters')
  await expect(page.getByRole('article')).toHaveCount(3)
}
const whole = (page: Page, name: string) =>
  page.getByRole('checkbox', { name: new RegExp(`^Add all .*: ${name}$`) })
const everything = (page: Page) =>
  page.getByRole('checkbox', { name: /^Select all .* shown/ })

test('pick whole videos from closed cards and create an instructional', async ({
  page,
}) => {
  await open(page)
  await whole(page, 'Camping/Vol 2.mp4').check()
  await whole(page, 'Camping/Vol 1.mp4').check()
  await expect(
    page.getByText('6 chapters selected from 2 videos'),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Create instructional' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('6 chapters from 2 videos')
  await expect(dialog.getByLabel('Name')).toHaveValue('Camping')
  const sent = page.waitForRequest(
    (r) => r.url().endsWith('/api/instructionals') && r.method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Create' }).click()
  const { parts } = (await sent).postDataJSON()
  expect(
    parts.map((p: { videoId: string; startMs: number }) => [
      p.videoId[0],
      p.startMs,
    ]),
  ).toEqual([
    ['1', 0],
    ['1', 5000],
    ['1', 60000],
    ['2', 0],
    ['2', 5000],
    ['2', 60000],
  ])
})

test('one click takes everything in a folder; single chapters still count', async ({
  page,
}) => {
  await open(page)
  await page.getByLabel('Folder').selectOption('Camping')
  await everything(page).check()
  await expect(
    page.getByText('6 chapters selected from 2 videos'),
  ).toBeVisible()
  await page.getByRole('button', { name: 'Expand all' }).click()
  await page
    .getByRole('checkbox', { name: 'Add Opening to instructional' })
    .first()
    .uncheck()
  const partly = whole(page, 'Camping/Vol 1.mp4')
  expect(
    await partly.evaluate((box) => (box as HTMLInputElement).indeterminate),
  ).toBe(true)
  await expect(partly).not.toBeChecked()
  await partly.check()
  await expect(everything(page)).toBeChecked()
  // A choice made in one folder survives looking at another.
  await page.getByLabel('Folder').selectOption('Other')
  await expect(everything(page)).not.toBeChecked()
  await expect(
    page.getByText('6 chapters selected from 2 videos'),
  ).toBeVisible()
  await page.getByLabel('Folder').selectOption('Camping')
  await everything(page).uncheck()
  await expect(page.getByText('0 chapters selected')).toBeVisible()
})

test('a search selects only what it shows, and missing videos stay out', async ({
  page,
}) => {
  await open(page, ['Camping/Vol 2.mp4'])
  await expect(whole(page, 'Camping/Vol 2.mp4')).toHaveCount(0)
  await page.getByRole('searchbox').fill('pressure')
  await everything(page).check()
  await expect(
    page.getByText('2 chapters selected from 2 videos'),
  ).toBeVisible()
  await page.getByRole('searchbox').fill('')
  await expect(
    page.getByText('2 chapters selected from 2 videos'),
  ).toBeVisible()
})

test('select everything left to analyze in a video', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Expand all' }).click()
  // One is analyzed already and one is under 10 seconds.
  await page
    .getByRole('button', { name: 'Select all to analyze (1)' })
    .first()
    .click()
  await expect(
    page.getByRole('button', { name: 'Analyze selected (1)' }),
  ).toBeEnabled()
})

test('the selection bar stays in view and fits a phone', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Expand all' }).click()
  await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight))
  await expect(
    page.getByRole('button', { name: 'Create instructional' }),
  ).toBeInViewport()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
