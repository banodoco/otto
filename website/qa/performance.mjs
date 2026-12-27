// Run against the built site. Measures real browser frames. No virtual clock,
// capture loop, command stream simulation or image export on the hot path.
import {mkdir,writeFile} from 'node:fs/promises'
import path from 'node:path'
import {timings} from '../src/ink/timing.js'
import {server,localBrowser,scenes} from './site.mjs'
const engine=process.env.ENGINE||'chromium'
const output=process.env.OUT||'artifacts/timing'
const browser=await localBrowser(engine)
const {url,stop}=await server()
const views=(process.env.VIEWS||'1440x900x1,390x844x3').split(',')
await mkdir(output,{recursive:true})
const durations=[4900,3600,3400,4250,10200,8000]
function distribution(nums){
  const sorted=nums.filter(Number.isFinite).sort((a,b)=>a-b)
  const n=sorted.length
  const p=q=>Math.round(sorted[Math.max(0,Math.ceil(n*q)-1)]*10)/10
  return {n,p50:p(.5),p95:p(.95),p99:p(.99),max:p(1),over50:sorted.filter(x=>x>50.2).length}
}
try{
for(const view of views){
  const [width,height,deviceScaleFactor=1]=view.split('x').map(Number)
  const page=await browser.newPage({viewport:{width,height},deviceScaleFactor,isMobile:engine!=='firefox'&&width<600,hasTouch:width<600})
  const errors=[]
  page.on('pageerror',err=>{errors.push(err.stack);console.error(err.message)})
  await page.addInitScript(()=>{
    const log=window.sample={frames:[],script:[],long:[],choose:[],shifts:[],paints:[]}
    if(window.PerformanceObserver){
      for(const [type,array]of [['longtask','long'],['layout-shift','shifts'],['paint','paints']]){
        if(!PerformanceObserver.supportedEntryTypes.includes(type))continue
        new PerformanceObserver(list=>{for(const entry of list.getEntries())log[array].push([entry.startTime,entry.duration,entry.name,entry.value,entry.hadRecentInput])}).observe({type,buffered:true})
      }
    }
    const raf=window.requestAnimationFrame.bind(window)
    let last
    function observe(){
      const now=performance.now()
      log.frames.push([now,last===undefined?null:now-last])
      last=now
      raf(observe)
    }
    raf(observe)
    window.requestAnimationFrame=cb=>raf(t=>{
      const start=performance.now()
      cb(t)
      log.script.push([start,performance.now()-start])
    })
    document.addEventListener('keydown',()=>log.choose.push(performance.now()),true)
  })
  await page.goto(url)
  await page.waitForSelector('html.animated')
  for(let i=0;i<6;i++) {
    if(i>0)await page.keyboard.press('ArrowDown')
    await page.waitForTimeout(durations[i])
  }
  await page.keyboard.press('Home')
  await page.waitForTimeout(1100)
  const log=await page.evaluate(()=>({...window.sample,memory:performance.memory?.usedJSHeapSize,paper:[document.querySelector('.paper').width,document.querySelector('.paper').height],ua:navigator.userAgent}))
  const starts=[0,...log.choose]
  const results=[],phases=[]
  for(const [i,t] of starts.entries()){
    const until=starts[i+1]||Infinity
    const name=scenes[i]||'return'
    function windowStats(name,from,to){
      const segment=list=>list.filter(([a])=>a>=from&&a<to).map(v=>v[1])
      const frames=distribution(segment(log.frames))
      const draw=distribution(segment(log.script))
      const long=segment(log.long)
      return {name,frames,draw,long}
    }
    results.push(windowStats(name,t,until))
    const turn=timings[i-1]
    if(turn)phases.push(windowStats('→ '+name,t,t+1000*turn.duration))
    const settle=t+(turn?1000*turn.duration:i?0:560)
    phases.push(windowStats(name,settle,until))
  }
  console.info(engine,view,'raster',log.paper,'paints',log.paints,'CLS',log.shifts.filter(s=>!s[4]).reduce((sum,s)=>sum+s[3],0))
  console.table(phases.map(({name,frames,draw,long})=>({name,...frames,draw95:draw.p95,drawMax:draw.max,long:long.length})))
  await writeFile(path.join(output,engine+'-'+view+'.json'),JSON.stringify({results,phases,errors,log},null,1))
  await page.close()
  if(errors.length)process.exitCode=1
}
}finally{
  await browser.close()
  await stop()
}
