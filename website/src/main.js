import { Cast, clamp, smooth } from './cast.js'
import { paintNight } from './night.js'
import { openExample } from './example.js'

const $ = s=>document.querySelector(s)
const all = s=>[...document.querySelectorAll(s)]
const stage=$('.stage'), night=$('#night')
const cast=new Cast($('#cast'))
const backgrounds=all('.world'), sections=all('section'), notes=all('.notes')
const levels=all('.rail a'), anchors=all('.anchors div'), meter=all('.level i')
const reduce=matchMedia('(prefers-reduced-motion: reduce)')
const pause=$('#pause')
let paused=reduce.matches, active=-1, step=1, elapsed=0, lastTime=0, deadline=7800, req=0
let position=0, progress=0

function renderLevel(l) {
  active=l
  stage.dataset.level=l+1
  const to=(l+1)%4
  sections.forEach((s,i)=>{
    s.inert=i!==l
    if(i>0) notes[i-1].inert=i!==l
    meter[i].classList.toggle('on',i<=l)
    if(i===l) levels[i].setAttribute('aria-current','step')
    else levels[i].removeAttribute('aria-current')
  })
  $('.level span').textContent='Level 0'+(l+1)
  $('.scroll span').textContent=to?'Scroll to evolve':'Back to top'
  $('.scroll').setAttribute('href',levels[to].hash)
  $('.scroll').classList.toggle('up',!to)
  $('figcaption').textContent=[
    'Six colorful pixel agents connect in a team. Shuffle to change their arrangement.',
    'The same team shares two linked records.',
    'An example workstream moves from a GitHub Issue to a proposal for human review.',
    'The pieces become a city. Two paths now lead to independent review.'
  ][l]
  if(l===0) deadline=elapsed+7800
}
let target=0, settled=true, settleTimer, previousDraw=-1
function sync() {
  const previous=position
  position=clamp(scrollY/step/3)*3
  const level=Math.round(position)
  if(level!==active) {
    renderLevel(level)
    if(!paused) for(const node of [sections[level],notes[level-1]]) {
      node?.animate([{opacity:0,translate:'0 '+(level>previous?24:-24)+'px'},{opacity:1,translate:'0 0'}],{duration:380,easing:'cubic-bezier(.15,.55,.3,1)'})
    }
  }
  clearTimeout(settleTimer)
  if(paused || previousDraw===-1){
    progress=target=level
    settled=true
    scenery()
  } else {
    const base=Math.floor(position)
    const next=base+smooth((position-base-.16)/.68)
    target=next
    settled=false
    // At rest never strand the reader between generations.
    settleTimer=setTimeout(()=>{target=active;settled=true;schedule()},155)
  }
  schedule()
}
function scenery(){
  backgrounds.forEach((el,i)=>{
    const f=clamp(progress-i)
    el.style.opacity=f
    el.style.visibility=progress<i+.001 || progress>=i+2?'hidden':'visible'
    el.style.transform=f>0?'scale('+(1+.125*(1-f))+')':'none'
  })
  $('.shade').style.opacity=clamp(progress)
}
function draw(now) {
  req=0
  if(document.hidden||$('dialog').open){lastTime=0;return}
  if(!paused){
    const dt=lastTime?Math.min(now-lastTime,100):16.7
    elapsed+=dt
    lastTime=now
    if(active===0 && position<.06 && elapsed>deadline) shuffle()
    if(progress!==target){
      progress+=(target-progress)*(1-Math.exp(-dt/(settled?91:58)))
      if(Math.abs(target-progress)<.002)progress=target
      scenery()
    }else if(now-previousDraw<31 && elapsed>cast.start+800){
      schedule()
      return
    }
    schedule()
  }
  cast.draw(progress,elapsed)
  previousDraw=now
}
function schedule(){if(!req)req=requestAnimationFrame(draw)}
function resize() {
  step=anchors[1].offsetTop
  paintNight(night,stage.clientWidth,stage.clientHeight)
  cast.resize()
  sync()
}
function shuffle() {
  deadline=elapsed+9500
  cast.shuffle(elapsed,paused)
  schedule()
}
function motion(value) {
  paused=value
  if(paused) cast.start=-10000
  lastTime=0
  stage.classList.toggle('paused',paused)
  pause.title=paused?'Play animation':'Pause animation'
  pause.setAttribute('aria-label',pause.title)
  pause.querySelector('path').setAttribute('d',paused?'M5 2l13 8L5 18Z':'M4 3h4v14H4zm8 0h4v14h-4z')
  sync()
}
pause.onclick=()=>motion(!paused)
reduce.addEventListener('change',()=>motion(reduce.matches))
$('#shuffle-button').onclick=shuffle
all('.inspect').forEach(button=>button.onclick=()=>openExample(button.dataset.example))
$('dialog').addEventListener('close',schedule)
all('a[href^="#"]').forEach(link=>link.addEventListener('click',e=>{
  if(e.ctrlKey||e.metaKey||e.shiftKey||e.altKey)return
  e.preventDefault()
  const id=link.hash
  const index=anchors.indexOf($(id))
  if(location.hash!==id)history.pushState(null,'',id)
  scrollTo({top:index*step,behavior:paused?'instant':'smooth'})
}))
addEventListener('scroll',sync,{passive:true})
addEventListener('resize',resize)
document.addEventListener('visibilitychange',schedule)
new ResizeObserver(resize).observe($('figure'))
resize()
motion(paused)
document.fonts.ready.then(resize)
async function load(i){
  const suffix=innerWidth<=740?'-small':''
  const img=new Image()
  img.src='/art/pieces'+(i+2)+'.webp'
  backgrounds[i].style.backgroundImage='url(/art/'+['valley','outpost','city'][i]+suffix+'.webp)'
  await img.decode()
  cast.sheets[i]=img
  schedule()
}
requestAnimationFrame(()=>{
  load(0)
  setTimeout(()=>{load(1);load(2)},active>1?0:500)
})
