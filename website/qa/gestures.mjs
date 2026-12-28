// Feed the browser actual pointer, wheel and touchscreen input, including
// momentum that outlives the turn. No synthetic JavaScript wheel handlers.
import {strict as assert} from 'node:assert'
import {server,localBrowser} from './site.mjs'

const browser=await localBrowser()
const {url,stop}=await server()
const errors=[]
async function open(settings) {
  const page=await browser.newPage(settings)
  page.on('pageerror',err=>errors.push(err.message))
  await page.goto(url)
  await page.waitForSelector('html.animated')
  await page.evaluate(async()=>{
    await document.fonts.ready
    window.sequence=['org']
    const paper=document.querySelector('.paper')
    window.fullSize=[paper.width,paper.height]
    const app=document.querySelector('.page')
    new MutationObserver(()=>{
      if(window.sequence.at(-1)!==app.dataset.chapter)window.sequence.push(app.dataset.chapter)
    }).observe(app,{attributes:true,attributeFilter:['data-chapter']})
  })
  return page
}
async function inspect(page,expected){
  // An interrupted turn may have reduced the backing canvas. Check the
  // actual resting frame in the live browser, outside the stepped clock.
  await page.waitForFunction(()=>{
    const paper=document.querySelector('.paper')
    return !document.querySelector('.hotspots').hidden&&
      paper.width===window.fullSize[0]&&paper.height===window.fullSize[1]
  },null,{timeout:4200})
  assert.deepEqual(await page.evaluate(()=>window.sequence),expected)
  const here=expected.at(-1)
  assert.equal(await page.locator('.chapter.active').getAttribute('id'),here)
  assert.equal(await page.evaluate(()=>window.scrollY),0)
}
async function wheel(){
  const p=await open({viewport:{width:1366,height:768}})
  const seq=['org']
  const glide=async(delta,wait)=>{
    await p.mouse.wheel(0,delta)
    await p.waitForTimeout(wait)
  }
  await p.mouse.move(712,427)
  await glide(12,60)
  await glide(-14,50)
  await inspect(p,seq)
  await glide(129,110)
  seq.push('intent')
  for(const delta of [107,97,82,69,55,47,38,31,26,21,17])await glide(delta,94)
  await p.waitForTimeout(99)
  for(const delta of [14,12,9,7,5,3,2,1])await glide(delta,23)
  await inspect(p,seq)
  await p.waitForTimeout(446)
  await glide(152,163)
  seq.push('action')
  await glide(-126,195)
  seq.push('intent')
  await inspect(p,seq)
  await p.waitForTimeout(420)
  await glide(125,180)
  seq.push('action')
  await p.locator('.steps a[href="#improve"]').click()
  seq.push('improve')
  for(const delta of [19,16,14,10,7,4,2,1])await glide(delta,19)
  await inspect(p,seq)
  await p.waitForTimeout(510)
  const last=p.locator('.steps a[href="#world"]')
  await last.click()
  seq.push('world')
  await p.waitForTimeout(104)
  await last.click()
  await p.waitForTimeout(1690)
  await inspect(p,seq)
  await p.locator('#world .start').click()
  await glide(232,64)
  await p.keyboard.press('Escape')
  await inspect(p,seq)
  console.log('Wheel, impulse reversal, long tail, mid-turn choice and repeated chapter',seq.join(' → '))
  await p.close()
}
async function phone(){
  const p=await open({viewport:{width:390,height:844},hasTouch:true,isMobile:true,deviceScaleFactor:2})
  const client=await p.context().newCDPSession(p)
  const event=(type,points,timestamp)=>client.send('Input.dispatchTouchEvent',{type,touchPoints:points,timestamp})
  async function swipe(x,y,dx,dy,steps=6,downAt){
    const touch=(type,i)=>event('touch'+type,[{id:1,x:x+dx*i/steps,y:y+dy*i/steps}],i?undefined:downAt)
    await touch('Start',0)
    for(let i=1;i<=steps;i++)await touch('Move',i)
    await event('touchEnd',[])
    await p.waitForTimeout(63)
  }
  const seq=['org']
  // Leave the browser's own sideways history gesture available. Diagonal
  // drift over a character should not cause a vertical chapter change.
  await swipe(207,442,-87,39)
  await swipe(116,630,-2,-14)
  await inspect(p,seq)
  // Hold a real drag long enough that a timer-driven turn would have
  // finished. The ink follows the hand, but the chapter remains uncommitted.
  const address=p.url()
  const finger=(type,y)=>event(type,[{id:1,x:194,y}])
  await finger('touchStart',682)
  await finger('touchMove',659)
  await p.waitForFunction(()=>Number(getComputedStyle(document.querySelector('#org .copy')).opacity)<.99)
  await finger('touchMove',532)
  await p.waitForTimeout(1250)
  assert.ok(await p.locator('.hotspots').isHidden())
  assert.ok(await p.locator('.paper').evaluate(canvas=>
    canvas.width===window.fullSize[0]&&canvas.height===window.fullSize[1]),
    'Holding a turn restores the full ink resolution')
  assert.equal(await p.locator('#intent .copy').evaluate(el=>Number(getComputedStyle(el).opacity)),1)
  assert.equal(p.url(),address)
  await finger('touchMove',673)
  await p.waitForFunction(()=>Number(getComputedStyle(document.querySelector('#org .copy')).opacity)>.95)
  await event('touchEnd',[])
  await inspect(p,seq)
  assert.equal(p.url(),address)
  await finger('touchStart',691)
  await finger('touchMove',523)
  await event('touchCancel',[])
  await inspect(p,seq)
  assert.equal(p.url(),address)
  await swipe(264,705,7,-298,4)
  seq.push('intent')
  // During a busy paint, touchstart can be dispatched after the last frame
  // even though the finger went down before it. Reproduce that ordering
  // with the original input timestamp, without depending on machine load.
  const downAt=await p.evaluate(()=>document.querySelector('.hotspots').hidden&&
    (performance.timeOrigin+performance.now())/1000)
  assert.ok(downAt,'First touch turn is underway')
  await inspect(p,seq)
  await swipe(194,725,-10,-192,3,downAt)
  await inspect(p,seq)
  await swipe(122,277,-4,185)
  seq.push('org')
  await inspect(p,seq)
  // Start another stroke before landing, then deliberately let the turn
  // finish underneath the finger. Only a fresh stroke can advance again.
  await swipe(184,616,-1,-190,1)
  seq.push('intent')
  await event('touchStart',[{id:1,x:192,y:690}])
  assert.ok(await p.locator('.hotspots').isHidden(),'Finger is down during the turn')
  await event('touchMove',[{id:1,x:192,y:684}])
  await inspect(p,seq)
  await event('touchMove',[{id:1,x:192,y:460}])
  await event('touchEnd',[])
  await inspect(p,seq)
  await swipe(184,616,-1,-190)
  seq.push('action')
  await p.locator('.steps a[href="#world"]').tap()
  seq.push('world')
  await inspect(p,seq)
  await p.locator('#world .start').tap()
  await swipe(201,642,3,-260)
  assert.equal(await p.locator('dialog').isVisible(),true)
  await p.locator('.close').tap()
  await inspect(p,seq)
  // Move around inside the magnified harbor without changing chapters.
  for(let i=0;i<=7;i++)await event(i?'touchMove':'touchStart',[
    {id:1,x:144-14*i,y:564-15*i},{id:2,x:228+14*i,y:622+15*i}
  ])
  await event('touchEnd',[])
  await p.waitForFunction(()=>visualViewport.scale>2&&document.documentElement.hasAttribute('data-zoomed'))
  await p.waitForTimeout(430)
  const top=await p.evaluate(()=>visualViewport.pageTop)
  await swipe(41,12,3,145,10)
  await p.waitForFunction(start=>visualViewport.pageTop<start-30,top,{timeout:2200})
  await inspect(p,seq)
  console.log('Touch, hold, rewind, cancel, drift, extra swipes, targets, modal and pinch-to-pan',seq.join(' → '))
  await p.close()
}
try {
  await wheel()
  await phone()
  assert.deepEqual(errors,[])
} finally {
  await browser.close()
  await stop()
}
