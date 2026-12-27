import {localBrowser} from './site.mjs'
import {mkdir} from 'node:fs/promises'
import path from 'node:path'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
const browser=await localBrowser()
const page=await browser.newPage({viewport:{width:1000,height:800}})
await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
page.on('pageerror',err=>console.error('browser',err.message,err.stack))
const name=process.argv[2]||'map',output=process.argv[3]||'artifacts/'+name
const url=process.env.URL||'http://127.0.0.1:4250/'
const flags=process.env.FLAGS||''
try{
  await mkdir(output,{recursive:true})
  const frames=+(process.env.FRAMES||16)
  await page.goto(url+'qa/connection.html?name='+name+'&u=0'+flags)
  await page.waitForFunction(()=>window.ready,{},{timeout:5800})
  const film=path.join(output,(process.env.NAME||'frames')+'.jpg')
  const child=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-c:v','mjpeg','-framerate','20','-i','-','-vf','scale='+(process.env.WIDTH||345)+':-1:flags=lanczos,tile=4x'+Math.ceil(frames/4)+':margin=3:padding=3:color=#d6cdbf','-frames:v','1','-q:v','2',film],{stdio:['pipe','ignore','inherit']})
  const done=once(child,'close')
  const times=[]
  for(let i=0;i<frames;i++){
    const u=+(process.env.FROM||0)+(+(process.env.TO||1)- +(process.env.FROM||0))*i/(frames-1)
    const cost=await page.evaluate(x=>{window.render(x);return window.elapsed},u)
    times.push(cost)
    const jpeg=await page.screenshot({type:'jpeg',quality:94})
    if(!child.stdin.write(jpeg))await once(child.stdin,'drain')
  }
  child.stdin.end()
  if((await done)[0])throw new Error('Film encode failed')
  console.log(film,times.map(n=>n.toFixed(1)).join(' '))
}finally{await browser.close()}
