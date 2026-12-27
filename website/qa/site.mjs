import {chromium,webkit,firefox} from 'playwright'
import {fileURLToPath,pathToFileURL} from 'node:url'
import {resolve} from 'node:path'
import {preview} from 'vite'

export const engines={chromium,webkit,firefox}
export function localBrowser(key='chromium'){
  return engines[key].launch(key==='chromium'?{executablePath:process.env.CHROMIUM || '/usr/bin/chromium'}:{})
}
export async function server(){
  const url=process.env.URL
  if(url)return {url:url.startsWith('/')?pathToFileURL(url).href:url,stop(){}}
  const mode=await preview({logLevel:'error',base:'./',preview:{host:'127.0.0.1',port:4231,strictPort:false},build:{outDir:resolve('dist')}})
  return {url:mode.resolvedUrls.local[0],stop:()=>mode.close()}
}
export const scenes=['org','intent','action','review','improve','world']
export async function freeze(page){
  const base=new Date('2026-01-03T11:00:00Z')
  await page.clock.install({time:base})
  await page.clock.pauseAt(new Date(base.getTime()+500))
}
export async function seek(page,milliseconds){
  for(let diff=milliseconds;diff>0;diff-=750) await page.clock.fastForward(Math.min(750,diff))
}
