import { test, expect, type Page } from '@playwright/test'

const video = '1'.repeat(64)
const idle = {
  active: false,
  done: 0,
  total: 0,
  failed: 0,
  canceled: 0,
  error: null as string | null,
}
const essay = (extra: object = {}) => ({
  paragraphs: [
    {
      text: 'The knee shield decides everything.',
      evidence: [
        {
          videoId: video,
          name: 'Course/Vol 1.mp4',
          startMs: 262000,
          endMs: 265000,
        },
      ],
    },
    { text: '压力过腿系统'.repeat(30), evidence: [] },
  ],
  edited: false,
  canRestore: false,
  parts: 3,
  writtenAt: '2026-12-22T12:00:00+00:00',
  ...extra,
})

async function open(page: Page, first: object | null, job = idle) {
  const calls: string[] = []
  const live = { essay: first, job, fail: false }
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({
      json: {
        id: 'ins-1',
        name: 'Camping',
        instructor: '',
        summary: '',
        parts: [],
        guides: [],
      },
    }),
  )
  await page.route('**/api/runner-status', (r) =>
    r.fulfill({ json: { lastSeen: new Date().toISOString() } }),
  )
  await page.route('**/api/instructionals/ins-1/essay**', (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split('/essay')[1]
    const now = () => r.fulfill({ json: { essay: live.essay, job: live.job } })
    if (req.method() === 'GET') return now()
    calls.push(`${req.method()} ${path} ${req.postData() ?? ''}`.trim())
    if (live.fail)
      return r.fulfill({ status: 409, json: { detail: 'Not right now.' } })
    if (path === '/preview')
      return r.fulfill({
        json: {
          calls: 1,
          maxCalls: 1,
          words: 2674,
          digest: 'abc',
          parts: [
            { id: 'p1', title: 'Passing', name: 'a/b.mp4', reason: null },
            {
              id: 'p2',
              title: 'Later',
              name: 'a/c.mp4',
              reason: 'not analyzed yet',
            },
          ],
          guides: [],
        },
      })
    if (path === '/cancel') return r.fulfill({ status: 204 })
    if (path === '/restore')
      live.essay = essay({ canRestore: true, edited: true })
    else if (req.method() === 'PUT')
      live.essay = essay({
        edited: true,
        paragraphs: [{ text: req.postDataJSON().text, evidence: [] }],
      })
    else {
      live.job = { ...idle, active: true, total: 1 }
      return r.fulfill({ status: 202, json: { calls: 1 } })
    }
    return now()
  })
  await page.goto('/?view=instructionals&instructional=ins-1#essay')
  await expect(page.getByTestId('essay')).toBeVisible()
  return { calls, live }
}

test('writes an essay after showing what is sent', async ({ page }) => {
  const { calls, live } = await open(page, null)
  await page.getByRole('button', { name: 'Write essay' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('1 Codex call')
  await expect(dialog).toContainText('Later: not analyzed yet')
  await expect(dialog).toContainText('No video, stills or audio')
  await expect(dialog.getByRole('checkbox')).toHaveCount(0)
  expect(calls).toEqual(['POST /preview {}'])
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Codex is writing the essay')).toBeVisible()
  expect(calls.at(-1)).toBe('POST  {"digest":"abc","ai":"codex"}')
  live.essay = essay()
  live.job = { ...idle, done: 1, total: 1 }
  await expect(
    page.getByText('The knee shield decides everything.'),
  ).toBeVisible({ timeout: 8000 })
  await expect(page.getByText('from 3 parts')).toBeVisible()
})

test('reads cleanly and shows sources only when asked', async ({ page }) => {
  await open(page, essay())
  const play = page.getByRole('button', { name: 'Play Vol 1.mp4 at 4:22' })
  await expect(play).toHaveCount(0)
  await page.getByRole('button', { name: 'Show sources' }).click()
  await page.route('**/api/media/**', () => undefined)
  await play.click()
  await expect(page.getByTestId('essay').locator('video')).toHaveAttribute(
    'src',
    /#t=262$/,
  )
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await page.getByRole('button', { name: 'Hide sources' }).click()
  await expect(play).toHaveCount(0)
})

test('edits, and switches between versions', async ({ page }) => {
  const { calls, live } = await open(page, essay({ canRestore: true }))
  await page.getByRole('button', { name: 'Edit' }).click()
  const field = page.getByLabel('Essay text')
  await expect(field).toHaveValue(/^The knee shield decides everything\.\n\n/)
  await field.fill('My own words.')
  live.fail = true
  await page.getByRole('button', { name: 'Save essay' }).click()
  await expect(page.getByRole('alert')).toContainText('Not right now.')
  await expect(field).toHaveValue('My own words.')
  live.fail = false
  await page.getByRole('button', { name: 'Save essay' }).click()
  await expect(page.getByText('Edited by you')).toBeVisible()
  expect(calls.at(-1)).toBe('PUT  {"text":"My own words."}')
  live.essay = essay({ canRestore: true })
  await page.reload()
  await page
    .getByRole('button', { name: 'Switch to the other version' })
    .click()
  await expect.poll(() => calls.at(-1)).toBe('POST /restore')
})

test('stops, and explains a failure without losing the text', async ({
  page,
}) => {
  const { calls, live } = await open(page, essay(), {
    ...idle,
    active: true,
    total: 1,
  })
  await expect(page.getByRole('button', { name: 'Write again' })).toBeDisabled()
  await page.getByRole('button', { name: 'Stop writing' }).click()
  await expect.poll(() => calls.at(-1)).toBe('POST /cancel {}')
  live.job = { ...idle, total: 1, failed: 1, error: 'Codex timed out' }
  await expect(
    page.getByText('The essay could not be written: Codex timed out'),
  ).toBeVisible({ timeout: 8000 })
  await expect(
    page.getByText('The knee shield decides everything.'),
  ).toBeVisible()
})
