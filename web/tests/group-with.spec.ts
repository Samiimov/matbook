import { test, expect } from '@playwright/test'

test('group techniques by hand and by saving the same name', async ({
  page,
}) => {
  // Group with: a hand-written technique joins an existing one by hand.
  await page.goto('/?edit=new')
  await page.getByLabel('Technique name').fill('Reverse step pass')
  await page.getByLabel('Position').fill('Half Guard')
  await page.getByLabel('Cue 1').fill('Step back over the leg')
  await page.getByRole('button', { name: 'Save guide' }).click()
  await page.getByText('Group with another technique', { exact: true }).click()
  await page.getByLabel('Find a technique to add').fill('backstep')
  await page.getByRole('button', { name: /Backstep Pass/ }).click()
  await expect(page.getByTestId('version-tab')).toHaveCount(2)

  // Saving a technique with an existing name and role groups it automatically.
  await page.goto('/?edit=new')
  await page.getByLabel('Technique name').fill('Old School Sweep')
  await page.getByLabel('Position').fill('Half Guard')
  await page.getByLabel('Role').selectOption('bottom')
  await page.getByLabel('Cue 1').fill('Hand-written cue')
  await page.getByRole('button', { name: 'Save guide' }).click()
  await expect(page.getByTestId('version-tab')).toHaveCount(2)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
