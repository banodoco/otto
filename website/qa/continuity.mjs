// Look one ten-thousandth of a turn either side of the joins. A paint
// difference is a place to inspect in the film, never a stand-alone grade.
import {mkdir,writeFile} from 'node:fs/promises'
import path from 'node:path'
import {localBrowser} from './site.mjs'
import {timings} from '../src/ink/timing.js'
const out=process.env.OUT||'artifacts/joins'
const root=process.env.URL||'http://127.0.0.1:4250/'
const browser=await localBrowser()
const cases=(process.env.TIMES||'.28,2.13,5.25,8.48,14.23,26.86').split(',').map(Number)
const turns=process.argv.slice(2)
const page=await browser.newPage({viewport:{width:1000,height:800}})
await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
page.on('pageerror',err=>console.error(err.message))
await mkdir(out,{recursive:true})
const joins=[]
const samples=process.env.STEPS?process.env.STEPS.split(',').map(Number):[0,1]
try{
for(const {name} of timings) {
  if(turns.length&&!turns.includes(name))continue
  for(const back of [false,true]){
    const url=new URL('qa/connection.html?name='+name+(back?'&back':''),root)
    await page.goto(url.href)
    await page.waitForFunction(()=>window.ready,{},{timeout:5800})
    await page.evaluate(()=>{
      const sample=document.createElement('canvas'),source=document.querySelector('canvas')
      const w=sample.width=500,h=sample.height=400
      const c=sample.getContext('2d',{willReadFrequently:true})
      function get(u,options){
        window.render(u,options)
        c.fillStyle='#fcf5eb'
        c.fillRect(0,0,w,h)
        c.drawImage(source,0,0,w,h)
        return c.getImageData(0,0,w,h)
      }
      window.compare=(u,t,back,action,age)=>{
        const local={t,now:t,still:false,arrival:false}
        if(action)Object.assign(local,{count:1,action,since:age,actions:{[action]:age}})
        const state=back?{high:local}:{low:local}
        const before=get(Math.max(0,u-.00005),state),after=get(Math.min(1,u+.00005),state)
        const a=before.data,b=after.data
        const delta=c.createImageData(w,h)
        let changed=0,large=0,total=0
        for(let i=0;i<a.length;i+=4){
          const change=Math.max(Math.abs(a[i]-b[i]),Math.abs(a[i+1]-b[i+1]),Math.abs(a[i+2]-b[i+2]))
          if(change>35)changed++
          if(change>100)large++
          total+=change
          delta.data[i]=Math.min(255,change*1.95)
          delta.data[i+1]=Math.min(255,change*1.07)
          delta.data[i+2]=Math.min(255,change*.69)
          delta.data[i+3]=255
        }
        let sheet
        if(large>8||changed>50){
          const triptych=document.createElement('canvas')
          triptych.width=w*3
          triptych.height=h
          const row=triptych.getContext('2d')
          ;[before,after,delta].forEach((img,i)=>row.putImageData(img,i*w,0))
          sheet=triptych.toDataURL('image/jpeg',.9).split(',')[1]
        }
        return {changed,large,total,sheet}
      }
    })
    for(const t of cases)for(const u of samples){
      if(u===(back?0:1)&&t!==cases[0])continue
      const action=process.env.ACTION, age=Number(process.env.AGE||.41)
      const {sheet,...info}=await page.evaluate(args=>window.compare(...args),[u,t,back,action,age])
      const key=[name,back?'back':'next',t,u,action||''].join('_')
      if(sheet)await writeFile(path.join(out,key+'.jpg'),Buffer.from(sheet,'base64'))
      joins.push({key,...info})
    }
  }
}
}finally{await browser.close()}
joins.sort((a,b)=>b.total-a.total)
console.table(joins.slice(0,Math.min(15,joins.length)))
await writeFile(path.join(out,'joins.json'),JSON.stringify(joins,null,2))
