// Exercise the real walkthrough, file links, examples and downloadable data.
// Also runs against a standalone file passed as URL=/path/to/Otto.html.
import {strict as assert} from 'node:assert'
import {readFile} from 'node:fs/promises'
import {unzipSync} from 'fflate'
import {server,localBrowser,freeze} from './site.mjs'

const engines=process.argv.slice(2)
const {url,stop}=await server()
const errors=[]
const readOnly=process.env.READING==='1'
function observe(p,key){
  p.setDefaultTimeout(7500)
  p.on('pageerror',e=>errors.push(key+' '+e.stack))
  p.on('response',r=>{if(r.status()>=400)errors.push(key+' '+r.status()+' '+r.url())})
  p.on('request',r=>{
    const loc=new URL(r.url())
    if(['https:','http:'].includes(loc.protocol)&&loc.origin!==new URL(url).origin)errors.push(key+' external '+loc.href)
  })
}
async function advance(p,ms=1000){
  // At most a tenth of a second of animation is integrated per frame.
  for(let n=ms;n>0;n-=86)await p.clock.fastForward(Math.min(86,n))
}
async function assertWidth(p){
  const [a,b]=await p.evaluate(()=>[document.documentElement.scrollWidth,innerWidth])
  assert.ok(a<=b+1,`Reflow ${a} vs ${b}`)
}
async function signature(p,selector='.workbench canvas'){
  return p.locator(selector).evaluate(c=>{
    const image=document.createElement('canvas')
    image.width=136;image.height=109
    const ctx=image.getContext('2d')
    ctx.drawImage(c,0,0,136,109)
    return image.toDataURL()
  })
}
async function article(p,i){
  return p.evaluate(i=>{
    const stack=getComputedStyle(document.querySelector('.walk')).display==='block'
    const mid=(innerHeight+(stack?document.querySelector('.workbench').offsetHeight:0))/2
    const section=document.querySelectorAll('.walk .leaf')[i]
    const b=section.getBoundingClientRect()
    scrollTo({top:i===0?0:scrollY+b.y+b.height/2-mid,behavior:'instant'})
    return section.id
  },i)
}
async function integrity(p){
  const problems=await p.evaluate(()=>{
    const ids=[...document.querySelectorAll('[id]')].map(e=>e.id)
    const links=[...document.querySelectorAll('a[href^="#"]')].map(e=>e.hash.slice(1))
    return [...new Set([...ids.filter((id,i)=>ids.indexOf(id)!==i),...links.filter(x=>!ids.includes(x))])]
  })
  assert.deepEqual(problems,[],'Duplicate IDs or missing local targets')
}
async function archive(p){
  const buffer=await p.locator('a.zip').getAttribute('href')
  assert.ok(buffer.startsWith('data:application/zip;base64,'))
  const files=unzipSync(Buffer.from(buffer.split(',')[1],'base64'))
  const names=await p.locator('#records article').evaluateAll(nodes=>nodes.map(el=>el.dataset.path))
  assert.equal(names.length,11)
  assert.equal(Object.keys(files).length,names.length)
  for(const name of names){
    const path='port-minnow/'+name
    const bytes=await readFile(path)
    assert.ok(bytes.equals(files[path]),'Mismatch '+name)
  }
}
async function tour(p){
  const poses=['Nudge','Lift','Shake','Check','Stamp','Ask Blue']
  const unique=new Set()
  for(const i of [0,1,2,3,4,5,4,3,2,1,0]){
    const anchor=await article(p,i)
    await advance(p,1130)
    const key=await p.locator('.desk-controls button').last().getAttribute('aria-label')
    assert.ok(key.startsWith(poses[i]),anchor+' selected '+key)
    const pose=await signature(p)
    assert.ok(pose.length>2500,anchor+' drawing missing')
    if(i===5){
      // Interrupt the handoff while the pencil is in the air. Manual
      // pause holds the gesture even though reduced motion uses a print.
      await p.locator('#pause').press('Enter')
      await advance(p,410)
      assert.equal(pose,await signature(p),'Pause should keep the exact handoff')
      await p.locator('#pause').press('Enter')
      await advance(p,2380)
      const signed=await signature(p)
      await advance(p,2700)
      assert.notEqual(signed,await signature(p),'The checked plan returns to Files')
      await p.locator('.desk-controls button').last().press('Enter')
      await advance(p,700)
      assert.notEqual(signed,await signature(p),'Blue is reviewing the plan again')
      await advance(p,2720)
    }
    if(i===0&&unique.size)continue
    unique.add(key)
  }
  assert.equal(unique.size,6)
  const before=await signature(p)
  await p.locator('.desk-controls button').first().press('Enter')
  await advance(p,500)
  assert.notEqual(before,await signature(p))
  await p.locator('#pause').click()
  assert.equal(await p.locator('#pause').getAttribute('aria-pressed'),'true')
  await advance(p,120)
  const quiet=await signature(p)
  await advance(p,610)
  assert.equal(quiet,await signature(p),'Paused plate should be still')
  assert.equal(await p.locator('.desk-controls').isHidden(),true)
  await p.locator('#pause').click()
  await advance(p,350)
  assert.notEqual(quiet,await signature(p),'Resuming should restore motion')
}

async function records(p){
  const book=p.locator('#records')
  const pick=book.locator('select')
  const place=p.url()
  await p.locator('a[href="#minnow-issue"]').first().click()
  assert.ok(await book.isVisible())
  assert.equal(new URL(p.url()).hash,'#minnow-issue')
  assert.equal(await pick.inputValue(),'minnow-issue')
  const callerY=await p.evaluate(()=>scrollY)
  await book.locator('.format').click()
  assert.ok((await book.locator('article:visible pre:visible').textContent()).includes('Issue #7'))
  await book.locator('.format').click()
  await book.locator('article:visible a').last().click()
  assert.equal(await pick.inputValue(),'minnow-plan')
  assert.equal(new URL(p.url()).hash,'#minnow-plan')
  await book.locator('.later').click()
  assert.equal(await pick.inputValue(),'minnow-inputs')
  await book.locator('.earlier').click()
  for(let j=0;j<11;j++){
    await pick.selectOption({index:j})
    assert.equal(await book.locator('article:visible').count(),1)
    assert.equal(await book.locator('article:visible').getAttribute('id'),await pick.inputValue())
    const fits=await book.evaluate(el=>[el,el.querySelector('.sheets')].every(box=>box.scrollWidth<=box.clientWidth+1))
    assert.ok(fits,'Horizontal overflow in file '+j)
  }
  await p.keyboard.press('Escape')
  await p.waitForURL(place)
  await advance(p,90)
  assert.ok(await book.isHidden())
  assert.ok(Math.abs((await p.evaluate(()=>scrollY))-callerY)<=2,'Reading location should survive a file visit')
  assert.ok(await p.locator('a[href="#minnow-issue"]').first().evaluate(e=>e.matches(':focus')))
  await p.locator('.explore').click()
  assert.equal(await pick.inputValue(),'minnow-readme')
  const entry=await p.evaluate(()=>scrollY)
  await book.locator('.later').click()
  await book.locator('.later').click()
  assert.equal(new URL(p.url()).hash,'#minnow-issue')
  await p.goBack()
  await p.waitForURL(place)
  await book.waitFor({state:'hidden'})
  await advance(p,170)
  assert.ok(Math.abs((await p.evaluate(()=>scrollY))-entry)<3,'Browser Back returns to the passage')
  await p.goForward()
  await book.waitFor({state:'visible'})
  assert.equal(await pick.inputValue(),'minnow-issue')
  await book.locator('.close').click()
  await p.waitForURL(place)
  assert.ok(await book.isHidden())
  await advance(p,120)
}

async function tabs(p){
  const tabs=p.locator('.tabs a')
  await tabs.nth(1).click()
  const check=async i=>{
    await advance(p,380)
    const name=await tabs.nth(i).getAttribute('aria-controls')
    assert.equal(new URL(p.url()).hash,'#'+name)
    assert.equal(await p.locator('.example:visible').count(),1)
    assert.equal(await p.locator('.example:visible').getAttribute('id'),name)
    const id='.example:visible canvas'
    const sig=await signature(p,id)
    assert.ok(sig.length>2500,'Missing drawing for '+name)
    await p.locator('.example:visible .proof').press('Enter')
    await advance(p,480)
    assert.notEqual(sig,await signature(p,id),name+' reacted')
  }
  await check(1)
  await tabs.nth(1).press('ArrowRight')
  await check(2)
  await tabs.nth(2).press('Home')
  await check(0)
  for(const [selector,panel]of [['.outro .start','#begin'],['.outro .secondary','#browse']]){
    await p.locator(selector).click()
    assert.ok(await p.locator('#workspaces[open] '+panel).isVisible())
    await p.keyboard.press('Escape')
    await advance(p,180)
    assert.ok(await p.locator('#workspaces').isHidden())
  }
}

async function openGuide(p){
  await p.goto(url)
  const link=p.locator('a.how')
  const guide=await link.evaluate(el=>el.href)
  await link.click()
  await p.waitForSelector('html.inking:not(.pending)')
  await p.evaluate(()=>document.fonts.ready)
  await p.addStyleTag({content:'html.handbook{scroll-behavior:auto}#records[open],#workspaces[open]{animation:none!important}'})
  await advance(p,220)
  return guide
}

async function withoutScripts(browser,engine){
  const p=await browser.newPage({viewport:{width:375,height:720},javaScriptEnabled:false,reducedMotion:'reduce'})
  observe(p,engine+' static')
  await p.goto(url)
  await p.locator('a.how').click()
  await assertWidth(p)
  await integrity(p)
  assert.equal(await p.locator('.walk .leaf:visible').count(),6)
  assert.equal(await p.locator('.example:visible').count(),3)
  const art=await p.locator('.print,.proof').evaluateAll(nodes=>nodes.map(x=>getComputedStyle(x).backgroundImage.startsWith('url(')))
  assert.equal(art.filter(Boolean).length,9)
  await p.locator('.explore').click()
  assert.ok(await p.locator('#minnow-readme').isVisible())
  // With scripts off the browser still follows the link to the right file.
  const file=await p.locator('#minnow-readme').boundingBox()
  assert.ok(file.y>=-1&&file.y<320,'The linked file should be in view')
  assert.equal(await p.locator('#records article:visible').count(),11)
  await archive(p)
  await p.close()
}

try{
  for(const engine of engines.length?engines:['chromium']){
    const browser=await localBrowser(engine)
    try{
      if(!readOnly){
        const p=await browser.newPage({viewport:{width:1366,height:820}})
        observe(p,engine)
        await freeze(p)
        const link=await openGuide(p)
        await integrity(p)
        await assertWidth(p)
        await archive(p)
        await tour(p)
        console.log(engine,'six illustrated plates, forward, reverse, pause and play')
        await records(p)
        await tabs(p)
        await p.locator('.story-link').click()
        await p.waitForSelector('html.animated')
        await p.close()
        console.log(engine,'eleven files, ZIP, backlinks, cases, GitHub dialog and return')
        const phone=await browser.newPage({viewport:{width:390,height:844},hasTouch:true,isMobile:engine!=='firefox'})
        observe(phone,engine+' phone')
        await freeze(phone)
        await openGuide(phone)
        await tour(phone)
        await records(phone)
        await tabs(phone)
        await phone.emulateMedia({reducedMotion:'reduce'})
        // The browser delivers media changes outside the stepped page clock.
        await phone.waitForSelector('#pause[aria-pressed="true"]')
        await phone.goto(link+'#otto-dev')
        await advance(phone,450)
        assert.equal(await phone.locator('#pause').getAttribute('aria-pressed'),'true')
        assert.equal(await phone.locator('.example:visible').getAttribute('id'),'otto-dev')
        await phone.goto(link+'#minnow-digest')
        await advance(phone,400)
        assert.equal(await phone.locator('#records select').inputValue(),'minnow-digest')
        await phone.locator('#records .close').tap()
        // The native dialog close event runs outside the stepped clock.
        // Wait for the reader to restore its caller before checking focus.
        await phone.waitForURL(link+'#decision')
        await advance(phone,130)
        await phone.setViewportSize({width:320,height:568})
        await assertWidth(phone)
        // The illustration stays on top of the text while scrolling.
        // Dismissing a direct link must leave focus in the visible area.
        await phone.goto(link+'#minnow-readme')
        await advance(phone,450)
        await phone.locator('#records .close').tap()
        await phone.waitForURL(link+'#checks')
        await advance(phone,220)
        assert.ok(await phone.locator('.explore').evaluate(e=>{
          const r=e.getBoundingClientRect()
          return e.matches(':focus')&&e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
        }),'After closing the README its link should be in view and focused')
        await phone.setViewportSize({width:568,height:320})
        await assertWidth(phone)
        await phone.close()
        console.log(engine,'phone, links, direct entry and reduced motion')
      }
      await withoutScripts(browser,engine)
      console.log(engine,'script-free plates, all examples and files')
    }finally{await browser.close()}
    assert.deepEqual(errors,[])
  }
}finally{await stop()}
