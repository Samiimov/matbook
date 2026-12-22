import { test, expect, type Page } from '@playwright/test'

const video = {
  id: '1'.repeat(64),
  name: 'Camping/压力过腿系统 Vol 1.mp4',
  folder: 'Camping',
  mode: 'local-only',
  modeFrom: null,
  status: null,
}
async function library(page: Page) {
  await page.route('**/api/videos', (r) => r.fulfill({ json: [video] }))
  await page.route('**/api/privacy', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/media/**', () => undefined) // never answers
}

test('watch a video from its folder and come back', async ({ page }) => {
  await library(page)
  await page.goto('/?view=videos&folder=Camping')
  // Watching sends nothing, so local-only videos have it too.
  const watch = page
    .getByTestId('video')
    .getByRole('link', { name: 'Watch', exact: true })
  await expect(watch).toHaveAttribute(
    'href',
    `/?view=watch&folder=Camping&video=${video.id}`,
  )
  await watch.click()
  await expect(
    page.getByRole('heading', { name: '压力过腿系统 Vol 1.mp4' }),
  ).toBeVisible()
  await expect(page.locator('video')).toHaveAttribute(
    'src',
    '/api/media/' + video.id,
  )
  await expect(page.locator('video')).toHaveAttribute('controls', '')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await page.getByRole('link', { name: '← Camping' }).click()
  await expect(page).toHaveURL(/view=videos&folder=Camping$/)
})

test('explains a video that is gone, and a list that fails', async ({
  page,
}) => {
  await library(page)
  await page.goto('/?view=watch&video=' + '2'.repeat(64))
  await expect(page.getByRole('alert')).toContainText('moved or changed')
  await expect(page.locator('video')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '← Videos' })).toBeVisible()
  await page.route('**/api/videos', (r) => r.fulfill({ status: 500, json: {} }))
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
})
