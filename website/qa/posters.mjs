// The fallback is a print of the same drawings, including text on the paper.
// Use the studio’s renderer so static art and interactive art cannot diverge.
import {mkdir, writeFile} from 'node:fs/promises'
import path from 'node:path'
import {createServer} from 'vite'
import {localBrowser,scenes} from './site.mjs'

const out=process.env.OUT||'public/stills'
await mkdir(out,{recursive:true})
const studio=await createServer({logLevel:'error',server:{host:'127.0.0.1',port:4317,hmr:false}})
await studio.listen()
const browser=await localBrowser()
const page=await browser.newPage({viewport:{width:1000,height:800}})
page.on('pageerror',err=>console.error(err.stack))
const requested=process.argv.slice(2)
const pages=['source','vision','intake','decision','project','checks','astrid-marketing','astrid-dev','otto-dev']
try{
  for(const [index,name]of [...scenes,'opening',...pages].entries()){
    if(requested.length&&!requested.includes(name))continue
    const source=['org','vision','plan','review','improve','world','org'][index]
    const first=name==='opening'
    const flags=first?'scale=1&t=0':'scale=1.5&still'
    const j=pages.indexOf(name)
    if(j>=0){
      const what=j<6?'q='+j:'example='+(j-6)
      await page.goto(studio.resolvedUrls.local[0]+'qa/desk.html?still&scale=1.4&'+what)
      await page.waitForFunction(()=>!!window.paint)
    }else{
      await page.goto(studio.resolvedUrls.local[0]+'qa/studio.html?scene='+source+'&'+flags)
      await page.waitForFunction(()=>window.ready)
    }
    const bytes=await page.evaluate(first=>{
      const c=document.querySelector('canvas')
      return c.toDataURL('image/webp',first?.82:.895).split(',')[1]
    },first)
    const file=path.join(out,name+'.webp')
    const data=Buffer.from(bytes,'base64')
    if(!data.subarray(8,12).equals(Buffer.from('WEBP')))throw new Error('No WebP encoder available')
    console.log(file,Math.round(data.length/1024)+' KiB')
    await writeFile(file,data)
  }
}finally{
  await browser.close()
  await studio.close()
}
