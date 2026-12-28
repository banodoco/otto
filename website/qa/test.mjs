import './bursts.mjs'
import {strict as assert} from 'node:assert'
import {server,localBrowser,scenes,freeze,seek} from './site.mjs'

const engines=process.argv.slice(2)
const {url,stop}=await server()
const errors=[]
const pageKey=p=>p.locator('.page').getAttribute('data-chapter')
const active=async(p,id,rest=true)=>{
  assert.equal(await pageKey(p),id)
  assert.equal(await p.locator('.chapter:not([inert])').getAttribute('id'),id)
  assert.equal(await p.locator('.steps [aria-current]').getAttribute('href'),'#'+id)
  assert.equal(await p.locator('.number').textContent(),'0'+(scenes.indexOf(id)+1)+' / 06')
  if(rest){
    assert.equal(await p.locator('.chapter.active').count(),1)
    assert.equal(await p.locator('.chapter.active').getAttribute('id'),id)
    assert.equal(await p.locator('.hotspots').isHidden(),false)
    assert.equal(await p.locator('.copy:visible').count(),1)
    assert.ok(await p.evaluate(()=>{
      const sample=document.createElement('canvas'),source=document.querySelector('.paper')
      sample.width=50;sample.height=40
      const ctx=sample.getContext('2d')
      ctx.drawImage(source,0,0,50,40)
      const bytes=ctx.getImageData(0,0,50,40).data
      let dark=0,color=0
      for(let i=3;i<bytes.length;i+=4){
        if(bytes[i]<18)continue
        if(bytes[i-3]+bytes[i-2]+bytes[i-1]<440)dark++
        if(Math.abs(bytes[i-1]-bytes[i-3])>48)color++
      }
      return dark>2&&color>2
    }),id+' should have a visible drawing')
  }
}
function observe(p,label){
  p.setDefaultTimeout(10800)
  p.on('pageerror',err=>{errors.push(label+' '+err.stack);console.error(err.message)})
  p.on('response',response=>{if(response.status()>=400)errors.push(label+' '+response.status()+' '+response.url())})
  p.on('request',req=>{
    const location=new URL(req.url())
    if(['https:','http:'].includes(location.protocol)&&location.origin!==new URL(url).origin)errors.push(label+' external request '+location.href)
  })
}
async function load(p,hash='org'){
  await p.goto(url+'#'+hash)
  await p.waitForSelector('html.animated')
  await p.evaluate(()=>document.fonts.ready)
  await p.clock.runFor(40)
}
async function digest(p){
  return p.evaluate(()=>{
    const sample=document.createElement('canvas')
    sample.width=147;sample.height=117
    sample.getContext('2d').drawImage(document.querySelector('.paper'),0,0,147,117)
    return sample.toDataURL()
  })
}

async function dialog(p,from,tab='begin'){
  const desk=p.locator('#workspaces')
  const chapter=await pageKey(p)
  await p.locator(from).click()
  assert.ok(await desk.isVisible())
  assert.equal(await desk.locator('[aria-selected=true]').getAttribute('id'),tab+'-tab')
  await p.keyboard.press('ArrowDown')
  await p.evaluate(()=>dispatchEvent(new WheelEvent('wheel',{deltaY:145})))
  await seek(p,1700)
  assert.equal(await pageKey(p),chapter)
  const pending=await digest(p)
  await seek(p,1200)
  assert.ok(pending===await digest(p),'Background pauses while reading')
  if(tab==='begin'){
    await desk.locator('#begin .copy-text').click()
    await p.waitForFunction(()=>window.clip?.includes('stand-up.md'))
    assert.match(await p.evaluate(()=>window.clip),/plan another agent can pick up/)
    await desk.locator('#begin-tab').focus()
    const origin=await desk.locator('#begin-tab').boundingBox()
    await p.keyboard.press('ArrowRight')
    assert.ok(await desk.locator('#browse').isVisible())
    const switched=await desk.locator('#begin-tab').boundingBox()
    assert.ok(Math.abs(origin.y-switched.y)<1,'Tab switch moved the controls')
  }
  assert.equal(await desk.locator('.entry .workspace').count(),4)
  assert.equal(await desk.locator('.entry a').count(),8)
  await desk.locator('#browse .copy-text').click()
  await p.waitForFunction(()=>window.clip?.includes('Marketing'))
  const note=await p.evaluate(()=>window.clip)
  for(const name of ['Astrid Dev','Astrid Marketing','Otto Dev','templates'])assert.ok(note.includes(name))
  assert.ok(!note.includes('com/banodoco/astrid-marketing'),'No private link in public note')
  await p.keyboard.press('Escape')
  await p.waitForSelector('#workspaces',{state:'hidden'})
  await p.clock.runFor(50)
  assert.ok(await p.locator('.page[data-playing]').count(),'Dismissing the dialog should leave the drawing running')
  assert.ok(await p.locator(from).evaluate(el=>document.activeElement===el),'Focus returns to the opener')
  await active(p,chapter)
}

async function tour(browser,engine){
  const p=await browser.newPage({viewport:{width:1366,height:768},reducedMotion:'no-preference'})
  observe(p,engine)
  await freeze(p)
  await p.addInitScript(()=>{
    Object.defineProperty(navigator,'clipboard',{value:{async writeText(txt){window.clip=txt}},configurable:true})
  })
  await load(p)
  assert.equal(await p.locator('.next,.back,#pause,.checks').count(),0)
  assert.equal(await p.locator('footer a').count(),6)
  assert.equal(await p.locator('.license').count(),1)
  assert.equal(await p.locator('#org .license').textContent(),'Free + open source')
  assert.equal(await p.getByRole('link',{name:'Free + open source',exact:true}).count(),1)
  assert.equal(await p.locator('#org .license').getAttribute('href'),'https://github.com/banodoco/otto/blob/main/LICENSE')
  assert.match(await p.locator('#action h2').textContent(),/Organize\s+your agents/)
  assert.match(await p.locator('#action p').textContent(),/roles, templates and workstreams/)
  assert.match(await p.locator('#review p').textContent(),/automatic/)
  assert.match(await p.locator('#improve p').textContent(),/check-ins/)
  assert.equal(await p.locator('#world h2').textContent(),'Build the world of orgs.')
  assert.equal(await p.locator('#world p').textContent(),'Share what works. Each org chooses what fits.')
  const starts=p.locator('.actions .start')
  assert.equal(await starts.count(),2)
  for(const label of await starts.allTextContents())assert.equal(label.trim(),'Runs entirely on GitHub')
  assert.equal(await p.locator('.chapter:has(.actions)').count(),2)
  assert.equal(await p.locator('.still[role=img][aria-label]').count(),6)
  assert.equal(await p.locator('a[target=_blank]:not([rel=noopener])').count(),0)
  await active(p,'org')
  const first=await digest(p)
  await seek(p,2200)
  // Sample the strip just inside Gold's left edge while Red is wedged.
  // The positions can be correct even if Red's bevel paints over Gold.
  assert.ok(await p.locator('.paper').evaluate(canvas=>{
    const sheet=document.querySelector('#org .still').getBoundingClientRect()
    const box=canvas.getBoundingClientRect(), scale=canvas.width/box.width
    const k=Math.min(sheet.width/1000,sheet.height/800)
    const x=(sheet.left+sheet.width/2-box.left+150*k)*scale
    const y=(sheet.top+sheet.height/2-box.top+50*k)*scale
    const pixels=canvas.getContext('2d').getImageData(x,y,10*k*scale,70*k*scale).data
    let yellow=0
    for(let i=0;i<pixels.length;i+=4){
      if(pixels[i]>180&&pixels[i+1]>140&&pixels[i+2]<130)yellow++
    }
    return yellow>pixels.length/4*.9
  }),"Red's tucked side should be hidden behind Gold")
  await seek(p,3060)
  assert.ok(first!==await digest(p))
  // A light wheel movement must be visible before the commit threshold.
  // Don't select another chapter or leave a history entry for the preview.
  const address=p.url()
  await p.evaluate(()=>dispatchEvent(new WheelEvent('wheel',{deltaY:5,cancelable:true})))
  await p.clock.runFor(64)
  assert.ok(await p.locator('#org .copy').evaluate(el=>Number(getComputedStyle(el).opacity)<.994))
  await active(p,'org',false)
  await p.clock.runFor(300)
  await active(p,'org')
  assert.equal(p.url(),address)
  await dialog(p,'#org .start')
  const shuffle=p.locator('.hotspots [data-action=shuffle]')
  await shuffle.focus()
  await p.keyboard.press('Escape')
  await seek(p,120)
  assert.ok(await shuffle.evaluate(e=>document.activeElement===e))
  assert.equal(await p.locator('.page[data-playing]').count(),0)
  const paused=await digest(p)
  await seek(p,900)
  assert.ok(paused===await digest(p))
  await p.keyboard.press('Escape')
  assert.equal(await p.locator('.page[data-playing]').count(),1)
  assert.ok(await shuffle.evaluate(e=>document.activeElement===e))
  await p.keyboard.press('ArrowDown')
  await seek(p,425)
  await active(p,'intent',false)
  await p.keyboard.press('ArrowUp')
  await seek(p,630)
  await active(p,'org')
  await p.keyboard.press('ArrowDown')
  await seek(p,495)
  await p.keyboard.press('Escape')
  await seek(p,100)
  await active(p,'intent')
  const resting=await digest(p)
  await seek(p,1840)
  assert.equal(await digest(p),resting,'Pausing during a turn holds its destination')
  await p.keyboard.press('Home')
  await seek(p,90)
  await active(p,'org')
  await p.keyboard.press('Escape')
  // Re-clicking a direct target during a second, reversed turn must not
  // enqueue an extra chapter after the requested one.
  await p.keyboard.press('PageDown')
  await seek(p,345)
  await p.locator('.steps a[href="#world"]').click()
  await seek(p,3600)
  await active(p,'world')
  await p.keyboard.press('Home')
  await seek(p,4960)
  for(let i=0;i<6;i++){
    if(i){
      await p.keyboard.press('ArrowDown')
      await seek(p,1535)
      await seek(p,i===5?5270:4350)
    }
    await active(p,scenes[i])
    const before=await digest(p)
    await seek(p,1570)
    await active(p,scenes[i])
    assert.ok(before!==await digest(p),'The '+scenes[i]+' scene should still be moving')
    const action=p.locator('.hotspots button:not([data-action=hello])').first()
    await action.focus()
    await p.keyboard.press('Enter')
    assert.ok((await p.locator('#status').textContent()).length)
    await seek(p,1855)
    await active(p,scenes[i])
  }
  await dialog(p,'#world .start')
  for(let i=4;i>=0;i--){
    await p.keyboard.press('PageUp')
    await seek(p,1850)
    await active(p,scenes[i])
  }
  await p.keyboard.press('End')
  await seek(p,5730)
  await p.locator('.brand').click()
  await seek(p,1700)
  await active(p,'org')
  await p.evaluate(()=>{
    Object.defineProperty(navigator,'clipboard',{value:null})
    document.execCommand=()=>false
  })
  await p.locator('#org .start').click()
  await p.locator('#begin .copy-text').click()
  const manual=p.locator('#copy-manually')
  await manual.waitFor({state:'visible'})
  assert.match(await manual.inputValue(),/stand-up.md/)
  assert.ok(await manual.evaluate(f=>f.selectionStart===0&&f.selectionEnd===f.value.length))
  await p.locator('.close').click()
  await p.close()
  console.log(engine,'forward, backward, interruption, linger, pause, agent prompts, modal and keyboard passed')
}

async function small(browser,engine){
  const p=await browser.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:engine!=='firefox',deviceScaleFactor:2,reducedMotion:'reduce'})
  observe(p,engine+' phone')
  await freeze(p)
  await load(p,'review')
  await active(p,'review')
  assert.equal(await p.locator('.page[data-playing]').count(),0)
  for(const id of scenes){
    await p.locator('.steps a[href="#'+id+'"]').tap()
    await seek(p,70)
    await active(p,id)
    if(id==='intent')assert.match(await p.locator('#status').textContent(),/intent and philosophy so agents can act on your behalf/)
    if(id==='review')assert.match(await p.locator('#status').textContent(),/funnel hits the bridge/)
    const a=await digest(p)
    await seek(p,1470)
    assert.ok(a===await digest(p),'Reduced motion is a complete still')
    await p.locator('.hotspots button').first().evaluate(button=>button.click())
    await seek(p,90)
    if(id==='intent'){
      const toot=await digest(p)
      assert.notEqual(a,toot,'Whistle can be seen with motion off')
      assert.match(await p.locator('#status').textContent(),/Toot!/)
      await seek(p,1700)
      assert.equal(await digest(p),toot,'The whistle holds its pose')
    }
  }
  await p.locator('#world .start').tap()
  await p.locator('#browse-tab').tap()
  assert.ok(await p.locator('#browse').isVisible())
  await p.locator('.close').tap()
  await p.setViewportSize({width:320,height:568})
  await seek(p,200)
  await active(p,'world')
  await p.setViewportSize({width:844,height:390})
  await seek(p,200)
  await active(p,'world')
  // A browser history quota should never block a chapter selection or
  // play back the intervening pages when the quota clears.
  await p.evaluate(()=>{
    const push=history.pushState
    history.pushState=()=>{throw new DOMException('History quota','SecurityError')}
    try{
      for(const id of ['org','improve','action'])document.querySelector('.steps a[href="#'+id+'"]').click()
    }finally{history.pushState=push}
  })
  await seek(p,75)
  await active(p,'action')
  assert.equal(new URL(p.url()).hash,'#world')
  await p.clock.fastForward(11_000)
  await active(p,'action')
  assert.equal(new URL(p.url()).hash,'#action')
  await p.close()
  console.log(engine,'direct load, phone, touch, reduced motion and resize passed')
}

async function reflow(browser,engine){
  const p=await browser.newPage({viewport:{width:1280,height:800},reducedMotion:'reduce'})
  observe(p,engine+' reflow')
  const resize=async(width,height,layout)=>{
    await p.setViewportSize({width,height})
    await p.waitForSelector('html.'+layout)
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))))
    assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)
  }
  await p.goto(url+'#review')
  await p.waitForSelector('html.animated')
  await p.evaluate(()=>document.fonts.ready)
  await resize(320,200,'reading')
  assert.equal(await p.locator('.chapter:not([inert]):visible').count(),6)
  assert.ok(Math.abs((await p.locator('#review').boundingBox()).y)<2)
  for(const id of ['world','org']){
    const btn=p.locator('#'+id+' .start')
    await btn.evaluate(el=>el.scrollIntoView({block:'center'}))
    const box=await btn.boundingBox()
    await p.mouse.click(box.x+box.width/2,box.y+box.height/2)
    assert.ok(await p.locator('#workspaces').isVisible())
    await p.keyboard.press('Escape')
    await p.waitForSelector('dialog',{state:'hidden'})
  }
  await p.locator('#improve').evaluate(el=>el.scrollIntoView())
  await p.waitForTimeout(70)
  await resize(1280,800,'animated')
  await active(p,'improve')
  assert.equal(await p.evaluate(()=>scrollY),0)
  await resize(360,225,'reading')
  await p.goto(url+'#action')
  await p.waitForFunction(()=>Math.abs(document.getElementById('action').getBoundingClientRect().top)<2)
  await p.waitForTimeout(70)
  await resize(280,653,'animated')
  await active(p,'action')
  const mark=await p.locator('.steps a[href="#review"]').boundingBox()
  assert.ok(mark.width>=24&&mark.height>=44)
  await p.mouse.click(mark.x+mark.width/2+5,mark.y+mark.height/2)
  await active(p,'review')
  await p.close()
  console.log(engine,'small windows, zoom, article position and navigation passed')
}

async function article(browser,engine){
  const p=await browser.newPage({viewport:{width:480,height:840},javaScriptEnabled:false})
  observe(p,engine+' article')
  await p.goto(url)
  assert.equal(await p.locator('.chapter:visible').count(),6)
  assert.equal(await p.locator('.entry .workspace:visible').count(),4)
  assert.ok(await p.locator('#begin a.guide').isVisible())
  assert.ok(await p.locator('footer').isHidden())
  assert.ok(await p.locator('.still').evaluateAll(nodes=>nodes.every(el=>getComputedStyle(el).backgroundImage.startsWith('url('))))
  await p.close()
  console.log(engine,'script-free page and examples passed')
}

try{
 for(const engine of engines.length?engines:['chromium']){
  const browser=await localBrowser(engine)
  try {
    console.log(engine,browser.version())
    await tour(browser,engine)
    await small(browser,engine)
    await reflow(browser,engine)
    await article(browser,engine)
  }finally{await browser.close()}
 }
 assert.deepEqual(errors,[])
} finally{await stop()}
