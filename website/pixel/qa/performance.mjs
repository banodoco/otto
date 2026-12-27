// Measure timestamp deltas during a foreground scroll in Chromium, separately
// from video encoding. These measure rAF delivery, not GPU presentation.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { preview } from 'vite'
const server = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
try {
  for (const [width, height, deviceScaleFactor] of [
    [1440, 900, 1],
    [390, 844, 3],
  ]) {
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor,
      isMobile: width < 600,
    })
    await page.goto('http://127.0.0.1:' + server.httpServer.address().port, { waitUntil: 'networkidle' })
    const report = await page.evaluate(async () => {
      const bytes = () =>
        performance.getEntriesByType('resource').reduce((n, r) => n + r.encodedBodySize, 0) +
        performance.getEntriesByType('navigation')[0].encodedBodySize
      const startBytes = bytes()
      const deltas = []
      const before = performance.now()
      const longTasks = []
      const observer = new PerformanceObserver((list) =>
        longTasks.push(...list.getEntries().map((t) => Math.round(t.duration))),
      )
      observer.observe({ type: 'longtask' })
      await new Promise((resolve) => {
        const stops = [...document.querySelectorAll('.anchors div')].map((el) => el.offsetTop)
        let last
        function animate(t) {
          if (last !== undefined) deltas.push(t - last)
          last = t
          const p = Math.min(4, Math.max(0, (t - before) / 2100))
          const i = Math.min(Math.floor(p), 3)
          scrollTo(0, stops[i] + (p - i) * (stops[i + 1] - stops[i]))
          if (p < 4 || t - before < 9600) requestAnimationFrame(animate)
          else resolve()
        }
        requestAnimationFrame(animate)
      })
      observer.disconnect()
      deltas.sort((a, b) => a - b)
      return {
        startBytes,
        totalBytes: bytes(),
        frames: deltas.length,
        p50ms: deltas[Math.floor(deltas.length / 2)].toFixed(1),
        p95ms: deltas[Math.floor(deltas.length * 0.95)].toFixed(1),
        gapsOver50ms: deltas.filter((t) => t > 50.2).length,
        longTasks,
      }
    })
    console.log(width + '×' + height, report)
    await page.close()
  }
} finally {
  await browser.close()
  await server.close()
}
