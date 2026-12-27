// The same references are plain intra-page links in a printed copy.
// On screen, keep the paper open at one record without losing our place
// at the sorting desk.
export function setupReader(desk){
  const book=document.querySelector('#records')
  const pages=[...book.querySelectorAll('article')]
  const shelf=book.querySelector('.sheets')
  const picker=book.querySelector('select')
  const back=book.querySelector('.earlier'),next=book.querySelector('.later')
  const raw=book.querySelector('.format')
  const sourceFor=key=>document.querySelector('.guidebook a[href="#'+key+'"]')
  const sheetFor=id=>document.getElementById(id)?.closest('#records article')
  let caller,current,asText=false,dismiss=false

  function open(page,part){
    if(!page)return
    if(!book.open){
      book.showModal()
      picker.focus({preventScroll:true})
    }
    const index=pages.indexOf(page)
    current=page
    const file=page.dataset.path
    picker.value=page.id
    book.querySelector('.position').textContent=(index+1)+' / '+pages.length
    book.querySelector('[role=status]').textContent=file
    shelf.setAttribute('aria-label',file)
    back.disabled=index===0
    next.disabled=index===pages.length-1
    for(const entry of pages)entry.hidden=entry!==page
    const plain=page.querySelector('.plain')
    raw.hidden=!plain
    if(plain){
      raw.textContent=asText?'Read formatted':'View source'
      raw.setAttribute('aria-pressed',String(asText))
      page.querySelector('.typeset').hidden=asText
      plain.hidden=!asText
    }
    shelf.scrollTop=0
    if(part&&!asText&&part!==page.id){
      const section=document.getElementById(part)
      if(page.contains(section))shelf.scrollTop=section.getBoundingClientRect().top-shelf.getBoundingClientRect().top-18
    }
  }

  // The reader is one stop in history. Paging updates the shareable link
  // without making the visitor back through every file they just read.
  function visit(page,part=page?.id){
    if(!page)return
    const hash='#'+part
    if(!book.open)history.pushState({record:part},'',hash)
    else if(location.hash!==hash)history.replaceState(history.state,'',hash)
    open(page,part)
  }

  const links=document.querySelectorAll('a[href^="#minnow-"]')
  for(const link of links){
    const inside=book.contains(link)
    const key=link.hash.slice(1)
    if(!inside){
      link.setAttribute('aria-controls',book.id)
      link.setAttribute('aria-haspopup','dialog')
    }
    link.addEventListener('click',e=>{
      if(e.button||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey)return
      if(!sheetFor(key))return
      e.preventDefault()
      if(!inside)caller=link
      asText=false
      visit(sheetFor(key),key)
      if(inside)shelf.focus({preventScroll:true})
    })
  }
  function change(step){
    const from=book.querySelector(':focus')
    visit(pages[pages.indexOf(current)+step])
    if(from?.disabled)(step<0?next:back).focus({preventScroll:true})
  }
  back.addEventListener('click',()=>change(-1))
  next.addEventListener('click',()=>change(1))
  picker.addEventListener('change',()=>visit(sheetFor(picker.value)))
  raw.addEventListener('click',()=>{asText=!asText;open(current)})
  book.querySelector('.close').addEventListener('click',()=>book.close())
  book.addEventListener('pointerdown',e=>{dismiss=e.target===book})
  book.addEventListener('click',e=>{if(dismiss&&e.target===book)book.close()})
  book.addEventListener('close',()=>{
    if(book.open)return
    asText=false
    if(sheetFor(location.hash.slice(1))){
      if(history.state?.record)history.back()
      else history.replaceState(null,'','#'+caller.closest('.leaf,.cases').id)
    }
    caller?.focus({preventScroll:true})
    desk()
  })
  function linked(){
    const key=location.hash.slice(1)
    const page=sheetFor(key)
    if(!page){
      if(book.open)book.close()
      return
    }
    const origin=history.state?.record
    caller=sourceFor(origin||page.id)||sourceFor('minnow-readme')
    if(!origin){
      caller.closest('.leaf,.cases').scrollIntoView({block:'start',behavior:'instant'})
      // On short screens the final link can sit below the fold. Make
      // room for the returning focus before the dialog locks the page.
      caller.scrollIntoView({block:'nearest',behavior:'instant'})
    }
    asText=false
    open(page,key)
  }
  window.addEventListener('hashchange',linked)
  if(location.hash.startsWith('#minnow-'))requestAnimationFrame(linked)
}
