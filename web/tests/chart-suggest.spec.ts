import { test, expect, type Page } from '@playwright/test'

const video = '1'.repeat(64)
const suggested = () => ({
  boxes: [
    {
      id: 'b1',
      kind: 'position',
      label: 'Half Guard',
      techniqueId: null,
      guide: 'none',
      x: 0,
      y: 0,
      status: 'accepted',
      evidence: [],
    },
    {
      id: 'b2',
      kind: 'situation',
      label: 'High knee shield',
      techniqueId: null,
      guide: 'none',
      x: 280,
      y: 0,
      status: 'suggested',
      evidence: [
        {
          videoId: video,
          name: 'Course/Vol 1.mp4',
          startMs: 495000,
          endMs: 499000,
        },
        { techniqueId: 'g-a', name: 'Knee shield pass' },
      ],
    },
  ],
  arrows: [
    {
      id: 'a1',
      from: 'b1',
      to: 'b2',
      kind: 'leads-to',
      label: 'if',
      status: 'suggested',
      evidence: [],
    },
  ],
})
const idle = {
  active: false,
  done: 0,
  total: 0,
  failed: 0,
  canceled: 0,
  error: null,
}
const preview = {
  calls: 2,
  maxCalls: 20,
  words: 8123,
  parts: [
    {
      id: 'p1',
      title: 'Passing basics',
      name: 'Course/Vol 1.mp4',
      reason: null,
    },
    {
      id: 'p2',
      title: 'Private part',
      name: 'Course/Vol 2.mp4',
      reason: 'its video is set to local only',
    },
    {
      id: 'p3',
      title: 'Later part',
      name: 'Course/Vol 3.mp4',
      reason: 'not analyzed yet',
    },
  ],
  guides: [{ id: 'g-a', name: 'Knee shield pass', reason: null }],
  digest: 'abc',
}

async function open(page: Page, chart: object, state: object = idle) {
  const calls: string[] = []
  const live = { chart, state, refuse: false }
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({
      json: {
        id: 'ins-1',
        name: 'Camping Origins',
        instructor: '',
        summary: '',
        parts: [],
        guides: [],
      },
    }),
  )
  await page.route('**/api/runner-status', (r) =>
    r.fulfill({ json: { lastSeen: null } }),
  )
  await page.route('**/api/instructionals/ins-1/chart**', (r) => {
    const req = r.request()
    if (req.method() === 'GET') return r.fulfill({ json: live.chart })
    const path = new URL(req.url()).pathname.split('/chart')[1]
    calls.push(`${req.method()} ${path} ${req.postData() ?? ''}`.trim())
    return r.fulfill({ status: 204 })
  })
  await page.route('**/api/instructionals/ins-1/suggest**', (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.split('ins-1')[1]
    if (req.method() === 'GET') return r.fulfill({ json: live.state })
    calls.push(`${req.method()} ${path} ${req.postData() ?? ''}`.trim())
    if (path.endsWith('/preview')) return r.fulfill({ json: preview })
    if (path.endsWith('/cancel')) return r.fulfill({ status: 204 })
    if (live.refuse)
      return r.fulfill({
        status: 409,
        json: { detail: 'What would be sent has changed.' },
      })
    live.state = { ...idle, active: true, total: 2 }
    return r.fulfill({ status: 202, json: { calls: 2 } })
  })
  await page.goto('/?view=instructionals&instructional=ins-1#chart')
  await expect(
    page.getByRole('button', { name: 'Suggest links' }),
  ).toBeVisible()
  return { calls, live }
}
const fits = async (page: Page) =>
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)

test('shows what is sent and sends nothing until confirmed', async ({
  page,
}) => {
  const { calls, live } = await open(page, { boxes: [], arrows: [] })
  await page.getByRole('button', { name: 'Suggest links' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('2 Codex calls')
  await expect(dialog).toContainText('8,123 words')
  await expect(dialog).toContainText('No video, stills or audio')
  await expect(dialog).toContainText('Private part')
  await expect(dialog).toContainText('its video is set to local only')
  await expect(
    dialog.getByRole('link', { name: 'Analyze first' }),
  ).toHaveAttribute('href', /view=chapters.*folder=Course/)
  await fits(page)
  await dialog.getByRole('button', { name: 'Cancel' }).click()
  expect(calls).toEqual(['POST /suggest/preview {"includeOwn":false}'])

  await page.getByRole('button', { name: 'Suggest links' }).click()
  await dialog.getByLabel('Include techniques I wrote myself').check()
  await expect.poll(() => calls.at(-1)).toContain('"includeOwn":true')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect
    .poll(() => calls.at(-1))
    .toBe('POST /suggest {"includeOwn":true,"digest":"abc","ai":"codex"}')
  await expect(page.getByText('Codex is reading the text')).toBeVisible()
  await expect(
    page.getByRole('button', { name: 'Suggest links' }),
  ).toBeDisabled()

  // The answer arrives: the chart appears without reloading the page.
  live.chart = suggested()
  live.state = { ...idle, done: 2, total: 2 }
  await expect(page.getByTestId('box')).toHaveCount(2, { timeout: 8000 })
  await expect(page.getByText('2 suggestions to review')).toBeVisible()
})

test('a changed preview asks for another look', async ({ page }) => {
  const { live } = await open(page, { boxes: [], arrows: [] })
  live.refuse = true
  await page.getByRole('button', { name: 'Suggest links' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(dialog.getByRole('alert')).toContainText('has changed')
})

test('accept, reject and check a suggestion', async ({ page }) => {
  const { calls } = await open(page, suggested())
  const mine = page.getByTestId('box').nth(0)
  await expect(mine.getByRole('button', { name: 'Accept' })).toHaveCount(0)
  const box = page.getByTestId('box').nth(1)
  await expect(box).toContainText('Suggested')
  // Suggestions can be judged without opening them.
  await expect(box.getByRole('button', { name: 'Accept' })).toBeVisible()
  await expect(box.getByRole('button', { name: 'Edit' })).toBeHidden()
  await box.locator('summary').click()
  await expect(
    box.getByRole('link', { name: 'Knee shield pass' }),
  ).toHaveAttribute('href', /guide=g-a.*chart=ins-1/)
  await page.route('**/api/media/**', () => undefined)
  await box.getByRole('button', { name: 'Play Vol 1.mp4 at 8:15' }).click()
  await expect(box.locator('video')).toHaveAttribute('src', /#t=495$/)
  await fits(page)
  await box.getByRole('button', { name: 'Accept' }).click()
  await expect
    .poll(() => calls.at(-1))
    .toBe('PATCH /boxes/b2 {"status":"accepted"}')
  const arrow = page.getByTestId('arrow')
  await arrow.getByRole('button', { name: 'Reject' }).click()
  await expect.poll(() => calls.at(-1)).toBe('DELETE /arrows/a1')
})

test('accept or reject everything at once', async ({ page }) => {
  const { calls } = await open(page, suggested())
  await page.getByRole('button', { name: 'Accept all' }).click()
  await expect
    .poll(() => calls.at(-1))
    .toBe('POST /suggested {"action":"accept"}')
  await page.getByRole('button', { name: 'Reject all' }).click()
  await expect(page.getByText('will not be suggested again')).toBeVisible()
  expect(calls).toHaveLength(1)
  await page.getByRole('button', { name: 'Confirm reject' }).click()
  await expect
    .poll(() => calls.at(-1))
    .toBe('POST /suggested {"action":"reject"}')
})

test('shows progress, cancels and explains a failure', async ({ page }) => {
  const { calls, live } = await open(
    page,
    { boxes: [], arrows: [] },
    { ...idle, active: true, done: 1, total: 3 },
  )
  await expect(page.getByText('1 of 3 calls done')).toBeVisible()
  await page.getByRole('button', { name: 'Stop suggesting' }).click()
  await expect.poll(() => calls.at(-1)).toBe('POST /suggest/cancel {}')
  live.state = {
    ...idle,
    total: 1,
    failed: 1,
    error: 'Codex usage limit reached — retry later',
  }
  await expect(page.getByText('Codex usage limit reached')).toBeVisible({
    timeout: 8000,
  })
  await expect(
    page.getByRole('button', { name: 'Suggest links' }),
  ).toBeEnabled()
})

test('chart jobs are listed under Analyses', async ({ page }) => {
  await page.route('**/api/requests', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/analyses', (r) =>
    r.fulfill({
      json: [
        {
          id: 'j1',
          kind: 'chart',
          targetId: 'ins-1',
          name: 'Flow chart: Camping Origins',
          startMs: 0,
          endMs: 0,
          instructor: '',
          focus: '',
          mode: 'transcript-only',
          status: 'done',
          error: null,
          drafts: [],
          createdAt: '',
        },
      ],
    }),
  )
  await page.goto('/?view=analyses')
  const card = page.getByTestId('analysis')
  await expect(card).not.toContainText('0:00')
  await expect(
    card.getByRole('link', { name: 'Open flow chart' }),
  ).toHaveAttribute('href', /view=instructionals&instructional=ins-1#chart$/)
})

// Needs the whole application: worker, runner and the stand-in Codex.
test('end to end: from an analyzed part to reviewed suggestions', async ({
  page,
  baseURL,
}) => {
  test.setTimeout(120000)
  const headers = { origin: baseURL! }
  const api = page.request
  const videos = await (await api.get('/api/videos')).json()
  const { id: videoId } = videos.find(
    (v: { name: string }) => v.name === 'Course/Intro.mp4',
  )
  await api.post('/api/indexing', { headers, data: { ids: [videoId] } })
  await expect
    .poll(
      async () =>
        (await (await api.get('/api/indexing')).json()).find(
          (i: { id: string }) => i.id === videoId,
        )?.revision,
      { timeout: 30000 },
    )
    .toBeGreaterThan(0)
  const range = { videoId, startMs: 0, endMs: 12000 }
  const job = await (
    await api.post('/api/analyses', {
      headers,
      data: { ...range, mode: 'transcript-only' },
    })
  ).json()
  await expect
    .poll(
      async () =>
        (await (await api.get('/api/analyses/' + job.id)).json()).status,
      { timeout: 60000 },
    )
    .toBe('done')
  const made = await (
    await api.post('/api/instructionals', {
      headers,
      data: { name: 'End to end', parts: [{ ...range, title: 'All of it' }] },
    })
  ).json()
  await page.goto('/?view=instructionals&instructional=' + made.id + '#chart')
  await page.getByRole('button', { name: 'Suggest links' }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('1 Codex call')
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('5 suggestions to review')).toBeVisible({
    timeout: 40000,
  })
  await expect(page.getByTestId('box').nth(2)).toContainText('Knee Cut Pass')
  await page.getByRole('button', { name: 'Accept all' }).click()
  await expect(page.getByText('to review')).toHaveCount(0)
  await page.reload()
  await expect(page.getByTestId('arrow')).toHaveCount(2)
  await expect(page.getByTestId('outline')).not.toContainText('Suggested')
  // The same answer again adds nothing.
  await page.getByRole('button', { name: 'Suggest links' }).click()
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('No new suggestions')).toBeVisible({
    timeout: 40000,
  })
  await expect(page.getByTestId('box')).toHaveCount(3)

  // The same parts can also be read as a short text.
  await page.locator('summary', { hasText: 'Essay' }).click()
  await page.getByRole('button', { name: 'Write essay' }).click()
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  const essay = page.getByTestId('essay')
  await expect(essay).toContainText('begins with the underhook', {
    timeout: 40000,
  })
  await expect(essay).toContainText('the knee slide across')
  // And asked about.
  await page.locator('summary', { hasText: 'Questions' }).click()
  await page
    .getByLabel('Ask about this instructional')
    .fill('How does it begin?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  const answer = page.getByTestId('question')
  await expect(answer).toContainText('begins with the underhook', {
    timeout: 40000,
  })
  await expect(
    answer.getByRole('button', { name: 'Play Intro.mp4 at 0:00' }),
  ).toBeVisible()
})
