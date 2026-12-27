export {windCall as interrupt} from './sailing.js'
import { air } from './world-weather.js'
import { track, unfold, upriver, perspective } from './world-lens.js'
import { message } from './world-note.js'
import { relay } from '../turns/port-post.js'
import { horizon, away } from './world-horizon.js'
import { nib, pennant, random, tau, bannerCloth } from './world-pen.js'
import { agent, mail, rays } from './world-people.js'
import { crossingLayers, crossing, hand, crossingActor } from './world-crossing.js'
import { sea, sky, glints } from './world-water.js'
import { works, roads, shifts, post, building } from './world-works.js'
import { port, harbor, dock } from './world-harbor.js'
import { railBack, railFace, terminals, train, stations, asks } from './world-rail.js'
import { districts as growthAt, seed, hinge, tributaries } from '../turns/port-growth.js'
import { districts, roundAt, correspondence } from './world-round.js'
import { age, beat, gaze, knock, stay, lesson } from './world-life.js'

const { PI, sin, cos, abs, min, max }=Math
export const still=5.28
export const cursor={
  harbor:'Share the review with the harbor',
  works:'Share the review with the workshop',
  rail:'Share the review with the railway',
}
export const warm=[...crossingLayers, sea, horizon, roads, port, railBack, railFace, terminals, works]

export const favorite='bridge'

function ease(t,start,len){
  const a=max(0,min(1,(t-start)/len))
  return a*a*(3-2*a)
}

export function camera(s){
  const frame=track(s.t)
  const base=[500+(500-frame.x)/frame.k,512+(400-frame.y)/frame.k,frame.k]
  const d=districts[s.action]
  if(!d||s.still)return base
  const t=s.since
  const [x,y]=d.center
  // A second choice mid-flight begins at the actual previous composition.
  const prev=s.prev&&t<.98?s.prev.pose?.camera||camera(s.prev):base
  const target=[500+(x-500)*.943,400+(y-400)*.932,d.zoom||(s.small?2.13:1.97)]
  const a=ease(t,0,.98), b=ease(t,4.20,1.23)
  return base.map((v,i)=>(prev[i]*(1-a)+target[i]*a)*(1-b)+v*b)
}

// A second tap during the demonstration gets a reaction from the pair
// at the desk. They keep working from the letter already in their hands.
export function revisit(s,key) {
  if(s.still||s.action!==key||s.since>=4.2)return ''
  return key==='works'?'plaza':key==='harbor'?'dock':'station'
}

export function snapshot(s) {
  const local={...s,live:s.still?0:1}
  local.post=roundAt(local,growthTime(local,s.t))
  const jobs={},approved={}
  for(const key of Object.keys(districts)){
    jobs[key]=lesson(local,key)
    const a=age(local,key)
    approved[key]=Boolean(s.prev?.pose?.approved?.[key]||Number.isFinite(a)&&a>=3.6)
  }
  return {camera:camera(s),jobs,approved}
}

function outside(x,y,s,k) {
  if(!s.action||k<=1.001)return false
  const d=ease(k,1,.112),power=2/(.154+.496*d)
  return (abs(x-500)/(490-15*d))**power+(abs(y-400)/(390-22*d))**power>1.025
}

export function pick(x,y,s){
  if(s.t<.94&&!s.action&&!s.still)return ''
  const [a,b,k]=camera(s)
  if(outside(x,y,s,k))return ''
  const u=(x-500)/k+a,v=(y-400)/k+b
  if(v<12||u<12||u>988)return ''
  if(u>820&&v<279&&asks(u,v,s))return 'rail'
  if(u>=193&&u<=801&&v<289-abs(u-502)*.26)return 'works'
  if(u<=335 && v>102 && v<467 && (u>61||v>260))return 'harbor'
  if(u>=610 && v>187&&v<472 && (u<925||v>271))return 'rail'
  return ''
}

function local(x,y,[a,b,k]){
  return {x:(x-500)/k+a,y:(y-400)/k+b}
}

export function spot(key,s){
  const [a,b,k]=camera(s)
  const d=districts[key]
  if(d&&s.t<.94&&!s.action)return null
  const [x,y]=d?d.desk:[500,528]
  const u=(x-a)*k+500,v=(y-16-b)*k+400
  if(u<44||u>956||v<42||v>758)return null
  return [u,v,(d?136:114)*k,90*k]
}

function growthTime(s,time){
  const open=unfold(time)
  return s.action?open+(4.64-open)*ease(s.since,0,.61):open
}

export function actor(x,y,s){
  if(s.still||x<0||x>1000||y<0||y>800)return ''
  const view=camera(s)
  const k=view[2]
  if(outside(x,y,s,k))return ''
  const {x:u,y:v}=local(x,y,view)
  const pad=(s.small?15:5)/k
  const hit=(a,b,w,h)=>abs(u-a)<=w+pad&&abs(v-b)<=h+pad
  const growth=growthTime(s,s.t)
  const scene={...s,live:1}
  const letter=v>=398&&v<=508 ? roundAt(scene,growth).traveler : null
  const glance=letter?.read ? letter.read*(1-stay(knock(scene,'traveler'),.015,.97,.18,.38)) : 0
  const near=crossingActor(hit,s.t,growth,glance,scene)
  if(near)return near
  const d=growthAt(growth)
  if(d.square>.89&&hit(500,227,35,15))return 'plaza'
  if(d.works>.85&&hit(500,84,66,21))return 'tower'
  if(d.docks>.92&&hit(194,346,35,15))return 'dock'
  if(d.rail>.87&&hit(801,257,35,15))return 'station'
  return ''
}

// The water's edge and the close-up lens have a deckled boundary.
const rand=random(347)
const edge=Array.from({length:390},(_,i)=>{
  const a=i/390*tau
  const v=1+.016*sin(a*7)+.008*sin(a*21)+.006*sin(a*43)+.019*(rand()-.5)
  return [v*cos(a),v*sin(a)]
})
function border(p,x,y,w,h,exp,draw) {
  const d=new Path2D()
  let first=true
  for(const [a,b] of edge){
    const u=x+w*a*Math.pow(abs(a)+.0001,exp-1)
    const v=y+h*b*Math.pow(abs(b)+.0001,exp-1)
    if(first)d.moveTo(u,v)
    else d.lineTo(u,v)
    first=false
  }
  d.closePath()
  p.clip(d,draw)
}

function precincts(p,s,d,left,right) {
  seed(p,500,164,d.coast,()=>{
    sky(p,air(s))
    horizon(p)
    away(p,s)
  })
  works(p,d.works,d.terrace)
  shifts(p,s,d.works)
  roads(p,d)
  post(p,s,d)
  relay(p,s,d,hand)
  seed(p,500,241,ease(d.square,.6,.4),()=>desk(p,s,'works'))
  building(p,d.works,'tower',()=>banner(p,s,'works',age(s,'works')))
  // The lens can move while a delivery is under way. Use conservative
  // bounds so an off-stage district never has to paint through a mask.
  if(left<406){
    port(p,d.docks,s.turn??1)
    harbor(p,s,d.docks)
    dock(p,d.docks,()=>seed(p,194,360,ease(d.docks,.61,.32),()=>desk(p,s,'harbor')))
    dock(p,d.docks,()=>seed(p,266,255,ease(d.docks,.76,.19),()=>banner(p,s,'harbor',age(s,'harbor'))))
  }
  if(right>584){
    railBack(p,d.rail)
    train(p,s,false,d.rail)
    terminals(p,d.rail)
    stations(p,s,d.rail)
    seed(p,801,271,ease(d.rail,.69,.27),()=>desk(p,s,'rail'))
    hinge(p,801,274,ease(d.rail,.55,.31),120,65,()=>banner(p,s,'rail',age(s,'rail')),1,false)
    railFace(p,d.rail)
    train(p,s,true,d.rail)
  }
}

export function river(p,t,growth,trackTime,upper=false) {
  const water=()=>{sea(p); glints(p,t)}
  tributaries(p,growth,water,upper,perspective(trackTime))
}

export function distant(p,s,growth,projection,left=0,right=1000) {
  if(growth<=1.21)return
  const live=s.still?0:1-(s.leave||0)
  const scene=s.post?s:{...s,relayAt:projection,live,hot:'',post:{}}
  upriver(p,projection,()=>precincts(p,scene,growthAt(growth),left,right))
}

export function draw(p,s,view=null) {
  const [x,y,k]=view?.camera||camera(s)
  const time=view?.time??s.t
  const projection=view?.projection??time
  const growth=view?.growth??growthTime(s,time)
  const live=s.still?0:1-(s.leave||0)
  const point=s.pointer||(s.sincePoke<.89?s.pokedAt:null)
  const eye=live&&point?local(point.x,point.y,[x,y,k]):null
  s={...s,live,eye,relayAt:time,hot:live?s.hot:''}
  s.post=roundAt(s,growth)
  const page=()=>p.group(500-k*x,400-k*y,0,k,()=>{
    river(p,s.t,growth,projection)
    distant(p,s,growth,projection,x-507/k,x+507/k)
    if(y+404/k>374)crossing(p,s,time,growth)
    correspondence(p,s)
    p.fade(ease(growth,4.14,.55),()=>sky(p,air(s),true))
    if(s.action)p.fade(live,()=>deliver(p,s,s.action))
  })
  if(k<=1.001||!s.action)page()
  else {
    const d=ease(k,1,.112)
    const open=1-(view?.focus??1)
    border(p,500,400,490-15*d+146*open,390-22*d+132*open,.154+.496*d,page)
  }
}

function banner(p,s,key,ago) {
  const {C}=p
  const [x,y]=districts[key].mast
  const here=s.hot===key
  const again=s.prev?.pose?.approved?.[key]||s.prev?.actions?.[key]>=3.6
  const approved=again?1:Number.isFinite(ago)?ease(ago,3.28,.32):0
  if(!approved) {
    pennant(p,air(s),x,y,here?41:35)
    if(here)rays(p,x+12,y-35,20+sin(s.t*5)*1.34,4)
    return
  }
  p.group(x,y,0,1,()=>{
    const h=key==='works'?38:49
    p.oval(0,0,5.1,1.86,C.stone,1.32)
    p.line([0,-h,0,0],3.1)
    p.line([.27,-h,.27,-2],.97,C.white)
    p.dot(0,-h,2.33)
    const stretch=.42+approved*.58+.08*sin(PI*approved)
    p.group(0,1-h,0,stretch,()=>{
      bannerCloth(p,air(s),x,again?1:ease(ago,3.42,.32))
    })
    const ring=sin(PI*ease(ago,3.57,.72))
    if(ring>.001||here)rays(p,x<500?24:26,18-h,25+ring*8,5,C.ink,key==='works'?-.46:-1.85,.88)
  })
}

function desk(p,s,key) {
  const {desk:[x,y],pair,watch}=districts[key]
  const a=age(s,key)
  const active=Number.isFinite(a)
  const here=s.hot===key
  const up=here&&!active||a<.82
  const passing=s.post[key]
  const reach=passing?.reach||0, catchUp=passing?.receive||0,send=passing?.send||0
  const pass=sin((active?a:s.t)*1.74)
  const poke=knock(s,key==='works'?'plaza':key==='harbor'?'dock':'station')
  const success=active?sin(PI*ease(a,3.40,.44)):0
  const read=stay(a,.97,3.77,.42,.42)
  const attempt=passing?.attempt||a
  for(const dir of [-1,1]){
    const late=dir<0?.12:0
    const jump=beat(poke,late,.41)*s.live
    const cheer=beat(a,3.40+late,.45)
    const peer=stay(poke,.12,.46)*s.live
    const excited=up||read||cheer||peer
    const [look,dy]=gaze(s,x+dir*22.2,y-19,-dir*.94,.14,81)
    // One reads the letter aloud. Their partner looks first, then both
    // follow the local trial and turn back in time to agree on the result.
    const check=watch?stay(attempt,1.31+late,2.77+late,.25,.24)*(passing?.attempt?reach:1):0
    const study=read||passing?.read||0
    const dx=watch?Math.max(-1,min(1,(watch[0]-x-dir*22.2)/49)):0
    const aim=watch?Math.max(-1,min(1,(watch[1]-y+19)/54)):0
    agent(p,s.t+2*dir,x+dir*22.2,y,26,pair[dir<0?0:1],-dir,{
      role:'offer',wave:dir>0&&up?1:max(cheer,peer),
      jump:cheer*(dir>0?8:6)+5*jump+send*(dir>0?6:3)+catchUp*4,
      lean:-dir*(.064+.052*pass+catchUp*.16-send*.14-jump*.19),
      look:p.mix(excited?.96:-dir*look,-dir*dx,check),
      up:p.mix(up?-.82:dy-study*.89-.75*(send+catchUp),aim,check),
      reach:max(active?.58:0,reach*.93+send*.53),
    })
  }
  if(active&&a>=.95){
    const sway=pass*(1-read)
    const u=x+5.1*sway
    p.fade(1-reach,()=>message(p,u,y-17-success*4,a,read,.15*sway))
  }
  if(send+catchUp>.01)p.fade(max(send,catchUp),()=>rays(p,x,y-22,13,3))
  if(here&&!active)rays(p,x+19,y-22,13,3)
}

function deliver(p,s,key){
  if(!districts[key])return
  const t=age(s,key)
  if(t>1.56)return
  const [x1,y1]=hand(s.t-t)
  const [x2,y2]=districts[key].desk
  const phase=ease(t,0,.95)
  const X=u=>x1+(x2-x1)*u+sin(PI*u)*(key==='works'?79:0)
  const Y=u=>y1+(y2-17-y1)*u-99*sin(PI*u)
  p.fade(1-ease(t,.79,.51),()=>{
    for(let i=0;i<phase;i+=.049){
      const j=min(phase,i+.022)
      const path=[X(i),Y(i),X(j),Y(j)]
      nib(p,path,3.4,p.C.cream)
      nib(p,path,1.79,p.C.ink)
    }
  })
  if(t<.95)mail(p,X(phase),Y(phase),1-.22*phase+1.01*sin(phase*PI),sin(phase*tau)*.29)
  else {
    const q=ease(t,.95,.61)
    p.fade(sin(q*PI),()=>rays(p,x2,y2-19,14+q*8,4))
  }
}
