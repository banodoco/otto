import {setupReader} from './reader.js'
import {setupDirectory} from '../directory.js'
import {createBrush} from '../ink/brush.js'
import {ease,mix} from '../ink/paths.js'
import {bench} from './bench.js'
import {hostHit} from './host.js'
import {proof} from './proofs.js'

// Bookmarks are real anchors. All three examples read as ordinary sections
// when scripting is unavailable.
function examples(tabs,panels,show){
  const current=()=>panels.findIndex(el=>location.hash==='#'+el.id)
  tabs[0].parentNode.setAttribute('role','tablist')
  let selected
  function select(index,link=false){
    selected=index
    tabs.forEach((tab,i)=>{
      tab.setAttribute('aria-selected',String(index===i))
      tab.tabIndex=index===i?0:-1
      panels[i].hidden=index!==i
    })
    if(link){
      const hash=tabs[index].hash
      if(location.hash!==hash)history.replaceState(null,'',hash)
      tabs[index].focus({preventScroll:true})
    }
    show(index)
  }
  tabs.forEach((tab,i)=>{
    const panel=panels[i]
    tab.setAttribute('role','tab')
    tab.setAttribute('aria-controls',panel.id)
    panel.setAttribute('role','tabpanel')
    tab.addEventListener('click',e=>{
      if(e.button||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey)return
      e.preventDefault()
      select(i,true)
    })
    tab.addEventListener('keydown',e=>{
      if(e.metaKey||e.altKey||e.ctrlKey)return
      const n=tabs.length
      const next={Home:0,End:n-1,ArrowRight:(i+1)%n,ArrowLeft:(i+n-1)%n,' ':i}[e.key]
      if(next===undefined)return
      e.preventDefault()
      select(next,true)
    })
  })
  select(Math.max(0,current()))
  const linked=()=>{
    if(current()===-1)return
    if(selected!==current())select(current())
    tabs[0].parentNode.scrollIntoView({block:'start',behavior:'instant'})
  }
  window.addEventListener('hashchange',linked)
  if(current()>=0)requestAnimationFrame(linked)
}

function drawing(canvas){
  const ctx=canvas.getContext('2d')
  const pen=createBrush(ctx,1.14)
  function fit(){
    const box=canvas.getBoundingClientRect()
    if(!box.width)return
    const w=Math.min(1220,Math.round(box.width*Math.min(2.6,devicePixelRatio||1)))
    if(canvas.width!==w){canvas.width=w;canvas.height=Math.round(w*.8)}
  }
  function paint(draw,state){
    ctx.setTransform(canvas.width/1000,0,0,canvas.height/800,0,0)
    ctx.clearRect(0,0,1000,800)
    pen.on(ctx,()=>draw(pen,state))
  }
  function point(e){
    const box=canvas.getBoundingClientRect()
    return {x:(e.clientX-box.x)*1000/box.width,y:(e.clientY-box.y)*800/box.height}
  }
  return {fit,paint,point}
}

export function guide(){
  const doc=document.documentElement
  const $=q=>document.querySelector(q), all=q=>[...document.querySelectorAll(q)]
  const modal=$('#workspaces'),book=$('#records')
  if(modal?.showModal)setupDirectory()
  const leaves=all('.walk .leaf'), panels=all('.example')
  const stage=$('.workbench'),canvas=stage.querySelector('canvas'),pause=$('#pause')
  const mode=matchMedia('(prefers-reduced-motion: reduce)')
  const short=matchMedia('(max-width:509px) and (max-height:430px)')
  const cases=all('.proof')
  const backdrop=document.createElement('canvas')
  backdrop.setAttribute('aria-hidden','true')
  backdrop.width=1000
  backdrop.height=800
  if(!book?.showModal||!('inert' in HTMLElement.prototype)||!canvas.getContext('2d')||!('IntersectionObserver' in window)){
    doc.classList.remove('pending','inking')
    return
  }
  const desk=drawing(canvas),sample=drawing(backdrop)
  let t=0,last=null,stopped=mode.matches,frame=0,dirty=true,positions=[]
  let front=true,inside=false,i=0,selected=0,start=0,phase=0,from=0,choice=0
  let reviewAge=0,resumeReview=0
  let pointer=null,hot='',poke='',repeat=false,pressed=-Infinity,touched=-Infinity,count=0
  const taps={},age=()=>t-start
  const actions=()=>Object.fromEntries(Object.entries(taps).map(([k,v])=>[k,t-v]))
  let small=false,smallProof=false
  let holdDesk=false,holdSample=false
  const controls=$('.desk-controls'),feature=controls.lastElementChild
  function state(){
    return {t,now:t,phase,age:age(),reviewAge,still:stopped&&!holdDesk,small,
      hot,pointer,poke,sincePoke:t-pressed,repeat,actions:actions()}
  }
  function schedule(){
    if(!frame)frame=requestAnimationFrame(render)
  }
  function resize(){dirty=true;schedule()}
  function poses(){
    const stacked=getComputedStyle(stage).position==='sticky'&&getComputedStyle($('.walk')).display==='block'
    const mid=stacked?(innerHeight+stage.offsetHeight)/2:innerHeight/2
    positions=leaves.map((leaf,index)=>{
      const rect=leaf.getBoundingClientRect()
      return index?scrollY+rect.y+rect.height/2-mid:0
    })
    desk.fit()
    sample.fit()
    small=canvas.clientWidth<500
    smallProof=backdrop.clientWidth<500
    dirty=false
  }

  function turn(){
    // Scroll stays native. Choose the most legible passage and complete
    // its small movement even if the reader pauses between paragraphs.
    const y=scrollY
    let j=0
    for(let n=1;n<positions.length;n++)if(y>(positions[n]+positions[n-1])/2)j=n
    if(j!==selected){
      holdDesk=false
      start=t
      from=phase
      selected=j
      if(j===5||j===4){
        if(j===5)resumeReview=phase>4.36?reviewAge:0
        delete taps.stamp
      }
      describe()
      if(stopped||last===null||Math.abs(j-phase)>1.15)from=phase=j
    }
    if(!stopped)phase=mix(from,selected,ease(age(),0,from===5&&selected===4?.88:.63))
    else if(!holdDesk)phase=selected
    if(selected===5)reviewAge=age()+resumeReview
  }

  function render(now){
    frame=0
    if(document.hidden||modal.open||book.open){last=null;return}
    const dt=last===null?0:Math.min(.1,(now-last)/1000)
    if(!stopped)t+=dt
    if(dirty)poses()
    turn()
    if(front&&!short.matches)desk.paint(bench,state())
    if(inside)sample.paint(proof,{
      i,t:t-choice,now:t,small:smallProof,still:stopped&&!holdSample,
      hot:hoverSample,pointer:samplePoint,count,sincePoke:t-touched,
    })
    const moving=!stopped&&((front&&!short.matches)||inside)
    last=moving?now:null
    if(moving)schedule()
  }

  function describe(){
    const [key,what,left,top]=[
      ['letter','Nudge the envelope',42,38],
      ['files','Lift the drawing',59,26],
      ['letter','Shake out the report',47,28],
      ['files','Check the mast again',68,25],
      ['stamp','Stamp the link',49,39],
      ['stamp','Ask Blue to check again',35,33],
    ][selected]
    feature.dataset.gesture=key
    feature.setAttribute('aria-label',what)
    feature.style.left=left+'%'
    feature.style.top=top+'%'
  }

  function paused(value,manual=false){
    // Keep an interrupted gesture on the page. A different passage
    // gets its full illustration while the reader has motion off.
    holdDesk=holdSample=value&&manual
    stopped=value
    controls.hidden=stopped
    pause.setAttribute('aria-pressed',String(stopped))
    pause.setAttribute('aria-label',stopped?'Play animation':'Pause animation')
    for(const entry of cases){
      if(stopped)entry.removeAttribute('tabindex')
      else entry.tabIndex=0
      entry.setAttribute('role',stopped?'img':'button')
      entry.setAttribute('aria-label',stopped?entry.dataset.image:entry.dataset.play)
    }
    if(stopped)canvas.style.cursor=''
    if(!manual){
      pointer=null;hot='';samplePoint=null;hoverSample=false
      from=phase=selected
    }
    last=null
    schedule()
  }

  function itemAt(at){
    const {x,y}=at
    const who=hostHit(x,y,state())
    if(who)return who
    const within=(a,b,c,d)=>x>=a&&x<=c&&y>=b&&y<=d
    const red=within(300,387,552,597),blue=within(654,377,913,595)
    if(selected===0){
      if(red||within(308,218,538,382))return 'letter'
      if(blue||within(683,211,877,398))return 'files'
    }
    if(selected===1&&(blue||within(311,26,869,392)))return 'files'
    if(selected===2&&(red||within(335,39,640,386)))return 'letter'
    if(selected===3||selected===4){
      if(selected===4&&within(427,239,550,357))return 'stamp'
      if(red||within(252,60,479,354))return 'letter'
      if(blue||within(485,55,944,368))return 'files'
    }
    if(selected===5&&within(241,40,968,397))return 'stamp'
    return ''
  }
  canvas.addEventListener('pointermove',e=>{
    if(stopped||e.pointerType==='touch')return
    pointer=desk.point(e)
    hot=itemAt(pointer)
    canvas.style.cursor=hot?'pointer':''
  })
  canvas.addEventListener('pointerleave',()=>{if(!stopped){pointer=null;hot='';canvas.style.cursor=''}})
  function tap(key){
    if(stopped||!key)return
    if(key==='cup'&&t-taps.cup<1.6)return
    if(key==='stamp'&&t-taps.stamp<(selected===5?3.23:.66))return
    repeat=t-taps[key]<1.6
    poke=key
    taps[key]=pressed=t
    schedule()
  }
  canvas.addEventListener('click',e=>tap(itemAt(desk.point(e))))
  for(const button of controls.children){
    button.addEventListener('click',()=>tap(button.dataset.gesture))
  }
  let hoverSample=false,samplePoint=null
  function nudge(){
    if(stopped)return
    count++
    touched=t
    schedule()
  }
  for(const entry of cases){
    entry.dataset.image=entry.getAttribute('aria-label')
    entry.addEventListener('click',nudge)
    entry.addEventListener('keydown',e=>{
      if(e.key===' '||e.key==='Enter'){e.preventDefault();if(!e.repeat)nudge()}
    })
  }
  backdrop.addEventListener('pointermove',e=>{
    if(stopped||e.pointerType==='touch')return
    samplePoint=sample.point(e)
    hoverSample=true
  })
  backdrop.addEventListener('pointerleave',()=>{if(!stopped){samplePoint=null;hoverSample=false}})
  const observer=new IntersectionObserver(entries=>{
    for(const entry of entries){
      if(entry.target===stage)front=entry.isIntersecting
      if(entry.target===cases[i])inside=entry.isIntersecting
    }
    schedule()
  },{rootMargin:'34px 0px'})
  doc.classList.add('inking')
  describe()
  observer.observe(stage)
  setupReader(resize)
  examples(all('.tabs a'),panels,index=>{
    observer.unobserve(cases[i])
    holdSample=false
    i=index
    count=0
    choice=t
    touched=-Infinity
    hoverSample=false
    samplePoint=null
    cases[i].append(backdrop)
    observer.observe(cases[i])
    inside=true
    resize()
  })
  pause.addEventListener('click',()=>paused(!stopped,true))
  mode.addEventListener('change',()=>paused(mode.matches,false))
  document.addEventListener('visibilitychange',()=>{last=null;schedule()})
  addEventListener('pageshow',resize)
  addEventListener('resize',resize)
  addEventListener('scroll',schedule,{passive:true})
  modal.addEventListener('close',()=>{last=null;schedule()})
  document.fonts?.ready.then(resize)
  if(window.ResizeObserver)new ResizeObserver(resize).observe($('.walk'))
  paused(stopped)
  doc.classList.remove('pending')
}
