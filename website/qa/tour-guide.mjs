// From website/ after a build, or set URL to the root of a running site.
// VIEW=1440x936 FPS=30 node qa/tour-guide.mjs
// VIEW=390x844 DPR=2 FPS=30 node qa/tour-guide.mjs
// A continuous trip down the real page. As in film.mjs, stepping the page
// clock separates the timing of the drawings from screenshot/encoder cost.
import {mkdir,writeFile} from 'node:fs/promises'
import {spawn} from 'node:child_process'
import {once} from 'node:events'
import path from 'node:path'
import {server,localBrowser,freeze} from './site.mjs'

const [width,height]=(process.env.VIEW||'1440x936').split('x').map(Number)
const dpr=Number(process.env.DPR||1)
const fps=Number(process.env.FPS||24)
const engine=process.env.ENGINE||'chromium'
const out=process.env.OUT||'artifacts/film'
const name=process.env.NAME||'How-Otto-works-'+width
const stem=path.join(out,name)
const file=stem+'.mp4'
const options=['-hide_banner','-loglevel','error','-y','-filter_threads','1']
await mkdir(out,{recursive:true})
const browser=await localBrowser(engine)
const {url,stop}=await server()
const guide=new URL('how-it-works/',url.endsWith('/')?url:url+'/')
const touch=width<600
const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:dpr,
  isMobile:touch&&engine!=='firefox',hasTouch:touch})
const errors=[]
page.on('pageerror',err=>errors.push(err))
await page.route('**/@vite/client',route=>route.fulfill({contentType:'text/javascript',body:''}))

let frames=0
const segments=[],actions=[]
const clock=n=>Math.round(n*1000/fps)
const movie=spawn('ffmpeg',[...options,'-f','image2pipe','-c:v','mjpeg','-framerate',String(fps),'-i','-',
  '-an','-vcodec','libx264','-threads','2','-crf','15','-preset','veryfast','-pix_fmt','yuv420p',
  '-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2:color=0xfcf5eb','-movflags','+faststart',file],
  {stdio:['pipe','ignore','inherit']})
const done=once(movie,'close')
async function take(){
  // The guide caps a long frame at 100ms. Preserve time in low-fps drafts.
  const ms=clock(frames+1)-clock(frames)
  for(let left=ms;left>0;left-=100)await page.clock.fastForward(Math.min(100,left))
  if(errors.length)throw errors[0]
  const jpeg=await page.screenshot({type:'jpeg',quality:97})
  if(!movie.stdin.write(jpeg))await once(movie.stdin,'drain')
  frames++
}
async function hold(seconds){
  for(let n=Math.round(seconds*fps);n>0;n--)await take()
}
async function tap(label,selector,u=.5,v=.5){
  const {x,y}=await page.locator(selector).evaluate((el,[u,v])=>{
    // At book size even a short inline link can span two lines.
    const r=el.getClientRects()[0]
    const x=Math.round(r.left+r.width*u),y=Math.round(r.top+r.height*v)
    if(!el.contains(document.elementFromPoint(x,y)))throw new Error('Unreachable '+el.outerHTML.slice(0,100))
    return {x,y}
  },[u,v])
  if(touch)await page.touchscreen.tap(x,y)
  else await page.mouse.click(x,y)
  actions.push({label,frame:frames,at:frames/fps,x,y})
}
async function slide(top,seconds){
  const start=await page.evaluate(()=>scrollY)
  const end=Math.round(top)
  if(Math.abs(end-start)<2)return
  const n=Math.round(seconds*fps)
  for(let j=1;j<=n;j++){
    // The hand accelerates, then coasts a little longer into the rest.
    const u=j/n,progress=u*u*(4.5-5*u+1.5*u*u)
    const y=Math.round(start+(end-start)*progress)
    await page.evaluate(top=>scrollTo({top,behavior:'instant'}),y)
    await take()
  }
}
async function segment(label,play){
  const first=frames,begin=first/fps
  await play()
  const info={label,first,begin,length:(frames-first)/fps,y:await page.evaluate(()=>scrollY)}
  console.log(label,begin.toFixed(2),info.length.toFixed(2),info.y)
  segments.push(info)
}

try{
  await freeze(page)
  await page.goto(guide.href,{waitUntil:'load'})
  await page.evaluate(()=>document.fonts.ready)
  await page.clock.runFor(34)
  // Measure after the fonts settle. On a phone the passage is read in the
  // space below the sticky drawing. Use the actual document for every stop.
  const {leaves,overview,samples}=await page.evaluate(()=>{
    const $=q=>document.querySelector(q)
    if(!$('.handbook.inking')||!$('.tabs [role=tab]'))throw new Error('Guide did not start')
    const stacked=getComputedStyle($('.walk')).display==='block'
    const mid=(innerHeight+(stacked?$('.workbench').offsetHeight:0))/2
    const leaves=[...document.querySelectorAll('.walk .leaf')].map((el,i)=>{
      const box=el.getBoundingClientRect()
      return {id:el.id,y:i?box.top+box.height/2-mid:0}
    })
    const top=q=>$(q).getBoundingClientRect().top
    // Keep the heading in the shot if it fits above the whole example.
    // The illustrations have a little unpainted paper below the shadows.
    const example=$('.example:not([hidden])')
    const bottom=Math.max(example.querySelector('.file').getBoundingClientRect().bottom,
      example.getBoundingClientRect().bottom-.04*example.querySelector('.proof').clientHeight)
    const title=top('#cases-title')
    const margin=Math.max(.018*innerHeight,Math.min(.04*innerHeight,innerHeight+title-bottom))
    const overview=Math.max(top('#examples'),title-margin)
    const intro=top('.intro')-innerHeight*(stacked ? .01 : .022)
    const tabs=top('.tabs')-.02*innerHeight
    const end=stacked?bottom:$('.outro').getBoundingClientRect().bottom
    const samples=bottom<=overview+innerHeight+1?overview:end<=intro+.98*innerHeight?intro:tabs
    return {leaves,overview,samples}
  })

  await segment(leaves[0].id,async()=>{
    await hold(2.2)
    await tap('gold','.workbench canvas',.15,.59)
    await hold(1.95)
    if(!touch)await page.mouse.move(1,1)
  })
  // The letter lands 2.45s after crossing into intake. Wait for the
  // reviewer's double take and coffee before turning to the decision.
  const passages=[[1.15,4.25],[1.12,5.75],[1.1,4.5],[1.18,4.65],[1.25,7.2]]
  for(const [j,[move,read]] of passages.entries()){
    const {id,y}=leaves[j+1]
    await segment(id,async()=>{
      await slide(y,move)
      await hold(read)
    })
  }
  await segment('port-minnow',async()=>{
    await tap('open-files','#checks .explore')
    await hold(2.55)
    await tap('report','#minnow-readme [href="#minnow-issue"]')
    await hold(3.35)
    await tap('plan','#minnow-issue [href="#minnow-plan"]')
    await hold(2.2)
    await tap('drawing','#records .later')
    await hold(1.7)
    const bottom=await page.locator('.sheets').evaluate(box=>box.scrollHeight-box.clientHeight)
    if(bottom>0){
      for(let j=1;j<=fps;j++){
        const u=j/fps
        await page.locator('.sheets').evaluate((box,y)=>box.scrollTop=y,bottom*u*u*(3-2*u))
        await take()
      }
    }
    await hold(2.45)
    await tap('put-away','#records .close')
    await hold(.67)
  })
  await segment('examples',async()=>{
    await slide(overview,1.52)
    await hold(2.55)
    await slide(samples,.78)
  })
  await segment('astrid-marketing',async()=>{
    await hold(.68)
    await tap('clapperboard','#astrid-marketing .proof canvas',.71,.73)
    await hold(3.75)
  })
  for(const [id,tab] of [['astrid-dev','#dev-link'],['otto-dev','#otto-link']]){
    await segment(id,async()=>{
      await tap(id,tab)
      if(await page.locator(tab).getAttribute('aria-selected')!=='true')throw new Error('Missed '+id)
      await hold(5.35)
    })
  }
  await segment('outro',async()=>{
    const finish=await page.evaluate(()=>{
      const top=q=>scrollY+document.querySelector(q).getBoundingClientRect().top
      const stacked=getComputedStyle(document.querySelector('.walk')).display==='block'
      const target=stacked?top('#otto-dev .proof'):top('.intro')-.022*innerHeight
      const bottom=scrollY+document.querySelector('.outro').getBoundingClientRect().bottom
      const max=document.documentElement.scrollHeight-innerHeight
      return Math.min(max,Math.max(scrollY,target,bottom-.96*innerHeight))
    })
    await slide(finish,.87)
    await hold(2.9)
  })
}finally{
  movie.stdin.end()
  await browser.close()
  await stop()
}
if((await done)[0])throw new Error('Could not encode '+file)
await writeFile(stem+'.json',JSON.stringify({width,height,dpr,fps,frames,segments,actions},null,2)+'\n')

// Select from the encoded film so the sheets show the very frames delivered.
async function sheet(label,times){
  const columns=width<height?3:2
  const size=width<height?216:470
  const select=times.map(t=>'eq(n,'+Math.round(t*fps)+')').join('+')
  const filter="select='"+select+"',scale="+size+':-1:flags=lanczos,tile='+columns+'x'+
    Math.ceil(times.length/columns)+':margin=3:padding=3:color=#d6cdbf'
  const job=spawn('ffmpeg',[...options,'-threads','2','-i',file,'-vf',filter,
    '-frames:v','1','-q:v','2',stem+'-'+label+'.jpg'],{stdio:'inherit'})
  if((await once(job,'close'))[0])throw new Error('Sheet encode failed')
}
if(process.env.SHEETS!=='0'){
  const at=(index,t)=>segments[index].begin+t
  await sheet('guide',[2.61,at(1,2.4),at(2,3.01),at(3,3),at(4,3.2),at(5,2.03)])
  await sheet('files',[at(6,1),at(6,4),at(6,6.65),at(7,-2)])
  await sheet('examples',[at(7,2.1),at(8,.94),at(8,2.1),at(9,3.3),at(10,3.68),frames/fps-1])
}
console.log(file)
