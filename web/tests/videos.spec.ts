import { test, expect } from '@playwright/test'

test('index actions have space below video search', async ({ page }) => {
  await page.goto('/?view=videos')
  for (const name of ['Index entire library', 'Index folder']) {
    if (name === 'Index folder')
      await page.getByTestId('folder').first().click()
    const button = page.getByRole('button', { name, exact: true })
    await expect(button).toBeVisible()
    const search = await page.getByRole('searchbox').boundingBox()
    const bounds = await button.boundingBox()
    expect(bounds!.y - (search!.y + search!.height)).toBeGreaterThanOrEqual(8)
  }
})

test('chapter search clears the Index videos button', async ({ page }) => {
  await page.goto('/?view=chapters')
  const button = await page
    .getByRole('link', { name: 'Index videos' })
    .boundingBox()
  const search = await page.getByRole('searchbox').boundingBox()
  expect(search!.y - (button!.y + button!.height)).toBeGreaterThanOrEqual(8)
})

test('browse videos by folder', async ({ page }) => {
  await page.goto('/?view=videos')
  const folders = page.getByTestId('folder')
  const videos = page.getByTestId('video')
  await expect(folders).toHaveText([
    /Course.*3 videos/,
    /Series.*1 video · 1 analyzed/,
  ])
  await expect(videos).toHaveCount(0)

  await folders.filter({ hasText: 'Course' }).click()
  await expect(page).toHaveURL(/folder=Course/)
  await expect(page.getByTestId('breadcrumb')).toHaveText(
    /Videos\s*›\s*Course$/,
  )
  await expect(page.getByText('3 videos · 0 analyzed')).toBeVisible()
  // The three folder actions look alike: same size, in one style.
  const looks = await Promise.all(
    ['Index folder', 'Analyze folder', 'Turn into instructional'].map(
      async (name) => {
        const button = page.getByRole('button', { name, exact: true })
        const { width, height } = (await button.boundingBox())!
        const style = await button.evaluate((b) => {
          const s = getComputedStyle(b)
          return [s.backgroundColor, s.borderRadius, s.fontSize].join()
        })
        return `${width}x${height} ${style}`
      },
    ),
  )
  expect(new Set(looks).size).toBe(1)
  await expect(folders).toHaveText([/Part 1.*2 videos/])
  await expect(videos).toHaveText([/Intro\.mp4/])

  await folders.click()
  await expect(videos).toHaveText([/Drill 2\.mp4/, /Drill 10\.mp4/])
  await page.goBack()
  await expect(page.getByTestId('breadcrumb')).toHaveText(
    /Videos\s*›\s*Course$/,
  )

  await page.getByRole('searchbox').fill('drill 1')
  await expect(videos).toHaveText([/Part 1\/Drill 10\.mp4/])
  await expect(folders).toHaveCount(0)
  await page.getByRole('searchbox').fill('')
  await page
    .getByTestId('breadcrumb')
    .getByRole('link', { name: 'Videos' })
    .click()
  await expect(folders).toHaveCount(2)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
