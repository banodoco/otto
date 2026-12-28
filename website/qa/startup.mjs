// Cost of the first drawing, background preparation, and an impatient
// reader's first turn. This test never drives or replaces the animation clock.
import {mkdir,writeFile} from 'node:fs/promises'
import path from 'node:path'
import {server,localBrowser} from './site.mjs'
const engine=process.env.ENGINE||'chromium'
const browser=await localBrowser(engine)
const {url,stop}=await server()
const out=process.env.OUT||'artifacts/startup'
const views=(process.env.VIEWS||'1440x900x1,390x844x3').split(',')
const starts=(process.env.STARTS||'org,world').split(',')
const wait=Number(process.env.WAIT||850)
const samples=[]
await mkdir(out,{recursive:true})
try {
 for(const vp of views)for(const start of starts)for(let i=0;i<Number(process.env.RUNS||1);i++){
  const [width,height,deviceScaleFactor]=vp.split('x').map(Number)
  const p=await browser.newPage({viewport:{width,height},hasTouch:width<600,isMobile:engine!=='firefox'&&width<600,deviceScaleFactor})
  await p.addInitScript(skip=>{
    const log=window.timings={gaps:[],long:[],art:[],inputs:[],paints:[],stageShifts:[]}
    if(window.PerformanceObserver)for(const [type,name]of [['longtask','long'],['paint','paints']]){
      if(PerformanceObserver.supportedEntryTypes.includes(type)){
        new PerformanceObserver(e=>log[name].push(...e.getEntries().map(q=>[q.startTime,q.duration,q.name]))).observe({type,buffered:true})
      }
    }
    // On touch devices the initial viewport can count as recent input.
    // Check the stage itself even when the shift is excluded from CLS.
    if(window.PerformanceObserver?.supportedEntryTypes.includes('layout-shift')){
      new PerformanceObserver(list=>{
        for(const entry of list.getEntries()){
          if(entry.sources?.some(s=>s.node?.matches?.('.stage,.paper'))){
            log.stageShifts.push([entry.startTime,entry.value])
          }
        }
      }).observe({type:'layout-shift',buffered:true})
    }
    const now=()=>Math.round(performance.now())
    // Checking without worker support exercises the synchronous fallback.
    if(skip)window.Worker=undefined
    else if(window.Worker){
      const worker=window.Worker
      window.Worker=class extends worker{
        constructor(...args){
          super(...args)
          log.worker=now()
          this.addEventListener('message',e=>{
            if(e.data.done)log.complete=now()
            else log.art.push([now(),e.data.pictures.length])
          })
        }
      }
    }
    let prev=0
    function count(){
      const t=now()
      if(!log.ready&&document.documentElement.classList.contains('animated'))log.ready=t
      if(prev)log.gaps.push([t,t-prev])
      prev=t
      requestAnimationFrame(count)
    }
    requestAnimationFrame(count)
    document.addEventListener('keydown',()=>log.inputs.push(now()),true)
  },!!process.env.SYNC)
  const errors=[]
  p.on('pageerror',err=>errors.push(err.message))
  await p.goto(url+'#'+start)
  await p.waitForSelector('html.animated')
  await p.waitForTimeout(wait)
  await p.keyboard.press(start==='world'?'ArrowUp':'ArrowDown')
  await p.waitForTimeout(2100)
  const log=await p.evaluate(()=>window.timings)
  if(log.stageShifts.some(([t])=>t<log.inputs[0]))errors.push('Drawing stage shifted on startup')
  const list=a=>a.map(v=>v[1]).sort((a,b)=>a-b)
  const after=list(log.gaps.filter(([t])=>t>=log.inputs[0])),before=list(log.gaps.filter(([t])=>t<log.inputs[0]))
  const p95=x=>x[Math.floor(x.length*.95)]
  const row={vp,start,first:log.paints[0]?.[0],ready:log.ready,prepared:log.complete,initial95:p95(before),turn95:p95(after),turnMax:after.at(-1),long:log.long.length}
  samples.push({row,log,errors})
  console.log(Object.entries(row).map(pair=>pair.join('=')).join(' '))
  await p.close()
  if(errors.length){console.error(errors);process.exitCode=1}
 }
}finally{
 await writeFile(path.join(out,engine+'.json'),JSON.stringify(samples,null,2))
 await browser.close()
 await stop()
}
