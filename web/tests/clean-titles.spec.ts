import { test, expect, type Page } from '@playwright/test'

const id = '1'.repeat(64)
const read = ['Opening', 'KNEE PIN EV ERR S', 'y 4 Oe']
const good = ['Opening', 'Knee Pin', 'Passing to the Back']

async function open(page: Page) {
  const live = {
    titles: read,
    state: { jobs: [] as object[], proposals: [] as object[] },
    fail: false,
  }
  const calls: string[] = []
  await page.route('**/api/ai', (r) =>
    r.fulfill({ json: { default: 'claude', ready: ['claude'] } }),
  )
  await page.route('**/api/videos', (r) =>
    r.fulfill({
      json: [
        {
          id,
          name: 'Camping/Vol 1.mp4',
          folder: 'Camping',
          mode: 'transcript-stills',
          modeFrom: null,
          status: null,
        },
      ],
    }),
  )
  await page.route('**/api/chapter-analyses', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/indexing', (r) =>
    r.fulfill({
      json: [
        {
          id,
          name: 'Camping/Vol 1.mp4',
          status: 'completed',
          stage: '',
          error: null,
          durationMs: 90000,
          revision: 1,
          edited: false,
          review: false,
          profile: null,
          candidates: [],
          chapters: live.titles.map((title, i) => ({
            title,
            startMs: i * 30000,
            origin: 'Card',
          })),
        },
      ],
    }),
  )
  await page.route('**/api/chapter-titles**', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: live.state })
    calls.push('POST ' + r.request().postData())
    live.state = {
      jobs: [{ videoId: id, active: true, error: null, ai: 'claude' }],
      proposals: [],
    }
    return r.fulfill({ status: 202, json: { queued: 1 } })
  })
  await page.route('**/api/chapter-titles/preview', (r) =>
    r.fulfill({
      json: [
        {
          id,
          name: 'Camping/Vol 1.mp4',
          chapters: 2,
          mode: 'transcript-stills',
          reason: null,
        },
        {
          id: '2'.repeat(64),
          name: 'Camping/Vol 2.mp4',
          chapters: 0,
          mode: 'transcript-only',
          reason: 'no titles from text recognition',
        },
      ],
    }),
  )
  await page.route(`**/api/chapter-titles/${id}**`, (r) => {
    if (live.fail)
      return r.fulfill({ status: 409, json: { detail: 'These are gone.' } })
    calls.push(`${r.request().method()} ${r.request().postData() ?? ''}`.trim())
    if (r.request().method() === 'POST')
      live.titles = [good[0], good[1], read[2]]
    live.state = { jobs: [], proposals: [] }
    return r.request().method() === 'DELETE'
      ? r.fulfill({ status: 204 })
      : r.fulfill({ json: { changed: 1 } })
  })
  return { live, calls }
}
const offer = {
  videoId: id,
  ai: 'claude',
  titles: [1, 2].map((i) => ({
    startMs: i * 30000,
    old: read[i],
    new: good[i],
  })),
}

test('asks once, then the owner picks the titles', async ({ page }) => {
  const { live, calls } = await open(page)
  await page.goto('/?view=chapters')
  await page.getByRole('button', { name: 'Clean all titles shown' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('1 Claude call · 2 titles in 1 video')
  await expect(dialog).toContainText('1 video left out')
  await expect(dialog).toContainText('its small chapter picture')
  await expect(dialog).toContainText('Sent to Anthropic')
  expect(calls).toEqual([])
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  expect(calls).toEqual([
    `POST {"videos":[{"id":"${id}","mode":"transcript-stills"}],"ai":"claude"}`,
  ])
  await expect(page.getByText('Claude is cleaning the titles')).toBeVisible()
  live.state = {
    jobs: [{ videoId: id, active: false, error: null, ai: 'claude' }],
    proposals: [offer],
  }
  const review = page.getByTestId('title-review')
  await expect(review).toContainText('Claude suggests 2 better titles', {
    timeout: 8000,
  })
  await expect(review).toContainText('was “y 4 Oe”')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await review.getByLabel('Use Passing to the Back').uncheck()
  live.fail = true
  await review.getByRole('button', { name: 'Use 1 title' }).click()
  await expect(review.getByRole('alert')).toContainText('These are gone.')
  live.fail = false
  await review.getByRole('button', { name: 'Use 1 title' }).click()
  await expect(review).toHaveCount(0)
  expect(calls.at(-1)).toBe('POST {"starts":[30000]}')
  await page.getByRole('button', { name: 'Expand all' }).click()
  await expect(page.getByRole('button', { name: /Knee Pin/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /y 4 Oe/ })).toBeVisible()
})

test('keeps the old titles, and explains an empty result', async ({ page }) => {
  const { live, calls } = await open(page)
  live.state = { jobs: [], proposals: [offer] }
  await page.goto('/?view=chapters')
  await page.getByRole('button', { name: 'Keep the old ones' }).click()
  await expect(page.getByTestId('title-review')).toHaveCount(0)
  expect(calls).toEqual(['DELETE'])
  live.state.jobs = [
    {
      videoId: id,
      active: false,
      error: 'No better titles found.',
      ai: 'codex',
    },
  ]
  await page.reload()
  await expect(page.getByText('Titles: No better titles found.')).toBeVisible()
})

test('each indexed video has its own button, also on a closed card', async ({
  page,
}) => {
  const { live } = await open(page)
  await page.goto('/?view=chapters')
  const button = page.getByRole('button', {
    name: 'Clean titles: Camping/Vol 1.mp4',
  })
  await expect(page.getByRole('button', { name: 'Edit chapters' })).toHaveCount(
    0,
  )
  const asked = page.waitForRequest('**/api/chapter-titles/preview')
  await button.click()
  expect((await asked).postDataJSON()).toEqual({ ids: [id] })
  live.state = {
    jobs: [{ videoId: id, active: true, error: null, ai: 'claude' }],
    proposals: [],
  }
  await page
    .getByRole('dialog')
    .getByRole('button', { name: 'Confirm' })
    .click()
  await expect(button).toBeDisabled()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})
