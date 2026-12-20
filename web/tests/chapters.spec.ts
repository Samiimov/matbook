import { test, expect } from '@playwright/test'

test('index a video locally, split a chapter and find the correction', async ({
  page,
}) => {
  await page.goto('/?view=videos&folder=Course')
  await page
    .getByTestId('video')
    .filter({ hasText: 'Intro.mp4' })
    .getByRole('button', { name: 'Index video' })
    .click()
  const preview = page.getByRole('dialog')
  await expect(preview).toContainText('Nothing leaves this computer')
  await preview.getByRole('button', { name: 'Queue 1 video' }).click()
  const item = page.getByRole('article').filter({ hasText: 'Course/Intro.mp4' })
  await item
    .getByRole('button', { name: 'Course/Intro.mp4', exact: true })
    .click()
  await item.getByRole('button', { name: 'Edit chapters' }).click()
  await page.getByRole('button', { name: 'Split', exact: true }).first().click()
  await page.getByLabel('Title 2', { exact: true }).fill('Butterfly sweep')
  await page.getByRole('button', { name: 'Save chapters' }).click()
  await page.getByRole('searchbox').fill('butterfly')
  await expect(item).toContainText('Butterfly sweep')
  await page.reload()
  await expect(page.getByText('Butterfly sweep', { exact: true })).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  // Simulate a browser that decodes the original's audio but not its picture.
  await page.addInitScript(() => {
    const width = Object.getOwnPropertyDescriptor(
      HTMLVideoElement.prototype,
      'videoWidth',
    )!.get!
    Object.defineProperty(HTMLVideoElement.prototype, 'videoWidth', {
      get(this: HTMLVideoElement) {
        return this.currentSrc.includes('/api/media/') ? 0 : width.call(this)
      },
    })
  })
  await page.reload()
  const chapter = item.getByRole('button', { name: /Butterfly sweep/ })
  await chapter.click()
  const previewVideo = item.locator('video')
  await expect(previewVideo).toHaveAttribute(
    'src',
    /\/api\/previews\/.+\/video#t=6$/,
    { timeout: 10000 },
  )
  await expect
    .poll(() => previewVideo.evaluate((v) => v.videoWidth))
    .toBeGreaterThan(0)
  await expect
    .poll(() => previewVideo.evaluate((v) => v.currentTime))
    .toBeGreaterThanOrEqual(6)
  await chapter.click()
  await page.route('**/api/media/*', (route) => route.continue())
  const originals: string[] = []
  page.on('request', (req) => {
    if (req.url().includes('/api/media/')) originals.push(req.url())
  })
  await chapter.click()
  await expect(previewVideo).toHaveAttribute(
    'src',
    /\/api\/previews\/.+\/video#t=6$/,
  )
  expect(originals).toEqual([])
  await page.route('**/api/videos', (route) => route.fulfill({ json: [] }))
  await page.reload()
  await expect(item).toContainText('Source unavailable')
  await expect(
    item.getByRole('button', { name: /Butterfly sweep/ }),
  ).toBeDisabled()
  await expect(item.getByRole('button', { name: 'Reindex' })).toHaveCount(0)
})
