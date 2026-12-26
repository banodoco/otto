import { chromium } from 'playwright'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { existsSync } from 'node:fs'
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
const dir = process.env.OUT || 'artifacts/recordings'
await mkdir(dir, { recursive: true })
const views = process.env.VIEW === 'phone' ? [true] : process.env.VIEW === 'desktop' ? [false] : [false, true]
for (const mobile of views) {
  const size = mobile ? { width: 390, height: 844 } : { width: 1280, height: 800 }
  const name = mobile ? 'phone' : 'desktop'
  const context = await browser.newContext({
    viewport: size,
    recordVideo: { dir, size },
    isMobile: mobile,
    hasTouch: mobile,
  })
  const page = await context.newPage()
  page.on('pageerror', console.error)
  await page.goto(process.env.URL || 'http://localhost:3030/', { waitUntil: 'networkidle' })
  const hold = (ms) => page.waitForTimeout(ms)
  await hold(3850)
  if (!mobile) {
    const box = await page.locator('figure').boundingBox()
    for (const [x, y] of [
      [0.5, 0.07],
      [0.56, 0.12],
      [0.2, 0.32],
    ]) {
      await page.mouse.move(box.x + box.width * x, box.y + box.height * y, { steps: 8 })
      await hold(360)
    }
  }
  if (!mobile) {
    await page.locator('#shuffle-button').click()
    await hold(980)
    await page.locator('.relay').click()
    await hold(2230)
  }
  async function scroll(n, duration) {
    await page.evaluate(
      ({ n, duration }) =>
        new Promise((resolve) => {
          const from = scrollY,
            distance = document.querySelectorAll('.anchors div')[n].offsetTop - from
          const start = performance.now()
          function move(t) {
            const x = Math.min((t - start) / duration, 1)
            scrollTo(0, from + distance * (x * x * (3 - 2 * x)))
            if (x < 1) requestAnimationFrame(move)
            else resolve()
          }
          requestAnimationFrame(move)
        }),
      { n, duration },
    )
  }
  for (const n of [1, 2, 3, 4]) {
    await scroll(n, [0, 3180, 3670, 3100, 7480][n])
    if (n === 4)
      await page.waitForFunction(
        () =>
          document.querySelector('.stage').dataset.level === '5' &&
          getComputedStyle(document.querySelector('.copy')).opacity > 0.99,
      )
    await hold([0, 5020, 6090, 8840, 2980][n])
    if (n === 4) {
      const globe = await page.locator('figure').boundingBox()
      for (const [u, v] of [
        [0.77, 0.712],
        [0.193, 0.403],
      ]) {
        const x = globe.x + globe.width * u
        const y = globe.y + globe.height * 0.5 + globe.width * (v - 0.5)
        if (mobile) await page.touchscreen.tap(x, y)
        else {
          await page.mouse.move(x, y, { steps: 10 })
          await hold(265)
          await page.mouse.click(x, y)
        }
        await hold(5440)
      }
      await page.locator('.story-link').click()
      await hold(3900)
      if (mobile) await page.locator('#workspaces .close').tap()
      else await page.keyboard.press('Escape')
      await hold(720)
    }
  }
  await scroll(2, 3590)
  await hold(600)
  await page.locator('.brand').click()
  await hold(5250)
  const video = page.video()
  await context.close()
  await video.saveAs(path.join(dir, name + '.webm'))
  await video.delete()
  console.log(name, 'ready')
}
await browser.close()
