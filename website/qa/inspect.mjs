import {chromium,webkit,firefox} from 'playwright'
import {mkdir} from 'node:fs/promises'
import path from 'node:path'
const engine=process.env.ENGINE||'chromium'
const browser=await ({chromium,webkit,firefox}[engine]).launch(engine==='chromium'?{executablePath:process.env.CHROMIUM || '/usr/bin/chromium'}:{})
const output=process.env.OUT||'artifacts/early'
await mkdir(output,{recursive:true})
const url=process.env.URL||'http://127.0.0.1:4250/'
const views=(process.env.VIEWS||'1440x900,390x844').split(',')
const frames=(process.env.FRAMES||'org:0,org:1800,org:5050,intent:2710,world:5200').split(',')
const scale=Number(process.env.DPR||1)
try{
for(const view of views){
  const [width,height]=view.split('x').map(Number)
  const page=await browser.newPage({viewport:{width,height},deviceScaleFactor:scale,hasTouch:width<600,isMobile:engine!=='firefox'&&width<600,reducedMotion:process.env.STILL?'reduce':'no-preference',javaScriptEnabled:!process.env.NOJS})
  await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
  page.on('pageerror',err=>console.error('browser:',err.message,err.stack))
  page.on('console',m=>{if(m.type()==='error')console.error(m.text())})
  const base=new Date('2026-01-03T11:00:00Z')
  await page.clock.install({time:base})
  await page.clock.pauseAt(new Date(base.getTime()+500))
  let chapter='',t=0
  for(const spec of frames){
    const [key,duration,mode]=spec.split(':')
    if(chapter!==key||Number(duration)<t){
      await page.goto('about:blank')
      await page.goto(url+'#'+key,{waitUntil:'load'})
      await page.evaluate(()=>document.fonts.ready)
      if(!process.env.NOJS&&!url.includes('read'))await page.waitForSelector('html.animated',{timeout:5000})
      await page.clock.runFor(35)
      chapter=key;t=35
    }
    for(let diff=Number(duration)-t+1;diff>0;diff-=811) await page.clock.fastForward(Math.min(811,diff))
    t=Number(duration)
    if(mode==='menu'||mode==='cta'){
      await page.locator('#'+key+' .start').click()
      if(mode==='menu')await page.locator('#browse-tab').click()
      await page.clock.runFor(604)
      await page.waitForTimeout(420)
    }
    await page.screenshot({path:path.join(output,[view,key,duration,mode].filter(Boolean).join('-')+'.png'),fullPage:!!process.env.NOJS})
  }
  await page.close()
}
}finally{await browser.close()}
