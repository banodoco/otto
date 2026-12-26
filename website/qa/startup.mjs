// Cold visits to the production HTML. Simulate a constrained connection,
// measure the initial paint and watch for shifts as the pixel title loads.
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { chromium } from 'playwright'
import { preview } from 'vite'

const runs = Number(process.env.RUNS ?? 3)
assert(Number.isInteger(runs) && runs > 0, 'RUNS must be a positive integer')
const server = process.env.URL
  ? null
  : await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const url = process.env.URL || 'http://127.0.0.1:' + server.httpServer.address().port
let browser
try {
  browser = await chromium.launch({
    executablePath:
      process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
  })
  for (const [width, height, deviceScaleFactor] of [
    [390, 844, 3],
    [1280, 800, 1],
  ]) {
    const phone = width === 390
    for (let run = 1; run <= runs; run++) {
      const context = await browser.newContext({
        viewport: { width, height },
        isMobile: phone,
        hasTouch: phone,
        deviceScaleFactor,
      })
      const page = await context.newPage()
      const errors = []
      page.on('pageerror', (e) => errors.push(e.message))
      page.on('response', (r) => {
        if (r.status() >= 400) errors.push(r.url())
      })
      const session = await context.newCDPSession(page)
      await session.send('Network.enable')
      await session.send('Network.setCacheDisabled', { cacheDisabled: true })
      await session.send('Network.emulateNetworkConditions', {
        offline: false,
        latency: 150,
        downloadThroughput: 1_600_000 / 8,
        uploadThroughput: 740_000 / 8,
        connectionType: 'cellular4g',
      })
      if (phone) await session.send('Emulation.setCPUThrottlingRate', { rate: 4 })
      await page.addInitScript(() => {
        const stats = (window.ottoStartup = { largest: 0, shift: 0, ready: 0 })
        new PerformanceObserver((records) => {
          for (const entry of records.getEntries()) stats.largest = entry.startTime
        }).observe({ type: 'largest-contentful-paint', buffered: true })
        new PerformanceObserver((records) => {
          for (const entry of records.getEntries()) if (!entry.hadRecentInput) stats.shift += entry.value
        }).observe({ type: 'layout-shift', buffered: true })
        document.addEventListener('DOMContentLoaded', () => {
          const button = document.querySelector('#shuffle-button')
          requestAnimationFrame(function tick() {
            if (button.disabled) requestAnimationFrame(tick)
            else stats.ready = performance.now()
          })
        })
      })
      await page.goto(url, { waitUntil: 'networkidle' })
      await page.evaluate(() => document.fonts.ready)
      await page.waitForFunction(() => window.ottoStartup.ready > 0)
      await page.waitForTimeout(380)
      const result = await page.evaluate(() => {
        const { largest, shift, ready } = window.ottoStartup
        const overview = performance
          .getEntriesByType('resource')
          .find((e) => e.name.endsWith('/art/overview.webp'))
        return {
          firstContentMs: Math.round(performance.getEntriesByName('first-contentful-paint')[0].startTime),
          largestContentMs: Math.round(largest),
          shuffleReadyMs: Math.round(ready),
          overviewMs: overview ? Math.round(overview.responseEnd) : null,
          layoutShift: Number(shift.toFixed(5)),
        }
      })
      assert.deepEqual(errors, [])
      console.log(JSON.stringify({ width, height, run, ...result }))
      await context.close()
    }
  }
} finally {
  await browser?.close()
  await server?.close()
}
