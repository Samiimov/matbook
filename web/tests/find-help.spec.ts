import { test, expect, type Page } from '@playwright/test'

const video = '1'.repeat(64)
const search = (extra: object = {}) => ({
  id: 's1',
  problem: 'Problems with outside passing',
  status: 'done',
  error: null,
  ai: 'claude',
  answered: true,
  meaning: 'Your guard gets passed on the outside',
  other: 'I cannot pass on the outside',
  paragraphs: [
    {
      text: 'Frame before they reach the hip.',
      evidence: [
        {
          videoId: video,
          name: 'Course/Vol 2.mp4',
          startMs: 760000,
          endMs: 762000,
        },
      ],
    },
  ],
  techniques: [
    {
      id: 'g-a',
      name: 'Knee Shield Entry',
      position: 'Half Guard',
      reason: 'It keeps the hip away.',
    },
  ],
  ...extra,
})

async function open(page: Page, items: object[] = []) {
  const live = { items, digest: 'one' }
  const calls: string[] = []
  await page.route('**/api/ai', (r) =>
    r.fulfill({ json: { default: 'claude', ready: ['claude'] } }),
  )
  await page.route('**/api/techniques?**', (r) => {
    const q = new URL(r.request().url()).searchParams.get('q')
    return r.fulfill({
      json:
        q === 'knee'
          ? [
              {
                id: 'g-a',
                name: 'Knee Shield Entry',
                position: 'Half Guard',
                role: 'bottom',
                tags: [],
                status: 'verified',
              },
            ]
          : [],
    })
  })
  await page.route('**/api/find**', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: live.items })
    calls.push('POST ' + r.request().postData())
    const body = r.request().postDataJSON()
    if (body.digest !== live.digest)
      return r.fulfill({
        status: 409,
        json: { detail: 'What would be sent has changed.' },
      })
    live.items = [
      search({
        id: 's' + calls.length,
        problem: body.problem,
        status: 'active',
        answered: null,
        meaning: '',
        other: '',
        paragraphs: [],
        techniques: [],
      }),
      ...live.items,
    ]
    return r.fulfill({ status: 202, json: { id: 'x' } })
  })
  await page.route('**/api/find/preview', (r) =>
    r.fulfill({
      json: {
        calls: 1,
        maxCalls: 2,
        words: 24000,
        digest: live.digest,
        parts: [
          { id: 'a', title: 'Vol 1.mp4', name: 'a/Vol 1.mp4', reason: null },
          {
            id: 'b',
            title: 'Vol 2.mp4',
            name: 'a/Vol 2.mp4',
            reason: 'its video is set to local only',
          },
        ],
        guides: [{ id: 'g', name: 'Mine', reason: 'you wrote it' }],
      },
    }),
  )
  await page.route('**/api/find/quick**', (r) =>
    r.fulfill({
      json:
        new URL(r.request().url()).searchParams.get('q') === 'knee'
          ? [
              {
                kind: 'said',
                text: 'Pin the knee first.',
                videoId: video,
                name: 'Course/Vol 1.mp4',
                startMs: 65000,
              },
            ]
          : [],
    }),
  )
  await page.route('**/api/find/s*', (r) => {
    calls.push('DELETE')
    live.items = []
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/media/**', () => undefined)
  await page.goto('/')
  await expect(
    page.getByRole('heading', { name: 'What are you struggling with?' }),
  ).toBeVisible()
  return { live, calls }
}
const field = (page: Page) => page.getByLabel('Describe your problem')

test('shows matches while typing, without asking an AI', async ({ page }) => {
  const { calls } = await open(page)
  await field(page).fill('knee')
  const quick = page.getByTestId('quick')
  await expect(
    quick.getByRole('link', { name: 'Knee Shield Entry' }),
  ).toHaveAttribute('href', '/?guide=g-a')
  await expect(quick).toContainText('“Pin the knee first.”')
  await quick.getByRole('button', { name: 'Play Vol 1.mp4 at 1:05' }).click()
  await expect(quick.locator('video')).toHaveAttribute('src', /#t=65$/)
  await field(page).fill('knee that finds nothing')
  await expect(quick).toHaveCount(0)
  expect(calls).toEqual([])
})

test('answers a problem and offers the other meaning', async ({ page }) => {
  const { live, calls } = await open(page)
  await field(page).fill('Problems with outside passing')
  await field(page).press('Enter')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('1 Claude call · 1 video · 24,000 words')
  await expect(dialog).toContainText(
    'Vol 2.mp4: its video is set to local only',
  )
  await expect(dialog).toContainText('Mine: you wrote it')
  await expect(dialog).toContainText(
    'your problem, the chapter titles and transcripts of those videos, and the names, positions and cues of your techniques. No file names. No video',
  )
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  expect(calls).toEqual([
    'POST {"problem":"Problems with outside passing","digest":"one","ai":"claude"}',
  ])
  await expect(
    page.getByText('Claude is looking through your library'),
  ).toBeVisible()
  live.items = [search()]
  const result = page.getByTestId('search')
  await expect(result).toContainText('Frame before they reach the hip.', {
    timeout: 8000,
  })
  await expect(result).toContainText('Your guard gets passed on the outside')
  await expect(
    result.getByRole('button', { name: 'Play Vol 2.mp4 at 12:40' }),
  ).toBeVisible()
  await expect(
    result.getByRole('link', { name: 'Knee Shield Entry' }),
  ).toHaveAttribute('href', '/?guide=g-a')
  await expect(result).toContainText('It keeps the hip away.')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  // Already agreed, so the other meaning goes straight through.
  await result.getByRole('button', { name: /^I meant/ }).click()
  await expect(result).toHaveCount(2)
  expect(calls.at(-1)).toBe(
    'POST {"problem":"I cannot pass on the outside","digest":"one","ai":"claude"}',
  )
  // Once the library has changed, what is sent is shown again.
  live.digest = 'two'
  await field(page).fill('Third')
  await page.getByRole('button', { name: 'Find help', exact: true }).click()
  await expect(dialog).toBeVisible()
})

test('says when there is no help, folds older searches and deletes', async ({
  page,
}) => {
  const { calls } = await open(page, [
    search({
      answered: false,
      meaning: '',
      other: '',
      paragraphs: [],
      techniques: [],
      problem: 'Leg locks',
    }),
    search({ id: 's2' }),
  ])
  const [first, second] = [
    page.getByTestId('search').nth(0),
    page.getByTestId('search').nth(1),
  ]
  await expect(first).toContainText('Your library has no help with this yet.')
  await expect(first).not.toContainText('Understood as')
  await expect(second.getByText('Frame before they')).toBeHidden()
  await second.locator('summary').click()
  await expect(second.getByText('Frame before they')).toBeVisible()
  await first.getByRole('button', { name: 'Delete' }).click()
  expect(calls).toEqual([])
  await first.getByRole('button', { name: 'Delete search' }).click()
  await expect(page.getByTestId('search')).toHaveCount(0)
  expect(calls).toEqual(['DELETE'])
})

test('the technique list has its own page, and old addresses still work', async ({
  page,
}) => {
  await open(page)
  await page
    .getByRole('navigation')
    .getByRole('link', { name: 'Techniques' })
    .click()
  await expect(
    page.getByRole('heading', { name: 'Technique library' }),
  ).toBeVisible()
  await page.goto('/?q=%23kneecut')
  await expect(page.getByLabel('Search techniques')).toHaveValue('#kneecut')
})

// Needs the whole application: worker, runner and the stand-in Codex.
test('end to end: a problem gets an answer from the library', async ({
  page,
}) => {
  test.setTimeout(90000)
  await page.goto('/')
  await field(page).fill('They pass me on the outside')
  await field(page).press('Enter')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('Codex call')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  const result = page.getByTestId('search').first()
  await expect(result).toContainText('Win the underhook early.', {
    timeout: 60000,
  })
  await expect(result).toContainText('It keeps them from settling.')
  await result.getByRole('button', { name: 'Delete' }).click()
  await result.getByRole('button', { name: 'Delete search' }).click()
  await expect(page.getByText('Win the underhook early.')).toHaveCount(0)
})
