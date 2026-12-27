// Run npm run build && npm test. Only the local production build is served.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { exchange, processState, readingTime, linkedTime, cycle, departingReview } from '../src/timing.js'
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

// The file leaves only after the request, opens in the reviewer's
// hands and gains a reply after the inspection. A later structural
// check is a different event, with a second team using the fixed route.
assert.equal(exchange(890).send, 0)
assert.equal(exchange(2360).send, 1)
assert.ok(exchange(2360).catchIt > 0)
assert.equal(exchange(readingTime).open, 1)
assert.equal(exchange(readingTime).stamp, 0)
const early = departingReview(700, 700, 0.24)
assert.equal(exchange(early.clock).open, 1)
assert.ok(early.lift < 0.022)
assert.equal(departingReview(700, early.clock, 0.072).clock, early.clock)
assert.deepEqual(departingReview(4720, 4720, 0.24), { clock: 4720, lift: 0.24 })
assert.equal(departingReview(700, 700, 1).lift, 1)
assert.equal(exchange(4850).open, 0)
assert.equal(exchange(4850).stamp, 1)
assert.equal(exchange(6310).w, 0)
assert.deepEqual(exchange(900), exchange(6410 + 900))
assert.equal(processState(970).check, 0)
assert.equal(processState(2610).check, 0)
assert.equal(processState(2610).guide, 0)
assert.equal(processState(linkedTime).guide, 1)
assert.ok(processState(970).x > processState(1780).x)
assert.equal(processState(1780).reject, 1)
assert.equal(processState(2180).repair, 1)
assert.equal(processState(2180).check, 0)
assert.equal(processState(2780).x, processState(970).x)
assert.equal(processState(linkedTime).check, 1)
assert.ok(processState(linkedTime).release > 0)
assert.ok(Math.abs(processState(linkedTime).x - 6) < 0.18, 'The posts obscure the file in the still')
assert.equal(processState(3950).run, false)
assert.equal(processState(5700).run, true)
assert.equal(processState(5700).check, 1)
assert.equal(processState(7910).release, 1)
assert.equal(processState(4810).guide, 1)
assert.equal(processState(7460).guide, 1)
assert.equal(processState(7460).read, 1)
assert.equal(processState(7460).confirm, 0)
assert.equal(processState(8900).confirm, 1)
for (let t = cycle; t < cycle * 3; t += 45) {
  const { check, reject } = processState(t)
  assert.equal(check, 1, 'The repair must survive the shift change')
  assert.equal(reject, 0)
}
console.log('Authorship, review, structural check and second run passed')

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
    if (url.pathname.includes('/art/read-')) errors.push('Loaded a static pose during animation')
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
  const cue = page.locator('.scroll')
  assert.ok(
    await cue.evaluate((a) => a.getAttribute('aria-label').startsWith(a.textContent.trim())),
    'Voice commands need the visible scroll label in the accessible name',
  )
  const controls = await section.locator('a,button').all()
  if (id === 'team' || id === 'world') assert.ok(controls.length, 'Expected a working action')
  for (const control of controls) await control.click({ trial: true })
  const problems = await page.evaluate(() => {
    const bounds = (node) => node.getBoundingClientRect()
    const header = bounds(document.querySelector('header'))
    const footer = bounds(document.querySelector('footer'))
    const issues = []
    const visible = document.querySelectorAll(
      'header, footer, header a, header button, footer a, footer button, .level, section:not([inert]) :is(h1,h2,p,a,button)',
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

// Checking element bounds alone would miss light from the vision file
// shining through the caption on a compact portrait display.
async function checkIntentLight(page) {
  const overlap = await page.locator('#cast').evaluate((canvas) => {
    const text = document.querySelector('#intent-title + p').getBoundingClientRect()
    if (text.bottom > canvas.parentElement.getBoundingClientRect().top + 2) return false
    const bounds = canvas.getBoundingClientRect()
    const end = Math.floor(((text.bottom - bounds.top) * canvas.height) / bounds.height)
    if (end <= 0) return false
    const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, end).data
    for (let i = 3; i < pixels.length; i += 4) if (pixels[i] > 45) return true
    return false
  })
  assert.ok(!overlap, 'Keep the island glow below the caption at ' + JSON.stringify(page.viewportSize()))
}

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

const links = [
  'astrid-dev',
  'astrid-dev/blob/main/plans/96-astrid-marketing-organisation/plan.md',
  'astrid-marketing',
  'otto/blob/main/templates/marketing/guidance.md',
  'otto/tree/main/dev',
  'otto/blob/main/dev/projects/release-lane-delivery/evidence/r-review.md',
  'otto/tree/main/templates',
].map((path) => 'https://github.com/banodoco/' + path)

async function checkDirectory(page, source = '.directory-trigger', dismiss = 'escape') {
  const button = page.locator(source)
  const panel = page.locator('#workspaces')
  const startHistory = await page.evaluate(() => [location.href, history.length])
  await button.press('Enter')
  await panel.waitFor()
  await page.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
  const { x, y, width, height } = await panel.boundingBox()
  const opener = await button.boundingBox()
  assert.ok(y + height <= opener.y || y >= opener.y + opener.height, 'Menu covers invoking button')
  const viewport = page.viewportSize()
  assert.ok(
    x >= 0 && y >= 0 && x + width <= viewport.width + 1 && y + height <= viewport.height + 1,
    'Menu cut off at ' + JSON.stringify(viewport),
  )
  assert.deepEqual(await panel.locator('a').evaluateAll((as) => as.map((a) => a.href)), links)
  assert.ok(
    await panel
      .locator('a')
      .evaluateAll((as) =>
        as.every((a) => a.relList.contains('noopener') && a.target === '_blank' && a.innerText.trim()),
      ),
  )
  assert.match(await panel.locator('a[href$="organisation/plan.md"]').innerText(), /public plan/i)
  assert.match(await panel.locator('a[href$="/astrid-marketing"]').innerText(), /private/i)
  assert.ok(await panel.evaluate((el) => el.scrollWidth <= el.clientWidth + 1), 'Horizontal menu scroll')
  if (dismiss === 'reverse') {
    await page.keyboard.press('Shift+Tab')
    await panel.waitFor({ state: 'hidden' })
    assert.ok(
      await button.evaluate((el) => document.activeElement === el),
      'Reverse traversal obscured focus',
    )
  } else if (dismiss === 'escape') {
    await page.keyboard.press('Tab')
    await page.waitForFunction(() => document.querySelector('#workspaces').contains(document.activeElement))
    await page.keyboard.press('Escape')
  } else if (dismiss === 'outside') {
    await page.mouse.click(4, 4)
  } else {
    await panel.locator('.close').click()
  }
  await panel.waitFor({ state: 'hidden' })
  if (dismiss === 'escape')
    assert.ok(await button.evaluate((el) => document.activeElement === el), 'Menu lost opener focus')
  assert.deepEqual(
    await page.evaluate(() => [location.href, history.length]),
    startHistory,
    'Opening references changed the route',
  )
}

// The first composed frame precedes the renderer. Hold its script and
// external fonts in transit to check the poster and the deep-link heading.
async function checkPosters() {
  for (const id of ['team', 'vision']) {
    const page = await browser.newPage({ viewport: { width: 390, height: 844 }, isMobile: true })
    page.setDefaultTimeout(7500)
    page.on('pageerror', (e) => errors.push(e.message))
    let release
    const pending = new Promise((resolve) => {
      release = resolve
    })
    await page.route(/\.(js|woff2?)$/, async (route) => {
      await pending
      return route.continue()
    })
    let firstWidth
    try {
      await page.goto(origin + '/#' + id, { waitUntil: 'commit' })
      await page.locator('section:not([inert]) #' + id + '-title').waitFor()
      const [art, sky, stage, disabled] = await page.evaluate(() => {
        const get = (q) => document.querySelector(q)
        const team = get('.stage').dataset.level === '1'
        return [
          team
            ? getComputedStyle(get('#cast')).backgroundImage
            : getComputedStyle(get('figure'), '::before').backgroundImage,
          getComputedStyle(get('#night')).backgroundImage,
          get('.stage').hasAttribute('data-staging'),
          get('#shuffle-button').disabled && get('#pause').disabled,
        ]
      })
      assert.ok(stage && disabled)
      if (id === 'team') {
        assert.match(art, /data:image\/webp/)
        assert.match(sky, /data:image\/webp/)
        // A system monospace is wider than the pixel font and can push
        // the title off the right edge before any other fonts arrive.
        await page.waitForFunction(() => document.fonts.check('60px "Jersey 10"'))
        const title = await page.locator('#team-title').boundingBox()
        assert.ok(title.x >= 0 && title.x + title.width <= 390, 'Opening heading cut off before load')
        firstWidth = title.width
      } else assert.match(art, /overview\.webp/)
    } finally {
      release()
    }
    await page.locator('.stage:not([data-staging])').waitFor()
    if (id === 'team') {
      await page.evaluate(() => document.fonts.ready)
      const { width } = await page.locator('#team-title').boundingBox()
      assert.equal(width, firstWidth, 'The opening type changed after the first frame')
    }
    await verifyLevel(page, id)
    await page.locator('#pause').click({ trial: true })
    await page.close()
  }
  console.log('Early team and chapter artwork before script delivery passed')
}

// Some file viewers disable scripts. A failed module request should
// leave the same five readable chapters and working GitHub destinations.
async function checkReading() {
  for (const blocked of [true, false]) {
    const page = await browser.newPage({
      viewport: blocked ? { width: 320, height: 480 } : { width: 1280, height: 800 },
      javaScriptEnabled: !blocked,
    })
    page.setDefaultTimeout(7500)
    const poses = new Set()
    page.on('response', (r) => {
      if (r.status() >= 400) errors.push(r.url())
      if (r.ok() && r.url().includes('/art/read-')) poses.add(r.url().split('/').pop())
    })
    if (!blocked) await page.route(/\.js$/, (r) => r.abort())
    await page.goto(origin + (blocked ? '/' : '/#world'), { waitUntil: 'networkidle' })
    assert.deepEqual(poses, new Set(levels.map((id) => 'read-' + id + '.webp')))
    assert.equal(await page.locator('section:not([inert]) h2:visible').count(), levels.length)
    assert.equal(await page.getByRole('img').count(), levels.length)
    assert.equal(await page.locator('#shuffle-button').isVisible(), false)
    assert.equal(await page.locator('#pause').isVisible(), false)
    for (const [width, height] of [
      [320, 480],
      [390, 844],
      [480, 286],
      [768, 1024],
      [850, 460],
      [1280, 800],
    ]) {
      await page.setViewportSize({ width, height })
      const clipped = await page.evaluate(() => {
        const nodes = document.querySelectorAll('h2, p, .end, header nav, .brand')
        return [...nodes]
          .filter((node) => {
            const box = node.getBoundingClientRect()
            return box.left < 0 || box.right > innerWidth || node.scrollWidth > node.clientWidth + 1
          })
          .map((node) => node.textContent.trim())
      })
      assert.deepEqual(clipped, [], 'Static text clipped at ' + width + '×' + height)
    }
    await page.locator('.end .action').click({ trial: true })
    await page.locator('.story-link').click()
    await page.locator('#workspaces:popover-open').waitFor()
    assert.equal(await page.locator('#workspaces a:visible').count(), 7)
    await page.close()
  }
  console.log('Illustrated page with scripts disabled or unavailable passed')
}

async function checkStills() {
  const page = await openPage(true)
  await page.goto(origin, { waitUntil: 'networkidle' })
  await verifyLevel(page, 'team')
  // Keyboard paging should not jump over these shorter chapters.
  await page.keyboard.press('Space')
  await verifyLevel(page, 'intent')
  await page.keyboard.press('Space')
  await verifyLevel(page, 'work')
  await page.keyboard.press('Shift+Space')
  await verifyLevel(page, 'intent')
  await page.goto(origin, { waitUntil: 'networkidle' })
  await page.evaluate(() => scrollTo(0, document.querySelector('#work').offsetTop))
  await verifyLevel(page, 'work')
  await page.waitForTimeout(300)
  await page.locator('.rail a[href="#world"]').tap()
  await verifyLevel(page, 'world')
  await page.goBack()
  await verifyLevel(page, 'work')

  const stills = new Map()
  for (const mode of ['initial', 'manual', 'preference']) {
    await page.locator('.brand').tap()
    await verifyLevel(page, 'team')
    if (mode !== 'initial') {
      const toggle = page.locator('#pause')
      await toggle.press('Space')
      assert.match(await toggle.getAttribute('aria-label'), /pause/i)
      await page.waitForTimeout(675)
      if (mode === 'manual') await toggle.press('Space')
      else {
        // Let the browser deliver the first media change. Two changes
        // inside one rendering step may be coalesced into no event.
        await page.evaluate(() => {
          const preference = matchMedia('(prefers-reduced-motion: reduce)')
          preference.addEventListener(
            'change',
            () => {
              document.body.dataset.unpaused = String(!preference.matches)
            },
            { once: true },
          )
        })
        await page.emulateMedia({ reducedMotion: 'no-preference' })
        await page.waitForFunction(() => document.body.dataset.unpaused === 'true')
        await page.emulateMedia({ reducedMotion: 'reduce' })
      }
      await page.locator('#pause[aria-label*="Play"]').waitFor()
    }
    for (const id of ['intent', 'work', 'vision', 'world']) {
      await page.locator('.rail a[href="#' + id + '"]').tap()
      await verifyLevel(page, id)
      await page.waitForLoadState('networkidle')
      await page.waitForTimeout(220)
      const frame = await fingerprint(page)
      if (mode === 'initial') stills.set(id, frame)
      else assert.ok(stills.get(id) === frame, 'Wrong ' + id + ' still after ' + mode + ' pause')
    }
  }
  // The planet is smaller above the bridge. All six rooftops still
  // accept a direct tap, with the new route visible without animation.
  const globe = await page.locator('.signal').boundingBox()
  assert.ok(globe, 'Missing district selection in reduced motion')
  let before = await fingerprint(page)
  let count = 0
  for (const [u, v, name] of [
    [0.79, 0.74, 'Rose'],
    [0.17, 0.4, 'Sunny'],
    [0.32, 0.19, 'Mint'],
    [0.77, 0.2, 'Violet'],
    [0.24, 0.74, 'Blue'],
    [0.48, 0.75, 'Tangerine'],
  ]) {
    await page.touchscreen.tap(globe.x + u * globe.width, globe.y + v * globe.height)
    const text = await page.locator('#now').textContent()
    count++
    assert.ok(text.startsWith(name + ' adopted') && text.includes(count + ' of 6'), text)
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    const after = await fingerprint(page)
    assert.ok(before !== after, name + ' needs a visible still of the new checkpoint')
    before = after
  }
  await page.waitForTimeout(330)
  assert.ok(before === (await fingerprint(page)), 'Adoption must stay still in reduced motion')
  await page.locator('.signal').press('ArrowRight')
  assert.match(await page.locator('#now').textContent(), /selected/)
  await page.locator('.signal').press('Enter')
  assert.match(await page.locator('#now').textContent(), /6 of 6/)
  console.log('Six direct touch targets, stationary adoption and keyboard selection passed')
  await page.close()
  console.log('Space, initial scroll history and matching feature illustrations on pause passed')
}

async function checkShortSwipes(page) {
  await page.setViewportSize({ width: 390, height: 664 })
  await page.locator('.brand').tap()
  await verifyLevel(page, 'team')
  // Reproduce four short native scrolls on a reduced-motion phone.
  for (const id of levels.slice(1)) {
    await page.evaluate(() => scrollBy(0, 346))
    await page.locator('.rail a[aria-current][href="#' + id + '"]').waitFor()
    assert.equal(await page.locator('.copy').evaluate((el) => el.inert), false)
  }
  for (const id of levels.slice(0, -1).reverse()) {
    await page.keyboard.press('PageUp')
    await verifyLevel(page, id)
  }
  await page.keyboard.press('PageDown')
  await verifyLevel(page, 'intent')
  console.log('Reduced-motion short scrolls and keyboard steps passed')
}

async function checkSharing(page) {
  const button = page.locator('.signal')
  await button.press('ArrowRight')
  assert.match(await button.getAttribute('aria-label'), /Violet/)
  assert.equal(await page.locator('#now').textContent(), 'Violet selected.')
  await button.press('ArrowLeft')
  assert.match(await button.getAttribute('aria-label'), /Mint/)
  const districts = new Set()
  for (let n = 1; n <= 6; n++) {
    await button.press('Enter')
    const status = await page.locator('#now').textContent()
    assert.ok(status.includes(n + ' of 6 districts connected.'), status)
    assert.match(status, /adopted the review guide/)
    districts.add(status.split(' ')[0])
  }
  assert.equal(districts.size, 6, 'The keyboard must reach every district')
  await button.click()
  assert.match(await page.locator('#now').textContent(), /6 of 6/)
  console.log('Planet sharing by keyboard and pointer passed')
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
  await Promise.all([
    retry.waitForResponse((response) => response.url().endsWith('/arcology-small.webp') && response.ok()),
    (async () => {
      await retry.goto(origin + '/#vision', { waitUntil: 'domcontentloaded' })
      await verifyLevel(retry, 'vision')
      await filled(retry)
      await checkDirectory(retry)
    })(),
  ])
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
  await checkPosters()
  await checkReading()
  await checkLoading()
  await checkStills()
  const desktop = await openPage(false)
  await verifyLevel(desktop, 'team')
  await checkMotion(desktop)
  await desktop.locator('.relay').press('Enter')
  assert.match(await desktop.locator('#now').textContent(), /request through the team/)
  for (const id of ['intent', 'work', 'vision', 'world', 'team']) {
    await desktop.locator('.scroll').click()
    await verifyLevel(desktop, id)
    if (id === 'intent') await checkDirectory(desktop)
    if (id === 'vision') await checkDirectory(desktop, '.directory-trigger', 'outside')
    if (id === 'world') {
      await checkDirectory(desktop, '.story-link', 'close')
      await checkSharing(desktop)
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
    shot: +document.querySelector('.rail').style.getPropertyValue('--across'),
    inactive: document.querySelector('.copy').inert,
  }))
  assert.ok(overhead.inactive && overhead.shot > 0.87 && overhead.shot < 0.98, 'Missing the overhead road')
  await desktop.close()
  console.log('Desktop animation, shuffle, five levels, real workspaces and return passed')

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
  await phone.waitForFunction(() => document.activeElement?.id === 'intent-title')
  await checkDirectory(phone)
  await phone.goBack()
  await verifyLevel(phone, 'team')
  await phone.goForward()
  await verifyLevel(phone, 'intent')
  await phone.locator('.rail a[href="#world"]').press('Enter')
  await verifyLevel(phone, 'world')
  await phone.keyboard.press('Tab')
  assert.ok(
    await phone.locator('section:not([inert]) .action').evaluate((el) => el === document.activeElement),
    'Tab after keyboard navigation should reach the new level action',
  )
  await checkDirectory(phone, '.story-link')
  await checkDirectory(phone, '.story-link', 'reverse')
  await checkDirectory(phone, '.directory-trigger', 'reverse')
  // Back and forward navigate by anchor even after rotation. The
  // portrait position of level 3 is near the landscape document end.
  for (const id of levels) {
    await phone.locator('.rail a[href="#' + id + '"]').tap()
    await verifyLevel(phone, id)
    if (id === 'team') {
      await phone.locator('.directory-trigger').tap()
      await phone.locator('#workspaces').waitFor()
      await phone.touchscreen.tap(200, 510)
      await phone.locator('#workspaces').waitFor({ state: 'hidden' })
      await verifyLevel(phone, id)
    }
  }
  await phone.setViewportSize({ width: 844, height: 390 })
  await verifyLevel(phone, 'world')
  for (const id of ['vision', 'work', 'intent']) {
    await phone.goBack()
    await verifyLevel(phone, id)
    assert.equal(new URL(phone.url()).hash, '#' + id)
  }
  await phone.goForward()
  await verifyLevel(phone, 'work')
  await phone.setViewportSize({ width: 390, height: 844 })
  await verifyLevel(phone, 'work')
  await checkShortSwipes(phone)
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
      if (id === 'team') await checkDirectory(phone, '.directory-trigger', 'close')
      if (id === 'intent') await checkIntentLight(phone)
      if (id === 'world') await checkDirectory(phone, '.story-link')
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
        +document.querySelector('.rail').style.getPropertyValue('--across') > 0.22,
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
