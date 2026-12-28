// Exports the actual interactive webpage, including DOM copy. The page clock
// advances independently of capture time so encoding cannot slow the acting.
// performance.mjs measures the separate, unmodified browser clock.
import {mkdir, writeFile} from 'node:fs/promises'
import path from 'node:path'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import {server,localBrowser,scenes,freeze,seek} from './site.mjs'
import {turn} from '../src/ink/turn.js'

const engine=process.env.ENGINE||'chromium'
const [width,height]=(process.env.VIEW||'1440x900').split('x').map(Number)
const DPR=Number(process.env.DPR||1)
const fps=Number(process.env.FPS||24)
const cuts=process.env.MODE==='cuts'
const out=process.env.OUT||'artifacts/film'
const name=process.env.NAME||(cuts?'turns':'Otto')+'-'+width
const file=path.join(out,name+'.mp4')
const start=Number(process.env.START||0)
const end=Number(process.env.END||(cuts?10:5))
const id=i=>i<=5?i:10-i
const browser=await localBrowser(engine)
const {url,stop}=await server()
const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:DPR,isMobile:engine!=='firefox'&&width<600,hasTouch:width<600})
const errors=[]
page.on('pageerror',err=>{errors.push(err.stack);console.error(err.message)})
page.on('console',m=>{if(m.type()==='error')console.error(m.text())})
const segments=[]
const options=['-hide_banner','-loglevel','error','-y']
await mkdir(out,{recursive:true})
const movie=spawn('ffmpeg',[...options,'-f','image2pipe','-c:v','mjpeg','-framerate',String(fps),'-i','-','-an','-vcodec','libx264','-threads','2','-crf','15','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',file],{stdio:['pipe','ignore','inherit']})
const done=once(movie,'close')
let frames=0
async function take(){
  const jpeg=await page.screenshot({type:'jpeg',quality:94})
  if(!movie.stdin.write(jpeg))await once(movie.stdin,'drain')
  frames++
}
async function record(duration,events=[]){
  let t=0
  for(let j=0;j<Math.ceil(fps*duration);j++){
    const ms=Math.round(1000*(j+1)/fps)
    while(events.length&&events[0][0]*1000<=t){
      const [,key]=events.shift()
      if(key.startsWith('#'))await page.evaluate(selector=>document.querySelector(selector).click(),key)
      else await page.evaluate(key=>document.querySelector('button[data-action="'+key+'"]').click(),key)
    }
    // Sample a 60 Hz render loop. A single 33–42 ms jump for each film
    // frame would make the page think the browser was dropping frames.
    for(let n=Math.max(1,Math.round((ms-t)*60/1000));n>0;n--){
      const step=Math.round((ms-t)/n)
      await page.clock.fastForward(step)
      t+=step
    }
    await take()
  }
  if(errors.length)throw new Error(errors[0])
}
async function frameSet(label,offset,length,num,grid,size){
  const sheet=path.join(out,label+'.jpg')
  const s=spawn('ffmpeg',[...options,'-ss',String(offset),'-t',String(length),'-i',file,'-vf','fps='+num/length+',scale='+size+':-1:flags=lanczos,tile='+grid+':margin=3:padding=3:color=#d6cdbf','-frames:v','1','-q:v','2',sheet],{stdio:'inherit'})
  if((await once(s,'close'))[0])throw new Error('Sheet encode failed')
}
try{
  await freeze(page)
  await page.goto(url+'#'+scenes[id(start)],{waitUntil:'load'})
  await page.evaluate(()=>document.fonts.ready)
  await page.waitForSelector('html.animated')
  await page.clock.runFor(34)
  const plays=[
    [6.8,[]],[5.25,[[3.39,'tug']]],[4.8,[[3.18,'tape']]],[6.45,[]],
    [10.47,[]],[14.65,[[7.22,'rail']]],
  ]
  if(process.env.PLAIN)for(const p of plays)p[1]=[]
  if(process.env.SHUFFLE)plays[0]=[11.8,[[7.92,'shuffle'],[9.93,'shuffle']]]
  if(cuts)await seek(page,5100)
  for(let i=start;i<=end;i++){
    const chapter=id(i),prior=id(i-1)
    if(i===start&&cuts)continue
    const label=(i<=5?'next-':'back-')+(chapter+1)
    const begin=frames/fps
    if(i!==start){
      if(cuts)await record(.14)
      await page.keyboard.press(i<=5?'ArrowDown':'ArrowUp')
    }
    if(cuts)await record(turn(prior,chapter).duration+.23)
    else await record(...plays[chapter])
    if(await page.locator('.page').getAttribute('data-chapter')!==scenes[chapter])throw new Error('Missed chapter '+chapter)
    const info={label,begin,length:frames/fps-begin}
    console.log(info.label,info.begin.toFixed(2),info.length.toFixed(2))
    segments.push(info)
    if(cuts)await seek(page,chapter===4?9070:5170)
  }
}finally{
  movie.stdin.end()
  await browser.close()
  await stop()
}
if((await done)[0])throw new Error('Could not encode '+file)
await writeFile(path.join(out,name+'.json'),JSON.stringify({width,height,fps,frames,segments},null,2))
if(process.env.SHEETS!=='0'){
  for(const s of segments){
    await frameSet(name+'-'+s.label,s.begin,s.length,cuts?12:16,width<700?'4x'+(cuts?'3':'4'):cuts?'3x4':'4x4',width<700?274:cuts?490:424)
  }
  await frameSet(name,0,frames/fps,24,width<700?'6x4':'4x6',width<700?235:384)
}
console.log(file)
