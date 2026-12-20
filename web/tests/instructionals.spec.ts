import { test, expect, type Page } from '@playwright/test'

const names = ['Camping Origins/Vol 2.mp4', 'Camping Origins/Vol 10.mp4']
const videos = names.map((name, i) => ({
  id: String(i + 1).repeat(64),
  name,
  folder: 'Camping Origins',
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
    { title: 'Pressure pass', startMs: 30000, origin: 'Owner' },
    { title: 'Finish', startMs: 60000, origin: 'Owner' },
  ],
}))

async function chapters(page: Page, existing: object[] = []) {
  await page.route('**/api/indexing', (r) => r.fulfill({ json: entries }))
  await page.route('**/api/videos', (r) => r.fulfill({ json: videos }))
  await page.route('**/api/chapter-analyses', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/instructionals', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: existing })
    return r.fulfill({ status: 201, json: { id: 'new-id' } })
  })
  await page.goto('/?view=chapters')
  await page.getByRole('button', { name: 'Expand all' }).click()
}
const pick = (page: Page, title: string, index: number) =>
  page
    .getByRole('checkbox', { name: `Add ${title} to instructional` })
    .nth(index)

test('create an instructional from chapters of two videos', async ({
  page,
}) => {
  await chapters(page, [
    { id: 'old', name: 'Earlier', instructor: '', parts: 1, guides: 0 },
  ])
  const create = page.getByRole('button', { name: 'Create instructional' })
  await expect(page.getByText('0 chapters selected')).toBeVisible()
  await expect(create).toBeDisabled()
  // Cards follow the API order (Vol 2, then Vol 10); parts sort by video name, naturally.
  await pick(page, 'Finish', 0).check()
  await pick(page, 'Opening', 0).check()
  await pick(page, 'Pressure pass', 1).check()
  await expect(page.getByText('3 chapters selected')).toBeVisible()
  await create.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('0:00 – 0:30')
  await expect(dialog).toContainText('1:00 – 1:30')
  await expect(dialog.getByLabel('Name')).toHaveValue('Camping Origins')
  await expect(dialog.getByLabel('Add to existing')).toContainText('Earlier')
  await dialog.getByLabel('Name').fill('Camping summary')
  await dialog.getByLabel('Instructor').fill('Roger')
  const sent = page.waitForRequest(
    (r) => r.url().endsWith('/api/instructionals') && r.method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Create' }).click()
  const body = (await sent).postDataJSON()
  expect(body.name).toBe('Camping summary')
  expect(body.instructor).toBe('Roger')
  expect(
    body.parts.map((p: { videoId: string; startMs: number; endMs: number }) => [
      p.videoId[0],
      p.startMs,
      p.endMs,
    ]),
  ).toEqual([
    ['1', 0, 30000],
    ['1', 60000, 90000],
    ['2', 30000, 60000],
  ])
  await expect(page).toHaveURL(/view=instructionals&instructional=new-id/)
})

test('add chapters to an existing instructional and clear the selection', async ({
  page,
}) => {
  await chapters(page, [
    { id: 'old', name: 'Earlier', instructor: '', parts: 1, guides: 0 },
  ])
  await pick(page, 'Opening', 0).check()
  await page.getByRole('button', { name: 'Create instructional' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Add to existing').selectOption('old')
  await expect(dialog.getByLabel('Name')).toBeDisabled()
  const sent = page.waitForRequest((r) =>
    r.url().includes('/instructionals/old/parts'),
  )
  await page.route('**/api/instructionals/old/parts', (r) =>
    r.fulfill({ json: { id: 'old' } }),
  )
  await dialog.getByRole('button', { name: 'Add' }).click()
  expect((await sent).postDataJSON().parts).toHaveLength(1)
})

test('selection can be cleared and fits a phone', async ({ page }) => {
  await chapters(page)
  await pick(page, 'Opening', 0).check()
  await page.getByRole('button', { name: 'Clear all' }).click()
  await expect(page.getByText('0 chapters selected')).toBeVisible()
  await expect(pick(page, 'Opening', 0)).not.toBeChecked()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
