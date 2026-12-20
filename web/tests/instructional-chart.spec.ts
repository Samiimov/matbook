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
  await page.goto('/?view=instructionals&instructional=ins-1')
  await expect(page.getByRole('heading', { name: 'Flow chart' })).toBeVisible()
  return calls
}
const outline = (page: Page) => page.getByTestId('outline')

test('build a chart by hand', async ({ page }) => {
  const calls = await fakeChart(page)
  await expect(page.getByText('No boxes yet')).toBeVisible()
  const add = async (kind: string, label: string, guide?: string) => {
    await page.getByLabel('Box kind').selectOption({ label: kind })
    await page.getByLabel('Box label').fill(label)
    if (guide)
      await page.getByLabel('Link a guide').selectOption({ label: guide })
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
  await expect(page.getByTestId('box').nth(3)).toContainText('Accepted')
  await page.getByLabel('From').selectOption({ label: 'Half Guard' })
  await page
    .getByLabel('To', { exact: true })
    .selectOption({ label: 'High knee shield' })
  await page.getByLabel('Arrow kind').selectOption({ label: 'Leads to' })
  await page.getByLabel('Arrow label').fill('if')
  await page.getByRole('button', { name: 'Connect' }).click()
  const arrow = page.getByTestId('arrow').first()
  await expect(arrow).toContainText('Half Guard → High knee shield (Leads to)')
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
  const [linked, removed] = await page.getByTestId('box').all()
  await expect(
    linked.getByRole('link', { name: 'Open guide' }),
  ).toHaveAttribute('href', '/?guide=g-a&chart=ins-1')
  await expect(removed).toContainText('Guide removed')
  await expect(removed).toContainText('Old technique')
  await expect(removed.getByRole('link', { name: 'Open guide' })).toHaveCount(0)
})

test('everything works from the keyboard', async ({ page }) => {
  const calls = await fakeChart(page, [
    box('b1', 'Half Guard'),
    box('b2', 'Pass', { kind: 'technique' }),
  ])
  await page.getByLabel('Box label').focus()
  await page.keyboard.type('Closed Guard')
  await page.keyboard.press('Enter') // submits the form
  await expect(outline(page)).toContainText('Closed Guard')
  expect(calls[0]).toBe(
    'POST /boxes {"kind":"position","label":"Closed Guard"}',
  )
  await page.getByLabel('Arrow label').focus()
  await page.keyboard.type('then')
  await page.keyboard.press('Enter')
  expect(calls[1]).toMatch(/^POST \/arrows .*"label":"then"/)
})

test('a failed write shows the reason and keeps what was typed', async ({
  page,
}) => {
  await fakeChart(page, [box('b1', 'Half Guard')], [], true)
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
  await page.goto('/?view=instructionals&instructional=ins-1')
  await expect(page.getByRole('alert')).toContainText('could not be loaded')
  await expect(
    page.getByRole('heading', { name: 'Camping Origins' }),
  ).toBeVisible()
})
