import {setupDirectory} from '../directory.js'
import {listen} from './gestures.js'
import {drawingSpace} from './layout.js'
import {composition,crossing,turn,arriving,departing} from './turn.js'
import {advanceTurn,pull,push,release} from './drive.js'
import {clamp} from './paths.js'
import {chapters} from './catalog.js'

export function read(pressFactory){
  const doc=document.documentElement
  const $=q=>document.querySelector(q)
  const page=$('.page'),canvas=$('.paper'),main=$('main')
  const sections=[...document.querySelectorAll('.chapter')]
  const copies=sections.map(el=>el.querySelector('.copy'))
  const steps=[...document.querySelectorAll('.steps a')]
  let pendingHash
  const setHash=(i,explicit=false,retry=true)=>{
    clearTimeout(pendingHash)
    const id='#'+sections[i].id
    if(location.hash===id)return
    // WebKit can reject history changes during a burst of chapter choices.
    // Keep turning the page. Retry only the last URL once the limit clears.
    try {history[explicit?'pushState':'replaceState'](null,'',id)}
    catch(error){if(error.name!=='SecurityError')throw error}
    if(retry&&location.hash!==id)pendingHash=setTimeout(()=>setHash(i,explicit,false),10_100)
  }
  function index(key){
    const alias=({team:'org',work:'review',vision:'improve'})[key]||key
    return Math.max(0,sections.findIndex(el=>el.id===alias))
  }
  const media=matchMedia('(prefers-reduced-motion: reduce)')
  // At high page zoom there isn't room for text, controls and a drawing
  // on one screen. Keep the same chapters in a normal scrolling document.
  const compact=matchMedia('(max-height:309px), (max-width:269px), (max-width:567px) and (min-aspect-ratio:11/10), (max-height:499px) and (max-aspect-ratio:11/10)')
  const workspaces=$('#workspaces')
  const userReading=new URLSearchParams(location.search).has('read')
  const modal=typeof workspaces.showModal==='function'
  if(modal)setupDirectory()
  if(userReading||!canvas.getContext('2d')||!modal||doc.classList.contains('reading')){
    doc.className='reading'
  }else{
    boot()
  }

  function boot(){
    const space=drawingSpace(canvas,sections)
    const buttons=$('.hotspots'),status=$('#status'),counter=$('.number')
    const city={}

    let position=index(location.hash.slice(1)), stopped=media.matches, time=0
    let pointer=null,hover='',focus='',frame=0,last=null,travel=null
    let resizeNeeded=true,warming=null,press=null,painted=false

    function visit(i) {
      return {i,t:stopped?chapters[i].still:0,still:stopped,action:'',when:-Infinity,count:0,prev:null,poke:'',pokedAt:null,knock:-Infinity}
    }
    let current=visit(position)
    let reading=false, bookmark=position
    function state(v,t=v.t,interactive=true){
      const i=v.i, p=interactive&&pointer?space.hit(i,pointer):null
      const ages={}
      if(i===5)for(const [key,at]of Object.entries(city))ages[key]=time-at
      if(v.action)ages[v.action]=t-v.when
      const s={t,now:time,arrival:v.arrival,still:v.still,small:space.phone,pointer:p,hot:'',action:v.action,
        count:v.count,since:t-v.when,prev:v.prev,actions:ages,pauses:v.pauses,
        poke:v.poke,pokedAt:v.pokedAt,sincePoke:t-v.knock,
        prevPoke:v.beforePoke?{...v.beforePoke,sincePoke:t-v.beforePoke.knock}:null}
      if(interactive){
        s.hot=focus||(p&&chapters[i].pick?.(p.x,p.y,s))||''
        const hit=s.hot||(p&&chapters[i].actor?.(p.x,p.y,s))||''
        if(hit!==hover){
          hover=hit
          canvas.style.cursor=hover?'pointer':''
        }
      }
      return s
    }
    function poke(who,at=null){
      if(travel||!who||stopped)return
      if(current.poke){
        const {poke,pokedAt,knock}=current
        current.beforePoke={poke,pokedAt,knock}
      }
      current.pauses=chapters[current.i].interrupt?.(current.pauses,current.t,who)
      current.poke=who
      current.pokedAt=at
      current.knock=current.t
      redraw()
    }
    function activate(key){
      if(travel||!key)return
      const v=current
      const before=state(v)
      const reply=chapters[v.i].revisit?.(before,key)
      if(reply)return poke(reply)
      v.prev={...before,pose:chapters[v.i].snapshot?.(before),prev:v.prev?{...v.prev,prev:null}:null}
      if(!stopped)v.pauses=chapters[v.i].interrupt?.(v.pauses,v.t,key)
      v.action=key
      if(!v.count)v.count=chapters[v.i].initialCount?.(v.prev)||0
      v.count++
      v.when=v.t
      if(stopped){
        v.still=true
        v.t=chapters[v.i].still
        v.when=v.t-4.8
      }
      if(v.i===5)city[key]=time-(stopped?4.8:0)
      if(v.i===0)status.textContent=['Reporting lines','A circular handoff','Two parallel crews'][v.count%3]
      else if(v.i===1)status.textContent='Toot! The tug lets off a puff of steam.'
      else if(v.i===3)status.textContent=key==='fits'?'A person walks across the bridge.':'The boat’s funnel hits the bridge. More clearance is needed.'
      else if(v.i===5)status.textContent='Review shared with the '+({works:'workshop',harbor:'harbor',rail:'railway'})[key]+'.'
      else status.textContent=chapters[v.i].cursor?.[key]||''
      redraw()
    }

    const spots={measure:[295,568,287,282],test:[505,215,463,277],tug:[560,305,132,120]}
    const faces=[null,[560,668,189,148],null,[768,588,175,166],[512,563,182,193]]
    function locate(button,s){
      const {i}=current, key=button.dataset.action
      const getSpot=chapters[i].spot
      const xy=getSpot?getSpot(key,s):key==='hello'?faces[i]:spots[key]
      // When a district is beyond the close-up, the keyboard label
      // remains available, without circling a different district.
      button.classList.toggle('out-of-frame',!xy)
      space.place(button,i,...(xy||[500,400,80,80]))
    }
    function positionButtons(){
      const s=state(current,current.t,false)
      for(const button of buttons.children)locate(button,s)
    }
    function buildButtons(){
      buttons.replaceChildren()
      const {cursor={},favorite}=chapters[current.i]
      focus=''
      const actions={...cursor}
      if(favorite&&!stopped)actions.hello='Get a character’s attention'
      for(const [key,label]of Object.entries(actions)){
        const b=document.createElement('button')
        b.type='button'
        b.setAttribute('aria-label',label)
        b.dataset.action=key
        b.addEventListener('focus',()=>{
          focus=key
          buttons.dataset.choice=label
          locate(b,state(current,current.t,false))
          redraw()
        })
        b.addEventListener('blur',()=>{focus='';redraw()})
        b.addEventListener('click',()=>key==='hello'?poke(favorite):activate(key))
        buttons.append(b)
      }
      positionButtons()
    }
    function controls(i,announce=false){
      position=i
      page.dataset.chapter=sections[i].id
      counter.textContent='0'+(i+1)+' / 06'
      for(const [j,l]of steps.entries()){
        if(i===j)l.setAttribute('aria-current','step')
        else l.removeAttribute('aria-current')
        l.classList.toggle('past',j<i)
        sections[j].inert=j!==i
      }
      $('.read').href='?read#'+sections[i].id
      if(announce){
        status.textContent=[steps[i].getAttribute('aria-label')+'.',
          copies[i].querySelector('p')?.textContent,
          sections[i].querySelector('.still').getAttribute('aria-label')].filter(Boolean).join(' ')
      }
    }
    function show(i){
      for(let j=0;j<sections.length;j++){
        sections[j].classList.toggle('active',i===j)
        copies[j].style.removeProperty('opacity')
      }
      buttons.hidden=false
      buildButtons()
    }
    let landedAt=0,landedDirection=0
    function turnDirection(pressedAt){
      // Input queued during the last paint still belongs to that turn.
      // A new stroke after the paint is free to move immediately.
      if(!travel)return pressedAt>0&&pressedAt<landedAt?landedDirection:0
      if(travel.preview||travel.device==='cancel')return 0
      return Math.sign(arriving(travel)-departing(travel))
    }
    function drag(distance,device){
      if(stopped||turnDirection())return
      const direction=Math.sign(distance)
      if(travel&&direction&&direction!==travel.to-travel.from)settle(current,false)
      if(!travel){
        const target=current.i+direction
        if(!direction||!sections[target])return
        go(target,false,false,true)
      }
      pull(travel,distance,device,innerHeight)
    }
    function drop(direction){
      if(stopped&&direction)return step(direction)
      if(travel?.preview!=='touch')return
      if(direction)step(direction,'touch')
      else release(travel,-1,'cancel')
    }
    function boost(delta){
      if(travel?.device==='wheel'&&turnDirection()===Math.sign(delta))push(travel,delta,innerHeight)
    }
    function step(direction,device) {
      if(travel&&!turnDirection()&&direction!==travel.to-travel.from)settle(current,false)
      if(travel){
        if(turnDirection()===direction||!travel.near)return
        release(travel,direction===travel.to-travel.from?1:-1,device)
        controls(arriving(travel))
        setHash(position)
        return
      }
      const target=Math.min(5,Math.max(0,current.i+direction))
      go(target,false)
      if(travel&&device)release(travel,1,device)
    }
    function settle(v,announce=true){
      const restore=v===current&&travel?.focused
      travel=null
      current=v
      controls(current.i,announce)
      show(current.i)
      if(restore&&document.activeElement===document.body){
        buttons.querySelector('[data-action="'+restore+'"]')?.focus({preventScroll:true})
      }
    }
    function go(target,explicit,historyCall=false,preview=false){
      if(position===target&&!travel)return
      if(!historyCall&&!preview)setHash(target,explicit)
      // An explicit choice replaces a pending turn. It never chains through
      // intermediate chapters. Keyboard and trackpad reversals use step().
      if(travel){
        if(target===arriving(travel)&&!travel.preview)return
        if(target===travel.from||target===travel.to){
          release(travel,target===travel.to?1:-1)
          controls(target)
          return
        }
        settle(visit(target))
        redraw()
        return
      }
      const dest=visit(target)
      dest.arrival=(target===2||target===3)&&current.i===target-1
      if(stopped||Math.abs(current.i-target)!==1) {
        settle(dest)
      }else{
        if(last===null)last=performance.now()
        travel=turn(current.i,target)
        travel.dest=dest
        travel.focused=focus
        if(!preview)controls(target)
        sections[target].classList.add('active')
        copies[target].style.opacity=0
        buttons.hidden=true
        canvas.style.cursor=''
        focus=hover=''
      }
      redraw()
    }
    function open(key){go(index(key),true)}
    function updateTurn(dt){
      const trip=travel
      advanceTurn(trip,dt)
      const {advance,outgoing,incoming}=composition(trip,dt,space.phone)
      trip.dest.t=advance+(trip.extra||0)
      if(!trip.preview&&(trip.sign>0?trip.q===1:trip.q===0)){
        // Returning readers see the same test from its measured pose.
        if(trip.sign>0&&trip.from===4&&trip.to===3){
          trip.dest.action='test'
          trip.dest.when=advance
          trip.dest.count=1
        }
        settle(trip.sign>0?trip.dest:current,trip.device!=='cancel')
        return
      }
      copies[trip.from].style.opacity=outgoing
      copies[trip.to].style.opacity=incoming
    }
    function warm(){
      if(warming===space.pen||!window.Worker||!window.OffscreenCanvas||!OffscreenCanvas.prototype.transferToImageBitmap)return
      const pen=warming=space.pen
      const order=chapters.map((_,i)=>i)
      order.sort((a,b)=>Math.abs(a-current.i)-Math.abs(b-current.i))
      press?.terminate()
      // Dynamic layers are always drawable synchronously, including on browsers
      // without worker support and when the reader beats the press to a page.
      setTimeout(()=>{
        if(warming!==pen)return
        try{
          const prep=press=pressFactory()
          prep.onmessage=({data})=>{
            if(data.done){prep.terminate();if(press===prep)press=null}
            else if(space.pen===pen)pen.accept(data.pictures)
            else for(const [,bitmap] of data.pictures)bitmap.close()
          }
          prep.onerror=e=>{e.preventDefault();prep.terminate()}
          prep.postMessage({order,scale:pen.scale,cached:pen.cached()})
        }catch{ /* Offscreen rendering may be disabled by the embedding page. */ }
      },80)
    }
    function turnQuality(dt){
      // Wait for repeated missed frames, or a full missed beat while
      // scaling the town. Ignore idle tabs and clocks with no drawing cost.
      const port=travel.edge===4
      if(!travel.quick&&travel.cost>1){
        const late=dt>.023&&dt<.17
        travel.lag=Math.max(0,(travel.lag||0)+(late?1:-1))
        const remaining=travel.sign>0?1-travel.q:travel.q
        if((travel.lag>=2||(port&&late&&dt>.031))&&remaining>.24)travel.quick=true
      }
      // A fling compresses the run, bridge lift and harbor pullback.
      // Budget for them from the start. Restore full detail on a hold.
      if((port||travel.edge===0||travel.edge===2)&&
          (travel.device==='wheel'||travel.device==='touch'||travel.preview==='touch'&&travel.aim>.08)){
        travel.quick=true
      }
      const held=travel.preview==='touch'&&travel.idle>.18&&Math.abs(travel.aim-travel.q)<.001
      space.quality(travel.quick&&!held,port)
    }
    function paint(now){
      frame=0
      if(painted&&(document.hidden||workspaces.open&&!travel&&!resizeNeeded)){last=null;return}
      const dt=last===null?0:clamp((now-last)/1000)
      last=now
      if(resizeNeeded){
        space.measure()
        positionButtons()
        resetSize()
        resizeNeeded=false
        warm()
      }
      if(!stopped)time+=dt
      const start=travel&&performance.now()
      const turning=travel
      if(turning)updateTurn(dt)
      if(travel)turnQuality(dt)
      else space.quality(false)
      space.clear()
      if(travel){
        const startPose=state(current,current.t,false)
        const endPose=state(travel.dest,travel.dest.t,false)
        crossing(space,travel,startPose,endPose)
      }else{
        if(!turning&&!stopped)current.t+=dt
        const s=state(current)
        space.at(current.i,p=>chapters[current.i].draw(p,s))
        if(focus&&document.activeElement?.parentNode===buttons)locate(document.activeElement,s)
      }
      if(travel)travel.cost=performance.now()-start
      else if(turning){
        landedAt=performance.now()
        landedDirection=turning.device==='cancel'?0:Math.sign(arriving(turning)-departing(turning))
      }
      painted=true
      if(!stopped)redraw()
      else last=null
    }
    function redraw(){
      if(!reading&&!frame)frame=requestAnimationFrame(paint)
    }
    function resize(){resizeNeeded=true;redraw()}
    function resetSize(){
      canvas.dataset.size=space.phone?'phone':'wide'
    }
    function syncMotion(){
      page.toggleAttribute('data-playing',!stopped)
    }
    function toggleMotion(){
      pauseAt(!stopped)
      status.textContent=stopped?'Animation paused.':'Animation resumed.'
    }
    function pauseAt(rest,snap=false){
      // Motion changes rebuild the actors' hit targets. Keep the keyboard
      // on the same actor, or its chapter if the gesture needs animation.
      const selected=focus
      stopped=rest
      if(travel&&rest)settle(visit(position))
      if(snap&&rest){current.still=true;current.t=chapters[current.i].still}
      if(!rest)current.still=false
      syncMotion()
      buildButtons()
      if(selected){
        const target=buttons.querySelector('[data-action="'+selected+'"]')||steps[current.i]
        target.focus({preventScroll:true})
      }
      last=null
      redraw()
    }
    function track(e){
      if(e.pointerType==='touch'||travel||workspaces.open)return
      pointer={x:e.clientX,y:e.clientY}
    }
    canvas.addEventListener('click',e=>{
      if(travel)return
      const at=space.hit(current.i,{x:e.clientX,y:e.clientY})
      const scene=chapters[current.i],s=state(current)
      // The envelope becomes the vision sheet in the next scene. The
      // reporting lines beneath it can be rearranged independently.
      if(scene.hitsLetter?.(at.x,at.y,s))return go(1,true)
      const who=scene.actor?.(at.x,at.y,s)
      if(who)poke(who,at)
      activate(scene.pick?.(at.x,at.y,s))
    })
    window.addEventListener('pointermove',track,{passive:true})
    document.documentElement.addEventListener('pointerleave',()=>pointer=null)
    media.addEventListener('change',()=>pauseAt(media.matches,true))
    workspaces.addEventListener('close',()=>{
      if(!travel)last=performance.now()
      redraw()
    })
    document.addEventListener('visibilitychange',()=>{last=null;redraw()})
    addEventListener('pageshow',()=>{last=null;resize()})
    addEventListener('hashchange',()=>{
      clearTimeout(pendingHash)
      if(!reading)go(index(location.hash.slice(1)),false,true)
    })
    new ResizeObserver(resize).observe(main)
    addEventListener('resize',resize)
    document.fonts?.ready.then(resize)
    listen(page,{step,open,turnDirection,toggleMotion,pull:drag,drop,push:boost})
    syncMotion()
    controls(position)
    space.measure()
    show(position)
    function keepPlace(){
      const line=innerHeight*.42
      bookmark=sections.findIndex(el=>el.getBoundingClientRect().bottom>line)
      if(bookmark<0)bookmark=sections.length-1
    }
    function format(){
      // The book has one main title. In animated mode only one chapter is
      // exposed to assistive technology, so its title leads the page.
      for(const heading of page.querySelectorAll('.chapter h2')){
        if(compact.matches)heading.removeAttribute('aria-level')
        else heading.setAttribute('aria-level','1')
      }
      if(compact.matches){
        main.removeAttribute('aria-keyshortcuts')
        main.removeAttribute('aria-description')
        if(travel)settle(travel.to===position?travel.dest:current,false)
        reading=true
        bookmark=current.i
        cancelAnimationFrame(frame)
        frame=0
        last=pointer=warming=null
        press?.terminate()
        press=null
        doc.className='reading'
        for(const section of sections)section.inert=false
        if(bookmark)sections[bookmark].scrollIntoView()
        addEventListener('scroll',keepPlace,{passive:true})
        return
      }
      doc.className='animated'
      main.setAttribute('aria-keyshortcuts','Escape')
      main.setAttribute('aria-description','Press Escape to pause or resume the drawings.')
      if(reading){
        removeEventListener('scroll',keepPlace)
        reading=false
        window.scrollTo(0,0)
        if(bookmark!==position)setHash(bookmark)
        settle(bookmark===current.i?current:visit(bookmark),false)
        resize()
      }else{
        resizeNeeded=false
        resetSize()
        paint(performance.now())
        warm()
      }
    }
    compact.addEventListener('change',format)
    format()
  }
}
