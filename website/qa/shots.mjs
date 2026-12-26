// Capture ordinary resting views, or a full set of still illustrations
// that includes the crossing in front of the planet. No hidden page API.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'

const dir = process.env.OUT || 'artifacts/screens'
await mkdir(dir, { recursive: true })
const stills = process.env.STILLS === '1'
const ratio = Number(process.env.DPR || 1)
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
  args: ['--force-device-scale-factor=' + ratio],
})
try {
  const viewports = (process.env.SIZES || '1440x900 390x844').split(' ')
  for (const vp of viewports) {
    const [width, height] = vp.split('x').map(Number)
    const page = await browser.newPage({
      viewport: { width, height },
      deviceScaleFactor: ratio,
      isMobile: width < 560,
      reducedMotion: stills ? 'reduce' : 'no-preference',
    })
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('response', (r) => {
      if (r.status() >= 400) errors.push(r.url())
    })
    await page.goto(process.env.URL || 'http://localhost:3030/', { waitUntil: 'networkidle' })
    await page.evaluate(() => document.fonts.ready)
    for (const i of (process.env.LEVELS || '0 1 2 3 4').split(' ')) {
      await page.evaluate((i) => scrollTo(0, document.querySelectorAll('.anchors div')[i].offsetTop), +i)
      await page
        .locator('.stage[data-level="' + (+i + 1) + '"]:not([data-staging]) .copy:not([inert])')
        .waitFor()
      await page.waitForLoadState('networkidle')
      await page.waitForTimeout(stills ? 240 : i === '4' ? 1760 : 1100)
      const name = path.join(dir, vp + '-' + i)
      await page.screenshot(stills ? { path: name + '.jpg', quality: 96 } : { path: name + '.png' })
    }
    await page.close()
    if (errors.length) throw Error(errors.join('\n'))
    console.log(vp, ratio + 'x', stills ? 'still' : 'animated')
  }
} finally {
  await browser.close()
}
