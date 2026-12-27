import {guide} from '../how/guide.js'
import {read} from './main.js'
import {prepare} from './prepare.js'

// There is only one book of drawings. The worker reuses the downloaded
// module. A standalone HTML file can share the same source through a Blob.
function printWorker(){
  const inline=document.querySelector('script[data-book]')
  const options={type:'module',name:'Otto drawings'}
  if(!inline)return new Worker(import.meta.url,options)
  const url=URL.createObjectURL(new Blob([inline.textContent],{type:'text/javascript'}))
  try{return new Worker(url,options)}
  finally{URL.revokeObjectURL(url)}
}

if(typeof document==='undefined')self.onmessage=prepare
else if(document.documentElement.classList.contains('handbook'))guide()
else read(printWorker)
