import { test, expect, type Page } from '@playwright/test'

type Item = Record<string, unknown> & { id: string }
const answered = (id: string, question: string, extra: object = {}): Item => ({
  id,
  question,
  status: 'done',
  error: null,
  answered: true,
  paragraphs: [
    {
      text: 'Step over the shield.',
      evidence: [
        {
          videoId: '1'.repeat(64),
          name: 'Course/Vol 1.mp4',
          startMs: 262000,
          endMs: 265000,
        },
      ],
    },
  ],
  ...extra,
})

async function open(page: Page, items: Item[] = []) {
  const calls: string[] = []
  const live = { items, digest: 'one' }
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
  await page.route('**/api/instructionals/ins-1/questions**', (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split('/questions')[1]
    if (req.method() === 'GET') return r.fulfill({ json: live.items })
    calls.push(`${req.method()} ${path} ${req.postData() ?? ''}`.trim())
    if (path === '/preview')
      return r.fulfill({
        json: {
          calls: 1,
          maxCalls: 1,
          words: 2674,
          digest: live.digest,
          parts: [{ id: 'p', title: 'All', name: 'a.mp4', reason: null }],
          guides: [],
        },
      })
    if (req.method() === 'DELETE') {
      live.items = live.items.filter((q) => '/' + q.id !== path)
      return r.fulfill({ status: 204 })
    }
    const body = req.postDataJSON()
    if (body.digest !== live.digest)
      return r.fulfill({
        status: 409,
        json: { detail: 'What would be sent has changed.' },
      })
    const made = answered(`q${calls.length}`, body.question, {
      status: 'active',
      answered: null,
      paragraphs: [],
    })
    live.items = [made, ...live.items]
    return r.fulfill({ status: 202, json: { id: made.id } })
  })
  await page.goto('/?view=instructionals&instructional=ins-1#question')
  await expect(page.getByTestId('questions')).toBeVisible()
  return { calls, live }
}
const field = (page: Page) => page.getByLabel('Ask about this instructional')

test('confirms the first question only, and again after a change', async ({
  page,
}) => {
  const { calls, live } = await open(page)
  await expect(page.getByRole('button', { name: 'Ask' })).toBeDisabled()
  await field(page).fill('What about a high shield?')
  await field(page).press('Enter')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('and your question')
  await expect(dialog).toContainText('No video, stills or audio')
  expect(calls).toEqual(['POST /preview {}'])
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Codex is looking for the answer')).toBeVisible()
  expect(calls.at(-1)).toBe(
    'POST  {"question":"What about a high shield?","digest":"one","ai":"codex"}',
  )
  await expect(field(page)).toHaveValue('')
  live.items = [answered('q2', 'What about a high shield?')]
  await expect(page.getByText('Step over the shield.')).toBeVisible({
    timeout: 8000,
  })
  // The next one goes straight through.
  await field(page).fill('And a low one?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByTestId('question')).toHaveCount(2)
  await expect(dialog).toHaveCount(0)
  // New material must be looked at first; the question is not lost.
  live.digest = 'two'
  await field(page).fill('Third?')
  await field(page).press('Enter')
  await expect(dialog).toBeVisible()
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect.poll(() => calls.at(-1)).toContain('"digest":"two"')
  await expect(page.getByTestId('question')).toHaveCount(3)
})

test('answers link straight to the video moments', async ({ page }) => {
  await open(page, [answered('q1', '压力过腿系统'.repeat(20))])
  await page.route('**/api/media/**', () => undefined)
  await page.getByRole('button', { name: 'Play Vol 1.mp4 at 4:22' }).click()
  await expect(page.locator('video')).toHaveAttribute('src', /#t=262$/)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('says when something is not covered or failed, and deletes', async ({
  page,
}) => {
  const { calls } = await open(page, [
    answered('q1', 'Leg locks?', { answered: false, paragraphs: [] }),
    answered('q2', 'Takedowns?', { answered: false }),
    answered('q3', 'Broken?', {
      status: 'failed',
      answered: null,
      error: 'Codex timed out',
      paragraphs: [],
    }),
  ])
  await expect(page.getByTestId('question')).toHaveCount(3)
  const [none, near, failed] = await page.getByTestId('question').all()
  await expect(none).toContainText('This instructional does not answer that.')
  await expect(none).not.toContainText('closest')
  await expect(near).toContainText('The closest it comes:')
  await expect(failed).toContainText('No answer: Codex timed out')
  await none.getByRole('button', { name: 'Delete' }).click()
  expect(calls).toEqual([])
  await none.getByRole('button', { name: 'Delete question' }).click()
  await expect(page.getByTestId('question')).toHaveCount(2)
  expect(calls).toEqual(['DELETE /q1'])
})
