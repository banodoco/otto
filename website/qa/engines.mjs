// Exercise a real transition and the reduced-motion interaction path in other engines.
// Point URL at a local server or at a file: URL for the standalone document.
import { chromium, firefox, webkit } from 'playwright'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import assert from 'node:assert/strict'

const source = process.env.URL || 'http://127.0.0.1:3030/'
const out = process.env.OUT || 'artifacts/engines'
const engines = { webkit, firefox, chromium }
await mkdir(out, { recursive: true })
for (const name of (process.env.ENGINES || 'webkit,firefox').split(',')) {
  const browser = await engines[name].launch(
    name === 'chromium' ? { executablePath: process.env.CHROMIUM } : {},
  )
  try {
    console.log(name, browser.version())
    for (const phone of [false, true]) {
      const viewport = phone ? { width: 390, height: 844 } : { width: 1366, height: 768 }
      const page = await browser.newPage({
        viewport,
        ...(name !== 'firefox' ? { isMobile: phone } : {}),
        hasTouch: phone,
        reducedMotion: phone ? 'reduce' : 'no-preference',
      })
      const errors = []
      const label = name + '-' + viewport.width
      page.setDefaultTimeout(14000)
      page.on('pageerror', (e) => errors.push(e.message))
      page.on('response', (r) => {
        if (r.status() >= 400) errors.push(r.url())
      })
      page.on('requestfailed', (r) => errors.push(r.url().slice(0, 125) + ' ' + r.failure()?.errorText))
      page.on('request', (r) => {
        if (new URL(r.url()).origin !== new URL(source).origin)
          errors.push('Unexpected request ' + r.url().slice(0, 125))
      })
      const shot = (frame) =>
        page.screenshot({ path: path.join(out, label + '-' + frame + '.jpg'), quality: 90 })
      const activate = (q) => (phone ? page.locator(q).tap() : page.locator(q).click())
      const rest = async (n) => {
        await page.waitForFunction(
          (n) =>
            document.querySelector('.stage').dataset.level === String(n) &&
            Math.abs(document.querySelectorAll('.anchors div')[n - 1].getBoundingClientRect().top) < 3 &&
            !document.querySelector('.copy').inert &&
            getComputedStyle(document.querySelector('.copy')).opacity === '1',
          n,
        )
        // The text changes halfway through a moving shot. Give the camera
        // time to reach the new chapter before checking for blank artwork.
        if (!phone && n !== 5) await page.waitForTimeout(1400)
        await page.waitForFunction(() => {
          const el = document.querySelector('#cast')
          if (el.style.visibility === 'hidden') return false
          const sample = document.createElement('canvas')
          sample.width = sample.height = 96
          const c = sample.getContext('2d')
          c.drawImage(el, 0, 0, 96, 96)
          const data = c.getImageData(0, 0, 96, 96).data
          let count = 0
          for (let i = 3; i < data.length; i += 4) if (data[i] > 180) count++
          return count > data.length / (4 * 27)
        })
        await shot(n)
      }
      try {
        await page.goto(source, { waitUntil: 'networkidle' })
        await rest(1)
        await activate('.drop')
        await rest(2)
        await activate('.directory-trigger')
        const menu = page.locator('#workspaces')
        await menu.waitFor()
        assert.equal(await menu.locator('a').count(), 7)
        assert.match(await menu.innerText(), /private/i)
        await shot('menu')
        await activate('.close')
        await menu.waitFor({ state: 'hidden' })
        await activate('.rail [href="#work"]')
        await rest(3)
        await activate('.scroll')
        await rest(4)
        await activate('.rail [href="#world"]')
        if (!phone) {
          await page.locator('#voyage').waitFor()
          await page.waitForFunction(
            () => +document.querySelector('.rail').style.getPropertyValue('--across') > 0.39,
          )
          await shot('road')
        }
        await rest(5)
        await activate('.signal')
        assert.match(await page.locator('#now').textContent(), /adopted the review guide/)
        if (phone) await shot('adoption')
        await activate('.story-link')
        await menu.waitFor()
        await shot('end-menu')
        await page.keyboard.press('Escape')
        await menu.waitFor({ state: 'hidden' })
        await activate('.brand')
        await rest(1)
        assert.deepEqual(errors, [])
        console.log(label, 'all levels, both menu triggers and return passed')
      } catch (e) {
        console.error(
          label,
          errors,
          await page
            .evaluate(() => [location.hash, scrollY, document.querySelector('.stage')?.dataset.level])
            .catch(() => null),
        )
        await shot('error').catch(() => {})
        throw e
      } finally {
        await page.close()
      }
    }
  } finally {
    await browser.close()
  }
}
