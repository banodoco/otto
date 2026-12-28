// Look for clipped type, unreachable links and collisions with the active
// drawing. Exercise both sides of each responsive layout breakpoint.
import {server,localBrowser,scenes,freeze,seek} from './site.mjs'

const engine=process.env.ENGINE||'chromium'
const browser=await localBrowser(engine)
const {url,stop}=await server()
const views=(process.env.VIEWS||
  '270x500,290x553,320x568,360x640,375x667,390x844,393x852,412x915,430x932,456x673,480x790,550x723,575x830,600x690,640x690,646x666,660x780,694x674,568x310,667x375,740x360,812x375,844x390,915x412,932x430,1024x600,768x1024,810x1080,820x1180,912x1368,1024x768,1180x820,1280x720,1366x768,1440x900,1536x864,1920x1080,2560x1440,2560x1080').split(',')
const errors=[]
const page=await browser.newPage({viewport:{width:1366,height:768},reducedMotion:'reduce'})
page.on('pageerror',err=>errors.push(err.message))
await freeze(page)
try {
  await page.goto(url)
  await page.waitForSelector('html.animated')
  await page.evaluate(()=>document.fonts.ready)
  await page.clock.runFor(80)
  for(const view of views) {
    const [width,height]=view.split('x').map(Number)
    await page.setViewportSize({width,height})
    await page.clock.runFor(60)
    for(const id of scenes){
      await page.evaluate(id=>document.querySelector('.steps a[href="#'+id+'"]').click(),id)
      await seek(page,65)
      const problems=await page.evaluate(()=>{
        const results=[]
        const $=q=>document.querySelector(q),$$=q=>[...document.querySelectorAll(q)]
        const rect=el=>el.getBoundingClientRect()
        const overlap=(a,b)=>a.left<b.right-1&&b.left<a.right-1&&a.top<b.bottom-1&&b.top<a.bottom-1
        const title=el=>el.className||el.getAttribute('aria-label')||el.tagName
        const width=innerWidth,height=innerHeight
        const buttons=$$('header a:not(.read),footer button,footer a').filter(el=>el.clientHeight)
        const paper=$('.paper'),image=rect(paper)
        const thumb=document.createElement('canvas'),s=1/3
        thumb.width=Math.ceil(image.width*s);thumb.height=Math.ceil(image.height*s)
        const c=thumb.getContext('2d',{willReadFrequently:true})
        c.drawImage(paper,0,0,thumb.width,thumb.height)
        const pixels=c.getImageData(0,0,thumb.width,thumb.height).data
        const blocks=$$('.chapter.active .copy > *')
        for(const el of [...blocks,...buttons]){
          const r=rect(el)
          const b=[r.left,r.top,r.right,r.bottom].map(Math.round)
          if(r.left<-.6||r.top<-.6||r.right>width+.6||r.bottom>height+.6)results.push([title(el),'screen edge',b])
          for(const btn of buttons){
            if(btn!==el&&overlap(r,rect(btn)))results.push([title(el),'control overlap',title(btn),b])
          }
          if(!buttons.includes(el)&&overlap(r,image)){
            let corners=0
            for(let y=Math.max(0,Math.ceil((r.top-image.top)*s));y<Math.min(thumb.height,(r.bottom-image.top)*s);y++){
              for(let x=Math.max(0,Math.ceil((r.left-image.left)*s));x<Math.min(thumb.width,(r.right-image.left)*s);x++){
                if(pixels[(y*thumb.width+x)*4+3]>84)corners++
              }
            }
            if(corners>4)results.push([title(el),'touches art',corners,b])
          }
        }
        function checkTarget(btn){
          const r=rect(btn),el=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)
          if(el!==btn&&!btn.contains(el))results.push([title(btn),'covered',title(el)])
          if(r.width<23.99||r.height<23.99)results.push([title(btn),'small',r.width,r.height])
        }
        for(const btn of buttons)checkTarget(btn)
        for(const link of $$('.chapter.active .actions a'))checkTarget(link)
        // The link to the reading edition appears on keyboard focus.
        const read=$('header .read')
        read.focus({preventScroll:true})
        checkTarget(read)
        if(!read.matches(':focus')||read.hash!=='#'+$('.chapter.active').id)results.push(['read','wrong chapter'])
        read.blur()
        return results
      })
      for(const row of problems)errors.push(view+' '+id+' '+JSON.stringify(row))
    }
    await page.locator('#world .start').click()
    for(const tab of ['begin','browse']){
      await page.locator('#'+tab+'-tab').click()
      await page.clock.runFor(30)
      const overflow=await page.locator('#workspaces').evaluate(el=>el.scrollWidth-el.clientWidth)
      if(overflow>1)errors.push([view,tab,'panel overflow',overflow])
    }
    await page.keyboard.press('Escape')
    await page.clock.runFor(40)
  }
  // At 4:3 the waterfront used to cross the longer title on the way back.
  // Sample the drawing itself so changes to either type or timing are covered.
  await page.setViewportSize({width:1024,height:768})
  await page.emulateMedia({reducedMotion:'no-preference'})
  await page.waitForSelector('.page[data-playing][data-chapter=world]')
  await seek(page,3850)
  await page.keyboard.press('PageUp')
  let visible=false
  for(let ms=50;ms<=1300;ms+=50){
    await seek(page,50)
    const coverage=await page.evaluate(()=>{
      const heading=document.querySelector('#title-improve')
      if(!heading.offsetWidth||Number(getComputedStyle(heading.parentElement).opacity)<.05)return null
      const point=heading.querySelector('.stop').getBoundingClientRect()
      const paper=document.querySelector('.paper'),r=paper.getBoundingClientRect()
      const k=paper.width/r.width
      const area=paper.getContext('2d').getImageData((point.x-r.x-32)*k,(point.y-r.y)*k,(point.width+36)*k,point.height*k)
      return area.data.some((value,j)=>j%4===3&&value>84)
    })
    if(coverage!==null)visible=true
    if(coverage)errors.push(['harbor return',ms,'art covers heading'])
  }
  if(!visible)errors.push('Missing heading on return from the harbor')
  for(const problem of errors)console.log(problem)
  console.log(engine,views.length,'viewports,',views.length*scenes.length,'illustrations,',views.length*2,'panel states,',errors.length,'issues')
  if(errors.length)process.exitCode=1
} finally {
  await browser.close()
  await stop()
}
