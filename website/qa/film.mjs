// Fixed-time browser capture for the showcase. Use record.mjs for wall-clock QA.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
const mobile = process.env.PHONE === '1'
const dir = process.env.OUT || 'artifacts/film'
const output = path.join(dir, mobile ? 'otto-mobile.mp4' : 'otto.mp4')
const fps = 25
const length = Number(process.env.SECONDS_TO_RENDER || 32)
await mkdir(dir, { recursive: true })
const enc = spawn(
  'ffmpeg',
  [
    '-hide_banner',
    '-loglevel',
    'error',
    '-y',
    '-f',
    'image2pipe',
    '-framerate',
    String(fps),
    '-vcodec',
    'mjpeg',
    '-i',
    '-',
    '-an',
    '-vcodec',
    'libx264',
    '-threads',
    '2',
    '-preset',
    'veryfast',
    '-crf',
    '16',
    '-pix_fmt',
    'yuv420p',
    '-movflags',
    '+faststart',
    output,
  ],
  { stdio: ['pipe', 'ignore', 'inherit'] },
)
const end = once(enc, 'close')
try {
  const size = mobile ? { width: 390, height: 844 } : { width: 1280, height: 800 }
  const page = await browser.newPage({
    viewport: size,
    deviceScaleFactor: mobile ? 2 : 1,
    isMobile: mobile,
  })
  page.on('pageerror', (err) => {
    throw err
  })
  const base = new Date('2026-01-01T10:00:00Z')
  await page.clock.install({ time: base })
  await page.clock.pauseAt(new Date(base.getTime() + 1000))
  await page.goto(process.env.URL || 'http://localhost:3030/', { waitUntil: 'networkidle' })
  await page.evaluate(() => document.fonts.ready)
  const cdp = await page.context().newCDPSession(page)
  const snap = async () => {
    const result = await cdp.send('Page.captureScreenshot', {
      format: 'jpeg',
      quality: 96,
      optimizeForSpeed: true,
    })
    if (!enc.stdin.write(Buffer.from(result.data, 'base64'))) await once(enc.stdin, 'drain')
  }
  // Master the real site's native scroll, hover and shuffle with a fixed
  // browser clock so the encoder does not affect camera speed.
  await page.clock.runFor(64)
  for (let frame = 0; frame < length * fps; frame++) {
    const ms = (frame * 1000) / fps
    if (ms % 4000 === 0) console.log(ms / 1000 + 's')
    await page.evaluate((ms) => {
      const figure = document.querySelector('figure')
      if (ms >= 700 && ms < 1900) {
        const { x, y, width, height } = figure.getBoundingClientRect()
        figure.dispatchEvent(
          new PointerEvent('pointermove', {
            clientX: x + width * (0.42 + 0.2 * Math.sin((ms - 700) / 300)),
            clientY: y + height * 0.135,
          }),
        )
      } else if (ms === 1920) figure.dispatchEvent(new PointerEvent('pointerleave'))
      if (ms === 2440) document.querySelector('#shuffle-button').click()
      const smooth = (n) => {
        const f = Math.min(1, Math.max(0, n))
        return f * f * (3 - 2 * f)
      }
      const target =
        smooth((ms - 4920) / 2740) +
        smooth((ms - 11680) / 2070) +
        smooth((ms - 17920) / 2160) +
        smooth((ms - 24800) / 2940)
      const y = Math.round(target * document.querySelector('#intent').offsetTop)
      if (y !== scrollY) {
        scrollTo(0, y)
        dispatchEvent(new Event('scroll'))
      }
    }, ms)
    await page.clock.runFor(40)
    await page.evaluate((ms) => {
      for (const effect of document.getAnimations()) {
        if (effect.filmStart === undefined) {
          effect.pause()
          effect.filmStart = ms
        }
        effect.currentTime = ms - effect.filmStart
      }
    }, ms)
    await snap()
  }
} finally {
  enc.stdin.end()
  await browser.close()
  const [code] = await end
  if (code) throw new Error('ffmpeg returned ' + code)
}
