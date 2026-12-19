import { test, expect } from '@playwright/test'

test('attach a local excerpt and retain it across canceled replacements', async ({
  page,
}) => {
  await page.goto('/?edit=new')
  await page.getByLabel('Technique name').fill('Local lesson')
  await page.getByLabel('Position').fill('Half Guard')
  await page.getByLabel('Cue 1').fill('Local cue')
  await page.getByText('Choose video').click()
  await page
    .getByLabel('Local video')
    .selectOption({ label: 'Series/Training.mp4' })
  await expect(page.locator('dialog video')).toBeVisible()
  await page.getByLabel('Start (seconds)').fill('1.9')
  await page.getByLabel('Loop length').selectOption('4')
  await page.getByRole('button', { name: 'Extract locally' }).click()
  await page
    .getByRole('button', { name: 'Attach to step' })
    .click({ timeout: 10000 })
  await expect(page.getByLabel('Cue 1')).toHaveValue('Local cue')
  await page.getByText('Replace video').click()
  await page.getByRole('button', { name: 'Close picker' }).click()
  await page.getByRole('button', { name: 'Save guide' }).click()
  await expect(page.getByText('Local cue')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Local cue')).toBeVisible()
  const image = page.getByRole('img', { name: 'Step 1 illustration' })
  await expect
    .poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0)
  const playSource = page.getByRole('button', { name: /Play source/ })
  await expect(playSource).toBeVisible()
  await expect(
    page.getByRole('link', { name: 'Open original file' }),
  ).toHaveAttribute('href', /original#t=1\.9$/)
  // Simulate a browser that can decode only the original's audio track.
  await page.evaluate(() => {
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
  await playSource.click()
  const source = page.locator('video')
  await expect(source).toHaveAttribute(
    'src',
    /\/api\/previews\/.+\/video#t=1\.9$/,
    { timeout: 10000 },
  )
  await expect
    .poll(() => source.evaluate((v) => v.videoWidth))
    .toBeGreaterThan(0)
  await expect
    .poll(() => source.evaluate((v) => v.currentTime))
    .toBeGreaterThanOrEqual(1.9)
  await page.getByRole('button', { name: 'Close source' }).click()
  await expect(image).toBeVisible()
  await page.route('**/api/excerpts/*', async (route) => {
    const response = await route.fetch()
    await route.fulfill({
      response,
      json: { ...(await response.json()), originalAvailable: false },
    })
  })
  await page.reload()
  await expect(page.getByText('Original unavailable')).toBeVisible()
  await expect(playSource).toHaveCount(0)
  await page.getByText('Play loop').click()
  await expect
    .poll(() =>
      page.locator('video').evaluateAll((v) => v[0]?.currentTime ?? 0),
    )
    .toBeGreaterThan(0)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
