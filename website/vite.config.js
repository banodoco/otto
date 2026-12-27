import {defineConfig} from 'vite'
import {printRecords} from './press.mjs'
import {readFileSync} from 'node:fs'

// The header, GitHub dialog and its portraits are printed into the HTML
// for both URLs, including when a reader has disabled JavaScript.
function sharedInk(){
  return {
    name:'otto-print',
    transformIndexHtml:{
      order:'pre',
      handler(html,ctx){
        return html.replace(/<!-- include (icons|github|start|otto|desk|records) -->/g,(_,name)=>{
          if(name==='records')return printRecords()
          const part=readFileSync(new URL('./src/includes/'+name+'.html',import.meta.url),'utf8').trimEnd()
          return name==='otto'&&ctx.path.includes('/how-it-works/') ? part.replace('#org','../') : part
        })
      },
    },
  }
}
export default defineConfig({
  plugins:[sharedInk()],
  build:{
    // The main module also runs in a worker, without a document.
    modulePreload:false,
    rollupOptions:{input:['index.html','how-it-works/index.html']},
  },
})
