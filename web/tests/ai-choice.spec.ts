import { test, expect, type Page } from '@playwright/test'

async function open(page: Page, start: string, ready: string[]) {
  const live = { default: start, ready }
  const sent: { url: string; body: unknown }[] = []
  await page.route('**/api/ai', (r) => {
    if (r.request().method() === 'PUT') {
      live.default = r.request().postDataJSON().default
      sent.push({ url: 'ai', body: r.request().postDataJSON() })
    }
    return r.fulfill({ json: live })
  })
  await page.route('**/api/runner-status', (r) =>
    r.fulfill({ json: { lastSeen: new Date().toISOString(), ais: ready } }),
  )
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
  await page.route('**/api/instructionals/ins-1/questions**', (r) => {
    if (r.request().method() === 'GET') return r.fulfill({ json: [] })
    if (r.request().url().endsWith('/preview'))
      return r.fulfill({
        json: {
          calls: 1,
          maxCalls: 1,
          words: 10,
          digest: 'one',
          parts: [{ id: 'p', title: 'All', name: 'a.mp4', reason: null }],
          guides: [],
        },
      })
    sent.push({ url: 'ask', body: r.request().postDataJSON() })
    return r.fulfill({ status: 202, json: { id: 'q' } })
  })
  await page.goto('/?view=instructionals&instructional=ins-1#question')
  await page.getByLabel('Ask about this instructional').fill('Why?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('1 C')
  return sent
}

test('names who receives the text, and keeps the choice for later questions', async ({
  page,
}) => {
  const sent = await open(page, 'codex', ['codex', 'claude'])
  const dialog = page.getByRole('dialog')
  const claude = dialog.getByRole('radio', { name: 'Claude' })
  await expect(dialog.getByRole('radio', { name: 'Codex' })).toBeChecked()
  await expect(dialog).toContainText('Sent to OpenAI through your Codex')
  await claude.check()
  await expect(dialog).toContainText('Sent to Anthropic through your Claude')
  await expect(dialog).toContainText('1 Claude call')
  await expect(dialog).not.toContainText('not signed in')
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(375)
  await dialog.getByRole('button', { name: 'Confirm' }).click()
  await expect(page.getByText('Claude answers, one call')).toBeVisible()
  await page.getByLabel('Ask about this instructional').fill('And then?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect.poll(() => sent.length).toBe(2)
  expect(sent.map((s) => s.body)).toEqual([
    { question: 'Why?', digest: 'one', ai: 'claude' },
    { question: 'And then?', digest: 'one', ai: 'claude' },
  ])
  // Changing it means looking at what is sent again.
  await page.getByRole('button', { name: 'Choose again' }).click()
  await page.getByLabel('Ask about this instructional').fill('Third?')
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await expect(dialog.getByRole('radio', { name: 'Codex' })).toBeChecked()
})

test('starts with the default, which can be changed', async ({ page }) => {
  const sent = await open(page, 'claude', ['claude'])
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByRole('radio', { name: 'Claude' })).toBeChecked()
  await dialog.getByRole('radio', { name: 'Codex' }).check()
  await expect(dialog).toContainText('./matbook codex-login')
  const always = dialog.getByRole('button', { name: 'Make Codex the default' })
  await always.click()
  await expect(always).toHaveCount(0)
  expect(sent).toEqual([{ url: 'ai', body: { default: 'codex' } }])
})
