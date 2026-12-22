import { test, expect, type Page } from '@playwright/test'

const names = ['Camping/Vol 1.mp4', 'Camping/Vol 2.mp4', 'Camping/Vol 3.mp4']
const id = (n: number) => String(n).repeat(64)
const preview = [
  {
    id: id(1),
    name: names[0],
    durationMs: 1980000,
    mode: 'transcript-stills',
    chapters: 7,
    calls: 4,
    skip: null,
  },
  {
    id: id(2),
    name: names[1],
    durationMs: 2400000,
    mode: 'transcript-only',
    chapters: null,
    calls: 10,
    skip: null,
  },
  {
    id: id(3),
    name: names[2],
    durationMs: null,
    mode: 'transcript-only',
    chapters: null,
    calls: 0,
    skip: 'cannot be read',
  },
]

async function folder(page: Page) {
  const sent: Record<string, unknown>[] = []
  await page.route('**/api/videos', (r) =>
    r.fulfill({
      json: names.map((name, i) => ({
        id: id(i + 1),
        name,
        folder: 'Camping',
        mode: 'transcript-only',
        modeFrom: null,
        status: null,
      })),
    }),
  )
  await page.route('**/api/privacy', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/instructionals', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/runner-status', (r) =>
    r.fulfill({ json: { lastSeen: null } }),
  )
  await page.route('**/api/instructional-builds**', (r) =>
    r.request().method() === 'GET'
      ? r.fulfill({ json: [] })
      : (sent.push(r.request().postDataJSON()),
        r.fulfill({ status: 202, json: { id: 'b1' } })),
  )
  await page.route('**/api/instructional-builds/preview', (r) =>
    r.fulfill({ json: preview }),
  )
  await page.goto('/?view=videos&folder=Camping')
  await page.getByRole('button', { name: /^Turn into instructional/ }).click()
  await expect(page.getByLabel('Include Camping/Vol 1.mp4')).toBeVisible()
  return sent
}

test('confirms once, with a limit that follows the choice', async ({
  page,
}) => {
  const sent = await folder(page)
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('2 videos of 3')
  await expect(dialog).toContainText('Left out: cannot be read')
  await expect(dialog).toContainText('Probably about 14 calls')
  await expect(dialog).toContainText('with up to 24 stills')
  await expect(dialog).toContainText('No runner seen recently')
  const limit = dialog.getByLabel('Use at most this many Codex calls')
  await expect(limit).toHaveValue('19') // 4 known, 10 guessed, half of those to spare
  await dialog.getByLabel('Include Camping/Vol 2.mp4').uncheck()
  await expect(limit).toHaveValue('4')
  await expect(dialog).toContainText('This takes 4 calls')
  await dialog.getByLabel('Include Camping/Vol 2.mp4').check()
  await limit.fill('')
  await expect(dialog.getByRole('button', { name: 'Start' })).toBeDisabled()
  await limit.fill('12')
  await dialog.getByLabel('Include Camping/Vol 1.mp4').uncheck()
  await expect(limit).toHaveValue('12') // a typed limit stays
  await expect(dialog).not.toContainText('stills')
  await expect(dialog.getByLabel('Name')).toHaveValue('Camping')
  await dialog.getByLabel('Instructor').fill('Roger')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  expect(sent).toEqual([])
  await dialog.getByRole('button', { name: 'Start' }).click()
  await expect(page).toHaveURL(/view=instructionals$/)
  expect(sent).toEqual([
    {
      videos: [{ id: id(2), mode: 'transcript-only' }],
      name: 'Camping',
      instructor: 'Roger',
      focus: '',
      maxCalls: 12,
      ai: 'codex',
    },
  ])
})

test('shows progress, then the instructional and its notes', async ({
  page,
}) => {
  const build = {
    id: 'b1',
    name: 'Camping',
    status: 'indexing',
    note: null as string | null,
    instructionalId: null as string | null,
    videos: 3,
    settled: 1,
    paused: false,
  }
  let builds = [build]
  let made: object[] = []
  await page.route('**/api/instructional-builds**', (r) => {
    if (r.request().method() === 'DELETE') {
      builds = []
      return r.fulfill({ status: 204 })
    }
    return r.fulfill({ json: builds })
  })
  await page.route('**/api/instructionals', (r) => r.fulfill({ json: made }))
  await page.goto('/?view=instructionals')
  const card = page.getByTestId('build')
  await expect(card).toContainText('Finding chapters: 1 of 3 videos done')
  made = [{ id: 'i1', name: 'Camping', instructor: '', parts: 22, guides: 0 }]
  builds = [
    {
      ...build,
      status: 'done',
      instructionalId: 'i1',
      note: '4 chapters not analyzed: the limit of 18 Codex calls was reached.',
    },
  ]
  await expect(card).toContainText('4 chapters not analyzed', { timeout: 9000 })
  await expect(page.getByText('22 parts')).toBeVisible()
  await expect(card.getByRole('link', { name: 'Camping' })).toHaveAttribute(
    'href',
    /instructional=i1/,
  )
  await card.getByRole('button', { name: 'Dismiss' }).click()
  await expect(card).toHaveCount(0)
})

test('the instructional shows how far the analysis is and can stop it', async ({
  page,
}) => {
  const part = (n: number, analysis: string) => ({
    id: `p${n}`,
    videoId: id(1),
    name: names[0],
    title: `Part ${n}`,
    startMs: n * 1000,
    endMs: n * 1000 + 900,
    position: n,
    available: true,
    analysis,
  })
  let parts = [part(1, 'done'), part(2, 'active'), part(3, 'active')]
  const detail = () => ({
    json: {
      id: 'i1',
      name: 'Camping',
      instructor: '',
      summary: '',
      parts,
      guides: [],
    },
  })
  await page.route('**/api/instructionals/i1', (r) => r.fulfill(detail()))
  await page.route('**/api/instructionals/i1/analyses/cancel', (r) => {
    parts = [part(1, 'done'), part(2, 'none'), part(3, 'none')]
    return r.fulfill(detail())
  })
  await page.goto('/?view=instructionals&instructional=i1')
  await expect(page.getByText('1 of 3 parts done, 2 to go')).toBeVisible()
  await page.getByRole('button', { name: 'Stop analyzing' }).click()
  await expect(page.getByText('to go')).toHaveCount(0)
})

// Needs the whole application: worker, runner and the stand-in Codex.
test('end to end: a folder becomes an instructional', async ({ page }) => {
  test.setTimeout(150000)
  await page.goto('/?view=videos&folder=' + encodeURIComponent('Course/Part 1'))
  await page.getByRole('button', { name: /^Turn into instructional/ }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('2 videos of 2')
  await dialog.getByLabel('Name').fill('From a folder')
  await dialog.getByRole('radio', { name: 'Claude' }).check()
  await expect(dialog).toContainText('Anthropic through your Claude')
  await dialog.getByRole('button', { name: 'Start' }).click()
  const made = page.getByRole('link', { name: 'From a folder' })
  await expect(made).toBeVisible({ timeout: 60000 })
  await made.click()
  await page.locator('summary', { hasText: 'Parts (2)' }).click()
  await expect(page.getByTestId('part')).toContainText([/Drill 2/, /Drill 10/])
  await expect(page.getByText('Analyzed', { exact: true })).toHaveCount(2, {
    timeout: 80000,
  })
  await page.locator('summary', { hasText: 'Techniques (' }).click()
  await expect(page.getByTestId('guide').first()).toContainText('Knee Cut Pass')
  await page.goto('/?view=analyses')
  await expect(
    page.getByTestId('analysis').filter({ hasText: 'Part 1/Drill' }).first(),
  ).toContainText('Claude · ')
})
