import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
const dir = process.env.OUT || 'artifacts/screens'
await mkdir(dir, { recursive: true })
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
const page = await browser.newPage()
page.on('pageerror', console.error)
page.on('console', (m) => {
  if (m.type() === 'error') console.log(m.text())
})
await page.goto(process.env.URL || 'http://localhost:3030/', { waitUntil: 'networkidle' })
const viewports = (process.env.SIZES || '1440x900 390x844').split(' ')
for (const vp of viewports) {
  const [width, height] = vp.split('x').map(Number)
  await page.setViewportSize({ width, height })
  await page.waitForTimeout(170)
  for (const i of (process.env.LEVELS || '0 1 2 3 4').split(' ')) {
    await page.evaluate((i) => scrollTo(0, document.querySelectorAll('.anchors div')[i].offsetTop), +i)
    await page.waitForTimeout(i === '4' ? 3050 : 1580)
    await page.screenshot({ path: path.join(dir, vp + '-' + i + '.png') })
  }
}
await browser.close()
