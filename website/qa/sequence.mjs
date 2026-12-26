// Lay out original film frames for a single-page visual check, without
// touching the live experience or adding the presentation to its payload.
import { chromium } from 'playwright'
import { existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import path from 'node:path'
import { promisify } from 'node:util'
import { execFile } from 'node:child_process'
const run = promisify(execFile)
const dir = process.env.OUT || 'artifacts/film'
const font = async (file) =>
  'data:font/woff2;base64,' + (await readFile('node_modules/' + file + '.woff2')).toString('base64')
const sans = await font('@fontsource-variable/inter/files/inter-latin-wght-normal')
const mono = await font('@fontsource/ibm-plex-mono/files/ibm-plex-mono-latin-500-normal')
const logo = (await readFile('index.html', 'utf8')).match(/<a class="brand"[^>]+>\s*(<svg[^]*?<\/svg>)/)[1]
const sheet = async (name, moments, width) => {
  const film = path.join(dir, name + '.mp4')
  const result = []
  for (const [stamp, caption] of moments) {
    const { stdout } = await run(
      'ffmpeg',
      [
        '-loglevel',
        'error',
        '-threads',
        '1',
        '-ss',
        String(stamp),
        '-i',
        film,
        '-vf',
        'scale=' + width + ':-2:flags=lanczos',
        '-frames:v',
        '1',
        '-f',
        'image2pipe',
        '-vcodec',
        'mjpeg',
        '-q:v',
        '2',
        'pipe:1',
      ],
      { encoding: 'buffer', maxBuffer: 8 * 1024 * 1024 },
    )
    const time = stamp.toFixed(2).padStart(5, '0')
    result.push(
      `<figure><img alt="${caption}" src="data:image/jpeg;base64,${stdout.toString('base64')}"><figcaption>${caption}<span>00:${time}</span></figcaption></figure>`,
    )
  }
  return result.join('')
}
const wide = await sheet(
  'otto',
  [
    [2.26, 'The wrong turn'],
    [8.71, 'A perfect fit'],
    [13.32, 'The shared plan'],
    [16.4, 'Outlying islands'],
    [19.1, 'A review request'],
    [20.95, 'The proposed change'],
    [27.6, 'Repairing the link'],
    [37.94, 'Both can cross'],
    [42.69, 'A familiar face'],
  ],
  960,
)
const narrow = await sheet(
  'otto-mobile',
  [
    [1.01, 'Team'],
    [11.77, 'Intent'],
    [21.37, 'Review'],
    [32.98, 'Reuse'],
    [36.93, 'The bridge'],
    [48.16, 'Adoption'],
  ],
  456,
)
const browser = await chromium.launch({
  executablePath: process.env.CHROMIUM || (existsSync('/usr/bin/chromium') ? '/usr/bin/chromium' : undefined),
})
try {
  const page = await browser.newPage({ viewport: { width: 1544, height: 1040 }, deviceScaleFactor: 2 })
  await page.setContent(`<!doctype html><html lang="en"><title>Otto · Motion study</title><style>
    @font-face{font-family:Inter;src:url(${sans})}
    @font-face{font-family:Mono;src:url(${mono})}
    *{box-sizing:border-box}
    body{margin:0;padding:54px;background:#070818;color:#f6f7ff;font:500 18px Inter}
    header,figcaption{display:flex;align-items:center;justify-content:space-between}
    header{padding-bottom:22px;border-bottom:1px solid #303344}
    svg{width:93px}
    header div,span{font:500 14px Mono;letter-spacing:.035em;text-transform:uppercase;color:#b9bdd4}
    header div{color:#69f7c7}
    h1{font-size:58px;font-weight:625;margin:30px 0 34px;letter-spacing:-.06em}
    i{color:#60f6c4;font-style:normal}
    section{display:grid;grid-template-columns:repeat(3,1fr);gap:30px 20px}
    figure{margin:0;min-width:0}img{border:1px solid #262940;display:block;width:100%}
    figcaption{padding:10px 0 0;letter-spacing:-.02em}
    footer{margin-top:42px;padding-top:32px;border-top:1px solid #303344;display:grid;grid-template-columns:repeat(6,1fr);gap:20px}
    footer figcaption{font-size:16px}
  </style><body><header>${logo}<div>Motion study &nbsp; / &nbsp; 00:51</div></header>
   <h1>From six pieces to a world<i>.</i></h1>
   <section>${wide}</section><footer>${narrow}</footer></body></html>`)
  await page.evaluate(async () => {
    await document.fonts.ready
    await Promise.all([...document.images].map((img) => img.decode()))
  })
  await page.screenshot({ path: path.join(dir, 'sequence.jpg'), fullPage: true, quality: 94 })
} finally {
  await browser.close()
}
