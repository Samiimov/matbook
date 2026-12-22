import { test, expect, type Page } from '@playwright/test'

const names = ['Camping Origins/Vol 2.mp4', 'Camping Origins/Vol 10.mp4']
const videos = names.map((name, i) => ({
  id: String(i + 1).repeat(64),
  name,
  folder: 'Camping Origins',
  mode: 'transcript-only',
  modeFrom: null,
  status: null,
}))
const entries = videos.map((v) => ({
  id: v.id,
  name: v.name,
  status: 'completed',
  stage: '',
  error: null,
  durationMs: 90000,
  revision: 1,
  edited: false,
  review: false,
  profile: null,
  candidates: [],
  chapters: [
    { title: 'Opening', startMs: 0, origin: 'Owner' },
    { title: 'Pressure pass', startMs: 30000, origin: 'Owner' },
    { title: 'Finish', startMs: 60000, origin: 'Owner' },
  ],
}))

async function chapters(page: Page, existing: object[] = []) {
  await page.route('**/api/indexing', (r) => r.fulfill({ json: entries }))
  await page.route('**/api/videos', (r) => r.fulfill({ json: videos }))
  await page.route('**/api/chapter-analyses', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/instructionals', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: existing })
    return r.fulfill({ status: 201, json: { id: 'new-id' } })
  })
  await page.goto('/?view=chapters')
  await page.getByRole('button', { name: 'Expand all' }).click()
}
const pick = (page: Page, title: string, index: number) =>
  page
    .getByRole('checkbox', { name: `Add ${title} to instructional` })
    .nth(index)

test('create an instructional from chapters of two videos', async ({
  page,
}) => {
  await chapters(page, [
    { id: 'old', name: 'Earlier', instructor: '', parts: 1, guides: 0 },
  ])
  const create = page.getByRole('button', { name: 'Create instructional' })
  await expect(page.getByText('0 chapters selected')).toBeVisible()
  await expect(create).toBeDisabled()
  // Cards follow the API order (Vol 2, then Vol 10); parts sort by video name, naturally.
  await pick(page, 'Finish', 0).check()
  await pick(page, 'Opening', 0).check()
  await pick(page, 'Pressure pass', 1).check()
  await expect(page.getByText('3 chapters selected')).toBeVisible()
  await create.click()
  const dialog = page.getByRole('dialog')
  await expect(dialog).toContainText('0:00 – 0:30')
  await expect(dialog).toContainText('1:00 – 1:30')
  await expect(dialog.getByLabel('Name')).toHaveValue('Camping Origins')
  await expect(dialog.getByLabel('Add to existing')).toContainText('Earlier')
  await dialog.getByLabel('Name').fill('Camping summary')
  await dialog.getByLabel('Instructor').fill('Roger')
  const sent = page.waitForRequest(
    (r) => r.url().endsWith('/api/instructionals') && r.method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Create' }).click()
  const body = (await sent).postDataJSON()
  expect(body.name).toBe('Camping summary')
  expect(body.instructor).toBe('Roger')
  expect(
    body.parts.map((p: { videoId: string; startMs: number; endMs: number }) => [
      p.videoId[0],
      p.startMs,
      p.endMs,
    ]),
  ).toEqual([
    ['1', 0, 30000],
    ['1', 60000, 90000],
    ['2', 30000, 60000],
  ])
  await expect(page).toHaveURL(/view=instructionals&instructional=new-id/)
})

test('add chapters to an existing instructional and clear the selection', async ({
  page,
}) => {
  await chapters(page, [
    { id: 'old', name: 'Earlier', instructor: '', parts: 1, guides: 0 },
  ])
  await pick(page, 'Opening', 0).check()
  await page.getByRole('button', { name: 'Create instructional' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Add to existing').selectOption('old')
  await expect(dialog.getByLabel('Name')).toBeDisabled()
  const sent = page.waitForRequest((r) =>
    r.url().includes('/instructionals/old/parts'),
  )
  await page.route('**/api/instructionals/old/parts', (r) =>
    r.fulfill({ json: { id: 'old' } }),
  )
  await dialog.getByRole('button', { name: 'Add' }).click()
  expect((await sent).postDataJSON().parts).toHaveLength(1)
})

test('selection can be cleared and fits a phone', async ({ page }) => {
  await chapters(page)
  await pick(page, 'Opening', 0).check()
  await page.getByRole('button', { name: 'Clear all' }).click()
  await expect(page.getByText('0 chapters selected')).toBeVisible()
  await expect(pick(page, 'Opening', 0)).not.toBeChecked()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

const unfold = (page: Page, name: string) =>
  page.locator('summary', { hasText: name }).click()
const part = (n: number, extra: object = {}) => ({
  id: `part-${n}`,
  videoId: String(n).repeat(64),
  name: `Camping Origins/Vol ${n}.mp4`,
  title: `Part ${n}`,
  startMs: 30000 * n,
  endMs: 30000 * n + 60000,
  position: n,
  available: true,
  analysis: 'none',
  ...extra,
})
const guide = (id: string, name: string, extra: object = {}) => ({
  id,
  name,
  position: 'Half Guard',
  role: 'top',
  status: 'ai-generated',
  partId: 'part-1',
  partTitle: 'Part 1',
  origin: 'auto',
  startMs: 1000,
  ...extra,
})
const detail = () => ({
  id: 'ins-1',
  name: 'Camping Origins',
  instructor: 'Roger',
  summary: 'The pressure system',
  parts: [
    part(1, { analysis: 'done' }),
    part(2, { analysis: 'active' }),
    part(3, { available: false }),
  ],
  guides: [
    guide('g-a', 'Knee shield pass'),
    guide('g-b', 'Over-one-leg entry'),
  ],
})

test('instructionals list opens a detail', async ({ page }) => {
  await page.route('**/api/instructionals', (r) =>
    r.fulfill({
      json: [
        {
          id: 'ins-1',
          name: 'Camping Origins',
          instructor: 'Roger',
          parts: 3,
          guides: 2,
        },
      ],
    }),
  )
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.goto('/?view=instructionals')
  const card = page.getByRole('article').filter({ hasText: 'Camping Origins' })
  await expect(card).toContainText('Roger')
  await expect(card).toContainText('3 parts')
  await expect(card).toContainText('2 techniques')
  await card.getByRole('link', { name: 'Camping Origins' }).click()
  await expect(
    page.getByRole('heading', { name: 'Camping Origins' }),
  ).toBeVisible()
})

test('detail shows parts, plays at the start and lists guides in order', async ({
  page,
}) => {
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.route('**/api/media/**', () => undefined) // never answers
  const pixel = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==',
    'base64',
  )
  await page.route('**/api/indexing/1111*/image/30000', (r) =>
    r.fulfill({ contentType: 'image/png', body: pixel }),
  )
  await page.goto('/?view=instructionals&instructional=ins-1')
  await unfold(page, 'Parts (3)')
  await unfold(page, 'Techniques (2)')
  const parts = page.getByTestId('part')
  await expect(parts).toHaveCount(3)
  await expect(parts.nth(0)).toContainText('Part 1')
  await expect(parts.nth(0)).toContainText('0:30 – 1:30')
  await expect(parts.nth(0)).toContainText('Analyzed')
  await expect(parts.nth(1)).toContainText('Analyzing')
  await expect(parts.nth(2)).toContainText('Unavailable')
  await expect(parts.nth(2).getByRole('button', { name: 'Play' })).toHaveCount(
    0,
  )
  await expect(parts.nth(0).locator('img')).toHaveAttribute(
    'src',
    `/api/indexing/${'1'.repeat(64)}/image/30000`,
  )
  await expect(parts.nth(1).locator('img')).toHaveCount(0) // a missing picture is hidden
  await parts.nth(0).getByRole('button', { name: 'Play' }).click()
  await expect(parts.nth(0).locator('video')).toHaveAttribute('src', /#t=30$/)
  const guides = page.getByTestId('guide')
  await expect(guides).toHaveText([/Knee shield pass/, /Over-one-leg entry/])
  await expect(
    guides.nth(0).getByRole('link', { name: 'Knee shield pass' }),
  ).toHaveAttribute('href', /guide=g-a/)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('edit details, remove a part, detach a guide and delete', async ({
  page,
}) => {
  const calls: string[] = []
  await page.route('**/api/instructionals/ins-1**', (r) => {
    const req = r.request()
    if (req.method() !== 'GET')
      calls.push(
        `${req.method()} ${new URL(req.url()).pathname} ${req.postData() ?? ''}`.trim(),
      )
    if (req.method() === 'DELETE' && req.url().endsWith('ins-1'))
      return r.fulfill({ status: 204 })
    return r.fulfill({ json: detail() })
  })
  await page.route('**/api/instructionals', (r) => r.fulfill({ json: [] }))
  await page.goto('/?view=instructionals&instructional=ins-1')
  await unfold(page, 'Parts (3)')
  await unfold(page, 'Techniques (2)')
  await page.getByLabel('Name').fill('New name')
  await page.getByLabel('Summary').fill('Short')
  await page.getByRole('button', { name: 'Save details' }).click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toBe(
    'PATCH /api/instructionals/ins-1 {"name":"New name","instructor":"Roger","summary":"Short"}',
  )
  await page
    .getByTestId('part')
    .nth(0)
    .getByRole('button', { name: 'Remove part' })
    .click()
  await page
    .getByTestId('guide')
    .nth(1)
    .getByRole('button', { name: 'Detach' })
    .click()
  await expect.poll(() => calls.length).toBe(3)
  expect(calls[1]).toBe('DELETE /api/instructionals/ins-1/parts/part-1')
  expect(calls[2]).toBe('DELETE /api/instructionals/ins-1/guides/g-b')
  await page.getByRole('button', { name: 'Delete instructional' }).click()
  await expect(page.getByText(/techniques and videos are kept/i)).toBeVisible()
  await page.getByRole('button', { name: 'Keep' }).click()
  expect(calls).toHaveLength(3)
  await page.getByRole('button', { name: 'Delete instructional' }).click()
  await page.getByRole('button', { name: 'Confirm delete' }).click()
  await expect(page).toHaveURL(/view=instructionals$/)
  expect(calls[3]).toBe('DELETE /api/instructionals/ins-1')
})

test('attach a guide by searching and show empty and error states', async ({
  page,
}) => {
  const put: string[] = []
  await page.route('**/api/instructionals/ins-1/guides/g-new', (r) => {
    put.push(r.request().method())
    return r.fulfill({ json: detail() })
  })
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: { ...detail(), guides: [] } }),
  )
  await page.route('**/api/techniques?**', (r) =>
    r.fulfill({
      json: [
        {
          id: 'g-new',
          name: 'Backstep',
          position: 'Half Guard',
          role: 'top',
          status: 'verified',
          tags: [],
        },
      ],
    }),
  )
  await page.goto('/?view=instructionals&instructional=ins-1')
  await unfold(page, 'Techniques (0)')
  await expect(page.getByText('No techniques attached yet')).toBeVisible()
  await page.getByLabel('Find a technique to attach').fill('back')
  await page.getByRole('button', { name: 'Attach Backstep' }).click()
  await expect.poll(() => put).toEqual(['PUT'])
  await page.route('**/api/instructionals/missing', (r) =>
    r.fulfill({ status: 404, json: {} }),
  )
  await page.goto('/?view=instructionals&instructional=missing')
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
  await page.getByRole('link', { name: 'All instructionals' }).click()
  await expect(page).toHaveURL(/view=instructionals$/)
})

const technique = {
  id: 'g-a',
  name: 'Knee shield pass',
  position: 'Half Guard',
  role: 'top',
  tags: [],
  status: 'verified',
  tested: false,
  revision: 1,
  steps: [{ cue: 'Win the underhook', detail: '', citations: [] }],
  sources: [],
}

test('a guide says which instructionals it comes from', async ({ page }) => {
  await page.route('**/api/techniques/g-a', (r) =>
    r.fulfill({ json: technique }),
  )
  await page.route('**/api/instructionals/by-guide/g-a', (r) =>
    r.fulfill({
      json: [
        { id: 'ins-1', name: 'Camping Origins' },
        { id: 'ins-2', name: 'Pressure passing' },
      ],
    }),
  )
  await page.goto('/?guide=g-a')
  const from = page.getByTestId('from')
  await expect(from).toContainText('From:')
  await expect(from.getByRole('link')).toHaveText([
    'Camping Origins',
    'Pressure passing',
  ])
  await expect(from.getByRole('link').first()).toHaveAttribute(
    'href',
    /view=instructionals&instructional=ins-1/,
  )
})

for (const [label, answer] of [
  ['no instructionals', { json: [] }],
  ['a failed lookup', { status: 500, json: {} }],
] as const)
  test(`a guide shows no "From" line for ${label}`, async ({ page }) => {
    await page.route('**/api/techniques/g-a', (r) =>
      r.fulfill({ json: technique }),
    )
    await page.route('**/api/instructionals/by-guide/g-a', (r) =>
      r.fulfill(answer),
    )
    await page.goto('/?guide=g-a')
    await expect(
      page.getByRole('heading', { name: 'Knee shield pass' }),
    ).toBeVisible()
    await expect(page.getByTestId('from')).toHaveCount(0)
  })

test('rename a part', async ({ page }) => {
  const calls: string[] = []
  await page.route('**/api/instructionals/ins-1/parts/part-1', (r) => {
    calls.push(`${r.request().method()} ${r.request().postData()}`)
    return r.fulfill({ json: detail() })
  })
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.goto('/?view=instructionals&instructional=ins-1')
  await unfold(page, 'Parts (3)')
  const first = page.getByTestId('part').first()
  await first.getByRole('button', { name: 'Rename' }).click()
  const field = first.getByLabel('Part title')
  await expect(field).toHaveValue('Part 1')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await field.fill('Pressure passing')
  await first.getByRole('button', { name: 'Cancel' }).click()
  expect(calls).toEqual([])
  await expect(first.getByLabel('Part title')).toHaveCount(0)
  await first.getByRole('button', { name: 'Rename' }).click()
  await first.getByLabel('Part title').fill('  Pressure passing  ')
  await first.getByRole('button', { name: 'Save title' }).click()
  await expect.poll(() => calls).toEqual(['PATCH {"title":"Pressure passing"}'])
  await first.getByRole('button', { name: 'Rename' }).click()
  await first.getByLabel('Part title').fill('   ')
  await expect(first.getByRole('button', { name: 'Save title' })).toBeDisabled()
})

test('the instructional checkbox stays in the same place on every chapter', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1000, height: 900 })
  await chapters(page)
  await page.unroute('**/api/chapter-analyses')
  await page.route('**/api/chapter-analyses', (r) =>
    r.fulfill({
      json: [
        {
          videoId: videos[0].id,
          startMs: 30000,
          endMs: 60000,
          status: 'done',
          drafts: [{ id: 'g-a', name: 'Pressure Passing Entry' }],
        },
      ],
    }),
  )
  await page.reload()
  await expect(
    page.getByRole('link', { name: 'Pressure Passing Entry' }),
  ).toBeVisible()
  const left = async (title: string) =>
    (await pick(page, title, 0).boundingBox())!.x
  expect(await left('Pressure pass')).toBe(await left('Opening'))
  expect(await left('Finish')).toBe(await left('Opening'))
})

test('analyzed techniques are listed below the actions as visible links', async ({
  page,
}) => {
  await chapters(page)
  await page.route('**/api/chapter-analyses', (r) =>
    r.fulfill({
      json: [
        {
          videoId: videos[0].id,
          startMs: 30000,
          endMs: 60000,
          status: 'done',
          drafts: [
            { id: 'g-a', name: 'Pressure Passing Entry' },
            { id: 'g-b', name: '压力过腿系统'.repeat(12) },
          ],
        },
      ],
    }),
  )
  await page.reload()
  const list = page.getByRole('list', { name: 'Techniques in Pressure pass' })
  await expect(list.getByRole('listitem')).toHaveCount(2)
  const link = list.getByRole('link', { name: 'Pressure Passing Entry' })
  await expect(link).toHaveAttribute('href', /guide=g-a/)
  await expect(link).toHaveCSS('text-decoration-line', 'underline')
  const again = (await page
    .getByRole('button', { name: 'Analyze again' })
    .boundingBox())!
  const done = (await page
    .getByRole('link', { name: 'Done', exact: true })
    .boundingBox())!
  const first = (await link.boundingBox())!
  const second = (await list.getByRole('link').nth(1).boundingBox())!
  expect(first.y).toBeGreaterThanOrEqual(again.y + again.height)
  expect(first.y).toBeGreaterThanOrEqual(done.y + done.height)
  expect(second.y).toBeGreaterThanOrEqual(first.y + first.height)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('sections are folded and remember what was opened', async ({ page }) => {
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.route('**/api/instructionals/ins-1/chart', (r) =>
    r.fulfill({ json: { boxes: [], arrows: [] } }),
  )
  const address = '/?view=instructionals&instructional=ins-1'
  await page.goto(address)
  for (const name of ['Parts (3)', 'Techniques (2)', 'Flow chart'])
    await expect(page.getByRole('heading', { name })).toBeVisible()
  await expect(page.getByTestId('part')).toHaveCount(0)
  await expect(page.getByTestId('guide')).toHaveCount(0)
  await expect(page.getByText('No boxes yet')).toHaveCount(0)
  await page.locator('summary', { hasText: 'Techniques (2)' }).press('Enter')
  await expect(page.getByTestId('guide')).toHaveCount(2)
  // Lists inside a section fold without closing the section or being remembered as one.
  await unfold(page, 'Flow chart')
  await unfold(page, 'Connect two boxes')
  await unfold(page, 'Connect two boxes')
  await page.reload()
  await expect(page.getByTestId('guide')).toHaveCount(2)
  await expect(page.getByText('No boxes yet')).toBeVisible()
  await expect(page.getByTestId('part')).toHaveCount(0)
  await unfold(page, 'Techniques (2)')
  await unfold(page, 'Flow chart')
  await page.reload()
  await expect(
    page.getByRole('heading', { name: 'Techniques (2)' }),
  ).toBeVisible()
  await expect(page.getByTestId('guide')).toHaveCount(0)
  // A link to the chart opens it.
  await page.goto(address + '#chart')
  await expect(page.getByText('No boxes yet')).toBeVisible()
})
