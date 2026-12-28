import {approach,scamper,dodge} from './org-step.js'
import { clamp, ease, mix, ramp } from '../paths.js'
import { arms, blocks as pieces, envelope, face, front, sides, onCup } from './org-actors.js'
import { direct, score, guard } from './org-life.js'
import { post } from './org-post.js'
import { junction, grip, watchLine, brace, accent } from './org-junction.js'
export { post }
export { interrupt } from './org-life.js'

export const still = 4.94
export const cursor = {shuffle:'Reorganize the org'}
export const favorite = 'red'

const {PI, sin, cos, abs, min, max, hypot} = Math
export const crew = ['courier','builder','gold','apprentice','blue','red']

// x, y, scale and rotation about the individual pivot. The five lower
// pieces make a 9 by 3 silhouette with one exact T-shaped hole.
//    · C B T T T G G ·
//    C C B A T A G G L
//    C B B A A A L L L
const stack = {
  courier:[133,589,1.02,0], builder:[286,538,1.02,0], gold:[745,538,1.02,0],
  apprentice:[490,691,1.02,0], blue:[796,691,1.02,0], red:[490,110,1.02,-.058],
}
const chart = {
  red:[490,87,1.07,0], builder:[283,379,.80,0], courier:[741,393,.88,-PI/2],
  gold:[157,687,.87,0], apprentice:[482,732,.86,0], blue:[811,732,.86,0],
}
const relay = {
  builder:[296,114,.71,0], gold:[708,134,.94,0], courier:[219,409,.85,-PI/2],
  red:[768,344,.96,0], apprentice:[300,706,.90,0], blue:[688,706,.95,0],
}
const pods = {
  builder:[294,199,1.21,0], courier:[738,228,1.24,-PI/2], gold:[120,637,.95,0],
  apprentice:[354,693,.66,0], red:[604,577,.735,0], blue:[838,693,.735,0],
}
const layouts = [chart,relay,pods]

// A compact trajectory per actor keeps the turns and gestures easy to seek.
function tween(from,to,q) {
  return from.map((x,i)=>mix(x,to[i],q))
}
function move(from,to,u,route=0) {
  const opening=route===0
  const blocks={}
  for(const [i,name] of crew.entries()){
    const k=opening ? [.058,.13,.185,.092,.107,0][i] : i*.031
    const t=ease(u,k,.81)
    const b=tween(from[name],to[name],t)
    const arc=sin(t*PI)
    b[0]+=arc*(opening?[-16,-72,23,0,9,0]:[-8,4,0,4,-10,0])[i]
    b[1]-=arc*(opening?[64,20,2,-14,5,40]:[19,7,5,13,11,4])[i]
    b[2]-=arc*(opening?[.26,.07,.36,.12,.02,.08]:[.16,.11,.21,.08,.08,0])[i]
    b[3]+=arc*(i%2?.09:-.11)
    approach(b,name,from[name],to[name],ramp(u,k,.81),opening)
    if(name==='red') {
      // Let the long end clear the trim as the cap swings back to level.
      b[1]=max(b[1],(150*abs(sin(b[3]))+50*cos(b[3])+16)*b[2]+16)
    }
    dodge(b,i,u,route)
    blocks[name]=b
  }
  return blocks
}

function miss(t) {
  const drop=ease(t,.28,.8)
  const wind=ease(t,.96,.16)
  const turn=ease(t,1.115,.29)
  const fall=ramp(t,1.06,.345)
  const impact=t-1.405
  const bounce=impact<0 ? 0 : sin(clamp(impact/.225)*PI)
  const lift=ease(t,2.185,.49)
  const peak=sin(lift*PI)
  // One cell to the right and a quarter turn put the foot on the
  // apprentice and the short arm on Gold. Rock away from Gold on impact.
  const [x,y,k,a]=stack.red
  const pitch=100*k
  const red=[
    x+pitch*turn-11*bounce-(pitch+37)*lift,
    y+104*drop-8*wind+179*fall*fall-21*bounce-176*lift-22*peak,
    k, a*(1-drop)+.105*(wind-turn)-PI/2*turn-.072*bounce+.062*lift-.15*peak,
  ]
  return {...stack,red}
}

function beat(t,live=t) {
  const turn=ease(t,1.09,.32)
  const brace=ease(t,1.1,.26)-ease(t,1.55,.28)
  const annoyed=ease(t,1.83,.26)-ease(t,2.58,.36)
  const shock=max(0,t-1.4)
  const shake=sin(shock*32)*13*Math.exp(-shock*8)
  // The cup drops with the hand. The coffee and then the eyes catch up.
  const drop=ramp(shock,.016,.196)
  const splash=4*drop*(1-drop)
  const check=ease(shock,.012,.062)-ease(shock,.191,.087)
  const cue=ease(t,2.52,.23)-ease(t,2.83,.24)
  // The T checks Gold's face. A blink from the empty socket is the only
  // answer for a moment, before the whole row narrows its eyes.
  const glance=ease(live,1.98,.14)
  const blink=ease(live,2.24,.058)-ease(live,2.33,.095)
  return {turn,brace,annoyed,shake,splash,check,cue,glance,blink,guard:0,catching:1-ease(t,1.45,.42),u:0}
}

function formation(t,type,carrying=false,live=t) {
  const base={blocks:layouts[type],pose:beat(4),page:type,lines:1,mail:t,age:4,carrying}
  base.pose.u=1
  if(type!==0 || t>=3.87)return base
  const u=ramp(t,2.79,1.08)
  const pose=beat(t,live)
  if(carrying){
    pose.guard=guard(t)
    pose.check=pose.splash=0
  }
  pose.u=ease(u,.1,.76)
  return {
    blocks:u>0 ? move(miss(t),chart,u) : miss(t),
    pose, page:0, lines:ease(t,3.33,.6), age:t, mail:t, carrying,
  }
}

// Let each pair finish a conversation before the room rearranges itself.
// The last run lands back in the stack. A tap takes over the running order.
const run=1.02, change=[14.95,26.95,38.95], cycle=change[2]+run

export function initialCount(s) {
  const t=s.t%cycle
  return s.still||t<change[0]||t>=change[2] ? 0 : t<change[1] ? 1 : 2
}

// Only the leg on screen needs remembering between taps. Its origin is
// always a settled drawing, never another run or a chain of user states.
export function snapshot(s) {
  return layout(s)
}

function partStack(before,since,span) {
  const q=since/span
  const part=formation(before.age<2.79?4:mix(before.age,3.87,q),0,before.carrying)
  part.mail=before.mail
  if(before.age<2.79){
    for(const k in before.pose)part.pose[k]=mix(before.pose[k],part.pose[k],ease(q))
    part.age=mix(before.age,4,ease(q,0,.28))
    part.blocks=move(before.blocks,chart,q)
    part.lines=mix(before.lines,1,ease(q,.56,.44))
  }
  part.parting={before,since}
  return part
}

function layout(s) {
  const page=s.count?s.count%3:initialCount(s)
  if(s.still)return formation(still,page)
  const t=s.t%cycle, last=(page+2)%3
  if(!s.count && t<change[0]){
    // Let the wrong fit sink in after the bounce. Hold just the pose,
    // leaving the blinks, steam and pointer on the live clock. Recover
    // the beat over the first conversation, before the next formation.
    const pause=min(.82,max(0,t-1.82))*(1-ease(t,5.72,7.65))
    return formation(t-pause,0,s.t>=cycle,t)
  }
  let since=s.count?s.since:t-change[last]
  let before
  if(s.count && s.prev){
    before=s.prev.pose||layout(s.prev)
    // On a tap during a run, complete the catch before changing direction.
    // A direct cut between routes would take the pieces through each other.
    if(before.transfer){
      const leg=before.transfer
      const left=run-leg.since, span=min(.48,left)
      if(since<span)return moving(leg.before,leg.page,leg.since+left*since/span)
      since-=span
      before=formation(leg.page?3.75:0,leg.page,true)
    }
    if(before.parting){
      since+=before.parting.since
      before=before.parting.before
      const span=min(.58,3.87-before.age)
      if(since<span)return partStack(before,since,span)
      since-=span
      before=formation(3.87,0,before.carrying)
    }
    if(before.page===page)return formation(before.mail+since,page,before.carrying)
    // Consecutive taps can request two changes before the first landing.
    // Take the intermediate route at a run, keeping one target at most.
    for(const target of before.page===last?[page]:[last,page]){
      if(before.page===0 && before.age<3.87){
        const span=min(.58,3.87-before.age)
        if(since<span)return partStack(before,since,span)
        since-=span
        before=formation(4,0,before.carrying)
        before.mail=3.75
      }
      if(target===page)break
      if(since<.48)return moving(before,target,run*since/.48)
      since-=.48
      before=formation(target?3.75:0,target,true)
    }
  }
  if(since>=run)return formation(since-run+(page?3.75:0),page,true)
  if(!before)before=s.count?formation(still,last):
    formation(last?change[last]-change[last-1]-run+3.75:change[0],last,true)
  return moving(before,page,since)
}

function moving(before,page,since) {
  const after=formation(page?3.75:0,page)
  const q=clamp(since/run), f=ease(q,.03,.87)
  const pose={}
  for(const k in before.pose) pose[k]=mix(before.pose[k],after.pose[k],f)
  const outgoing=q<.45
  return {
    blocks:move(before.blocks,after.blocks,q,page||3), pose,
    page:outgoing?before.page:page,
    lines:outgoing?before.lines*(1-ease(q,0,.24)):after.lines*ease(q,.56,.44),
    mail:outgoing?before.mail:0, retract:1-ease(q,0,.24),
    transfer:{before,page,since},
    age:outgoing?before.age:after.age,
  }
}

// The feet lift two silhouettes. Use their drawn positions for taps too.
function positioned(s) {
  const f=layout(s)
  const pull=f.pose.pull=junction(s,f)
  if(pull?.weight)brace(s,f,pull)
  return f
}

export function frame(s) {
  const f=positioned(s)
  f.pose.life=score(s,f)
  const {pull}=f.pose
  if(pull?.reach)f.pose.pluck=grip(pull,f.blocks.apprentice)
  // The other hand calls to Blue only after the spring.
  if(pull?.weight&&f.pose.life)f.pose.life.call*=ease(pull.t,1.08,.27)
  return f
}

export function envelopeAt(s) {
  return post(layout(s))
}

// Keyboard focus stays with the person or a reporting line. The letter
// has a different destination, even when it passes between those lines.
export function spot(key,s) {
  const f=layout(s)
  if(key==='hello'){
    const [x,y,k]=f.blocks.red
    return [x,y,180*k,127*k]
  }
  if(f.parting||f.transfer&&f.lines<.48)return null
  if(!f.page&&f.lines<.48)return [500,523,189,158]
  if(!f.page)return [480,565+(junction(s,f)?.bow||0),155,89]
  return f.page===1?[489,151,134,85]:[242,479,152,91]
}

function crease(p,points,q,rest=points) {
  const count=points.length-2
  for(let i=0;i<count;i+=2){
    const [x,y,u,v]=points.slice(i,i+4)
    // Keep the same dashes on the line while it stretches.
    const length=hypot(rest[i+2]-rest[i],rest[i+3]-rest[i+1])
    const n=max(1,Math.round(length/18))
    const end=n*clamp(q*count/2-i/2)
    for(let j=0;j<end;j++){
      const a=j/n,b=(j+.53)/n
      const rx=sin(j*3.4)*.69,ry=cos(j*1.1)*.84
      p.line([mix(x,u,a)+rx,mix(y,v,a)+ry,mix(x,u,b)+rx,mix(y,v,b)+ry],3.64)
    }
  }
}

const links=[
  [
    [490,229,490,266],[490,266,280,266,280,315],[490,266,709,266,709,324],
    [229,525,229,565,146,565,146,611],[229,565,480,565,480,695],
    [762,469,762,565,813,565,813,707],[480,565,762,565],
  ],
  [
    [291,149,697,157],[754,218,814,299],[766,466,767,588],
    [577,700,400,700],[235,568,218,476],[188,324,235,236],
  ],
  [
    [242,398,242,479,119,479,119,568],[242,479,359,479,359,673],
    [751,311,751,479,610,479,610,551],[751,479,829,479,829,688],
  ],
]

function connectors(page,q,visit,bow=0){
  if(q<=0)return
  for(const [i,points] of links[page].entries()){
    const drawn=page===0&&i>=3?ease(q,.29,.71):q
    if(drawn<=0)continue
    if(!page&&bow&&(i===4||i===6)){
      // The left branch and stem share a corner with the right branch.
      const bent=points.slice()
      bent[i===4?3:1]+=bow
      visit(bent,drawn,points)
    }else visit(points,drawn)
  }
}

function ground(p) {
  p.layer('org:ground',()=>{
    for(let j=0;j<124;j++){
      const x=12+j*7.58,y=760+sin(j*.8)*4+cos(j*12.3)*2
      const len=13+13*sin(j*.043+1)+7*cos(j*.72)
      if(len>0)p.line([x,y,x+len*1.81,y-len],1.17+sin(j*2.7)*.51,'#2c201acc')
    }
    p.line('M25 743 Q339 748 963 743',3.3,'#201710bd')
  },[6,698,991,88])
}

function flourishes(p,age) {
  const turn=ease(age,1.08,.29)
  const contact=ease(age,1.36,.05)-ease(age,1.55,.105)
  p.fade(1-turn,()=>{
    p.line('M283 135 C253 184 261 253 309 285 M276 280 Q290 285 309 285 L308 255',4.65)
    p.group(17,103*ease(age,.28,.8),0,1,()=>p.line('M715 130 Q728 150 722 170 M731 123 L744 151',3.6))
  })
  p.fade(turn*(1-ease(age,1.328,.077)),()=>{
    p.line('M448 266 C369 285 383 358 414 373 M384 368 L414 373 415 343',4.45)
    p.line('M683 245 Q705 262 714 284 M704 242 L722 262',3.8)
  })
  p.fade(contact,()=>p.line('M810 379 L823 352 M827 390 L857 375 M839 405 L858 405',5))
}

export function expression(s,name,f,i,mail) {
  const {age,pose,blocks} = f
  const {u,annoyed,brace,turn}=pose
  const red=blocks.red
  const target=name==='red' ? [490,522] : red.slice(0,2)
  if(name==='apprentice'){
    const thought=ease(age,2.38,.13)-ease(age,2.89,.3)
    target[0]=mix(target[0],153,thought)
    target[1]=mix(target[1],591,thought)
  }
  const idleTarget=mail?[mail.x,mail.y]:[489,426]
  const glance=((s.still?still:s.t)+2*i)%8.66
  let subject=idleTarget
  const peer=ease(glance,3.8,.13)-ease(glance,5.24,.15)
  if(name==='red'){
    target[0]+=turn*(pose.glance*229-80)
    subject=tween(blocks.courier,blocks.builder,peer)
  }else if(name==='apprentice')subject=tween(blocks.red,blocks.blue,peer)
  else if(name==='blue')subject=tween(blocks.builder,blocks.red,peer)
  else if(name==='gold')subject=blocks.builder
  else subject=tween(idleTarget,blocks[name==='courier'?'builder':'courier'],peer)
  // Gold, directly under the long end, notices first.
  const cross=name==='red' ? 0 : ease(annoyed,[.28,.19,0,.1,.38][i],.60)
  const lid=[.28,.13,.36,0,.53,.74][i] + .10*u
  const worry=name==='red' ? turn*(1-u) : name==='apprentice' ? .48*(1-u) : 0
  const mood={
    target:tween(target,subject,u),
    focused:age<2.66,
    lid:mix(lid,cross? .99:.48,cross||worry),
    frown:cross, worry,
    surprise:brace*.68,
    tiltBy:cross*[.014,-.15,.077,.05,.083,0][i]+(name==='red' ? .19*worry : 0),
    brow:[2,-3,1,.3,2,-3][i],
    shut:name==='red'?brace*(1-ease(age,1.41,.2)):name==='apprentice'?pose.blink:0,
  }
  if(mail?.run && (name===mail.run.from||name===mail.run.to)){
    const {follow,air}=mail.run
    mood.target=tween(mood.target,idleTarget,follow)
    mood.attention=1-follow*.91
    mood.brow+=(name===mail.run.to?-4:3)*follow
    mood.surprise+=.84*air
  }
  if(pose.life)direct(s,name,f,mail,mood)
  if(pose.pull)watchLine(s,name,mood,pose.pull)
  if(name==='gold'&&pose.guard){
    mood.attention=(mood.attention??1)*(1-pose.guard)
    mood.surprise*=1-pose.guard
  }
  if(name==='gold'&&pose.check){
    const check=pose.check*(1-(s.leave||0))
    const [x,y]=blocks.gold
    mood.target=tween(mood.target,[x+32,y+45],check)
    mood.attention=(mood.attention??1)*(1-check)
    mood.nod=(mood.nod||0)+5*check
    mood.brow-=5*check
  }
  return mood
}

export function diagram(p,f,q=1) {
  const {pose,page,lines,age}=f
  p.fade((1-pose.u)*q,()=>{
    ground(p)
    flourishes(p,age)
  })
  connectors(page,lines*q,(points,drawn,rest)=>{
    crease(p,points,drawn,rest)
    if(page!==1)return
    const [x,y,u,v]=points, a=Math.atan2(v-y,u-x)
    p.group((x+u)/2,(y+v)/2,a,1,()=>p.line('M-17 -12 L0 0 -18 13',4.4,p.C.ink,ease(drawn,.55,.3)))
  },pose.pull?.bow)
  if(pose.pull?.weight)accent(p,f,q)
  if(pose.life?.game){
    const {t,reach}=pose.life.game
    const flash=reach*(ease(t,1.61,.08)-ease(t,1.8,.14))
    if(flash>0)p.line('M699 606 L693 596 M711 604 L713 589 M723 606 L731 598',3.5,p.C.ink,q*flash)
  }
}

export function gestures(s,pose) {
  const t=s.still?still:s.t
  const settle=1-(s.leave||0)
  return {
    ...pose, release:s.stamp, steam:t, wave:sin(t*2.7),
    shake:pose.shake*settle, splash:pose.splash*settle,
    guard:pose.guard*settle,
    sip:pose.life?.sip||0,
  }
}

export function draw(p,s) {
  const f=frame(s)
  const {blocks,pose}=f
  const {u}=pose
  const mail=post(f)
  const place=(name,spin,fn)=>{
    const [x,y,k,a]=blocks[name]
    p.group(x,y,spin?a:0,k,fn)
  }
  diagram(p,f)
  const acting=gestures(s,pose)
  // Every front in the stack covers the bevels behind it, including
  // the lower edge of Red as it slides alongside Gold.
  const edge=name=>{
    scamper(p,name,blocks[name])
    place(name,true,()=>sides(p,name,blocks[name][3]))
  }
  const plane=name=>place(name,true,()=>front(p,name))
  const act=name=>place(name,false,()=>{
    arms(p,name,blocks[name],acting,mail)
    face(p,s,name,blocks[name],expression(s,name,f,crew.indexOf(name),mail))
  })
  const paint=name=>{edge(name); plane(name); act(name)}
  if(u<.04){
    crew.forEach(edge)
    crew.forEach(plane)
    crew.forEach(act)
  }else{
    ['apprentice','blue','builder','gold','red','courier'].forEach(paint)
  }
  if(mail&&!s.stamp)envelope(p,mail)
}

function onLetter(x,y,f,small){
  const mail=post(f)
  if(!mail||mail.q<.4)return ''
  const {a,q}=mail, dx=x-mail.x,dy=y-mail.y
  const u=abs(dx*cos(a)+dy*sin(a))/q,v=(dy*cos(a)-dx*sin(a))/q
  const tip=-35*cos(PI*(mail.open||0))*clamp(1-u/45)
  const paper=u<38?57*(mail.paper||0)-36:0
  const gap=q*max(u-45,v-30,-v-30-max(0,tip,paper))
  // Extra finger room is useful on paper but mustn't steal a block's tap.
  return gap<=0||(gap<=(small?25:10)&&!onPiece(x,y,f,6))?'shuffle':''
}

function onLine(x,y,f,small) {
  let gap=Infinity
  const distance=(points,drawn,rest)=>{
    if(rest)distance(rest,drawn) // Keep a moving target under the finger.
    const count=points.length/2-1
    for(let i=0;i<drawn*count;i++){
      const j=2*i,dx=points[j+2]-points[j],dy=points[j+3]-points[j+1]
      const u=x-points[j],v=y-points[j+1]
      const q=min(drawn*count-i,clamp((u*dx+v*dy)/(dx*dx+dy*dy)))
      gap=min(gap,hypot(u-dx*q,v-dy*q))
    }
  }
  connectors(f.page,f.lines,distance,f.pose.pull?.bow)
  // The gutter of a dashed line is tappable. Near a shoulder the closer
  // of the two targets wins, with a little extra room given to the actor.
  return gap<=(small?36:17)&&!onPiece(x,y,f,min(gap+7,small?31:20))
}

function onPiece(x,y,{blocks,pose},padding) {
  const order=pose.u<.04 ? ['red','blue','apprentice','gold','builder','courier'] :
    ['courier','red','gold','builder','blue','apprentice']
  let nearby=''
  for(const name of order) {
    const [bx,by,k,a]=blocks[name]
    // Test the actual concave piece, then its bevel and the touch margin.
    const dx=(x-bx)/k,dy=(y-by)/k, c=cos(a),h=sin(a)
    const u=dx*c+dy*h, v=dy*c-dx*h
    const {rim}=pieces[name]
    let inside=false, dist=Infinity
    for(let i=0;i<rim.length;i++) {
      const [rx,ry]=rim[i], [ex,ey]=rim[(i+1)%rim.length]
      if((ry>v)!==(ey>v)&&rx>u)inside=!inside
      const fx=max(min(rx,ex)-u,u-max(rx,ex),0)
      const fy=max(min(ry,ey)-v,v-max(ry,ey),0)
      dist=min(dist,max(fx,fy))
    }
    if(inside)return name
    if(!nearby&&dist<padding/k)nearby=name
  }
  return nearby
}

export function pick(x,y,s) {
  const f=positioned(s)
  return onLetter(x,y,f,s.small)||onLine(x,y,f,s.small)?'shuffle':''
}

export function hitsLetter(x,y,s) {
  return !!onLetter(x,y,layout(s),s.small)
}

export function actor(x,y,s) {
  if(s.still)return ''
  const f=positioned(s)
  if(f.pose.guard&&onCup(x,y,f,s.small))return 'gold'
  const name=onPiece(x,y,f,s.small?31:20)
  return name&&!onLetter(x,y,f,s.small)&&!onLine(x,y,f,s.small)?name:''
}
