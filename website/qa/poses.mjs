// Lay out closely spaced poses in a contact sheet. No faster or slower version
// of the scene is needed to inspect timing, e.g. FROM=2.7 TO=4 node qa/poses.mjs org.
import {localBrowser} from './site.mjs'
import {mkdir} from 'node:fs/promises'
import path from 'node:path'
import {spawn} from 'node:child_process'
import {once} from 'node:events'

const subject=process.argv[2]||'org'
const out=process.env.OUT||'artifacts/poses'
const file=path.join(out,(process.env.NAME||subject)+'.jpg')
const url=process.env.URL||'http://127.0.0.1:4250/'
const count=Number(process.env.FRAMES||16)
const size=Number(process.env.WIDTH||357)
const left=Number(process.env.FROM||0)
const right=Number(process.env.TO||4.16)
const start=Number(process.env.AT||left)
const browser=await localBrowser()
const page=await browser.newPage({viewport:{width:1000,height:800}})
await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
page.on('pageerror',err=>console.error('browser',err.message,err.stack))
try{
  await mkdir(out,{recursive:true})
  const base=url+'qa/studio.html?scene='+subject+'&t='+start+(process.env.FLAGS||'')
  await page.goto(base)
  await page.waitForFunction(()=>window.ready,{},{timeout:5800})
  const child=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-c:v','mjpeg','-framerate','20','-i','-','-vf','scale='+size+':-1:flags=lanczos,tile=4x'+Math.ceil(count/4)+':margin=3:padding=3:color=#d6cdbf','-frames:v','1','-q:v','2',file],{stdio:['pipe','ignore','inherit']})
  const done=once(child,'close')
  const actions=(process.env.ACTIONS||'').split(',').filter(Boolean).map(s=>s.split(':'))
  for(let i=0;i<count;i++){
    const t=left+(right-left)*i/(count-1)
    while(actions.length&&+actions[0][0]<=t){
      const [at,key]=actions.shift()
      await page.evaluate(([at,key])=>{
        window.render(+at)
        if(key.startsWith('!'))window.poke(key.slice(1))
        else window.activate(key)
      },[at,key])
    }
    await page.evaluate(t=>window.render(t),t)
    const jpeg=await page.screenshot({type:'jpeg',quality:94})
    if(!child.stdin.write(jpeg))await once(child.stdin,'drain')
  }
  child.stdin.end()
  if((await done)[0])throw new Error('Sheet encode failed')
  console.log(file)
}finally{await browser.close()}
