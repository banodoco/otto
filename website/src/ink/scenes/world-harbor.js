import { air } from './world-weather.js'
import { bollard, crate, foot, grove, mirror, nib, pennant, pier, plank, sides, solar } from './world-pen.js'
import { agent, exchange } from './world-people.js'
import { tug, wake } from './world-water.js'
import { atLight, harborLight, ledge } from '../turns/port-light.js'
import { seed, hinge } from '../turns/port-growth.js'
import { beat, cheer, lesson, stay } from './world-life.js'

const { PI, sin, cos, abs }=Math

function dispatch(p) {
  const {shape,C,line,box,hatch,oval}=p
  foot(p,196,321,103)
  shape('M112 207 L126 192 179 192 179 248 295 248 296 306 283 319 111 319Z',C.cream,1.73)
  hatch([166,206,179,192,179,251,166,260],2.63,-.83,.8)
  shape('M283 262 L296 248 296 307 283 319Z','#1d52c9',1.32)
  hatch('M283 262 L296 248 296 307 283 319Z',2.64,-.91,.73)
  const wall='M112 206 L166 206 166 261 283 261 283 320 246 320 L246 309 Q244 281 204 281 Q157 281 157 310 L157 321 112 321Z'
  shape('M151 325 L151 271 248 271 249 325Z','#ffde98',1.14)
  hatch('M151 325 L151 271 248 271 249 314 Q244 286 208 286 Q169 289 161 323Z',1.87,-.71,.89)
  for(const a of [180,221]) {
    line([a,281,a,293],1.11)
    oval(a,294,5,1.71,C.sun,1.07)
  }
  shape(wall,C.blue,2.04)
  line([114,208,163,208,163,264,282,264],1.44,C.sky)
  for(let i=0;i<3;i++)for(let j=0;j<2;j++){
    const x=124+j*20,y=218+i*22
    box(x,y,10,14,C.sun,1.22)
    line([x+3,y+2,x+3,y+7],1.21,C.white)
    if(i===2)box(x+129,y+12,9,13,C.gold,1.17)
  }
  solar(p,149,201,.95)
  solar(p,209,255,.92)
  box(188,312,29,6,'#a66845',1.17)
  box(199,316,5,9,C.stone,1.37)
  oval(202,325,8,2,C.stone,1.14)
  for(const x of [188,204]){
    box(x,300,15,12,C.white,1.16)
    box(x+2,302,11,8,C.sky,.89)
    line([x+4,307,x+6,305,x+8,307,x+11,304],.94,C.cream)
  }
}

function kiosk(p,x,y,dir) {
  p.group(x,y,0,.98,()=>{
    mirror(p,dir)
    const {C,shape,hatch,line}=p
    foot(p,0,-1,38)
    shape('M-34 0 L-34 -40 -18 -46 23 -56 32 -47 32 -17 23 -13Z',C.cream,1.61)
    shape('M-15 -1 L-15 -34 26 -45 26 -12Z','#f4bd6d',1.32)
    hatch('M-14 -7 L-14 -38 22 -41 22 -32 Q0 -34 -14 -7Z',2,-.89,.8)
    shape('M-33 0 L-33 -36 -16 -37 -16 -4Z',C.stone,1.42)
    hatch('M-33 0 L-33 -36 -16 -37 -16 -4Z',2.58,1.71,.69)
    for(let i=0;i<5;i++){
      const a=i*9-17,b=-34-i*2.7
      plank(p,[a,b,a+9,b-3,a+15,b+4,a+6,b+7],i%2?C.cream:C.red,1.12)
      shape('M'+(a+6)+' '+(b+7)+' l9 -3 q0 6 -6 6 q-3 0 -3 -3Z',i%2?C.white:C.red,1.11)
    }
    line([24,-13,24,-32],1.82)
  })
}

export function dock(p,q,draw){
  if(q<=0)return
  if(q===1)return draw()
  // The stones start at the quay. Slide the hinge to the inner pier
  // so the blue roof clears the lighthouse as the layers change order.
  const pivot=p.mix(210,323,q)
  p.group(pivot,360+167*(1-q)**4,0,q,()=>{
    p.ctx.scale(1,.74+.26*q)
    p.ctx.translate(-pivot,-360)
    draw()
  })
}

export function port(p,q=1,u=1) {
  // On a very early return, the dock is still well short of the yard.
  // Carry the ledge back with the foot of the lamp as it swings home.
  if(u>.33&&u<.517&&q<.47){
    const slide=145*(1-p.ease(q,.01,.46))*(1-p.ease(u,.287,.23))
    p.group(slide,1.75*slide,0,1,()=>ledge(p,q,u))
  } else ledge(p,q,u)
  dock(p,q,()=>{
    p.layer('world:harbor',()=>{
    pier(p,[20,351,49,365,69,361,84,375,43,415,76,425,155,383,163,388,136,446,168,454,194,449,198,386,212,381,249,433,282,426,288,417,239,373,255,365,290,390,329,381],
      [332,350,312,334,309,293,289,276,258,258,195,268,156,244,117,249,64,257,39,280,42,313,21,321],15)
    grove(p,[[43,310,45],[55,276,30],[251,253,47],[274,270,42,'poplar'],[33,345,39],[62,313,-17],[297,316,-13],[307,368,41,'poplar']])
    },[9,183,334,300],1.23)
  })
  harborLight(p,q,u)
  dock(p,q,()=>{
    hinge(p,195,320,p.ease(q,.26,.45),156,109,()=>p.layer('world:dispatch',()=>dispatch(p),[96,162,210,171],1.23),1)
    // The west awning opens once the light is on the dock.
    for(const [x,y,dir,delay,duration] of [[95,364,1,.75,.25],[272,363,-1,.19,.31]]){
      hinge(p,x,y,p.ease(q,delay,duration),56,51,()=>kiosk(p,x,y,dir),dir)
    }
    p.layer('world:wharf',()=>{
    const {C,oval,line}=p
    oval(194,350,56,25,C.cream,1.36)
    oval(194,350,44,19,null,.82,1,0,'#985331')
    for(let i=0;i<16;i++){
      const u=i*.3927
      line([194+44*cos(u),350+19*sin(u),194+56*cos(u),350+25*sin(u)],.81,'#7c3b1b8c')
    }
    crate(p,149,447,17)
    crate(p,75,413,19)
    crate(p,92,405,16)
    crate(p,79,400,16)
    crate(p,259,414,21)
    crate(p,245,408,17)
    for(const [x,y] of [[48,414],[169,446],[271,417]])bollard(p,x,y,.63)
    },[33,317,268,146],1.23)
  })
}

export function harbor(p,s,q=1) {
  if(!q)return
  if(q>.82)atLight(p,q,()=>signal(p,s,q))
  dock(p,q,()=>ships(p,s,q))
}

// The reel is level with the lip of the stack. The divisions travel with
// the falling foot, which dips just below the waterline on contact.
function plumb(p,x,y,a,k) {
  const {C,group,oval,line,shape}=p
  const fall=p.ramp(a,1.72,.4)
  const drop=fall*(.23+.77*fall)*(1-p.ease(a,2.95,.28))
  const splash=beat(a,2.12,.34)
  const length=4+50*drop+1.74*beat(a,2.1,.18)-.51*beat(a,2.28,.14)
  group(x,y,-.23*(1-drop),k,()=>{
    p.ctx.translate(9,4)
    p.box(-1,-3,10,length+3,C.gold,1.69)
    for(let i=0,v=length-5;v>0;i++,v-=4.6){
      nib(p,[8.5,v,i%5===0?1.6:i%2?5:3.4,v],i%5===0?1.47:1.13)
    }
    shape([-2,length-2,10,length-2,10,length+1,-4,length+1,-4,length,-2,length-2],C.stone,1.17)
    if(splash)p.fade(splash,()=>{
      nib(p,[-9,length,-4,length+2,7,length+2,14,length],1.84,C.white)
      nib(p,[-3,length+5,4,length+6,10,length+5],1.08,C.white)
      for(const d of sides)p.dot(3+d*(8+5*splash),length-4*splash,1.66,C.white)
    })
    shape('M-10 0 Q-13 -16 0 -16 Q10 -16 10 0Z','#d79418',1.57)
    shape('M-10 0 Q-13 -14 -2 -14 Q7 -14 6 0Z',C.gold,1.61)
    oval(-2,-6.8,4,4,C.sun,1.54)
    group(-2,-6.8,drop*PI*3.1,1,()=>line([-1.9,0,1.9,0],1.51))
    line([-7,-10,-5,-11],1.33,C.white)
    oval(-9,-4,2.43,2.49,C.white,1.4)
  })
}

function dockhand(p,t,{t:a,k,chosen}) {
  const walk=k*stay(a,1.12,chosen?4.14:3.05,.63,chosen?1.21:.81)
  const check=k*stay(a,1.69,3.04,.37,.31)
  const nod=k*beat(a,2.4,.36)
  const wave=k*stay(a,2.58,chosen?3.91:3.11,.26,.45)
  const x=174-12*walk,y=p.mix(402+12*sin(t*.71),425,walk)
  const reach=beat(a,1.48,.42)*k
  agent(p,t+1,x,y,23+2*walk,'red',1,{
    role:walk?'offer':'wave',step:t*3.86+3*PI*walk,motion:.86*(1-p.ease(walk,.63,.37)),
    lean:.04*check+.15*nod,blink:nod,up:check*.86-.81*wave,
    wave:.72*(1-walk)+wave,reach,
  })
  const hold=k*stay(a,1.52,3.22,.25,.23)
  if(hold) {
    const u=x+13+2*nod+2.6*reach,v=y-12+2*nod-4*reach
    const grip=p.mix(u,x+18,hold),height=p.mix(v,y-11-4*reach,hold)
    nib(p,[u,v,grip,height],1.9)
    plumb(p,grip,height,a,hold)
  }
}

function clearance(p,x,y) {
  const mark='M0 0 L0 -54 M-7 -45 L0 -54 7 -45 M-7 -9 L0 0 7 -9'
  p.group(x,y,0,1,()=>{
    for(const i of [-50,-42,-20,-12])nib(p,[i,-54,i+4,-54],1.77,p.C.white)
    p.line(mark,5.91,p.C.white)
    p.line(mark,3.17,'#ee391f')
  })
}

// A pair of broken ridges opens astern as the bow lifts.
function wash(p,t,x,y,size,go,out) {
  p.fade(go,()=>{
    wake(p,t,x,y,size,true)
    for(const d of sides){
      const u=sin(t*12+d),w=17+15*out
      nib(p,[x+d*17,y-5,x+d*(17+7*out),y-5-(5-u)*out,x+d*w,y-5-7*out,x+d*(w+3+u),y-5-12*out],1.72,p.C.white)
      p.dot(x+d*(w+u),y-5-14*out,1.3*out,p.C.white)
    }
  })
}

function fleet(p,t,q,{t:a,k,chosen}) {
  const berth=k*stay(a,1.13,3.27,.77,chosen?1.27:.73)
  const away=chosen?k*stay(a,3.27,4.49,1.17,1.22):0
  const go=chosen?k*stay(a,3.22,4.24,.24,.63):0
  const mark=k*stay(a,2.09,2.93,.19,.19)
  const watch=k*stay(a,1.21,chosen?3.55:3.26,.39,.45)
  const list=k*(.068*beat(a,1.12,.8)-.097*beat(a,3.21,1.32))
  for(const [x,y,size] of [[47,451,.4],[181,489,.43],[284,455,.4]]){
    const launch=p.ease(q,.76-x*.00129,.23)
    const u=x+2*sin(t+x),v=y+1.73*cos(2*t+x)-26*(1-launch)
    const middle=x===181
    const dx=middle?(222-u)*berth-18*away:0
    const dy=middle?(472-v)*berth+16*away:0
    const roll=middle?sin(t*2+x)*.06*(1-berth)+list:sin(t*2+x)*.06
    const steam=middle?go:0
    const scale=middle?size+.02*berth+.04*away:size
    seed(p,u,v,launch,()=>p.group(dx,dy,0,1,()=>{
      p.oval(u,v-3,23,6,'#0c40867b',0,1,0)
      tug(p,t+x,u,v,scale,roll,false,steam,null,middle?watch:0)
      if(steam<1)for(const d of sides)nib(p,[u+d*5,v,u+d*11,v-2,u+d*19,v-1,u+d*23,v-4],1.58*(1-steam),p.C.white)
      if(steam)wash(p,t,u,v,scale,steam,p.ease(v+dy,477,14))
      if(middle&&mark)p.fade(mark,()=>clearance(p,u+30,v))
    }))
  }
}

function signal(p,s,q) {
  const {t}=s
  const salute=cheer(s,'harbor',.16)
  const rays=p.ease(q,.82,.18)
  for(let i=0;i<10;i++){
    const a=PI*(1.09+i*.09)
    const r=28+1.6*sin(t*3+i)
    const size=(9+2.55*cos(t*3+i)+14*salute)*rays
    const d=[89+r*cos(a),154+r*sin(a),89+(r+size)*cos(a),154+(r+size)*sin(a)]
    nib(p,d,3.8*rays,p.C.gold)
    nib(p,d,1.58*rays)
  }
}

function ships(p,s,q) {
  const {t}=s
  const job=lesson(s,'harbor')
  hinge(p,195,320,p.ease(q,.26,.45),156,109,()=>pennant(p,air(s),161,199,34),1,false)
  const on=p.ease(q,.42,.33)
  seed(p,200,331,on,()=>exchange(p,t,200,331,23,2,{mailInHand:false,live:s.live}))
  seed(p,104,354,on,()=>agent(p,t,104,354,22,'gold',1,{role:'carry'}))
  seed(p,261,356,on,()=>agent(p,t,261,356,22,'blue',-1,{role:'read'}))
  seed(p,119,384,on,()=>agent(p,t,119-12*sin(t),384+6*sin(t),21,'blue',1,{motion:abs(cos(t)),step:t*5.93}))
  seed(p,174,402,on,()=>dockhand(p,t,job))
  seed(p,241,386,on,()=>agent(p,t,241+7*sin(t*.73),382+6*sin(t*.73),22,'gold',-1,{motion:.76,step:t*5,role:'carry'}))
  fleet(p,t,q,job)
}
