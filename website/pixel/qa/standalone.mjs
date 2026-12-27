// Bundle the production page as two local documents. Both contain their
// own fonts and stills. Only the interactive file carries the renderer.
import { mkdir, readFile, writeFile, readdir } from 'node:fs/promises'
import path from 'node:path'
const dir = process.env.OUT || 'artifacts'
await mkdir(dir, { recursive: true })
const data = async (file, type) =>
  'data:' + type + ';base64,' + (await readFile('dist/' + file)).toString('base64')
const assets = await readdir('dist/assets')
let html = await readFile('dist/index.html', 'utf8')
const script = await readFile('dist/assets/' + assets.find((file) => file.endsWith('.js')), 'utf8')
for (const file of assets.filter((name) => name.includes('.woff'))) {
  html = html.replaceAll('./assets/' + file, await data('assets/' + file, 'font/' + file.split('.').pop()))
}
const art = {}
for (const file of await readdir('dist/art')) {
  if (file.endsWith('.webp')) art[file.slice(0, -5)] = await data('art/' + file, 'image/webp')
}
const licenses = []
for (const file of await readdir('dist/licenses'))
  licenses.push(await readFile('dist/licenses/' + file, 'utf8'))
html = html
  .replace(/<link rel="preload"[^>]+>/g, '')
  .replace('./otto.svg', await data('otto.svg', 'image/svg+xml'))
  .replace(/url\((['"]?)(?:\.\/)?art\/([\w-]+)\.webp\1\)/g, (_, _quote, key) => {
    if (!art[key]) throw new Error('Missing illustration ' + key)
    return 'url(' + art[key] + ')'
  })
  .replace(
    '</body>',
    () =>
      '<template id="font-licenses">' +
      licenses.join('\n').replaceAll('&', '&amp;').replaceAll('<', '&lt;') +
      '</template></body>',
  )
const reading = html
  .replace(/<link rel="expect"[^>]+>/g, '')
  .replace(/<script\b[^>]*>[\s\S]*?<\/script>/g, '')
// The poses are already in the stylesheet. The renderer can read the
// detailed textures immediately, so it also skips the miniature atlas.
for (const key of Object.keys(art)) {
  if (key.startsWith('read-') || key === 'overview') delete art[key]
}
const interactive = html.replace(
  /<script type="module"[^>]*><\/script>/,
  () => '<script type="module">window.OTTO_ART=' + JSON.stringify(art) + ';\n' + script + '</script>',
)
if (!interactive.includes('window.OTTO_ART=') || reading.includes('<script')) {
  throw new Error('Failed to isolate the renderer')
}
for (const [file, contents] of [
  ['Otto.html', interactive],
  ['Otto-reading.html', reading],
]) {
  if (contents.includes('./assets/') || /url\(['"]?(?:\.\/)?art\//.test(contents)) {
    throw new Error(file + ' still references an external asset')
  }
  await writeFile(path.join(dir, file), contents)
}
