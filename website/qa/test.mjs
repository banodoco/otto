// Run npm run build && npm test. Only the local production build is served.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'
import { preview } from 'vite'
import { packed } from '../src/board.js'
import pieces from '../src/pieces.json' with { type: 'json' }

// Verify every cell after rotation around its piece's center. An offset by
// half a cell can look plausible in motion yet leave holes in the square.
const board = new Set()
for (const [i, piece] of pieces.entries()) {
  const [cx, cy, turns] = packed[i]
  const width = Math.max(...piece.cells.map(([x]) => x)) + 1
  for (const [x, y] of piece.cells) {
    let a = x + (1 - width) / 2
    let b = y - 0.5
    for (let j = 0; j < turns; j++) [a, b] = [-b, a]
    a += cx
    b += cy
    assert.ok(
      [a, b].every((v) => Number.isInteger(v) && Math.abs(v) <= 2),
      piece.name + ' off grid',
    )
    assert.ok(!board.has(a + ',' + b), piece.name + ' overlaps another piece')
    board.add(a + ',' + b)
  }
}
assert.equal(board.size, 25, 'The assembled square should contain exactly 25 filled cells')
console.log('All six pieces tile the board without gaps or overlaps')

assert.ok(existsSync('dist/index.html'), 'Build the site first with npm run build')
const server = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const origin = 'http://127.0.0.1:' + server.httpServer.address().port
const levels = ['team', 'intent', 'work', 'vision', 'world']
const errors = []
let browser

async function openPage(phone) {
  const page = await browser.newPage({
    viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
    isMobile: phone,
    hasTouch: phone,
    reducedMotion: phone ? 'reduce' : 'no-preference',
  })
  page.setDefaultTimeout(6000)
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(m.text())
  })
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push(r.status() + ' ' + r.url())
  })
  page.on('requestfailed', (r) => errors.push(r.url() + ' ' + r.failure()?.errorText))
  await page.route('**/*', (route) => {
    const url = new URL(route.request().url())
    if (url.origin === origin) return route.continue()
    errors.push('Unexpected request to ' + url.origin)
    return route.abort()
  })
  await page.goto(origin + (phone ? '/#intent' : '/'), { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  return page
}

async function verifyLevel(page, id) {
  await page.locator('.rail a[aria-current="step"][href="#' + id + '"]').waitFor()
  await page.waitForFunction(
    (id) => Math.abs(document.getElementById(id).getBoundingClientRect().top) < 3,
    id,
  )
  const section = page.locator('section:not([inert])')
  await section.locator('#' + id + '-title').waitFor()
  await section.locator('.action').click({ trial: true })
  const problems = await page.evaluate(() => {
    const bounds = (node) => node.getBoundingClientRect()
    const header = bounds(document.querySelector('header'))
    const footer = bounds(document.querySelector('footer'))
    const issues = []
    const visible = document.querySelectorAll(
      'header, footer, header a, footer a, footer button, .level, .notes:not([inert]), section:not([inert]) :is(h1,h2,p,a,button)',
    )
    for (const element of visible) {
      const r = bounds(element)
      if (!r.width || !r.height) continue
      const label = element.innerText || element.getAttribute('aria-label') || element.tagName
      if (r.top < -1 || r.bottom > innerHeight + 1 || r.left < -1 || r.right > innerWidth + 1)
        issues.push(label + ' outside viewport')
      if (element.matches('.notes') && r.bottom > footer.top + 2)
        issues.push(label + ' overlaps the footer')
      if (element.closest('.copy') && (r.top < header.bottom - 1 || r.bottom > footer.top + 1))
        issues.push(label + ' overlaps navigation')
      if (
        element.matches('button,a') &&
        !element.contains(document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2))
      )
        issues.push(label + ' obscured')
    }
    return issues
  })
  assert.deepEqual(problems, [], id + ' ' + JSON.stringify(page.viewportSize()) + ' ' + problems.join(', '))
}

// Sample rendered pixels, so a change to the button label alone cannot pass.
const fingerprint = (page) =>
  page.locator('#cast').evaluate((canvas) => {
    const sample = document.createElement('canvas')
    sample.width = sample.height = 96
    sample.getContext('2d').drawImage(canvas, 0, 0, 96, 96)
    return sample.toDataURL()
  })

async function checkMotion(page) {
  const toggle = page.locator('#pause')
  assert.match(await toggle.getAttribute('aria-label'), /pause/i)
  await toggle.click()
  assert.match(await toggle.getAttribute('aria-label'), /play|resume/i)
  await page.waitForTimeout(150)
  const still = await fingerprint(page)
  await page.waitForTimeout(320)
  assert.ok(still === (await fingerprint(page)), 'Animation continued after pause')
  await page.locator('#shuffle-button').click()
  await page.waitForTimeout(200)
  const changed = await fingerprint(page)
  assert.ok(changed !== still, 'Shuffle did not change the composition while paused')
  await toggle.click()
  await page.waitForTimeout(500)
  assert.ok(changed !== (await fingerprint(page)), 'Animation did not resume')
}

async function inspectExample(page, closeWithEscape) {
  const button = page.locator('section:not([inert]) .inspect')
  await button.click()
  const modal = page.getByRole('dialog')
  await modal.waitFor()
  assert.ok((await modal.getByRole('heading').innerText()).trim())
  assert.match(
    await modal.locator('a').first().getAttribute('href'),
    /^https:\/\/github\.com\/banodoco\/otto/,
  )
  if (closeWithEscape) await page.keyboard.press('Escape')
  else await modal.locator('.close').click()
  await modal.waitFor({ state: 'hidden' })
  assert.ok(await button.evaluate((el) => document.activeElement === el), 'Dialog lost trigger focus')
}

try {
  const executablePath =
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined)
  browser = await chromium.launch({ executablePath })
  const desktop = await openPage(false)
  await verifyLevel(desktop, 'team')
  await checkMotion(desktop)
  for (const id of ['intent', 'work', 'vision', 'world', 'team']) {
    await desktop.locator('.scroll').click()
    await desktop.waitForTimeout(1800)
    await verifyLevel(desktop, id)
    if (id !== 'team' && id !== 'world') await inspectExample(desktop, id !== 'work')
  }
  await desktop.close()
  console.log('Desktop animation, shuffle, five levels, examples and return passed')

  const phone = await openPage(true)
  assert.match(await phone.locator('#pause').getAttribute('aria-label'), /play|resume/i)
  await verifyLevel(phone, 'intent')
  await phone.setViewportSize({ width: 844, height: 390 })
  await verifyLevel(phone, 'intent')
  await phone.setViewportSize({ width: 390, height: 844 })
  await verifyLevel(phone, 'intent')
  await phone.locator('.brand').tap()
  await verifyLevel(phone, 'team')
  await phone.locator('.rail a[href="#intent"]').press('Enter')
  await verifyLevel(phone, 'intent')
  await phone.keyboard.press('Tab')
  assert.ok(
    await phone.locator('section:not([inert]) .action').evaluate((el) => el === document.activeElement),
    'Tab after keyboard navigation should reach the new level action',
  )
  await inspectExample(phone, true)
  console.log('Direct link, reduced motion, rotation and keyboard navigation passed')

  for (const [width, height] of [
    [390, 844],
    [320, 568],
    [568, 320],
    [740, 630],
    [1024, 768],
    [1280, 720],
  ]) {
    await phone.setViewportSize({ width, height })
    for (const id of levels) {
      await phone.locator('.rail a[href="#' + id + '"]').tap()
      await verifyLevel(phone, id)
    }
    console.log(width + '×' + height + ' controls and visible copy passed')
  }
  await phone.close()
  assert.deepEqual(errors, [], 'Browser or network errors\n' + errors.join('\n'))
} finally {
  try {
    await browser?.close()
  } finally {
    await server.close()
  }
}
