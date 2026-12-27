// Look for links disappearing behind the sticky desk and narrow configurations
// where the reader, file controls or alternate examples can spill off the page.
import {server,localBrowser} from './site.mjs'
import {strict as assert} from 'node:assert'

const sizes=(process.env.VIEWS||
  '280x653,320x500,320x568,360x640,375x667,390x844,412x915,430x932,480x505,480x320,508x400,510x320,550x723,568x320,640x480,667x375,740x360,760x690,768x1024,810x1080,812x375,900x1000,1024x768,1366x768,1440x936,1920x1080,2560x1440').split(',')
const {url,stop}=await server()
const engine=process.env.ENGINE||'chromium'
const browser=await localBrowser(engine)
const errors=[]
let links=0
try{
  const first=await browser.newPage()
  await first.goto(url)
  const guide=await first.locator('a.how').evaluate(a=>a.href)
  await first.close()
  for(const size of sizes){
    const [width,height]=size.split('x').map(Number)
    // Give each device its own session. Several hundred history edits on a
    // single document in a few seconds exceed WebKit's navigation rate limit.
    const p=await browser.newPage({viewport:{width,height},reducedMotion:'reduce'})
    p.on('pageerror',err=>errors.push(err.stack))
    await p.goto(guide)
    await p.waitForSelector('html.inking:not(.pending)')
    await p.evaluate(()=>document.fonts.ready)
    const result=await p.evaluate(async()=>{
      const $=q=>document.querySelector(q),all=q=>[...document.querySelectorAll(q)]
      const issues=[]
      const next=()=>new Promise(requestAnimationFrame)
      scrollTo(0,0)
      await next()
      await next()
      function within(e){
        const r=e.getBoundingClientRect()
        if(r.left<-.6||r.right>innerWidth+.6||e.scrollWidth>e.clientWidth+1&&e.clientWidth)
          issues.push(['spill',e.className||e.id||e.tagName,r.left,r.right,e.scrollWidth,e.clientWidth])
      }
      function accessible(e){
        return [...e.getClientRects()].some(r=>{
          const el=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)
          return !!el&&e.contains(el)
        })
      }
      for(const e of all('.guidebook header a')){
        if(e.clientHeight&&!accessible(e))issues.push(['header',e.textContent.trim()])
      }
      for(const tab of all('.tabs a')){
        tab.click()
        for(const e of all('.guidebook,.leaf>div:first-child,.intro,.tabs,.tabs a,.outro,.outro a,.example:not([hidden]),.example:not([hidden]) .file'))
          within(e)
      }
      $('.tabs a').click()
      // Moving backwards used to place the focused line *under* the desk.
      scrollTo(0,document.documentElement.scrollHeight)
      await next()
      const links=all('.leaf a,.cases .intro a')
      for(const e of links.reverse()){
        e.focus()
        await next()
        if(!accessible(e))await next()
        if(!accessible(e))issues.push(['obscured',e.textContent.trim(),Math.round(e.getBoundingClientRect().y)])
      }
      $('.explore').click()
      const picker=$('#records select')
      for(const el of all('#records,.file-browser,.file-actions,.file-actions button,.file-actions a'))within(el)
      for(const option of picker.options){
        picker.value=option.value
        picker.dispatchEvent(new Event('change'))
        within($('#records .sheets'))
      }
      $('#records .close').click()
      return {links:links.length,issues}
    })
    await p.waitForURL(u=>!u.hash.startsWith('#minnow-'))
    await p.close()
    links+=result.links
    errors.push(...result.issues.map(issue=>size+' '+JSON.stringify(issue)))
  }
  for(const issue of errors)console.log(issue)
  console.log(engine,sizes.length,'guide sizes,',links,'reverse focus checks,',sizes.length*11,'records,',errors.length,'issues')
  assert.equal(errors.length,0)
}finally{
  await browser.close()
  await stop()
}
