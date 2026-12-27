// Downloadable, network-independent editions. Both pages, both sets of
// illustrations, the files and the ZIP travel together in a single document.
import {mkdir,readFile,writeFile,readdir} from 'node:fs/promises'
import path from 'node:path'

const out=process.env.OUT||'artifacts'
await mkdir(out,{recursive:true})
const data=async(file,mime)=>'data:'+mime+';base64,'+(await readFile('dist/'+file)).toString('base64')
const source=await readFile('dist/index.html','utf8')
const other=await readFile('dist/how-it-works/index.html','utf8')
const moduleTag=/<script type="module"[^>]+src="\.\/(assets\/[^"]+\.js)"[^>]*><\/script>/
const styleTag=/<link rel="stylesheet"[^>]+href="\.\/(assets\/[^"]+\.css)"[^>]*>/
const modulePath=moduleTag.exec(source)[1],stylePath=styleTag.exec(source)[1]
if(![modulePath,stylePath].every(asset=>other.includes('../'+asset)))throw new Error('Expected shared book assets')
const script=await readFile('dist/'+modulePath,'utf8')
let css=await readFile('dist/'+stylePath,'utf8')
const stills=[]
for(const name of await readdir('dist/stills')){
  if(!name.endsWith('.webp'))continue
  const key=name.slice(0,-5)
  stills.push('--still-'+key+':url('+await data('stills/'+name,'image/webp')+')')
}
if(stills.length!==16)throw new Error('Run npm run posters to render the fallback drawings')
css=css.replace(/url\((['"]?)\.\.\/stills\/([\w-]+)\.webp\1\)/g,'var(--still-$2)')
const licenses=[]
for(const name of await readdir('dist/licenses'))licenses.push(await readFile('dist/licenses/'+name,'utf8'))
const note='<template id="licenses">'+licenses.join('\n').replaceAll('&','&amp;').replaceAll('<','&lt;')+'</template>'

// With scripting disabled the second part follows the first. With scripting
// enabled we only mount the requested half, before the module runs.
const start=other.indexOf('<div class="guidebook">')
const end=other.indexOf('<dialog id="workspaces"')
if(start<0||end<=start)throw new Error('Missing How it works')
const guide=other.slice(start,end)
  .replace('id="pause"','id="guide-pause" hidden')
  .replaceAll('href="../"','href="#org"')
const pick=`<script>
  (()=>{
    const root=document.documentElement
    const params=new URLSearchParams(location.search)
    const half=document.querySelector('#how-it-works')
    if(params.has('how')){
      document.querySelector('.page').remove()
      document.querySelector('#status').remove()
      document.title='How Otto works'
      root.className='reading handbook'
      half.querySelectorAll('a[href="#org"]').forEach(a=>a.href='?home')
      const pause=document.querySelector('#guide-pause')
      pause.id='pause'
      pause.hidden=false
      half.replaceWith(...half.childNodes)
      if('inert' in HTMLElement.prototype && 'IntersectionObserver' in window){
        root.classList.add('inking','pending')
        window.addEventListener('error',()=>root.classList.remove('pending','inking'),{once:true})
      }
    }else{
      half.remove()
      document.querySelector('.how').href='?how'
    }
  })()
</script>`
css=css.replaceAll(':root.reading.handbook',':is(:root.reading.handbook,#how-it-works)')
const extra='#how-it-works{font-size:var(--body);margin-top:2em;border-top:1px solid #37210e33}#guide-pause{display:none}'
const html=source.replace('./otto.svg',await data('otto.svg','image/svg+xml'))
  .replace(styleTag,()=>'<style>'+css+extra+':root{'+stills.join(';')+'}</style>')
  .replace('href="./how-it-works/"','href="#how-it-works"')
  .replace('<dialog id="workspaces"',()=>'<div class="handbook" id="how-it-works">'+guide+'</div>\n  <dialog id="workspaces"')
  .replace('</body>',()=>note+pick+'</body>')
const reading=html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'')
  .replaceAll('<dialog id=','<aside id=').replaceAll('</dialog>','</aside>')
  .replace('<aside id="records"','<aside style="display:none" id="records"')
  .replace('</style>','#records:has(:target){display:block!important}</style>')
const interactive=html.replace(moduleTag,()=>'<script type="module" data-book>'+script.replaceAll('</script','<\\/script')+'</script>')
for(const [file,body] of [['Otto.html',interactive],['Otto-reading.html',reading]]){
  if(/(?:src|href)=["']\.\.?\/|\.\.\/stills\//.test(body))throw new Error('Unbundled reference in '+file)
  if(file.includes('reading')?body.includes('<script'):!body.includes('type="module" data-book'))throw new Error('Unexpected script in '+file)
  await writeFile(path.join(out,file),body)
  console.log(file,Math.round(body.length/1024)+' KiB')
}
