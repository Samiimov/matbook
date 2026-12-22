import { test, expect } from '@playwright/test'

test('alias search, clear and filters', async ({ page }) => {
  await page.goto('/?view=techniques')
  const search = page.getByRole('searchbox'),
    cards = page.getByTestId('card')
  await search.fill('#halfgard #kneecut')
  await expect(cards).toHaveCount(1)
  await expect(cards).toContainText('Knee Cut Pass')
  await page.getByRole('button', { name: 'Clear' }).click()
  await expect(cards).toHaveCount(3)
  await page.getByLabel('Role').selectOption('bottom')
  await expect(cards).toHaveText(/Old School Sweep/)
  await search.fill('#kneecut')
  await expect(page.getByText('No matches')).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('failed filters do not hide a successful library response', async ({
  page,
}) => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => (release = resolve))
  await page.route('**/api/filters', async (route) => {
    await gate
    await route.fulfill({ status: 503 })
  })
  await page.goto('/?q=%23kneecut')
  await expect(page.getByTestId('card')).toHaveText(/Knee Cut Pass/)
  release()
  await expect(page.getByText('Filters unavailable')).toBeVisible()
  await expect(page.getByTestId('card')).toHaveText(/Knee Cut Pass/)
})

test('newest query wins', async ({ page }) => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => (release = resolve))
  await page.route('**/api/techniques?**', async (route) => {
    const response = await route.fetch()
    if (route.request().url().includes('sweep')) await gate
    await route.fulfill({ response })
  })
  await page.goto('/?view=techniques')
  const search = page.getByRole('searchbox')
  const pending = page.waitForRequest((req) => req.url().includes('sweep'))
  await search.fill('#sweep')
  await pending
  await search.fill('#kneecut')
  await expect(page.getByTestId('card')).toHaveText(/Knee Cut Pass/)
  release()
  await page.waitForLoadState('networkidle')
  await expect(page.getByTestId('card')).toHaveText(/Knee Cut Pass/)
})
