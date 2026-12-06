import { expect, test, type Page } from '@playwright/test'

const errors: string[] = []

/** Script errors, and anything the content policy blocked, fail the test. */
function watch(page: Page) {
  errors.length = 0
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.text().includes('Content Security Policy')) errors.push(m.text())
  })
}

async function open(page: Page) {
  watch(page)
  await page.goto('/')
  await expect(page.getByTestId('headline')).toBeVisible({ timeout: 30_000 })
  await page.waitForLoadState('networkidle').catch(() => {})
}

const width = (page: Page) => page.getByLabel('Road width for side 1')
const settled = (page: Page) => expect(page.getByLabel('Results')).toHaveAttribute('aria-busy', 'false')

test.afterEach(() => expect(errors).toEqual([]))

test('opens on a sample with limits and at least two designs', async ({ page }) => {
  await open(page)
  await expect(page.getByRole('tab')).not.toHaveCount(0)
  expect(await page.getByRole('tab').count()).toBeGreaterThanOrEqual(2)
  await expect(page.getByTestId('limit-far')).toHaveText('9,450 m²')
  await expect(page.locator('[data-check="parking"]')).toContainText('Not checked')
  await expect(page.locator('.checklist .s-FAIL')).toHaveCount(0)
})

test('a narrower road changes the answer without a reload', async ({ page }) => {
  await open(page)
  await page.evaluate(() => ((window as unknown as { marker: number }).marker = 1))
  const before = await page.getByTestId('headline').textContent()
  await width(page).fill('9')
  await expect(page.getByTestId('design-tower')).toHaveCount(0)
  await expect(page.getByTestId('design-garden_block')).toBeVisible()
  await expect(page.getByTestId('headline')).not.toHaveText(before!)
  await expect(page.getByText('If the road were 10 m wide')).toBeVisible()
  await expect(page.getByText('Entered by you')).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { marker: number }).marker)).toBe(1)
})

test('a missing road width gives no designs', async ({ page }) => {
  await open(page)
  await width(page).fill('')
  await expect(page.getByTestId('status')).toContainText('Enter the width of the road')
  await expect(page.getByRole('tab')).toHaveCount(0)
})

test('twenty fast edits end on the last input', async ({ page }) => {
  await open(page)
  for (const w of [20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 25, 30, 22, 18, 16, 12, 10, 40, 30, 9]) {
    await width(page).fill(String(w))
    await page.waitForTimeout(w % 3 === 0 ? 230 : 20)
  }
  await settled(page)
  await expect(width(page)).toHaveValue('9')
  await expect(page.getByTestId('design-tower')).toHaveCount(0)
  await expect(page.getByTestId('design-low_block')).toBeVisible()
})

test('a failing server leaves the last result, marked old', async ({ page }) => {
  await open(page)
  await settled(page)
  await page.route('**/api/analyze', (route) => route.abort())
  await width(page).fill('14')
  await expect(page.getByRole('alert').filter({ hasText: 'could not be reached' })).toBeVisible()
  await expect(page.getByTestId('headline')).toBeVisible()
  await expect(page.locator('.results .stale')).toHaveCount(1)
})

test('a self-crossing plot gets a readable error', async ({ page }) => {
  await open(page)
  await page.getByText('Paste coordinates').click()
  await page.getByLabel('GeoJSON polygon').fill('[[100.574,13.778],[100.5744,13.7784],[100.5744,13.778],[100.574,13.7784]]')
  await page.getByRole('button', { name: 'Use these coordinates' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'crosses or touches itself' })).toHaveCount(1) // said once, not in both panels
  await expect(page.locator('.inputs .figure')).toHaveCount(0) // a crossed outline has no area to show
})

test('a plot outside the zone is refused', async ({ page }) => {
  await open(page)
  await page.getByText('Paste coordinates').click()
  await page.getByLabel('GeoJSON polygon').fill('[[100.50,13.75],[100.5004,13.75],[100.5004,13.7504],[100.50,13.7504]]')
  await page.getByRole('button', { name: 'Use these coordinates' }).click()
  await expect(page.getByTestId('status')).toContainText('not fully inside zone')
})

test('the soi sample closes the tall path and still offers two forms', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Soi: under 10 m' }).click()
  await expect(page.getByTestId('design-garden_block')).toBeVisible()
  await expect(page.getByTestId('design-low_block')).toBeVisible()
  await expect(page.getByTestId('headline')).toContainText('closed')
})

test('changing the building type changes the rules applied', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Office', exact: true }).click()
  await expect(page.locator('[data-check="office_road"]')).toBeVisible()
  await expect(page.getByText('If you built a condominium instead')).toBeVisible()
})

test('a plot can be drawn, a road side clicked, and corners edited', async ({ page }) => {
  await open(page)
  await page.getByRole('button', { name: 'Clear' }).click()
  await expect(page.getByText('Draw your plot on the map')).toBeVisible()
  await page.getByRole('button', { name: 'Draw new plot' }).click()
  await page.waitForTimeout(900)
  const box = (await page.locator('canvas.maplibregl-canvas').boundingBox())!
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  const corners = [[-60, -50], [60, -50], [60, 50], [-60, 50]]
  for (const [dx, dy] of corners) {
    await page.mouse.click(cx + dx, cy + dy)
    await page.waitForTimeout(120)
  }
  await page.mouse.click(cx + corners[0][0], cy + corners[0][1])
  await expect(page.getByRole('button', { name: 'Draw new plot' })).toBeVisible()
  const figure = page.locator('.inputs .figure')
  await expect(figure).toContainText('m²')
  await settled(page)
  const drawn = await figure.textContent()

  // drag one corner: the area must follow
  await page.getByRole('button', { name: 'Edit corners' }).click()
  await page.waitForTimeout(900)
  await page.mouse.move(cx + 60, cy + 50)
  await page.mouse.down()
  await page.mouse.move(cx + 85, cy + 75, { steps: 8 })
  await page.mouse.move(cx + 110, cy + 90, { steps: 8 })
  await page.mouse.up()
  await expect(figure).not.toHaveText(drawn!)
  await page.getByRole('button', { name: 'Done editing' }).click()

  // click a plot side in plan view: it toggles between road and not road
  await page.getByRole('button', { name: 'Plan', exact: true }).click()
  await settled(page)
  await page.waitForTimeout(1200)
  const roads = page.locator('.inputs .road')
  const sides = async () => (await roads.locator('p', { hasText: 'Plot side' }).allTextContents()).join('|')
  const before = await sides()
  await page.mouse.click(cx, cy - 50)
  await expect.poll(sides).not.toBe(before)
  await page.mouse.click(cx, cy - 50)
  await expect.poll(sides).toBe(before)
  await page.screenshot({ path: 'test-results/drawn.png' })
})

test('a rejected plot says why next to the results, and old volumes leave the map', async ({ page }) => {
  await open(page)
  await settled(page)
  await page.getByText('Paste coordinates').click()
  await page.getByLabel('GeoJSON polygon').fill('[[100.574,13.778],[100.5744,13.7784],[100.5744,13.778],[100.574,13.7784]]')
  await page.getByRole('button', { name: 'Use these coordinates' }).click()
  const results = page.getByLabel('Results')
  await expect(results.getByRole('alert')).toContainText('cannot be analysed')
  await expect(results).toHaveAttribute('data-drawn', 'none')
})

test('loading another sample brings the camera all the way to that plot', async ({ page }) => {
  await open(page)
  const samples = (await (await page.request.get('/data/demo_plots.json')).json()) as { label: string; plot: { coordinates: number[][][] } }[]
  for (const sample of [samples[0], samples[2], samples[1]]) {
    const corners = sample.plot.coordinates[0]
    const middle = [0, 1].map((i) => (Math.min(...corners.map((p) => p[i])) + Math.max(...corners.map((p) => p[i]))) / 2)
    await page.getByRole('button', { name: sample.label }).click()
    await settled(page)
    await expect.poll(async () => {
      const centre = (await page.locator('.map').getAttribute('data-centre'))?.split(',').map(Number)
      return centre ? Math.hypot(centre[0] - middle[0], centre[1] - middle[1]) : Infinity
    }, { message: sample.label, timeout: 5000 }).toBeLessThan(0.0002)
  }
})

test('the map works before the surrounding buildings have arrived', async ({ page }) => {
  let release!: () => void
  const gate = new Promise<void>((resolve) => (release = resolve))
  await page.route('**/data/buildings.geojson', async (route) => {
    await gate
    await route.continue()
  })
  watch(page)
  await page.goto('/')
  await expect(page.getByTestId('headline')).toBeVisible({ timeout: 30_000 })
  await expect(page.locator('.map')).toHaveAttribute('data-centre', /\d/, { timeout: 20_000 })
  await expect(page.getByText('Loading surrounding buildings')).toBeVisible()
  release()
  await expect(page.getByText('Loading surrounding buildings')).toHaveCount(0, { timeout: 20_000 })
})

type Sample = { id: string; label: string; plot: { coordinates: number[][][] } }
const samplesOf = async (page: Page) => (await (await page.request.get('/data/demo_plots.json')).json()) as Sample[]
const middleOf = (s: Sample) => [0, 1].map((i) => (Math.min(...s.plot.coordinates[0].map((p) => p[i])) + Math.max(...s.plot.coordinates[0].map((p) => p[i]))) / 2)

async function offCentre(page: Page, sample: Sample) {
  const centre = (await page.locator('.map').getAttribute('data-centre'))?.split(',').map(Number)
  return centre ? Math.hypot(centre[0] - middleOf(sample)[0], centre[1] - middleOf(sample)[1]) : Infinity
}

/** The page, with every question about a hand-pasted or sample plot left unanswered from now on. */
async function silence(page: Page) {
  await page.route('**/api/**', () => {})
}

const PASTED = '[[100.5770592,13.7779882],[100.5771161,13.7781792],[100.5768497,13.778255],[100.5767928,13.778061]]'

test('the camera goes to a new plot even while the server is silent, and the wait is explained', async ({ page }) => {
  await open(page)
  await settled(page)
  const soi = (await samplesOf(page)).find((s) => s.id === 'soi')!
  await silence(page)
  await page.getByText('Paste coordinates').click()
  await page.getByLabel('GeoJSON polygon').fill(PASTED)
  await page.getByRole('button', { name: 'Use these coordinates' }).click()
  await expect.poll(() => offCentre(page, soi), { timeout: 3000 }).toBeLessThan(0.0002)
  await expect(page.getByRole('status').filter({ hasText: 'Still waiting for the server' })).toBeVisible({ timeout: 10_000 })
})

test('every sample opens without the server once the page has settled', async ({ page }) => {
  let analyses = 0
  page.on('requestfinished', (r) => r.url().endsWith('/api/analyze') && analyses++)
  await open(page)
  const samples = await samplesOf(page)
  await expect.poll(() => analyses, { timeout: 20_000 }).toBeGreaterThanOrEqual(samples.length)
  await silence(page)
  for (const id of ['soi', 'wide', 'medium']) {
    const sample = samples.find((s) => s.id === id)!
    await page.getByRole('button', { name: sample.label }).click()
    await settled(page)
    await expect(page.getByRole('tab').first()).toBeVisible()
    await expect.poll(() => offCentre(page, sample), { message: id, timeout: 5000 }).toBeLessThan(0.0002)
  }
})

test('the page is served under a content policy that blocks nothing it needs', async ({ page }) => {
  watch(page)
  const tile = page.waitForResponse((r) => r.url().startsWith('https://tiles.openfreemap.org/') && r.url().endsWith('.pbf') && r.ok(), { timeout: 40_000 })
  const response = await page.goto('/')
  expect(response!.headers()['content-security-policy']).toContain("default-src 'self'")
  expect(response!.headers()['x-content-type-options']).toBe('nosniff')
  await tile
  await expect(page.getByTestId('headline')).toBeVisible({ timeout: 30_000 })
})

test('swapped latitude and longitude are explained and the page stays up', async ({ page }) => {
  await open(page)
  await page.getByText('Paste coordinates').click()
  await page.getByLabel('GeoJSON polygon').fill('[[13.778,100.574],[13.778,100.5744],[13.7784,100.5744]]')
  await page.getByRole('button', { name: 'Use these coordinates' }).click()
  await expect(page.getByRole('alert').filter({ hasText: 'look swapped' })).toBeVisible()
  await expect(page.getByTestId('headline')).toBeVisible()
})

test('a reply the page cannot read shows a way back, not a blank screen', async ({ page }) => {
  await open(page)
  await settled(page)
  await page.route('**/api/analyze', (route) => route.fulfill({ json: {} }))
  await width(page).fill('17')
  await expect(page.getByRole('alert').filter({ hasText: 'Something went wrong' })).toBeVisible()
  await page.unroute('**/api/analyze')
  await page.getByRole('button', { name: 'Reload the page' }).click()
  await expect(page.getByTestId('headline')).toBeVisible({ timeout: 30_000 })
  errors.length = 0 // the crash above is the point of this test
})
