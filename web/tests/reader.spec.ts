import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.goto('/?q=%23kneecut')
  await page.getByTestId('card').click()
  await page.getByRole('button', { name: 'Next step' }).press('Enter')
  await expect(page.getByText('Slide the knee across')).toBeVisible()
})

test('quick review, loop, study and return', async ({ page }) => {
  await page.getByText('Play loop').click()
  await expect
    .poll(() => page.locator('video').evaluate((v) => v.currentTime))
    .toBeGreaterThan(0)
  await page.getByText('Pause loop').click()
  await expect(
    page.getByRole('img', { name: 'Step 2 illustration' }),
  ).toBeVisible()
  await page.getByText('Back step').click()
  await expect(page.getByText('Win the underhook')).toBeVisible()
  await page.getByText('Next step').click()
  await page.getByRole('button', { name: 'Detailed study' }).click()
  await expect(page.getByTestId('step')).toHaveCount(3)
  await expect(page.getByTestId('source')).toHaveCount(2)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await page.getByRole('link', { name: 'Library', exact: true }).click()
  await expect(page.getByRole('searchbox')).toHaveValue('#kneecut')
})

test('missing loop retains illustration and cue', async ({ page }) => {
  await page.route('**/api/sample/loop', (r) => r.abort())
  await page.getByText('Play loop').click()
  await expect(page.getByText('Clip unavailable')).toBeVisible()
  await expect(
    page.getByRole('img', { name: 'Step 2 illustration' }),
  ).toBeVisible()
  await expect(page.getByText('Slide the knee across')).toBeVisible()
  await page.getByText('Next step').click()
  await expect(page.getByText('Clear the foot')).toBeVisible()
})
