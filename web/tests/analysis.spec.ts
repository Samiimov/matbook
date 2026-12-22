import { test, expect } from '@playwright/test'

test('analyze a section and review the AI draft', async ({ page }) => {
  test.setTimeout(60000)
  await page.goto('/?view=techniques')
  await page.getByRole('link', { name: 'Videos' }).click()
  await page.getByTestId('folder').filter({ hasText: 'Series' }).click()
  await page.getByText('Advanced: what may be sent').click()
  await page
    .getByLabel('Privacy for Series', { exact: true })
    .selectOption('transcript-only')
  const row = page.getByTestId('video').filter({ hasText: 'Training.mp4' })
  const privacy = page
    .getByTestId('privacy')
    .filter({ hasText: 'Series/Training.mp4' })
  await expect(privacy).toContainText('Transcript only · from Series')

  await page
    .getByLabel('Privacy for Series/Training.mp4')
    .selectOption('local-only')
  await expect(
    row.getByRole('button', { name: 'Analyze', exact: true }),
  ).toBeDisabled()
  await expect(row).toContainText('Local only: nothing can be sent')
  await page.getByLabel('Privacy for Series/Training.mp4').selectOption('')
  await expect(
    row.getByRole('button', { name: 'Analyze', exact: true }),
  ).toBeEnabled()

  await row.getByRole('button', { name: 'Analyze part…' }).click()
  const dialog = page.getByRole('dialog')
  // The video's length is filled in once it loads; typing at that moment would mix the two.
  await expect(dialog.getByLabel('End (seconds)')).toHaveValue('12')
  await dialog.getByLabel('Start (seconds)').fill('0')
  await dialog.getByLabel('End (seconds)').fill('12')
  await dialog.getByLabel('Instructor').fill('Coach A')
  await dialog.getByLabel('Focus notes').fill('Knee cut only')
  await expect(dialog.getByText('13/1000')).toBeVisible()
  await expect(dialog).toContainText(
    /Transcript of 0:12 \(made on your computer\) will be sent to OpenAI.*Audio stays on your computer\./,
  )
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await dialog.getByRole('button', { name: 'Confirm' }).click()

  await expect(page.getByRole('heading', { name: 'Analyses' })).toBeVisible()
  const job = page.getByTestId('analysis').first()
  await expect(job).toContainText('Done', { timeout: 45000 })
  await job.getByRole('link', { name: 'Knee Cut Pass' }).click()

  await expect(page.getByTestId('status')).toHaveText('AI-generated')
  const image = page.getByRole('img', { name: 'Step 1 illustration' })
  await expect
    .poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0)
  await expect(page.getByText('Check in video:')).toBeVisible()
  await expect(page.getByText('Which arm is the underhook?')).toBeVisible()

  await page.getByText('Edit guide').click()
  await expect(page.getByLabel('Question 1 for step 1')).toHaveValue(
    'Which arm is the underhook?',
  )
  await page.getByLabel('Cue 1').fill('Win the underhook first')
  await page.getByRole('button', { name: 'Save guide' }).click()
  await expect(page.getByText('Win the underhook first')).toBeVisible()
  await page.reload()
  await expect(page.getByText('Which arm is the underhook?')).toBeVisible()
  await expect(page.getByTestId('status')).toHaveText('Needs correction')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
