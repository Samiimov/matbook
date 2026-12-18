import { test, expect } from '@playwright/test'

test('combine versions of a technique', async ({ page }) => {
  test.setTimeout(90000)
  await page.goto('/?q=%23kneecut')
  const card = page.getByTestId('card').filter({ hasText: 'Knee Cut Pass' })
  await expect(card).toHaveCount(1)
  await expect(card).toContainText(/\d versions/)
  await card.click()

  const tabs = page.getByTestId('version-tab')
  await expect(tabs.nth(1)).toBeVisible()
  await page.getByRole('button', { name: 'Write combined guide' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('No transcripts, stills or videos')
  await expect(dialog).toContainText('your own guide')
  await dialog.getByRole('button', { name: 'Confirm' }).click()

  const combined = page.getByRole('link', { name: 'Combined' })
  await expect(combined).toBeVisible({ timeout: 60000 })
  await combined.click()
  await expect(page.getByTestId('status')).toHaveText('AI-generated')
  await page.getByRole('button', { name: 'Detailed study' }).click()
  await expect(page.getByTestId('teachers').first()).toContainText('Coach A')
  await expect(page.getByTestId('variation').first()).toContainText(
    'Frame on the hip first.',
  )
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)

  const before = await tabs.count()
  await tabs.last().click()
  await page.getByText('Manage versions', { exact: true }).click()
  await page.getByRole('button', { name: 'Remove from group' }).click()
  await expect(tabs).toHaveCount(before - 1)

  // Duplicates is in the top menu, and links inside text look like links.
  await page.goto('/?view=analyses')
  const intro = page.locator('main p a', { hasText: 'Duplicates' })
  expect(
    await intro.evaluate((a) => getComputedStyle(a).textDecorationLine),
  ).toBe('underline')
  await page
    .getByRole('navigation')
    .getByRole('link', { name: /^Duplicates/ })
    .click()
  await expect(page.getByRole('heading', { name: 'Duplicates' })).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await page.getByRole('button', { name: 'Find duplicates' }).click()
  await expect(page.getByTestId('duplicates-status')).toBeVisible()
})
