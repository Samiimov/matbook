import { test, expect } from '@playwright/test'

test('review nonadjacent chapters before sending and reopen a draft', async ({
  page,
}) => {
  const videoId = 'a'.repeat(64)
  const video = {
    id: videoId,
    name: 'Course/Passes.mp4',
    mode: 'transcript-only',
  }
  const chapters = ['Intro', 'Grip', 'Frame', 'Finish'].map((title, i) => ({
    title,
    startMs: [0, 6000, 18000, 30000][i],
    origin: 'Owner',
  }))
  const history = {
    videoId,
    startMs: 18000,
    endMs: 30000,
    status: 'done',
    drafts: [{ id: 'example', name: 'Keep the frame' }],
  }
  await page.route('**/api/videos', (r) => r.fulfill({ json: [video] }))
  await page.route('**/api/indexing', (r) =>
    r.fulfill({
      json: [
        {
          ...video,
          revision: 2,
          chapters,
          durationMs: 42000,
          status: 'completed',
        },
      ],
    }),
  )
  const sent: object[] = []
  await page.route('**/api/chapter-analyses', (r) => {
    if (r.request().method() === 'GET')
      return r.fulfill({
        json: sent.length
          ? [
              history,
              {
                ...history,
                startMs: 6000,
                endMs: 18000,
                status: 'waiting',
                drafts: [],
              },
            ]
          : [history],
      })
    sent.push(r.request().postDataJSON())
    return r.fulfill({ json: { calls: 2 } })
  })
  await page.route('**/api/chapter-analyses/preview', (r) => {
    const starts: number[] = r.request().postDataJSON().starts
    return r.fulfill({
      json: {
        mode: video.mode,
        ranges: chapters
          .filter((c) => starts.includes(c.startMs))
          .map((c) => ({ ...c, endMs: c.startMs + 12000, split: false })),
        durationMs: starts.length * 12000,
        calls: starts.length,
        stills: 0,
      },
    })
  })
  await page.goto('/?view=chapters')
  await page
    .getByRole('button', { name: 'Course/Passes.mp4', exact: true })
    .click()
  await expect(page.getByText(/under 10 seconds/i)).toBeVisible()
  await expect(
    page.getByRole('link', { name: 'Keep the frame' }),
  ).toHaveAttribute('href', /guide=example/)
  await page.getByRole('button', { name: 'Analyze again' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Frame')
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  const analyze = page.getByRole('button', { name: /Analyze selected/ })
  const clear = page.getByRole('button', { name: 'Clear selection' })
  const grip = page.getByRole('checkbox', { name: 'Select Grip' })
  await expect(analyze).toBeVisible()
  await expect(analyze).toBeDisabled()
  await expect(clear).toBeDisabled()
  const top = await grip.evaluate((el) => el.offsetTop)
  await grip.check()
  await expect(analyze).toBeEnabled()
  expect(await grip.evaluate((el) => el.offsetTop)).toBe(top)
  await clear.click()
  await expect(analyze).toBeDisabled()
  await expect(clear).toBeDisabled()
  await grip.check()
  await page.getByRole('checkbox', { name: 'Select Finish' }).check()
  await analyze.click()
  await expect(dialog).toContainText('2 Codex calls')
  await expect(dialog).toContainText('0:24')
  await expect(dialog).not.toContainText('Frame')
  await expect(dialog).toContainText('Transcript only')
  await dialog.getByLabel('Instructor').fill('Coach')
  await dialog.getByLabel('Focus notes').fill('Elbows')
  expect(sent).toEqual([])
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Waiting for your computer')).toBeVisible()
  expect(sent).toEqual([
    {
      videoId,
      revision: 2,
      starts: [6000, 30000],
      approved: [
        [6000, 18000],
        [30000, 42000],
      ],
      mode: video.mode,
      again: false,
      instructor: 'Coach',
      focus: 'Elbows',
      ai: 'codex',
    },
  ])
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
