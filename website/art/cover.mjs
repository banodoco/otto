// Capture the hero ahead of script delivery, then a short picture book
// for file viewers with scripting disabled. Run after building the site.
// Requires ImageMagick 7 and Playwright's browser or Chromium.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { execFileSync } from 'node:child_process'
import { preview } from 'vite'

const server = await preview({ preview: { host: '127.0.0.1', port: 0, open: false } })
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
try {
  for (const [width, height] of [
    [1152, 720],
    [390, 844],
  ]) {
    const page = await browser.newPage({ viewport: { width, height }, reducedMotion: 'reduce' })
    await page.goto('http://127.0.0.1:' + server.httpServer.address().port, { waitUntil: 'networkidle' })
    const save = async (id, file, ...args) => {
      const png = await page.locator('#' + id).evaluate((el) => el.toDataURL().split(',')[1])
      execFileSync('magick', ['png:-', ...args, 'src/first/' + file + '.webp'], {
        input: Buffer.from(png, 'base64'),
      })
    }
    if (width > height) {
      // Preserve whole pixel edges. The faint radial glow fades in with motion.
      await save(
        'cast',
        'team',
        '-channel',
        'A',
        '-threshold',
        '42%',
        '+channel',
        '+dither',
        '-colors',
        '60',
        '-define',
        'webp:lossless=true',
        '-quality',
        '96',
      )
      await save('night', 'sky', '-sample', '312x', '-quality', '76')
    } else
      await save(
        'night',
        'portrait',
        '+dither',
        '-colors',
        '56',
        '-define',
        'webp:lossless=true',
        '-quality',
        '96',
      )
    await page.close()
  }
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  await page.goto('http://127.0.0.1:' + server.httpServer.address().port, { waitUntil: 'networkidle' })
  for (const id of ['team', 'intent', 'work', 'vision', 'world']) {
    await page.locator('.rail a[href="#' + id + '"]').click()
    await page.locator('#' + id + '-title').waitFor()
    await page.waitForLoadState('networkidle')
    await page.evaluate(() => document.fonts.ready)
    // Let the texture decoder commit its final frame.
    await page.waitForTimeout(510)
    const png = await page.locator('#cast').evaluate((el) => el.toDataURL().split(',')[1])
    execFileSync(
      'magick',
      ['png:-', '-resize', '760x760>', '-quality', '83', 'public/art/read-' + id + '.webp'],
      {
        input: Buffer.from(png, 'base64'),
      },
    )
  }
  await page.close()
} finally {
  await browser.close()
  await server.close()
}
