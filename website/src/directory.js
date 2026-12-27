// The same desk opens from either end of the story. All the source links
// remain normal anchors when JavaScript is unavailable or the file is offline.
export function setupDirectory(){
  const dialog=document.querySelector('#workspaces')
  const sources=[...document.querySelectorAll('[data-open]')]
  const tabs=[...dialog.querySelectorAll('[role=tab]')]
  const panels=[...dialog.querySelectorAll('[role=tabpanel]')]
  const manual=dialog.querySelector('.manual')
  const field=manual.querySelector('textarea')
  const report=dialog.querySelector('#copy-status')
  let timer=0,caller=null,operation=0
  let outside=false

  function reset(){
    operation++
    clearTimeout(timer)
    manual.hidden=true
    field.value=''
    dialog.classList.remove('sent')
    report.textContent=''
    for(const button of dialog.querySelectorAll('.copy-text')){
      const span=button.querySelector('span')
      if(!button.dataset.label)button.dataset.label=span.textContent
      span.textContent=button.dataset.label
      button.querySelector('use').setAttribute('href','#sheets')
    }
  }
  function select(key){
    reset()
    const active=key==='browse'?1:0
    tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-selected',String(i===active))
      tab.tabIndex=i===active?0:-1
      panels[i].hidden=i!==active
    })
    dialog.scrollTop=0
    if(dialog.open)tabs[active].focus({preventScroll:true})
  }
  function open(source){
    caller=source
    select(source.dataset.open)
    dialog.showModal()
    source.setAttribute('aria-expanded','true')
    tabs.find(t=>t.tabIndex===0).focus({preventScroll:true})
  }
  for(const source of sources) {
    source.setAttribute('aria-haspopup','dialog')
    source.setAttribute('aria-controls',dialog.id)
    source.setAttribute('aria-expanded','false')
    source.addEventListener('click',event=>{
      if(event.metaKey||event.ctrlKey||event.altKey||event.shiftKey)return
      event.preventDefault()
      open(source)
    })
  }
  dialog.querySelector('.close').addEventListener('click',()=>dialog.close())
  dialog.addEventListener('pointerdown',e=>{outside=e.target===dialog})
  dialog.addEventListener('click',e=>{if(outside&&e.target===dialog)dialog.close()})
  dialog.addEventListener('close',()=>{
    reset()
    caller?.setAttribute('aria-expanded','false')
    if(caller&&!caller.closest('[inert]'))caller.focus({preventScroll:true})
    caller=null
  })
  for(const [i,tab] of tabs.entries()){
    tab.addEventListener('click',()=>select(panels[i].id))
    tab.addEventListener('keydown',e=>{
      if(e.altKey||e.ctrlKey||e.metaKey)return
      const next=({ArrowLeft:1-i,ArrowRight:1-i,Home:0,End:1})[e.key]
      if(typeof next!=='number')return
      e.preventDefault()
      select(panels[next].id)
    })
  }
  function textFor(panel){
    if(panel.id==='begin'){
      return panel.querySelector('p').textContent.trim()+'\n\nFollow the Otto setup guide at '+panel.querySelector('.guide').href
    }
    const examples=[...panel.querySelectorAll('.entry')].map(entry=>{
      const a=entry.querySelector('.workspace')
      const detail=entry.querySelector('a.evidence')
      const name=a.textContent.trim()
      const primary=name==='Astrid Marketing'?'Astrid Marketing (public plan)':name
      let record=primary+' — '+a.href
      if(detail&&name!=='Astrid Marketing')record+='\n'+detail.textContent.trim()+' — '+detail.href
      return record
    })
    return 'Look at these Otto examples and templates. Ask about my goals, then suggest which roles, workflows and checks I could reuse for my own org. Explain what you would adapt and why.\n\n'+examples.join('\n\n')
  }
  async function copy(button) {
    reset()
    const n=operation
    const text=textFor(button.closest('section'))
    let copied=false
    try{
      await navigator.clipboard.writeText(text)
      copied=true
    }catch{
      if(n!==operation)return
      // Clipboard access may be disabled in an embed or a local file.
      manual.hidden=false
      field.value=text
      field.focus({preventScroll:true})
      field.select()
      try{copied=document.execCommand('copy')}catch{}
      if(!copied){
        report.textContent='Copy this selected text for your agent.'
        field.scrollIntoView({block:'nearest'})
        return
      }
      manual.hidden=true
      button.focus({preventScroll:true})
    }
    if(n!==operation)return
    dialog.classList.add('sent')
    button.querySelector('use').setAttribute('href','#sent')
    button.querySelector('span').textContent='Copied'
    report.textContent='Copied to clipboard.'
    timer=setTimeout(reset,2400)
  }
  for(const button of dialog.querySelectorAll('.copy-text')){
    button.addEventListener('click',()=>copy(button))
  }
  dialog.classList.add('ready')
  if(location.hash==='#workspaces')open(sources[0])
}
