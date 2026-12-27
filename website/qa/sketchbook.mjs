// Expose the character and pen choreography on its own. Deterministic stage
// samples are for art direction. See performance.mjs for real frame times.
import {chromium} from 'playwright'
import {mkdir,writeFile} from 'node:fs/promises'
import path from 'node:path'
import {spawn} from 'node:child_process'
import {once} from 'node:events'

const studio=new URL('qa/studio.html',process.env.URL || 'http://127.0.0.1:4250/')
const out = process.env.OUT || 'artifacts/studies'
const browser=await chromium.launch({executablePath:process.env.CHROMIUM||'/usr/bin/chromium'})
const page=await browser.newPage({viewport:{width:1000,height:800}})
await page.route('**/@vite/client',route=>route.fulfill({ contentType:'text/javascript',body:'export function createHotContext(){return {on(){},accept(){},dispose(){}}}' }))
page.on('pageerror',err=>console.error('browser',err.message,err.stack))
const fps=+(process.env.FPS||24)
const linger=!!process.env.LINGER
const sequences={
  org:[12,6.65,'shuffle',9.38,'shuffle'],vision:[7.4,3.59,'tug'],plan:[5.2,3.3,'tape'],
  review:[6.5,4.78,'test'],improve:[9,5.1,'measure'],world:[10,5.3,'rail'],
}
try {
  await mkdir(out,{recursive:true})
  const keys=process.argv.slice(2)
  for(const key of (keys.length ? keys : Object.keys(sequences))){
    const [intro,...early]=sequences[key]
    const duration=linger?40:intro
    const actions=linger?[
      34.18,'attention',36.32,early[1],...(key==='org'?[38.5,'shuffle']:[])
    ]:early
    await page.goto(studio+'?scene='+key+'&t=0&scale=1')
    await page.waitForFunction(()=>window.ready,{},{timeout:5000})
    await page.evaluate(()=>{
      const photo=document.createElement('canvas'),source=document.querySelector('canvas')
      photo.width=1000;photo.height=800
      const context=photo.getContext('2d',{alpha:false})
      window.take=(t,action,linger)=>{
        const pointer=linger&&t>=32.2&&t<34.18?{x:500+340*Math.cos(t*2.7),y:373+235*Math.sin(t*2.7)}:null
        if(action){
          window.render(t,{pointer})
          if(action==='attention')window.poke(window.scene.favorite)
          else window.activate(action)
        }
        window.render(t,{pointer})
        context.fillStyle='#fcf5eb'
        context.fillRect(0,0,1000,800)
        context.drawImage(source,0,0)
        return photo.toDataURL('image/jpeg',.965).split(',')[1]
      }
    })
    const film=path.join(out,key+'.mp4')
    const child=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-f','image2pipe','-c:v','mjpeg','-framerate',String(fps),'-i','-','-an','-vcodec','libx264','-threads','2','-crf','15','-preset','veryfast','-pix_fmt','yuv420p','-movflags','+faststart',film],{stdio:['pipe','ignore','inherit']})
    const done=once(child,'close')
    for(let i=0;i<duration*fps;i++){
      const t=i/fps
      const action=actions.length&&t>=actions[0]?actions.splice(0,2)[1]:null
      const jpeg=await page.evaluate(([t,a,l])=>window.take(t,a,l),[t,action,linger])
      if(!child.stdin.write(Buffer.from(jpeg,'base64')))await once(child.stdin,'drain')
    }
    child.stdin.end()
    if((await done)[0])throw new Error('Film encode failed')
    const sheets=linger?[[0,6,'-entrance'],[6,26,'-idle'],[32,8,'-visit'],[0,40,'']]:[[0,duration,'']]
    for(const [ss,len,suffix]of sheets){
      const sample=spawn('ffmpeg',['-hide_banner','-loglevel','error','-y','-ss',String(ss),'-t',String(len),'-i',film,'-vf','fps='+20/len+',scale=365:-1:flags=lanczos,tile=4x5:margin=3:padding=3:color=#e1d7c6','-frames:v','1','-q:v','2',path.join(out,key+suffix+'.jpg')],{stdio:'inherit'})
      if((await once(sample,'close'))[0])throw new Error('Sheet encode failed')
    }
    await writeFile(path.join(out,key+'.json'),JSON.stringify({key,duration,fps,linger,script:linger?{pointerAt:32.2,attentionAt:34.18,action:early[1],activateAt:36.32}:early},null,2))
    console.log(film)
  }
}finally{await browser.close()}
