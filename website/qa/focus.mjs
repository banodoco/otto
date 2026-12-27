// Look where a keyboard user would reach the drawings, including when
// the picture has changed shape since the last press.
import {mkdir} from 'node:fs/promises'
import path from 'node:path'
import assert from 'node:assert/strict'
import {localBrowser,server,scenes,freeze,seek} from './site.mjs'
const {url,stop}=await server()
const out=process.env.OUT, engine=process.env.ENGINE||'chromium'
if(out)await mkdir(out,{recursive:true})
const browser=await localBrowser(engine)
const errors=[]
let samples=0
try{
  for(const view of (process.env.VIEWS||'1280x800,390x844,320x568').split(',')){
    const [width,height]=view.split('x').map(Number)
    const page=await browser.newPage({viewport:{width,height}})
    await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
    page.on('pageerror',err=>errors.push(err.stack))
    await freeze(page)
    await page.goto(url)
    await page.evaluate(()=>document.fonts.ready)
    await page.waitForSelector('html.animated')
    await page.clock.runFor(35)
    await seek(page,5235)
    for(const [i,name]of scenes.entries()){
      if(i){
        await page.keyboard.press('ArrowDown')
        await seek(page,7200)
      }
      const buttons=page.locator('.hotspots button')
      const total=await buttons.count()
      assert.ok(total>1)
      for(let j=0;j<total;j++){
        const key=await buttons.nth(j).getAttribute('data-action')
        if(!j)await buttons.nth(j).focus()
        else await page.keyboard.press('Tab')
        const check=async k=>{
          const state=await page.evaluate(()=>{
            const b=document.activeElement
            const r=b.getBoundingClientRect()
            return {button:b.dataset.action,label:b.getAttribute('aria-label'),choice:b.parentNode?.dataset?.choice,
              visible:b.matches(':focus-visible'),stage:b.closest('.stage')!=null,
              inFrame:r.left>=-1&&r.top>=-1&&r.bottom<=innerHeight+1&&r.right<=innerWidth+1,
              offset:Math.abs(window.scrollY)+Math.abs(window.scrollX),
              ring:b.className,pose:[r.x,r.y,r.width,r.height].map(Math.round)}
          })
          samples++
          if(!state.visible||!state.stage||state.button!==key||!state.label||state.label!==state.choice||!state.inFrame||state.offset>1)errors.push([view,name,key,k,state])
          if(out)await page.screenshot({path:path.join(out,[view,name,key,k].join('-')+'.jpg'),quality:88})
        }
        await seek(page,36)
        await check(0)
        await page.keyboard.press('Enter')
        await seek(page,key==='shuffle'?1390:920)
        await check(1)
        if(key==='shuffle'){
          await page.keyboard.press('Space')
          await seek(page,1500)
          await check(2)
        }
      }
    }
    await page.close()
  }
  console.info(samples,'poses,',errors.length,'failures')
  if(errors.length){console.error(JSON.stringify(errors,null,2));process.exitCode=1}
}finally{await browser.close();await stop()}
