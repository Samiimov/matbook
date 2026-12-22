import { test, expect, type Page } from '@playwright/test'

const box = (id: string, kind: string, label: string, extra: object = {}) => ({
  id,
  kind,
  label,
  techniqueId: null,
  guide: 'none',
  x: 0,
  y: 0,
  status: 'accepted',
  evidence: [],
  ...extra,
})
const line = (from: string, to: string, label = '', kind = 'leads-to') => ({
  id: `${from}-${to}-${kind}`,
  from,
  to,
  kind,
  label,
  status: 'accepted',
  evidence: [],
})
// The shape of a real chart: a long main line, and situations that lead back to the technique.
const real = () => ({
  boxes: [
    box('open', 'position', 'Open Guard'),
    box('entry', 'technique', 'Over One Leg', {
      techniqueId: 'g-a',
      guide: 'linked',
    }),
    box('arms', 'situation', 'Opponent frames with arms'),
    box('knee', 'situation', 'Opponent adds the knee'),
    box('shield', 'position', 'Knee Shield'),
    box('press', 'technique', 'Pressure Pass'),
    box('holds', 'situation', 'Opponent keeps frames'),
    box('drops', 'situation', 'Opponent drops frames'),
    box('chest', 'position', 'Chest to Chest'),
  ],
  arrows: [
    line('open', 'entry'),
    line('entry', 'arms'),
    line('arms', 'entry'),
    line('entry', 'chest', 'Once the arms give way'),
    line('entry', 'knee'),
    line('knee', 'shield'),
    line('shield', 'press'),
    line('press', 'holds'),
    line('holds', 'press', 'When space opens'),
    line('press', 'drops'),
    line('drops', 'press'),
    line('press', 'chest'),
    line('chest', 'press'),
  ],
})

async function open(
  page: Page,
  chart: ReturnType<typeof real>,
  unfolded = false,
) {
  const saved: { positions: { id: string; x: number; y: number }[] }[] = []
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
  await page.route('**/api/instructionals/ins-1/suggest', (r) =>
    r.fulfill({ json: { active: false, done: 0, total: 0, error: null } }),
  )
  await page.route('**/api/instructionals/ins-1/chart**', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: chart })
    const body = r.request().postDataJSON()
    saved.push(body)
    for (const p of body.positions)
      Object.assign(
        chart.boxes.find((b) => b.id === p.id)!,
        p,
      )
    return r.fulfill({ status: 204 })
  })
  await page.goto('/?view=instructionals&instructional=ins-1#chart')
  await page.locator('.react-flow__node').first().waitFor()
  // Folded until asked for, also when the chart itself is open.
  await expect(page.getByTestId('chart-words')).toBeHidden()
  if (unfolded) await page.locator('summary', { hasText: 'In words' }).click()
  return saved
}
const words = (page: Page) => page.getByTestId('chart-words')
const block = (page: Page, name: string) =>
  words(page)
    .locator('section')
    .filter({ has: page.getByRole('heading', { name, exact: true }) })

test('writes the chart out in words, in the order it is played', async ({
  page,
}) => {
  await open(page, real(), true)
  await expect(words(page).getByRole('heading', { level: 4 })).toHaveText([
    'Open Guard',
    'Over One Leg',
    'Chest to Chest',
    'Knee Shield',
    'Pressure Pass',
  ])
  await expect(block(page, 'Open Guard').getByRole('listitem')).toHaveText([
    'Next, use Over One Leg.',
  ])
  await expect(block(page, 'Over One Leg').getByRole('listitem')).toHaveText([
    'If Opponent frames with arms: continue with Over One Leg.',
    'Once the arms give way: move to Chest to Chest.',
    'If Opponent adds the knee: move to Knee Shield.',
  ])
  await expect(block(page, 'Pressure Pass').getByRole('listitem')).toHaveText([
    'If Opponent keeps frames: continue with Pressure Pass (When space opens).',
    'If Opponent drops frames: continue with Pressure Pass.',
    'Next, move to Chest to Chest.',
  ])
  await expect(
    block(page, 'Over One Leg').getByRole('link', { name: 'Open technique' }),
  ).toHaveAttribute('href', /guide=g-a.*chart=ins-1/)
  // A named move jumps to its own part of the text.
  await block(page, 'Open Guard')
    .getByRole('link', { name: 'Over One Leg' })
    .click()
  await expect(block(page, 'Over One Leg')).toBeInViewport()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
})

test('words every kind of arrow, gaps and suggestions', async ({ page }) => {
  const chart = {
    boxes: [
      box('a', 'position', 'Half Guard'),
      box('s1', 'situation', 'High shield'),
      box('s2', 'situation', 'Far arm frames'),
      box('b', 'technique', 'Knee Cut'),
      box('c', 'technique', 'Backstep'),
      box('d', 'technique', 'Underhook'),
      box('gap', 'situation', 'Low shield', { status: 'suggested' }),
      box('alone', 'technique', 'Leg Drag'),
    ],
    arrows: [
      line('a', 's1', 'if'),
      line('s1', 'b'),
      line('s1', 'c', '', 'alternative'),
      line('s1', 's2'),
      line('s2', 'c'),
      line('a', 'gap'),
      line('b', 'c', '', 'counter'),
      line('d', 'b', '', 'prerequisite'),
      line('c', 'a', '', 'alternative'),
    ],
  }
  await open(page, chart, true)
  await expect(block(page, 'Half Guard').getByRole('listitem')).toHaveText([
    'If High shield: use Knee Cut, or use Backstep instead.',
    'If High shield, and then Far arm frames: use Backstep.',
    'If Low shield (suggested): no answer in the chart yet.',
  ])
  await expect(block(page, 'Knee Cut').getByRole('listitem')).toHaveText([
    'Watch out for Backstep, which counters this.',
  ])
  await expect(block(page, 'Underhook').getByRole('listitem')).toHaveText([
    'This sets up Knee Cut.',
  ])
  await expect(block(page, 'Backstep').getByRole('listitem')).toHaveText([
    'You can move to Half Guard instead.',
  ])
  await expect(block(page, 'Leg Drag')).toContainText(
    'No next step in the chart yet.',
  )
})

test('copies the text', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await open(page, real(), true)
  await words(page).getByRole('button', { name: 'Copy text' }).click()
  await expect(words(page).getByText('Copied')).toBeVisible()
  const copied = await page.evaluate(() => navigator.clipboard.readText())
  expect(copied).toContain(
    'Open Guard\n- Next, use Over One Leg.\n\nOver One Leg\n- If Opponent frames',
  )
})

test('a step and its way back share one line, without empty words', async ({
  page,
}) => {
  await open(page, real())
  await expect(page.locator('.react-flow__edge')).toHaveCount(9)
  const both = page.locator('.react-flow__edge.two-way')
  await expect(both).toHaveCount(4)
  await expect(both.first().locator('path').first()).toHaveAttribute(
    'marker-start',
    /url/,
  )
  await expect(page.locator('.flow-edge-text')).toHaveText([
    'Once the arms give way',
    'When space opens',
  ])
})

test('tidy layout keeps lines clear of other boxes', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const chart = real()
  const saved = await open(page, chart)
  await page.getByRole('button', { name: 'Edit chart' }).click()
  await page.getByRole('button', { name: 'Tidy layout' }).click()
  await expect.poll(() => saved.length).toBe(1)
  await page.waitForTimeout(700)
  const crossed = await page.evaluate(() => {
    const rects = [...document.querySelectorAll('.react-flow__node')].map(
      (n) => ({ id: n.getAttribute('data-id'), r: n.getBoundingClientRect() }),
    )
    const hits: string[] = []
    for (const edge of document.querySelectorAll('.react-flow__edge')) {
      const path = edge.querySelector<SVGPathElement>('.react-flow__edge-path')!
      const m = path.getScreenCTM()!
      for (let i = 0; i <= 200; i++) {
        const p = path
          .getPointAtLength((path.getTotalLength() * i) / 200)
          .matrixTransform(m)
        for (const { id, r } of rects)
          if (
            p.x > r.left + 4 &&
            p.x < r.right - 4 &&
            p.y > r.top + 4 &&
            p.y < r.bottom - 4
          )
            hits.push(`${edge.getAttribute('data-id')} over ${id}`)
      }
    }
    return [...new Set(hits)]
  })
  expect(crossed).toEqual([])
  // Labels stay readable: clear of every box and of each other.
  const covered = await page.evaluate(() => {
    const at = (q: string) =>
      [...document.querySelectorAll(q)].map((e) => e.getBoundingClientRect())
    const labels = at('.flow-edge-text')
    const others = [...at('.react-flow__node'), ...labels]
    return labels.flatMap((l) =>
      others.filter(
        (o) =>
          o !== l &&
          o.left < l.right - 1 &&
          o.right > l.left + 1 &&
          o.top < l.bottom - 1 &&
          o.bottom > l.top + 1,
      ),
    ).length
  })
  expect(covered).toBe(0)
})

test('a wide window gives the chart more room', async ({ page }) => {
  await page.setViewportSize({ width: 1800, height: 900 })
  await open(page, real())
  const size = (await page.locator('.flow-canvas').boundingBox())!
  expect(size.width).toBeGreaterThan(1600)
  expect(
    await page.evaluate(
      () =>
        document.documentElement.scrollWidth <=
        document.documentElement.clientWidth,
    ),
  ).toBe(true)
})

test('clicking a box shows only its connections', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await open(page, real())
  await page.getByRole('button', { name: 'Edit chart' }).click()
  await page.getByRole('button', { name: 'Tidy layout' }).click()
  await page.waitForTimeout(700)
  await page.getByRole('button', { name: 'Done editing' }).click()
  const node = (id: string) =>
    page.locator(`.react-flow__node[data-id="${id}"]`)
  await node('shield').locator('.flow-label').click()
  await expect(node('open')).toHaveClass(/faded/)
  await expect(node('press')).not.toHaveClass(/faded/)
  await expect(node('knee')).not.toHaveClass(/faded/)
  await page.locator('.react-flow__pane').click({ position: { x: 300, y: 15 } })
  await expect(page.locator('.faded')).toHaveCount(0)
})
