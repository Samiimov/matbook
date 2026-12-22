import { test, expect, type Page } from '@playwright/test'

type Box = {
  id: string
  kind: string
  label: string
  techniqueId: string | null
  guide: 'none' | 'linked' | 'removed'
  x: number
  y: number
  status: string
  evidence: unknown[]
}
type Arrow = {
  id: string
  from: string
  to: string
  kind: string
  label: string
  status: string
  evidence: unknown[]
}

const guides = [
  { id: 'g-a', name: 'Knee shield pass' },
  { id: 'g-b', name: 'Over-one-leg entry' },
]
const detail = () => ({
  id: 'ins-1',
  name: 'Camping Origins',
  instructor: '',
  summary: '',
  parts: [
    {
      id: 'part-1',
      videoId: '1'.repeat(64),
      name: 'Camping Origins/Vol 1.mp4',
      title: 'Part 1',
      startMs: 0,
      endMs: 60000,
      position: 0,
      available: true,
      analysis: 'none',
    },
  ],
  guides: guides.map((g) => ({
    ...g,
    position: 'Half Guard',
    role: 'top',
    status: 'verified',
    partId: 'part-1',
    partTitle: 'Part 1',
    origin: 'auto',
    startMs: 0,
  })),
})
const box = (id: string, label: string, extra: Partial<Box> = {}): Box => ({
  id,
  kind: 'position',
  label,
  techniqueId: null,
  guide: 'none',
  x: 0,
  y: 0,
  status: 'accepted',
  evidence: [],
  ...extra,
})

/** A small stand-in for the chart API that keeps state and records every write. */
async function fakeChart(
  page: Page,
  boxes: Box[] = [],
  arrows: Arrow[] = [],
  fail = false,
) {
  const calls: string[] = []
  let next = 100
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.route('**/api/instructionals/ins-1/chart**', async (r) => {
    const req = r.request()
    const path = new URL(req.url()).pathname.replace(
      '/api/instructionals/ins-1/chart',
      '',
    )
    const body = req.postData() ? JSON.parse(req.postData()!) : undefined
    if (req.method() === 'GET') return r.fulfill({ json: { boxes, arrows } })
    calls.push(`${req.method()} ${path} ${JSON.stringify(body ?? null)}`)
    if (fail)
      return r.fulfill({ status: 409, json: { detail: 'Nope, try later.' } })
    const [, kind, id] = path.split('/')
    if (req.method() === 'POST' && kind === 'boxes') {
      const made = box(`b${next++}`, body.label, {
        kind: body.kind,
        techniqueId: body.techniqueId ?? null,
        guide: body.techniqueId ? 'linked' : 'none',
      })
      boxes.push(made)
      return r.fulfill({ status: 201, json: made })
    }
    if (req.method() === 'POST' && kind === 'arrows') {
      const made: Arrow = {
        id: `a${next++}`,
        from: body.from,
        to: body.to,
        kind: body.kind,
        label: body.label ?? '',
        status: 'accepted',
        evidence: [],
      }
      arrows.push(made)
      return r.fulfill({ status: 201, json: made })
    }
    if (req.method() === 'PATCH') {
      const list = (kind === 'boxes' ? boxes : arrows) as { id: string }[]
      Object.assign(
        list.find((x) => x.id === id)!,
        body,
      )
      return r.fulfill({ json: list.find((x) => x.id === id) })
    }
    if (req.method() === 'DELETE') {
      if (kind === 'boxes') {
        const gone = boxes.findIndex((x) => x.id === id)
        boxes.splice(gone, 1)
        for (let i = arrows.length - 1; i >= 0; i--)
          if (arrows[i].from === id || arrows[i].to === id) arrows.splice(i, 1)
      } else
        arrows.splice(
          arrows.findIndex((x) => x.id === id),
          1,
        )
      return r.fulfill({ status: 204 })
    }
    return r.fulfill({ status: 204 })
  })
  await page.goto('/?view=instructionals&instructional=ins-1#chart')
  await expect(page.getByRole('heading', { name: 'Flow chart' })).toBeVisible()
  return calls
}
const outline = (page: Page) => page.getByTestId('outline')
const openForm = (page: Page, name: string) =>
  page.locator('summary', { hasText: name }).click()
/** Open Boxes and Arrows, and every line in them. */
const unfold = async (page: Page) => {
  await page.getByTestId('box').first().waitFor({ state: 'attached' })
  for (const summary of await outline(page).locator('summary').all())
    await summary.click()
}

test('build a chart by hand', async ({ page }) => {
  const calls = await fakeChart(page)
  await expect(page.getByText('No boxes yet')).toBeVisible()
  const add = async (kind: string, label: string, guide?: string) => {
    await page.getByLabel('Box kind').selectOption({ label: kind })
    await page.getByLabel('Box label').fill(label)
    if (guide)
      await page.getByLabel('Link a technique').selectOption({ label: guide })
    await page.getByRole('button', { name: 'Add box' }).click()
    await expect(outline(page)).toContainText(label)
  }
  await add('Position', 'Half Guard')
  await add('Situation', 'High knee shield')
  await add('Situation', 'Low knee shield')
  await add('Technique', 'Knee shield pass', 'Knee shield pass')
  expect(calls[0]).toBe('POST /boxes {"kind":"position","label":"Half Guard"}')
  expect(calls[3]).toBe(
    'POST /boxes {"kind":"technique","label":"Knee shield pass","techniqueId":"g-a"}',
  )
  await expect(page.getByTestId('box').nth(3)).toContainText('Technique')
  await openForm(page, 'Connect two boxes')
  await page.getByLabel('From').selectOption({ label: 'Half Guard' })
  await page
    .getByLabel('To', { exact: true })
    .selectOption({ label: 'High knee shield' })
  await page.getByLabel('Arrow kind').selectOption({ label: 'Leads to' })
  await page.getByLabel('Arrow label').fill('if')
  await page.getByRole('button', { name: 'Connect' }).click()
  const arrow = page.getByTestId('arrow').first()
  await expect(arrow).toContainText('Half Guard → High knee shield Leads to')
  await expect(arrow).toContainText('if')
  expect(calls[4]).toMatch(
    /^POST \/arrows \{"from":"b100","to":"b101","kind":"leads-to","label":"if"\}$/,
  )
})

test('edit and delete from the outline', async ({ page }) => {
  const a = box('b1', 'Half Guard')
  const b = box('b2', 'High knee shield', { kind: 'situation' })
  const calls = await fakeChart(
    page,
    [a, b],
    [
      {
        id: 'a1',
        from: 'b1',
        to: 'b2',
        kind: 'leads-to',
        label: '',
        status: 'accepted',
        evidence: [],
      },
    ],
  )
  await unfold(page)
  const first = page.getByTestId('box').first()
  await first.getByRole('button', { name: 'Edit' }).click()
  await first
    .getByLabel('Label', { exact: true })
    .fill('Knee shield half guard')
  await first
    .getByLabel('Kind', { exact: true })
    .selectOption({ label: 'Situation' })
  await first.getByRole('button', { name: 'Save' }).click()
  await expect(first).toContainText('Knee shield half guard')
  expect(calls[0]).toBe(
    'PATCH /boxes/b1 {"label":"Knee shield half guard","kind":"situation"}',
  )
  const line = page.getByTestId('arrow').first()
  await line.getByRole('button', { name: 'Edit' }).click()
  await line.getByLabel('Label', { exact: true }).fill('when')
  await line
    .getByLabel('Kind', { exact: true })
    .selectOption({ label: 'Counter' })
  await line.getByRole('button', { name: 'Save' }).click()
  expect(calls[1]).toBe('PATCH /arrows/a1 {"label":"when","kind":"counter"}')
  await line.getByRole('button', { name: 'Delete' }).click()
  await line.getByRole('button', { name: 'Keep' }).click()
  expect(calls).toHaveLength(2)
  await line.getByRole('button', { name: 'Delete' }).click()
  await line.getByRole('button', { name: 'Delete arrow' }).click()
  await expect(page.getByTestId('arrow')).toHaveCount(0)
  await page
    .getByTestId('box')
    .nth(1)
    .getByRole('button', { name: 'Delete' })
    .click()
  await page.getByRole('button', { name: 'Delete box' }).click()
  await expect(page.getByTestId('box')).toHaveCount(1)
  expect(calls.slice(2)).toEqual([
    'DELETE /arrows/a1 null',
    'DELETE /boxes/b2 null',
  ])
})

test('guide links and removed guides', async ({ page }) => {
  await fakeChart(page, [
    box('b1', 'Knee shield pass', {
      kind: 'technique',
      techniqueId: 'g-a',
      guide: 'linked',
    }),
    box('b2', 'Old technique', {
      kind: 'technique',
      techniqueId: 'g-gone',
      guide: 'removed',
    }),
  ])
  await expect(page.getByTestId('box')).toHaveCount(2)
  await unfold(page)
  const [linked, removed] = await page.getByTestId('box').all()
  await expect(
    linked.getByRole('link', { name: 'Open technique' }),
  ).toHaveAttribute('href', '/?guide=g-a&chart=ins-1')
  await expect(removed).toContainText('Technique removed')
  await expect(removed).toContainText('Old technique')
  await expect(
    removed.getByRole('link', { name: 'Open technique' }),
  ).toHaveCount(0)
})

test('everything works from the keyboard', async ({ page }) => {
  const calls = await fakeChart(page, [
    box('b1', 'Half Guard'),
    box('b2', 'Pass', { kind: 'technique' }),
  ])
  await page.locator('summary', { hasText: 'Add a box' }).press('Enter')
  await page.getByLabel('Box label').focus()
  await page.keyboard.type('Closed Guard')
  await page.keyboard.press('Enter') // submits the form
  await expect(outline(page)).toContainText('Closed Guard')
  expect(calls[0]).toBe(
    'POST /boxes {"kind":"position","label":"Closed Guard"}',
  )
  await page.locator('summary', { hasText: 'Connect two boxes' }).press('Enter')
  await page.getByLabel('Arrow label').focus()
  await page.keyboard.type('then')
  await page.keyboard.press('Enter')
  await expect.poll(() => calls.length).toBe(2)
  expect(calls[1]).toMatch(/^POST \/arrows .*"label":"then"/)
})

test('a failed write shows the reason and keeps what was typed', async ({
  page,
}) => {
  await fakeChart(page, [box('b1', 'Half Guard')], [], true)
  await openForm(page, 'Add a box')
  await page.getByLabel('Box label').fill('Closed Guard')
  await page.getByRole('button', { name: 'Add box' }).click()
  await expect(page.getByRole('alert')).toContainText('Nope, try later.')
  await expect(page.getByLabel('Box label')).toHaveValue('Closed Guard')
})

test('long labels fit a phone', async ({ page }) => {
  const chinese = '压力过腿系统'.repeat(25)
  const english =
    'Opponent frames with the far arm while recovering the knee shield '.repeat(
      2,
    )
  await fakeChart(
    page,
    [box('b1', chinese), box('b2', english, { kind: 'situation' })],
    [
      {
        id: 'a1',
        from: 'b1',
        to: 'b2',
        kind: 'counter',
        label: english,
        status: 'accepted',
        evidence: [],
      },
    ],
  )
  await expect(page.getByTestId('box')).toHaveCount(2)
  await unfold(page)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('a broken chart reply shows an error and keeps the page working', async ({
  page,
}) => {
  await page.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await page.route('**/api/instructionals/ins-1/chart', (r) =>
    r.fulfill({ json: { unexpected: true } }),
  )
  await page.goto('/?view=instructionals&instructional=ins-1#chart')
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
  await expect(
    page.getByRole('heading', { name: 'Camping Origins' }),
  ).toBeVisible()
})

const sample = () => {
  const boxes = [
    box('b1', 'Half Guard', { x: 0, y: 0 }),
    box('b2', 'High knee shield', { kind: 'situation', x: 0, y: 0 }),
    box('b3', 'Knee shield pass', {
      kind: 'technique',
      techniqueId: 'g-a',
      guide: 'linked',
      x: 0,
      y: 0,
    }),
    box('b4', 'Old technique', {
      kind: 'technique',
      techniqueId: 'g-gone',
      guide: 'removed',
      x: 0,
      y: 0,
    }),
  ]
  const arrows: Arrow[] = [
    ['a1', 'b1', 'b2', 'leads-to', 'if'],
    ['a2', 'b2', 'b3', 'alternative', ''],
    ['a3', 'b1', 'b4', 'counter', 'else'],
  ].map(([id, from, to, kind, label]) => ({
    id,
    from,
    to,
    kind,
    label,
    status: 'accepted',
    evidence: [],
  }))
  // Spread them out so they do not sit on top of each other.
  boxes.forEach((b, i) => {
    b.x = i * 320
    b.y = (i % 2) * 160
  })
  return { boxes, arrows }
}
/** Mouse events only reach what is on screen, so bring the canvas into view first. */
const reveal = async (page: Page) => {
  await page.locator('.react-flow__node').first().waitFor()
  await page.locator('.flow-canvas').scrollIntoViewIfNeeded()
  await page.waitForTimeout(500) // let the first fit-to-view settle
}
const node = (page: Page, id: string) =>
  page.locator(`.react-flow__node[data-id="${id}"]`)

test('the canvas shows boxes and arrows', async ({ page }) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await expect(page.locator('.react-flow__node')).toHaveCount(4)
  await expect(node(page, 'b1').locator('.flow-box')).toHaveClass(
    /box-position/,
  )
  await expect(node(page, 'b2').locator('.flow-box')).toHaveClass(
    /box-situation/,
  )
  await expect(node(page, 'b3').locator('.flow-box')).toHaveClass(
    /box-technique/,
  )
  await expect(node(page, 'b4')).toContainText('Technique removed')
  await expect(
    node(page, 'b3').getByRole('link', { name: 'Open technique' }),
  ).toHaveAttribute('href', '/?guide=g-a&chart=ins-1')
  for (const kind of ['leads-to', 'alternative', 'counter'])
    await expect(page.locator(`.react-flow__edge.arrow-${kind}`)).toHaveCount(1)
  const edgeText = page.locator('.flow-edge-text')
  await expect(edgeText.filter({ hasText: /^if$/ })).toHaveCount(1)
  await expect(edgeText.filter({ hasText: /^Alternative$/ })).toHaveCount(1)
  await expect(edgeText.filter({ hasText: /^else$/ })).toHaveCount(1)
})

test('dragging a box saves only its position', async ({ page }) => {
  const { boxes, arrows } = sample()
  const calls = await fakeChart(page, boxes, arrows)
  await reveal(page)
  await page.getByRole('button', { name: 'Edit chart' }).click()
  await reveal(page) // the button is below the chart on a phone
  const at = (await node(page, 'b1').boundingBox())!
  await page.mouse.move(at.x + at.width / 2, at.y + at.height / 2)
  await page.mouse.down()
  await page.mouse.move(at.x + at.width / 2 + 60, at.y + at.height / 2 + 90, {
    steps: 8,
  })
  await page.mouse.up()
  await expect.poll(() => calls.length).toBe(1)
  const [method, path, json] = calls[0].split(/ (.+?) (.*)/s).filter(Boolean)
  expect([method, path]).toEqual(['PUT', '/layout'])
  const [moved] = JSON.parse(json).positions
  expect(moved.id).toBe('b1')
  expect(Number.isFinite(moved.x) && Number.isFinite(moved.y)).toBe(true)
  expect(moved.x !== 0 || moved.y !== 0).toBe(true)
})

test('connect two boxes by dragging between their dots', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 }) // every box is on screen
  const { boxes, arrows } = sample()
  const calls = await fakeChart(page, boxes, arrows)
  await reveal(page)
  await page.getByRole('button', { name: 'Edit chart' }).click()
  const from = (await node(page, 'b3').locator('.source').boundingBox())!
  const to = (await node(page, 'b1').locator('.target').boundingBox())!
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, {
    steps: 10,
  })
  await page.mouse.up()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toBe(
    'POST /arrows {"from":"b3","to":"b1","kind":"leads-to","label":""}',
  )
  // Letting go on empty canvas creates nothing.
  await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
  await page.mouse.down()
  await page.mouse.move(from.x + 40, from.y + 260, { steps: 6 })
  await page.mouse.up()
  expect(calls).toHaveLength(1)
})

test('tidy layout moves targets to the right of their sources', async ({
  page,
}) => {
  const { boxes, arrows } = sample()
  const calls = await fakeChart(page, boxes, arrows)
  await page.getByRole('button', { name: 'Edit chart' }).click()
  await page.getByRole('button', { name: 'Tidy layout' }).click()
  await expect.poll(() => calls.length).toBe(1)
  expect(calls[0]).toMatch(/^PUT \/layout /)
  const spots = new Map<string, { x: number; y: number }>(
    JSON.parse(calls[0].slice('PUT /layout '.length)).positions.map(
      (p: { id: string; x: number; y: number }) => [p.id, p],
    ),
  )
  expect(spots.size).toBe(4)
  for (const a of arrows)
    expect(spots.get(a.to)!.x).toBeGreaterThan(spots.get(a.from)!.x)
  expect(new Set([...spots.values()].map((p) => `${p.x},${p.y}`)).size).toBe(4)
})

test('the canvas fits and pans on a phone', async ({ page }) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  const canvas = page.locator('.flow-canvas')
  await reveal(page)
  const size = (await canvas.boundingBox())!
  expect(size.width).toBeLessThanOrEqual(375)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  const view = page.locator('.react-flow__viewport')
  const before = await view.getAttribute('style')
  await page.mouse.move(size.x + 60, size.y + 20)
  await page.mouse.down()
  await page.mouse.move(size.x + 200, size.y + 20, { steps: 6 })
  await page.mouse.up()
  expect(await view.getAttribute('style')).not.toBe(before)
  const zoomed = await view.getAttribute('style')
  await page.getByRole('button', { name: 'Zoom in' }).click()
  await expect.poll(() => view.getAttribute('style')).not.toBe(zoomed)
})

test('the canvas loads only when a chart is opened', async ({ page }) => {
  const chunks: string[] = []
  page.on('request', (r) => {
    if (/FlowCanvas/.test(r.url())) chunks.push(r.url())
  })
  await page.route('**/api/indexing', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/videos', (r) => r.fulfill({ json: [] }))
  await page.route('**/api/chapter-analyses', (r) => r.fulfill({ json: [] }))
  await page.goto('/?view=chapters')
  await expect(page.getByRole('heading', { name: 'Chapters' })).toBeVisible()
  expect(chunks).toEqual([])
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await expect(page.locator('.react-flow__node')).toHaveCount(4)
  expect(chunks.length).toBeGreaterThan(0)
})

test('long labels stay inside their boxes', async ({ page }) => {
  const long = '压力过腿系统'.repeat(25)
  const english =
    'Opponent frames with the far arm while recovering the knee shield '.repeat(
      2,
    )
  await fakeChart(page, [box('b1', long), box('b2', english, { x: 400 })], [])
  await expect(page.locator('.react-flow__node')).toHaveCount(2)
  for (const text of await page.locator('.flow-box .flow-label').all())
    expect(await text.evaluate((e) => e.scrollWidth <= e.clientWidth + 1)).toBe(
      true,
    )
})

test('an empty chart shows no canvas', async ({ page }) => {
  await fakeChart(page)
  await expect(page.locator('.flow-canvas')).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Tidy layout' })).toHaveCount(0)
})

const guide = {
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
async function guidePage(page: Page, query: string) {
  await page.route('**/api/techniques/g-a', (r) => r.fulfill({ json: guide }))
  await page.route('**/api/instructionals/by-guide/g-a', (r) =>
    r.fulfill({ json: [] }),
  )
  await page.goto('/?guide=g-a' + query)
  await expect(
    page.getByRole('heading', { name: 'Knee shield pass' }),
  ).toBeVisible()
}

test('a guide opened from the chart offers a way back', async ({ page }) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await page.route('**/api/techniques/g-a', (r) => r.fulfill({ json: guide }))
  await page.route('**/api/instructionals/by-guide/g-a', (r) =>
    r.fulfill({ json: [] }),
  )
  await unfold(page)
  await page
    .getByTestId('box')
    .filter({ hasText: 'Knee shield pass' })
    .getByRole('link', { name: 'Open technique' })
    .click()
  await expect(
    page.getByRole('heading', { name: 'Knee shield pass' }),
  ).toBeVisible()
  await page.getByRole('link', { name: '← Back to chart' }).click()
  await expect(page).toHaveURL(/view=instructionals&instructional=ins-1#chart$/)
  await expect(page.getByRole('heading', { name: 'Flow chart' })).toBeVisible()
})

test('the back link appears only for a sensible chart parameter', async ({
  page,
}) => {
  await guidePage(page, '')
  await expect(page.getByRole('link', { name: '← Back to chart' })).toHaveCount(
    0,
  )
  await page.goto('/?guide=g-a&chart=' + encodeURIComponent('x"><script>/'))
  await expect(
    page.getByRole('heading', { name: 'Knee shield pass' }),
  ).toBeVisible()
  await expect(page.getByRole('link', { name: '← Back to chart' })).toHaveCount(
    0,
  )
  await page.goto('/?guide=g-a&chart=ins-1')
  await expect(
    page.getByRole('link', { name: '← Back to chart' }),
  ).toHaveAttribute('href', '/?view=instructionals&instructional=ins-1#chart')
})

const zoomOf = async (page: Page) =>
  Number(
    /scale\(([\d.]+)\)/.exec(
      (await page.locator('.react-flow__viewport').getAttribute('style')) ?? '',
    )?.[1],
  )

test('on a phone the chart starts readable at its first box', async ({
  page,
}) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await reveal(page)
  expect(await zoomOf(page)).toBeGreaterThanOrEqual(0.7)
  const canvas = (await page.locator('.flow-canvas').boundingBox())!
  const first = (await node(page, 'b1').boundingBox())!
  expect(first.x).toBeGreaterThanOrEqual(canvas.x)
  expect(first.x - canvas.x).toBeLessThan(60)
  // The last box lies off to the right, reached by panning sideways.
  const last = (await node(page, 'b4').boundingBox())!
  expect(last.x).toBeGreaterThan(canvas.x + canvas.width)
})

test('on a wide screen the whole chart fits', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await reveal(page)
  const canvas = (await page.locator('.flow-canvas').boundingBox())!
  for (const id of ['b1', 'b2', 'b3', 'b4']) {
    const at = (await node(page, id).boundingBox())!
    expect(at.x).toBeGreaterThanOrEqual(canvas.x)
    expect(at.x + at.width).toBeLessThanOrEqual(canvas.x + canvas.width + 1)
  }
})

test('the zoom buttons are visible and sized for touch', async ({ page }) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await reveal(page)
  const zoomIn = page.getByRole('button', { name: 'Zoom in' })
  const size = (await zoomIn.boundingBox())!
  expect(size.width).toBeGreaterThanOrEqual(24)
  expect(size.height).toBeGreaterThanOrEqual(24)
  expect(
    await zoomIn
      .locator('svg')
      .evaluate((e) => e.getBoundingClientRect().width),
  ).toBeGreaterThan(6)
})

test('boxes and arrows stay folded until opened', async ({ page }) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  const section = page.locator('summary', { hasText: 'Boxes (4)' })
  await expect(section).toBeVisible()
  await expect(page.locator('summary', { hasText: 'Arrows (3)' })).toBeVisible()
  const first = page.getByTestId('box').first()
  await expect(first).toBeHidden()
  await section.press('Enter')
  await expect(first).toBeVisible()
  // One line each: the name and its kind.
  const edit = first.getByRole('button', { name: 'Edit' })
  await expect(edit).toBeHidden()
  expect((await first.boundingBox())!.height).toBeLessThan(60)
  await first.locator('summary').click()
  await expect(edit).toBeVisible()
  // It stays open after a change.
  await edit.click()
  await first.getByLabel('Label', { exact: true }).fill('Closed Guard')
  await first.getByRole('button', { name: 'Save' }).click()
  await expect(first.locator('summary')).toContainText('Closed Guard')
  await expect(edit).toBeVisible()
})

test('the forms are folded, except when there is nothing yet', async ({
  page,
}) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await expect(page.locator('summary', { hasText: 'Add a box' })).toBeVisible()
  await expect(page.getByLabel('Box label')).toBeHidden()
  await expect(page.getByLabel('Arrow label')).toBeHidden()
  // Adding several in a row does not mean opening it again each time.
  await openForm(page, 'Add a box')
  await page.getByLabel('Box label').fill('Mount')
  await page.getByRole('button', { name: 'Add box' }).click()
  await expect(outline(page)).toContainText('Mount')
  await expect(page.getByLabel('Box label')).toBeVisible()
})

test('the mouse wheel zooms toward the pointer', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await reveal(page)
  const scrolled = () => page.evaluate(() => window.scrollY)
  const top = await scrolled()
  const start = await zoomOf(page)
  const before = (await node(page, 'b3').boundingBox())!
  const x = before.x + before.width / 2
  const y = before.y + before.height / 2
  await page.mouse.move(x, y)
  await page.mouse.wheel(0, -200)
  await expect.poll(() => zoomOf(page)).toBeGreaterThan(start)
  // The box under the pointer stays under it, and the page does not move.
  const after = (await node(page, 'b3').boundingBox())!
  expect(Math.abs(after.x + after.width / 2 - x)).toBeLessThan(3)
  expect(Math.abs(after.y + after.height / 2 - y)).toBeLessThan(3)
  expect(await scrolled()).toBe(top)
  const near = await zoomOf(page)
  await page.mouse.wheel(0, 400)
  await expect.poll(() => zoomOf(page)).toBeLessThan(near)
  // Beside the chart, the wheel scrolls the page as usual.
  await page.mouse.move(10, 450)
  await page.mouse.wheel(0, -200)
  await expect.poll(scrolled).not.toBe(top)
})

test('the chart opens on its own in another tab', async ({ page, context }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  const calls: string[] = []
  await context.route('**/api/instructionals/ins-1', (r) =>
    r.fulfill({ json: detail() }),
  )
  await context.route('**/api/instructionals/ins-1/chart**', (r) => {
    if (r.request().method() === 'GET')
      return r.fulfill({ json: { boxes, arrows } })
    calls.push(r.request().method())
    return r.fulfill({ status: 204 })
  })
  const opening = context.waitForEvent('page')
  await page.getByRole('link', { name: 'Open in a new tab' }).click()
  const tab = await opening
  await tab.setViewportSize({ width: 1440, height: 900 })
  await expect(tab).toHaveURL(/view=flowchart&instructional=ins-1$/)
  await expect(
    tab.getByRole('heading', { name: 'Camping Origins' }),
  ).toBeVisible()
  await expect(tab.locator('.react-flow__node')).toHaveCount(4)
  // Only the chart, as large as the window allows without scrolling the page.
  await expect(tab.getByTestId('outline')).toHaveCount(0)
  await expect(
    tab.getByRole('link', { name: 'Open in a new tab' }),
  ).toHaveCount(0)
  const canvas = (await tab.locator('.flow-canvas').boundingBox())!
  expect(canvas.height).toBeGreaterThan(600)
  expect(
    await tab.evaluate(
      () => document.documentElement.scrollHeight <= window.innerHeight,
    ),
  ).toBe(true)
  await tab.getByRole('button', { name: 'Edit chart' }).click()
  await tab.getByRole('button', { name: 'Tidy layout' }).click()
  await expect.poll(() => calls).toEqual(['PUT'])
  // A change made elsewhere shows up on returning to the tab.
  boxes[0].label = 'Closed Guard'
  await tab.evaluate(() => window.dispatchEvent(new Event('focus')))
  await expect(node(tab, 'b1')).toContainText('Closed Guard')
  await expect(
    tab.getByRole('link', { name: 'Back to the instructional' }),
  ).toHaveAttribute('href', '/?view=instructionals&instructional=ins-1#chart')
})

test('the chart page works on a phone and explains problems', async ({
  page,
}) => {
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await page.goto('/?view=flowchart&instructional=ins-1')
  await expect(page.locator('.react-flow__node')).toHaveCount(4)
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  boxes.length = 0
  arrows.length = 0
  await page.reload()
  await expect(page.getByText('This flow chart is empty')).toBeVisible()
  await page.route('**/api/instructionals/gone/chart', (r) =>
    r.fulfill({ status: 404, json: {} }),
  )
  await page.goto('/?view=flowchart&instructional=gone')
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
})

test('nothing moves until editing is turned on', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const { boxes, arrows } = sample()
  const calls = await fakeChart(page, boxes, arrows)
  await reveal(page)
  await expect(page.getByRole('button', { name: 'Tidy layout' })).toHaveCount(0)
  await expect(node(page, 'b1').locator('.source')).toBeHidden()
  const gap = async () =>
    (await node(page, 'b2').boundingBox())!.x -
    (await node(page, 'b1').boundingBox())!.x
  const apart = await gap()
  const at = (await node(page, 'b1').boundingBox())!
  const pull = async (x: number, y: number) => {
    await page.mouse.move(x, y)
    await page.mouse.down()
    await page.mouse.move(x + 80, y + 40, { steps: 6 })
    await page.mouse.up()
  }
  // Dragging from a box, or from its edge, looks around instead.
  await pull(at.x + at.width / 2, at.y + at.height / 2)
  const moved = (await node(page, 'b1').boundingBox())!
  expect(Math.abs(moved.x - at.x - 80)).toBeLessThan(8)
  await pull(moved.x + moved.width - 1, moved.y + moved.height / 2)
  expect(Math.abs((await gap()) - apart)).toBeLessThan(1)
  expect(calls).toEqual([])
  const edit = page.getByRole('button', { name: 'Edit chart' })
  await edit.click()
  await expect(node(page, 'b1').locator('.source')).toBeVisible()
  const now = (await node(page, 'b1').boundingBox())!
  await pull(now.x + now.width / 2, now.y + now.height / 2)
  await expect.poll(() => calls.length).toBe(1)
  await page.getByRole('button', { name: 'Done editing' }).click()
  await expect(edit).toBeVisible()
  await expect(node(page, 'b1').locator('.source')).toBeHidden()
})

test('the chart keeps its light look on a dark system, with room around it', async ({
  page,
}) => {
  await page.emulateMedia({ colorScheme: 'dark' })
  const { boxes, arrows } = sample()
  await fakeChart(page, boxes, arrows)
  await reveal(page)
  await expect(page.locator('.react-flow')).toHaveClass(/light/)
  await expect(page.locator('.react-flow')).not.toHaveCSS(
    'background-color',
    'rgb(20, 20, 20)',
  )
  const canvas = (await page.locator('.flow-canvas').boundingBox())!
  const above = (await page
    .getByRole('button', { name: 'Suggest links' })
    .boundingBox())!
  const below = (await page
    .getByRole('button', { name: 'Edit chart' })
    .boundingBox())!
  expect(canvas.y - above.y - above.height).toBeGreaterThanOrEqual(12)
  expect(below.y - canvas.y - canvas.height).toBeGreaterThanOrEqual(12)
})
