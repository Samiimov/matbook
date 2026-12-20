import { test, expect, type Page } from '@playwright/test'

const names = [
  'Course/Part 1/Drill.mp4',
  'Course/Intro.mp4',
  'Series/Volume 1.mp4',
  'Loose.mp4',
]
const entries = names.map((name, i) => ({
  id: String(i).repeat(64),
  name,
  status: 'completed',
  stage: '',
  error: null,
  durationMs: 60000,
  revision: 1,
  edited: false,
  review: false,
  profile: null,
  candidates: [],
  chapters: [
    { title: `${name} opening`, startMs: 0, origin: 'Owner' },
    { title: `${name} finish`, startMs: 30000, origin: 'Owner' },
  ],
}))

async function open(page: Page, url = '/?view=chapters') {
  await page.route('**/api/indexing', (r) => r.fulfill({ json: entries }))
  await page.route('**/api/videos', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/chapter-analyses', (r) => r.fulfill({ json: [] }))
  await page.goto(url)
}
const card = (page: Page, name: string) =>
  page.getByRole('article').filter({ hasText: name })
const toggle = (page: Page, name: string) =>
  page.getByRole('button', { name, exact: true })

test('index cards start collapsed and expand one at a time', async ({
  page,
}) => {
  await open(page)
  await expect(page.getByRole('article')).toHaveCount(4)
  await expect(page.getByRole('button', { name: /opening/ })).toHaveCount(0)
  const header = toggle(page, 'Course/Intro.mp4')
  await expect(header).toHaveAttribute('aria-expanded', 'false')
  await expect(card(page, 'Course/Intro.mp4')).toContainText('2 chapters')
  await header.click()
  await expect(header).toHaveAttribute('aria-expanded', 'true')
  await expect(
    card(page, 'Course/Intro.mp4').getByRole('button', { name: /opening/ }),
  ).toBeVisible()
  await expect(
    card(page, 'Series/Volume 1.mp4').getByRole('button', { name: /opening/ }),
  ).toHaveCount(0)
  await header.click()
  await expect(header).toHaveAttribute('aria-expanded', 'false')
})

test('expand all, collapse all and the remembered state', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Expand all' }).click()
  await expect(page.getByRole('button', { name: /opening/ })).toHaveCount(4)
  await page.reload()
  await expect(page.getByRole('button', { name: /opening/ })).toHaveCount(4)
  await page.getByRole('button', { name: 'Collapse all' }).click()
  await expect(page.getByRole('button', { name: /opening/ })).toHaveCount(0)
  await toggle(page, 'Loose.mp4').click()
  await page.reload()
  await expect(page.getByRole('button', { name: /opening/ })).toHaveCount(1)
})

test('filter by folder, including subfolders, and keep it in the address', async ({
  page,
}) => {
  await open(page)
  const folder = page.getByLabel('Folder')
  await expect(folder.locator('option')).toHaveText([
    'All folders (4)',
    'Course (2)',
    '\u00a0\u00a0Part 1 (1)',
    'Series (1)',
  ])
  await folder.selectOption('Course')
  await expect(page.getByRole('article')).toHaveCount(2)
  await expect(page).toHaveURL(/folder=Course/)
  await expect(page.getByText('Showing 2 of 4 videos')).toBeVisible()
  await folder.selectOption('Course/Part 1')
  await expect(page.getByRole('article')).toHaveCount(1)
  await page.reload()
  await expect(folder).toHaveValue('Course/Part 1')
  await expect(page.getByRole('article')).toHaveCount(1)
  await folder.selectOption('')
  await expect(page.getByRole('article')).toHaveCount(4)
  await expect(page).not.toHaveURL(/folder=/)
})

test('search opens matching cards without changing what you collapsed', async ({
  page,
}) => {
  await open(page)
  await page.getByRole('searchbox').fill('finish')
  await expect(page.getByRole('button', { name: /finish/ })).toHaveCount(4)
  await page.getByRole('searchbox').fill('')
  await expect(page.getByRole('button', { name: /finish/ })).toHaveCount(0)
  await open(page, '/?view=chapters&folder=Missing')
  await expect(page.getByText('No videos in this folder.')).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
