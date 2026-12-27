// The same two courses of stone become the foundations of the quay.
// All hinged sections keep their base planted while the deck lifts.
import {ease,mix} from '../paths.js'
import {approach,river,ripple,commuter,tug,bridge} from '../scenes/review-span.js'
import {yard,water,ripples,banks} from '../scenes/improve-yard.js'
import {popRoof,popYard} from './proof-pop.js'
import {arches,walker,steamer,walkerPose,steamerPose,wing} from '../scenes/improve-crossing.js'

const {sin,PI}=Math
function sides(p,paint) {
  for(const sign of [-1,1]){
    const x=sign<0?0:500
    p.ctx.save()
    p.ctx.beginPath()
    p.ctx.rect(x,-10,500,850)
    p.ctx.clip()
    paint(sign)
    p.ctx.restore()
  }
}
function foundation(p,low,high,u) {
  const flood=ease(u,.2,.48),foot=ease(u,.15,.38)
  const sink=ease(u,.108,.39)
  if(foot>=1&&flood>=1)return yard(p,high)

  if(flood){
    const stream=()=>{
      p.layer('improve:water',()=>water(p),[180,293,760,499])
      ripples(p,high.t)
    }
    const root=320
    p.ctx.save()
    p.ctx.translate(500,root)
    p.ctx.transform(.48+.52*flood,0,-.11*sin(PI*flood),.18+.82*flood,0,0)
    p.ctx.translate(-500,-root)
    stream()
    p.ctx.restore()
  }
  if(sink<1){
    // Retain the toe of the wall as the top two courses settle down.
    sides(p,sign=>{
      const pivot=500+sign*267
      p.group(pivot,344-12*sink,sign*.044*sin(sink*PI),1-.26*sink,()=>{
        p.ctx.scale(1,1-.87*sink)
        p.ctx.translate(-pivot,-344)
        p.layer('proof:masons',()=>approach(p),[29,16,951,359])
      })
    })
  }
  if(foot>0)sides(p,sign=>{
    const x=500+sign*239,y=332
    p.group(x,y,-sign*.17*sin(foot*PI),.64+.36*foot,()=>{
      p.ctx.scale(1,.01+.99*foot)
      p.ctx.translate(-x,-y)
      p.layer('improve:banks',()=>banks(p),[14,100,982,443])
    })
  })
  const wind=1-ease(u,.21,.33)
  if(wind>0){
    p.group(491,343,0,wind,()=>{
      p.ctx.translate(-491,-343)
      p.layer('proof:river',()=>river(p),[36,289,938,144])
      ripple(p,low.t)
    })
  }
}

function bareArch(p,q) {
  if(q<=0)return
  for(const d of [1,-1])p.group(500,0,0,1,()=>{
    p.ctx.scale(d,1)
    // The stone intrados is sprung from the edge of the deck. Both
    // wings use the same arch block and only take weight once anchored.
    p.ctx.translate(194,85)
    p.ctx.transform(.53+.47*q,0,.24*sin(PI*q),q,0,0)
    p.ctx.translate(-194,-85)
    p.layer('proof:arch',()=>wing(p),[184,61,144,215],1.2)
  })
}
function rails(p,q){
  if(q<=0)return
  for(let i=0;i<=10;i++) {
    const x=290+i*42,y=77-21*ease(q,i*.059,.36)
    p.line([x,77,x,y],7.4)
    p.line([x,77,x,y],3.7,p.C.cream)
    p.oval(x,y,4.36,4.1,p.C.white,2.4)
  }
  for(const y of [60,69]){
    p.line([290,y,710,y],3.95,p.C.ink,ease(q,.12,.87))
    p.line([290,y,710,y],1.37,p.C.cream,ease(q,.12,.87))
  }
}

function rotateTug(p,t,state,lift,q,high){
  if(!q)return tug(p,t,state,lift,state.alreadyBuilt)
  if(q>=1)return steamer(p,high)
  const {C,shape,oval,line,eyes}=p
  const k=ease(q,.03,.92)
  // Rotate from profile to a three-quarter view as the helmsman noses
  // through the gap. The stack is deliberately a hair below the joint.
  const dest=steamerPose(p,high)
  const x=mix(476,dest.x,q),y=mix(361,dest.y,q)
  p.group(x,y,.023*sin(PI*k)+dest.roll*q,1+q*(dest.k/1.242-1),()=>{
    p.oval(0,-3,63,12,'#08347555',0)
    const a=mix(-27,-2,k),h=mix(-138,-151,k)
    const side=mix(12,13,k)
    const mid=mix(-62,-86,q)
    const left=mix(-83,-61,k),right=mix(80,62,k)
    shape([left,-36,-9,-41-22*q,right,-48,42,-8,-8,-1,left,-36],'#e7a516',3)
    shape([a-side,mid,a-side,h,a+side,h,a+side,mid,a-side,mid],C.cream,3.54)
    for(let v=h;v+9<mid;v+=24){
      shape([a-side,v,a+side,v,a+side,v+11,a-side,v+11,a-side,v],C.ink,1.3,1,.28)
    }
    oval(a,h,side+1,3.7,C.stone,2.27)
    const x0=-56+27*q
    shape([x0,mid,24+6*q,mid,34,-27,x0,-24,x0,mid],C.gold,3.6)
    const peak=-30-12*k
    const hull='M'+left+' '+(-36-7*k)+' Q0 '+(-19-16*k)+' '+right+' '+(-46-10*k)+
      ' Q'+(73-12*k)+' -15 '+(54-42*k)+' 2 Q-19 6 '+(-59+20*k)+' '+(3-7*k)+' Q-73 -7 '+left+' '+(-36-7*k)+' Z'
    shape(hull,C.gold,3.9)
    line([13,-30-7*k,12,1],2.1,C.ink,k)
    line([left+12,peak+4,0,peak+9,right-10,peak-2],3,C.white)
    for(const xx of [-37,-23,41])oval(xx,-19,3.6*k,3.9*k,C.ink,0)
    eyes(-1+6*k,-47-20*q,13.4-4.1*k,.69-.67*k,-.23-.73*k,0)
    line([4,-42-14*k,15,-42-14*k],2.5,C.ink,k)
    for(const side of [1,-1]) {
      const len=61+q*19
      line([side*len,-22,side*(len-5),-15,side*(len+3),-13],3.5,C.white,k)
    }
    line([left,-2,left+17,-6,-32,1,0,-4,33,1,right-8,-10,right,-9],3.3,C.white)
  })
}

export function crossing(p,low,high,u,state,lift){
  const set=ease(u,.33,.32)
  state.alreadyBuilt=low.arrival
  foundation(p,low,high,u)
  popRoof(p,high,u)
  if(set<1){
    bareArch(p,set)
    bridge(p,low.arrival?Math.max(.87,low.t):low.t,state,lift,set)
    rails(p,set)
    const arrival=walkerPose(p,high)
    if(set<.1)p.group((arrival.a-304)*set,6*set,0,1,()=>commuter(p,low.arrival?Math.max(.76,low.t):low.t,lift,state))
    else p.group((304-arrival.a)*(1-set),-6*(1-set)-3*sin(6*PI*set),0,1,()=>walker(p,high))
  }else{
    p.layer('improve:span',()=>arches(p),[153,44,694,285])
    const admire=ease(high.t,.17,.24)
    p.eyes(498,119,15.46,-.39+.73*admire,1,0,.22*(1-admire))
    walker(p,high)
  }
  rotateTug(p,low.t,state,lift,ease(u,.405,.28),high)
  popYard(p,high,u)
}
