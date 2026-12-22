import { test, expect } from '@playwright/test'

test('manual guide survives retry, verification and correction', async ({
  page,
}) => {
  await page.goto('/?view=techniques')
  await page.getByText('New technique').click()
  await page.getByLabel('Technique name').fill('Practice pass')
  await page.getByLabel('Position').fill('Half Guard')
  await page.getByLabel('Tags').fill('#mydrill #halfgard')
  await page.getByLabel('Cue 1').fill('Second cue')
  await page.getByText('Add step').click()
  await page.getByLabel('Cue 2').fill('First cue')
  await page.getByRole('button', { name: 'Move up' }).last().click()
  await page.getByText('Add source').click()
  await page.getByLabel('Source title').fill('Session notes')
  await page.getByLabel('Instructor', { exact: true }).fill('Practice partner')
  await page.getByText('Add citation').first().click()
  await page.getByLabel('Start (seconds)').fill('3')
  await page.getByLabel('End (seconds)').fill('7')
  await page.route(
    '**/api/techniques',
    (route) => route.fulfill({ status: 503 }),
    { times: 1 },
  )
  const save = page.getByRole('button', { name: 'Save guide' })
  await save.click()
  await expect(page.getByLabel('Technique name')).toHaveValue('Practice pass')
  await expect(page.getByText('Not saved. Try again.')).toBeVisible()
  await save.click()
  await expect(page.getByText('First cue')).toBeVisible()
  await expect(page.getByText(/Session notes · 0:03–0:07/)).toBeVisible()
  await page.getByText('Verify', { exact: true }).click()
  await expect(page.getByTestId('status')).toHaveText('Verified')
  await page.getByLabel('Personally tested').check()
  await expect(page.getByLabel('Personally tested')).toBeChecked()
  await page.getByText('Edit guide').click()
  await page.getByLabel('Cue 1').fill('Revised cue')
  await save.click()
  await expect(page.getByText('Revised cue')).toBeVisible()
  await page.reload()
  await expect(page.getByTestId('status')).toHaveText('Needs correction')
  await expect(page.getByLabel('Personally tested')).toBeChecked()
  await expect(page.getByText('Revised cue')).toBeVisible()
  await expect(page.getByText(/Session notes · 0:03–0:07/)).toBeVisible()
  await page.getByRole('link', { name: 'Library', exact: true }).click()
  await page.getByRole('searchbox').fill('#mydrill')
  await expect(
    page.getByTestId('card').filter({ hasText: 'Practice pass' }).first(),
  ).toBeVisible()
})
