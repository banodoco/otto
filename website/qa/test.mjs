// Run npm run build && npm test. Only the local production build is served.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'
import { preview } from 'vite'
import { cell, middle, misstep, waiting, packed } from '../src/board.js'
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
// The joke needs two distinctly legible silhouettes. Mint is centered
// over the socket before turning, then perched on Tangerine after it.
const aligned = misstep(1150).lead
const perched = misstep(1710).lead
assert.equal(aligned[0], 6 + cell * packed[0][0])
assert.ok(Math.abs(aligned[3]) < 0.05)
assert.equal(perched[3], 1)
assert.ok(Math.abs(perched[1] + 1.5 * cell - (waiting[5][1] - 1.5 * cell)) < 1e-6)
assert.ok(Math.abs(perched[0] - waiting[5][0]) < 1e-6)
assert.equal(middle, waiting[5][1])
assert.ok(misstep(4110).lead.every((v, i) => Math.abs(v - waiting[0][i]) < 1e-6))
console.log('Opening joke and all 25 cells of the assembly passed')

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
  page.setDefaultTimeout(12000)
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
  await page.waitForFunction(
    () =>
      getComputedStyle(document.querySelector('.copy')).opacity === '1' &&
      !document.querySelector('.copy').inert,
  )
  const section = page.locator('section:not([inert])')
  await section.locator('#' + id + '-title').waitFor()
  const controls = await section.locator('.action').all()
  assert.ok(controls.length, 'Chapter needs a working action')
  for (const control of controls) await control.click({ trial: true })
  const problems = await page.evaluate(() => {
    const bounds = (node) => node.getBoundingClientRect()
    const header = bounds(document.querySelector('header'))
    const footer = bounds(document.querySelector('footer'))
    const issues = []
    const visible = document.querySelectorAll(
      'header, footer, header a, footer a, footer button, .level, section:not([inert]) :is(h1,h2,p,a,button)',
    )
    for (const element of visible) {
      const r = bounds(element)
      if (!r.width || !r.height) continue
      const label = element.innerText || element.getAttribute('aria-label') || element.tagName
      if (r.top < -1 || r.bottom > innerHeight + 1 || r.left < -1 || r.right > innerWidth + 1)
        issues.push(label + ' outside viewport')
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
const fingerprint = (page, selector = '#cast') =>
  page.locator(selector).evaluate((canvas) => {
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
  await page.waitForFunction(() => !history.state?.example)
  await button.evaluate((el) => new Promise((resolve) => requestAnimationFrame(resolve)))
  assert.ok(await button.evaluate((el) => document.activeElement === el), 'Dialog lost trigger focus')
}

// A deep link into the story must survive both a delayed connection
// and a missing detail render. Test the pixels as well as the controls.
async function checkLoading() {
  const phone = async (fault) => {
    const page = await browser.newPage({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
      reducedMotion: 'reduce',
    })
    page.setDefaultTimeout(7500)
    page.on('pageerror', (e) => errors.push(e.message))
    await page.route('**/*', (route) => {
      const { origin: host, pathname } = new URL(route.request().url())
      if (host !== origin) {
        errors.push('Unexpected request ' + host)
        return route.abort()
      }
      if (pathname.startsWith('/art/')) return fault(pathname.slice(5), route)
      return route.continue()
    })
    return page
  }
  const filled = async (page) => {
    await page.waitForFunction(() => {
      const sample = document.createElement('canvas')
      sample.width = sample.height = 20
      const ctx = sample.getContext('2d')
      ctx.drawImage(document.querySelector('#cast'), 0, 0, 20, 20)
      const data = ctx.getImageData(0, 0, 20, 20).data
      let filled = 0
      for (let i = 3; i < data.length; i += 4) if (data[i] > 170) filled++
      return filled > 60
    })
  }
  const unavailable = (route) => route.fulfill({ status: 503, body: 'Unavailable' })
  let release
  const blocked = new Promise((resolve) => (release = resolve))
  const first = await phone(async (file, route) => {
    if (file !== 'overview.webp') await blocked
    return route.continue()
  })
  try {
    await first.goto(origin + '/#world', { waitUntil: 'domcontentloaded' })
    await verifyLevel(first, 'world')
    await filled(first)
    await first.locator('.rail a[href="#vision"]').tap()
    await verifyLevel(first, 'vision')
    await filled(first)
  } finally {
    release()
    await first.waitForLoadState('networkidle')
    await first.close()
  }

  let attempts = 0
  const retry = await phone((file, route) => {
    if (file === 'arcology-small.webp' && ++attempts < 3) return unavailable(route)
    return route.continue()
  })
  const recovered = retry.waitForResponse(
    (response) => response.url().endsWith('/arcology-small.webp') && response.ok(),
  )
  await retry.goto(origin + '/#vision', { waitUntil: 'domcontentloaded' })
  await verifyLevel(retry, 'vision')
  await filled(retry)
  await retry.locator('#trial').tap()
  await retry.getByRole('button', { name: 'See the record' }).waitFor()
  await recovered
  await retry.waitForLoadState('networkidle')
  assert.equal(attempts, 3, 'Expected one bounded retry after both decode paths failed')
  await filled(retry)
  await retry.locator('.scroll').tap()
  await verifyLevel(retry, 'world')
  await filled(retry)
  await retry.close()

  const missing = await phone((file, route) =>
    /^(overview|arcology-small)\.webp$/.test(file) ? unavailable(route) : route.continue(),
  )
  await missing.goto(origin + '/#world', { waitUntil: 'networkidle' })
  await verifyLevel(missing, 'world')
  await filled(missing)
  await missing.close()
  console.log('Progressive artwork, transient city outage and independent planet passed')
}

try {
  const executablePath =
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined)
  browser = await chromium.launch({ executablePath })
  await checkLoading()
  const desktop = await openPage(false)
  await verifyLevel(desktop, 'team')
  await checkMotion(desktop)
  for (const id of ['intent', 'work', 'vision', 'world', 'team']) {
    await desktop.locator('.scroll').click()
    await verifyLevel(desktop, id)
    if (id !== 'team' && id !== 'world') await inspectExample(desktop, id !== 'work')
    if (id === 'vision') {
      await desktop.getByRole('button', { name: 'Try it once' }).click()
      const record = desktop.getByRole('button', { name: 'See the record' })
      await record.click()
      assert.match(await desktop.locator('#decision').innerText(), /42\sminutes/)
      assert.match(await desktop.getByRole('dialog').innerText(), /one fix/i)
      await desktop.keyboard.press('Escape')
      await inspectExample(desktop, false)
    }
  }
  await desktop.locator('.drop').press('Enter')
  await verifyLevel(desktop, 'intent')
  await desktop.locator('.rail a[href="#vision"]').press('Enter')
  await verifyLevel(desktop, 'vision')
  // The text is readable halfway through the lift. Start the next
  // gesture once the city is in place, even on a slow software renderer.
  await desktop.waitForFunction(() => document.querySelectorAll('.world')[2].style.opacity === '1')
  await desktop.waitForTimeout(725)
  // Pause in the first few frames of the exit, where the copy fades.
  // Resume must settle the view even without another wheel event.
  await desktop.evaluate(() => {
    scrollTo({
      top: document.querySelector('#vision').offsetTop + innerHeight * 0.213,
      behavior: 'instant',
    })
  })
  await desktop.waitForFunction(() => parseFloat(document.querySelector('.copy').style.opacity) < 0.65)
  const pause = desktop.locator('#pause')
  await pause.click()
  await desktop.waitForTimeout(100)
  await pause.click()
  await desktop.waitForFunction(
    () => document.querySelector('.copy').style.opacity === '1' && !document.querySelector('.copy').inert,
  )
  await desktop.locator('.rail a[href="#vision"]').click()
  await verifyLevel(desktop, 'vision')
  await desktop.keyboard.press('PageDown')
  await desktop.waitForTimeout(1200)
  assert.ok(await desktop.locator('#voyage').isVisible(), 'Bridge should be visible at this point')
  await desktop.locator('#pause').click()
  await desktop.waitForTimeout(100)
  const view = await fingerprint(desktop, '#voyage')
  await desktop.waitForTimeout(500)
  assert.equal(view, await fingerprint(desktop, '#voyage'), 'Pause should hold the exact shot')
  await desktop.locator('#pause').click()
  await desktop.keyboard.press('PageDown')
  await desktop.waitForFunction(
    () => document.querySelector('.scroll').hash === '#team' && !document.querySelector('.copy').inert,
  )
  await desktop.locator('.rail a[href="#team"]').press('Enter')
  await verifyLevel(desktop, 'team')
  await desktop.locator('.rail a[href="#world"]').press('Enter')
  await verifyLevel(desktop, 'world')
  await desktop.keyboard.press('Tab')
  assert.ok(
    await desktop.locator('section:not([inert]) .action').evaluate((el) => el === document.activeElement),
    'World action must be reachable immediately after the keyboard jump',
  )
  // After settling in orbit the native scroll thumb may still be part
  // way through the journey. A slight wheel tick must not hide the links.
  await desktop.mouse.wheel(0, -100)
  await desktop.waitForTimeout(2010)
  for (let i = 0; i < 3; i++) {
    await desktop.mouse.wheel(0, -20)
    await desktop.waitForTimeout(390)
    assert.equal(await desktop.locator('.copy').evaluate((el) => el.inert), false)
    assert.equal(await desktop.locator('.scroll').getAttribute('href'), '#team')
    await desktop.waitForTimeout(547)
  }
  // Just over the overhead settling threshold, even a tiny previous
  // wheel tick can put the native thumb on the other side. The settle
  // timer must respect the same movement tolerance as the live gesture.
  await desktop.evaluate(() => {
    const station = document.querySelector('#vision').offsetTop
    scrollTo(0, station + 0.889 * (document.querySelector('#world').offsetTop - station))
  })
  await desktop.waitForTimeout(2250)
  await desktop.waitForFunction(
    () => document.querySelector('.scroll').hash === '#team' && !document.querySelector('.copy').inert,
  )
  await desktop.mouse.wheel(0, -12)
  await desktop.waitForTimeout(1690)
  assert.equal(
    await desktop.locator('.copy').evaluate((el) => el.inert),
    false,
    'A slight correction rewound the bridge',
  )
  // A deliberate reversal reaches the neighborhood. It must not
  // bounce back into orbit after the wheel has stopped.
  await desktop.mouse.wheel(0, -350)
  await desktop.waitForTimeout(2110)
  const overhead = await desktop.evaluate(() => ({
    shot: +document.querySelector('.stage').style.getPropertyValue('--across'),
    inactive: document.querySelector('.copy').inert,
  }))
  assert.ok(overhead.inactive && overhead.shot > 0.87 && overhead.shot < 0.98, 'Missing the overhead road')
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
  await phone.locator('section:not([inert]) .inspect').tap()
  await phone.goBack()
  await phone.getByRole('dialog').waitFor({ state: 'hidden' })
  await verifyLevel(phone, 'intent')
  await phone.goForward()
  await phone.getByRole('dialog').waitFor()
  await phone.keyboard.press('Escape')
  console.log('Direct link, reduced motion, rotation and keyboard navigation passed')

  for (const [width, height] of [
    [390, 844],
    [375, 667],
    [768, 1024],
    [896, 414],
    [760, 760],
    [320, 568],
    [568, 320],
    [320, 480],
    [480, 286],
    [512, 512],
    [1366, 768],
    [740, 630],
    [1024, 768],
    [1280, 720],
  ]) {
    await phone.setViewportSize({ width, height })
    for (const id of levels) {
      await phone.locator('.rail a[href="#' + id + '"]').tap()
      await verifyLevel(phone, id)
      if (id === 'vision' && width === 390) {
        await phone.locator('#trial').tap()
        await phone.getByRole('button', { name: 'See the record' }).waitFor()
        await verifyLevel(phone, id)
      }
    }
    console.log(width + '×' + height + ' controls and visible copy passed')
  }
  // The thumb has already stopped. Freeze the bridge while the camera
  // is catching up. Both the rail and End must still reveal the actions.
  await phone.setViewportSize({ width: 320, height: 568 })
  for (const action of ['rail', 'End']) {
    await phone.locator('.rail a[href="#vision"]').tap()
    await verifyLevel(phone, 'vision')
    await phone.locator('#pause').tap()
    await phone.locator('.rail a[href="#world"]').tap()
    await phone.waitForFunction(
      () =>
        scrollY >= document.body.scrollHeight - innerHeight - 1 &&
        +document.querySelector('.stage').style.getPropertyValue('--across') > 0.22,
    )
    await phone.locator('#pause').tap()
    assert.ok(await phone.locator('.copy').evaluate((el) => el.inert), 'Expected the paused crossing')
    if (action === 'End') await phone.keyboard.press(action)
    else await phone.locator('.rail a[href="#world"]').tap()
    await verifyLevel(phone, 'world')
  }
  console.log('Navigation from a paused bridge at the bottom of the page passed')
  await phone.close()
  assert.deepEqual(errors, [], 'Browser or network errors\n' + errors.join('\n'))
} finally {
  try {
    await browser?.close()
  } finally {
    await server.close()
  }
}
