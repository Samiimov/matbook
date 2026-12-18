import { test, expect } from '@playwright/test'

test('analyze a whole folder, then again', async ({ page, request }) => {
  test.setTimeout(120000)
  const knees = async () =>
    (await (await request.get('/api/techniques')).json()).filter(
      (t: { name: string }) => t.name === 'Knee Cut Pass',
    ).length

  await page.goto('/?view=videos')
  await page.getByTestId('folder').filter({ hasText: 'Series' }).click()
  await page.getByRole('button', { name: /Analyze this folder/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByTestId('summary')).toContainText('1 video')
  await expect(dialog.getByTestId('summary')).toContainText(
    'are sent to OpenAI through your Codex subscription',
  )
  await dialog.getByLabel('Focus notes').fill('Passing only')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await dialog.getByRole('button', { name: 'Confirm' }).click()

  const job = page.getByTestId('request').first()
  await expect(job).toContainText('Done', { timeout: 90000 })
  await expect(job).toContainText('1 draft')
  const activity = job.getByTestId('activity')
  await expect(activity).toContainText('Transcript ready')
  await expect(activity).toContainText(
    'Section 1 done: 1 technique: Knee Cut Pass',
  )
  await expect(activity).toContainText('1 draft published')
  await expect(activity).toContainText('Started: 1 video')
  await job.getByText('Videos').click()
  await job.getByRole('link', { name: 'Knee Cut Pass' }).click()
  await expect(page.getByTestId('status')).toHaveText('AI-generated')
  await expect(page.getByText('Check in video:')).toBeVisible()
  const before = await knees()

  await page.goto('/?view=videos&folder=Series')
  await page.getByRole('button', { name: /Analyze this folder/ }).click()
  await expect(dialog).toContainText('Nothing to analyze here')
  await expect(dialog.getByRole('button', { name: 'Confirm' })).toBeDisabled()
  await dialog.getByLabel(/Analyze again/).check()
  await expect(dialog.getByTestId('summary')).toContainText('1 video')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByTestId('request').first()).toContainText('Done', {
    timeout: 90000,
  })
  expect(await knees()).toBe(before) // the untouched earlier draft was replaced
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
