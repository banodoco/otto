// Fixed-time browser capture for the showcase. Use record.mjs for wall-clock QA.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
const mobile = process.env.PHONE === '1'
const ratio = mobile ? 2 : 1.5
const browser = await chromium.launch({
  executablePath:
    process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
  // The headless compositor captures its own scale even when page
  // emulation reports a higher DPR. Keep the two in step, without
  // resizing or clipping the document between frames.
  args: ['--force-device-scale-factor=' + ratio],
})
const dir = process.env.OUT || 'artifacts/film'
const output = path.join(dir, mobile ? 'otto-mobile.mp4' : 'otto.mp4')
const fps = 30
const length = Number(process.env.SECONDS_TO_RENDER || 44)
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
    '-vf',
    'scale=iw:ih:in_range=pc:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p',
    '-colorspace',
    'bt709',
    '-color_trc',
    'bt709',
    '-color_primaries',
    'bt709',
    '-color_range',
    'tv',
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
    deviceScaleFactor: ratio,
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
    const ms = Math.round((frame * 1000) / fps)
    const next = Math.round(((frame + 1) * 1000) / fps)
    if (ms % 4000 === 0) console.log(ms / 1000 + 's')
    await page.evaluate(
      ({ ms, next, mobile }) => {
        const at = (time) => ms <= time && time < next
        const figure = document.querySelector('figure')
        if (!mobile && ms >= 3680 && ms < 4920) {
          const { x, y, width, height } = figure.getBoundingClientRect()
          figure.dispatchEvent(
            new PointerEvent('pointermove', {
              clientX: x + width * (0.52 + 0.18 * Math.sin((ms - 3680) / 290)),
              clientY: y + height * 0.65,
            }),
          )
        }
        if (!mobile && at(4920)) figure.dispatchEvent(new PointerEvent('pointerleave'))
        if (!mobile && at(5200)) document.querySelector('#shuffle-button').click()
        const smooth = (n) => {
          const f = Math.min(1, Math.max(0, n))
          return f * f * (3 - 2 * f)
        }
        if (at(26240)) document.querySelector('#trial').click()
        const shot = Math.min(1, Math.max(0, (ms - 30560) / 7330))
        const passage = shot * 0.7 + 0.3 * smooth(shot)
        const [a, b, c, d, e] = [...document.querySelectorAll('.anchors div')].map((el) => el.offsetTop)
        // Phone viewers see the original gap close directly. The extra
        // beat on the island shows the courier returning to the team.
        const opening = mobile ? (ms - 4990) / 3710 : (ms - 7140) / 3030
        const target =
          (b - a) * smooth(opening) +
          (c - b) * smooth((ms - 13920) / 3460) +
          (d - c) * smooth((ms - 21120) / 2440)
        const y = Math.round(target + passage * (e - d))
        if (at(39520)) document.querySelector('.signal').click()
        if (y !== scrollY) {
          scrollTo(0, y)
          dispatchEvent(new Event('scroll'))
        }
      },
      { ms, next, mobile },
    )
    await page.clock.runFor(next - ms)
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
