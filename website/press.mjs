// One set of real files supplies the reader, its source view and the ZIP.
// No Markdown renderer or archive code needs to ship to the browser.
import {readFileSync} from 'node:fs'
import {posix} from 'node:path'
import {marked,Renderer} from 'marked'
import {zipSync,strToU8} from 'fflate'

const files=[
  'README.md','vision.md','issue.md','ingest.md','digest.md',
  'gaps/mast.md','projects/span/plan.md','projects/span/inputs.md',
  'projects/span/tasks.md','review.md','otto.toml',
]
const id=file=>'minnow-'+posix.parse(file).name.toLowerCase()
const escape=s=>s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')

function body(file,raw){
  if(file.endsWith('.toml'))return '<pre><code>'+escape(raw)+'</code></pre>'
  // Only print the local, checked-in example. Resolve relative links before
  // an HTML optimizer ever sees them. Headings are scoped to their file.
  const renderer=new Renderer()
  // One task fits on a phone as a short set of fields. Its raw Markdown
  // still shows the six columns an agent would actually edit.
  renderer.table=function({header,rows}){
    const inline=cell=>this.parser.parseInline(cell.tokens)
    return rows.map(row=>'<dl>'+row.map((cell,i)=>
      '<dt>'+inline(header[i])+'</dt><dd>'+inline(cell)+'</dd>'
    ).join('')+'</dl>').join('\n')
  }
  const md=marked.parse(raw,{async:false,renderer})
  return md.replace(/<a href="([^"]+)">/g,(_,href)=>{
    const [path,fragment]=href.split('#')
    const dest=path?posix.join(posix.dirname(file),path):file
    if(!files.includes(dest))throw new Error('Unbound example link '+file+' → '+dest)
    return '<a href="#'+id(dest)+(fragment?'--'+fragment:'')+'">'
  }).replace(/<h([12])>(.*?)<\/h\1>/g,(_,level,heading)=>{
    const n=Number(level)+2
    const slug=heading.toLowerCase().replace(/[^a-z0-9 ]/g,'').trim().replace(/ +/g,'-')
    return '<h'+n+' id="'+id(file)+'--'+slug+'">'+heading+'</h'+n+'>'
  })
}

export function printRecords(){
  const archive={},sections=[],options=[]
  for(const file of files){
    const raw=readFileSync(new URL('./port-minnow/'+file,import.meta.url),'utf8')
    archive['port-minnow/'+file]=strToU8(raw)
    const source=file.endsWith('.md')?'<pre class="plain" hidden><code>'+escape(raw)+'</code></pre>':''
    sections.push(`<article id="${id(file)}" data-path="${file}" aria-label="${file}">
      <div class="filename">${file}</div>
      <div class="typeset">${body(file,raw)}</div>${source}
    </article>`)
    options.push(`<option value="${id(file)}">${file}</option>`)
  }
  const bytes=zipSync(archive,{level:9,mtime:new Date(2026,0,1)})
  const href='data:application/zip;base64,'+Buffer.from(bytes).toString('base64')
  return readFileSync(new URL('./src/includes/records.html',import.meta.url),'utf8')
    .replace('<!-- files -->',()=>sections.join('\n'))
    .replace('<!-- paths -->',()=>options.join('\n'))
    .replace('PORT_MINNOW_ZIP',()=>href)
}
