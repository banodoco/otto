// Fixed-time browser capture for the showcase. Use record.mjs for wall-clock QA.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
const mobile = process.env.PHONE === '1'
const ratio = process.env.FAST ? 1 : mobile ? 2 : 1.5
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
  // The headless compositor captures its own scale even when page
  // emulation reports a higher DPR. Keep the two in step, without
  // resizing or clipping the document between frames.
  args: ['--force-device-scale-factor=' + ratio],
})
const dir = process.env.OUT || 'artifacts/film'
const output = path.join(dir, mobile ? 'otto-mobile.mp4' : 'otto.mp4')
const fps = Number(process.env.FPS || (process.env.FAST ? 12 : 30))
const length = Number(process.env.SECONDS_TO_RENDER || 51)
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
let code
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
  if (process.env.BLIND)
    await page.addStyleTag({ content: '.copy,header,footer{visibility:hidden!important}' })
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
        // Once the world has greeted you, send the guide to one
        // district. The same interaction is available on touch screens.
        if ((!mobile && at(43990)) || at(44750)) {
          const { x, y, width, height } = figure.getBoundingClientRect()
          const button = figure.querySelector('.signal')
          if (!button.offsetWidth) throw new Error('The district controls have not appeared')
          button.dispatchEvent(
            new MouseEvent(at(44750) ? 'click' : 'pointermove', {
              bubbles: true,
              detail: 1,
              clientX: x + width * (mobile ? 0.79 : 0.189),
              clientY: y + height / 2 + width * (mobile ? 0.212 : -0.084),
            }),
          )
        }
        if (at(49270)) figure.dispatchEvent(new PointerEvent('pointerleave'))
        const smooth = (n) => {
          const f = Math.min(1, Math.max(0, n))
          return f * f * (3 - 2 * f)
        }
        const shot = Math.min(1, Math.max(0, (ms - 33650) / 7910))
        const passage = shot * 0.7 + 0.3 * smooth(shot)
        const [a, b, c, d, e] = [...document.querySelectorAll('.anchors div')].map((el) => el.offsetTop)
        // Phone viewers see the original gap close directly. The extra
        // beat on the island gives the last arrival time to take a bow.
        const first = mobile ? 4880 : 7270
        const lock = mobile ? 6580 : 8530
        const opening =
          0.477 * smooth((ms - first) / (lock - first)) + 0.523 * smooth((ms - lock - 310) / 1860)
        const target =
          (b - a) * opening + (c - b) * smooth((ms - 14810) / 3800) + (d - c) * smooth((ms - 22710) / 3500)
        const y = Math.round(target + passage * (e - d))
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
  code = (await end)[0]
}
if (code) throw new Error('ffmpeg returned ' + code)
