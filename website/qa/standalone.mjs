// Bundle the production document as one local HTML file, with no server.
// Inlining is reserved for downloads. Keep lazy loading for hosted pages.
import { mkdir, readFile, writeFile, readdir } from 'node:fs/promises'
import path from 'node:path'
const dir = process.env.OUT || 'artifacts'
await mkdir(dir, { recursive: true })
const data = async (file, type) =>
  'data:' + type + ';base64,' + (await readFile('dist/' + file)).toString('base64')
const assets = await readdir('dist/assets')
const bundle = (ext) => readFile('dist/assets/' + assets.find((file) => file.endsWith(ext)), 'utf8')
let css = await bundle('.css')
for (const file of assets.filter((name) => name.includes('.woff'))) {
  css = css.replaceAll('/assets/' + file, await data('assets/' + file, 'font/' + file.split('.').pop()))
}
const art = {}
for (const file of await readdir('dist/art')) {
  if (file.endsWith('.webp')) art[file.slice(0, -5)] = await data('art/' + file, 'image/webp')
}
let html = await readFile('dist/index.html', 'utf8')
const script = await bundle('.js')
html = html
  .replace(/<link rel="preload"[^>]+>/g, '')
  .replace('/otto.svg', await data('otto.svg', 'image/svg+xml'))
  .replace(/<link rel="stylesheet"[^>]*>/, () => '<style>' + css + '</style>')
  .replace(
    /<script type="module"[^>]*><\/script>/,
    () => '<script type="module">window.OTTO_ART=' + JSON.stringify(art) + ';\n' + script + '</script>',
  )
const licenses = []
for (const file of await readdir('dist/licenses'))
  licenses.push(await readFile('dist/licenses/' + file, 'utf8'))
html = html.replace(
  '</body>',
  () =>
    '<template id="font-licenses">' +
    licenses.join('\n').replaceAll('&', '&amp;').replaceAll('<', '&lt;') +
    '</template></body>',
)
await writeFile(path.join(dir, 'Otto.html'), html)
