import {chromium} from 'playwright'
import {mkdir} from 'node:fs/promises'
import path from 'node:path'
const browser=await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium', args:['--no-sandbox']})
const dir=process.env.OUT||'/workspace/scratch/motion1'
await mkdir(dir,{recursive:true})
for (const mobile of [false,true]){
  const size=mobile?{width:390,height:844}:{width:1280,height:800}
  const name=mobile?'phone':'desktop'
  const context=await browser.newContext({viewport:size,recordVideo:{dir,size},isMobile:mobile,hasTouch:mobile})
  const page=await context.newPage()
  page.on('pageerror',console.error)
  await page.goto(process.env.URL||'http://localhost:3030/', {waitUntil:'networkidle'})
  const hold=ms=>page.waitForTimeout(ms)
  await hold(900)
  await page.locator('#shuffle-button').click()
  await hold(2000)
  async function scroll(n,duration) {
    await page.evaluate(({n,duration}) => new Promise(resolve=>{
      const from=scrollY, distance=document.getElementById('intent').offsetTop*n-from
      const start=performance.now()
      function move(t){
        const x=Math.min((t-start)/duration,1)
        scrollTo(0,from+distance*(x*x*(3-2*x)))
        if(x<1)requestAnimationFrame(move)
        else resolve()
      }
      requestAnimationFrame(move)
    }),{n,duration})
  }
  for(const n of [1,2,3]){
    await scroll(n,1400)
    await hold(2000)
    if(!mobile){
      await page.locator('section:not([inert]) .inspect').click()
      await hold(1900)
      await page.keyboard.press('Escape')
      await hold(600)
    }
  }
  await scroll(1.7,1400)
  await hold(600)
  await page.locator('.brand').click()
  await hold(1800)
  const video=page.video()
  await context.close()
  await video.saveAs(path.join(dir,name+'.webm'))
  await video.delete()
  console.log(name, 'ready')
}
await browser.close()
