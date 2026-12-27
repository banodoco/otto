// Blind viewing. Keep the actual figure geometry and remove only the page
// furniture. The reviewer sees the performance before seeing the pitch.
import { chromium } from 'playwright'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { existsSync } from 'node:fs'
import { mkdir } from 'node:fs/promises'
import path from 'node:path'
const output = process.env.OUT || 'artifacts/studies'
await mkdir(output, { recursive: true })
const phone = process.env.PHONE === '1'
const root = process.env.URL || 'http://localhost:3030/'
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
const fps = Number(process.env.FPS || 16)
const viewport = phone ? { width: 390, height: 844 } : { width: 1200, height: 750 }
const silent = '.copy,header,footer{visibility:hidden!important}'
const crop = phone ? 'crop=390:508:0:297' : 'crop=700:720:500:16'
const chapters = ['team', 'intent', 'work', 'vision', 'world']
try {
  for (const level of (process.env.LEVELS || '2 3 4').split(' ').map(Number)) {
    const page = await browser.newPage({ viewport, isMobile: phone, hasTouch: phone })
    page.on('pageerror', (err) => {
      throw err
    })
    const now = new Date('2026-04-04T10:00:00Z')
    await page.clock.install({ time: now })
    await page.clock.pauseAt(new Date(now.getTime() + 1000))
    await page.goto(root + '#' + chapters[level - 1], { waitUntil: 'networkidle' })
    await page.evaluate(() => document.fonts.ready)
    await page.addStyleTag({ content: silent })
    const cdp = await page.context().newCDPSession(page)
    const name = path.join(output, (phone ? 'phone' : 'wide') + '-' + level + '.mp4')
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
        '-vf',
        crop,
        '-vcodec',
        'libx264',
        '-threads',
        '2',
        '-preset',
        'veryfast',
        '-crf',
        '15',
        '-pix_fmt',
        'yuv420p',
        '-movflags',
        '+faststart',
        name,
      ],
      { stdio: ['pipe', 'ignore', 'inherit'] },
    )
    const end = once(enc, 'close')
    let code
    try {
      await page.clock.runFor(64)
      const length = Number(process.env.LENGTH || [4, 6, 7, 9, 5][level - 1])
      for (let i = 0; i < fps * length; i++) {
        await page.clock.runFor(Math.round((1000 * (i + 1)) / fps) - Math.round((1000 * i) / fps))
        const { data } = await cdp.send('Page.captureScreenshot', {
          format: 'jpeg',
          quality: 94,
          optimizeForSpeed: true,
        })
        if (!enc.stdin.write(Buffer.from(data, 'base64'))) await once(enc.stdin, 'drain')
      }
    } finally {
      enc.stdin.end()
      await page.close()
      code = (await end)[0]
    }
    if (code) throw new Error('Film could not be written')
    console.log(name)
  }
} finally {
  await browser.close()
}
