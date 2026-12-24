import {chromium} from 'playwright'
const browser=await chromium.launch({executablePath:process.env.CHROMIUM || '/usr/bin/chromium', args:['--no-sandbox']})
const page=await browser.newPage()
page.on('pageerror',console.error)
page.on('console',m=>{if(m.type()==='error')console.log(m.text())})
await page.goto(process.env.URL||'http://localhost:3030/', {waitUntil:'networkidle'})
const viewports=(process.env.SIZES||'1440x900 390x844').split(' ')
for(const vp of viewports){
  const [width,height]=vp.split('x').map(Number)
  await page.setViewportSize({width,height})
  await page.waitForTimeout(170)
  for(const i of (process.env.LEVELS||'0 1 2 3').split(' ')){
    await page.evaluate(i=>scrollTo(0,i*document.getElementById('intent').offsetTop),+i)
    await page.waitForTimeout(710)
    await page.screenshot({path:(process.env.OUT||'/workspace/scratch/')+vp+'-'+i+'.png'})
  }
}
await browser.close()
