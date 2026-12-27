import { ease, mix } from '../ink/paths.js'
import { grip, pencil, rays } from '../ink/scenes/improve-pen.js'

const { sin, cos, PI, max, min, hypot }=Math
const pass={x:235,y:297,angle:-2.47,grip:62}
const beat=(t,a,b,r=.14,f=.22)=>ease(t,a,r)-ease(t,b,f)

// On the turn back the arms trace the same arc home, with both hands
// on the shaft again before Blue lets go. Don't rewind the ink.
export function exchange(s){
  const q=s.phase, age=s.still?4.7:s.reviewAge??s.age??s.t
  if(q<=4.36||age<.41)return
  const t=s.still?3:s.t
  const cue=(start,duration,back,span)=>min(ease(age,start,duration),ease(q,back,span))
  const perch=cue(.41,.21,4.36,.14)
  const rise=cue(.51,.51,4.4,.29)
  const offer=cue(.72,.64,4.43,.24)
  const take=cue(.95,.47,4.56,.14)
  const release=cue(1.63,.43,4.74,.19)
  const swing=cue(1.72,.81,4.75,.25)
  // Once the pencil is here a tap can replay the check. If it is
  // still changing hands, wait for the first mark to be finished.
  const tap=s.still?Infinity:s.actions?.stamp??(s.poke==='stamp'?s.sincePoke:Infinity)
  const replay=age>=3.43&&age-tap>.41?min(tap,age-3.43):Infinity
  // The checked drawing slips back into the files. If called back for
  // another look, it needs to be on the easel before the nib lands.
  const fileAt=t=>ease(t,4.52,.83)
  const start=fileAt(age-replay)
  const storage=replay===Infinity?fileAt(age):start*(1-ease(replay,0,.49))+ease(replay,2.38,.83)
  const filed=ease(q,4.70,.30)*(s.still?1:storage)
  const again=replay-.4*start
  const back=beat(again,0,.82,.34,.42)
  const rest=ease(age,2.99,.43)*(1-back)*ease(swing,.79,.21)
  const u=(age-3.4)%12.6
  const idle=s.still?0:rest*beat(u,4.05,5.38,.35,.47)
  const dip=idle*ease(u,4.52,.118), flick=idle*ease(u,4.65,.23)
  const checkAt=again<1.28?again-.34:age-2.53
  const first=ease(checkAt,0,.157),last=ease(checkAt,.157,.272)
  const accent=s.still?0:swing*beat(checkAt,.36,.53,.094,.28)
  const room=cue(.57,.4,4.94,.06)

  // A pair of strokes with one moving endpoint. On a tap trace once
  // more over the original mark, which stays on the page underneath.
  const x=507+12*first+34*last,y=98+13*first-44*last
  const arc=sin(PI*swing)
  const ready=ease(filed,.24,.76)
  const wrist=mix(-2.36+.19*first+.15*last,-1.99+.041*sin(2.42*t)-.23*idle-.51*ready,rest)
  const angle=mix(pass.angle,wrist,swing)+.46*arc
  const d=21+23*swing
  const aimX=mix(x,439+3*sin(1.95*t)-38*idle+11*dip+30*flick+36*sin(PI*ready)-22*ready,rest)
  const aimY=mix(y,101+3*sin(2.42*t)-26*idle+11*dip-33*flick+216*ready,rest)-19*sin(PI*rest)
  const nibX=mix(pass.x-pass.grip*sin(pass.angle),aimX,swing)+57*arc
  const nibY=mix(pass.y+pass.grip*cos(pass.angle),aimY,swing)+146*arc

  const returned=s.still?0:max(beat(age,3.61,4.46),beat(again,.9,1.66),beat(u,5.3,6.42))
  const lean=-.029-.046*(1-ease(age,1.57,.57))+.047*swing*(1-rest)-.041*returned+.009*sin(2.34*t)
  const drop=(1-rise)*327-17*beat(age,.69,.97,.29,.26)+7*accent+1.6*sin(2.47*t)
  const shift=60*(1-rise)
  const turn=(x,y)=>[387+shift+(x-387)*cos(lean)-(y-440)*sin(lean),440+drop+(x-387)*sin(lean)+(y-440)*cos(lean)]
  const bx=mix(408,nibX+d*sin(angle),take)
  const by=mix(359+drop,nibY-d*cos(angle),take)+28*sin(PI*take)
  return {age,pass,perch,rise,offer,take,release,swing,room,lean,drop,turn,shift,tap,u,filed,
    x,y,first,last,rest,again,accent,returned,idle,bx,by,nibX,nibY,angle}
}

function block(p){
  const {C,shape,hatch,line}=p
  for(const d of ['M289 290 L319 308 340 494 319 471Z','M302 181 L335 202 351 298 315 278Z']){
    shape(d,'#3870d4',4.18)
    hatch(d,5.12,-.94,1.53,'#20162cbf')
  }
  shape('M289 290 L315 278 351 298 319 308Z',C.sky,4)
  shape('M302 181 L390 158 424 176 335 202Z',C.sky,4.1)
  shape('M319 308 L351 298 335 202 424 176 438 478 340 494Z',C.blue,4.68)
  line('M341 205 L419 183 M325 312 L347 304',2.52,'#d7e5ffbd')
}

function look(p,s,c){
  const {age,turn,returned,lean,accent,idle}=c
  const [x,y]=turn(385,245)
  const ask=1-ease(age,1.43,.17)*ease(s.phase,4.73,.19), glance=max(ask,returned)
  const meet=s.still?0:max(beat(c.again,1.62,2.53),beat(c.u,8.36,9.42))
  let dx=.64-1.35*glance,dy=-.75+1.44*glance
  // A look at the vane first, then at the box. Watch the plan drop
  // into the drawer and read down the two rows on the new sheet.
  const inspect=beat(age,1.42,2.22,.16,.22)
  const follow=beat(c.filed,.08,.82,.39,.18)
  const rows=c.filed*(.12+.34*beat(c.u,3.8,5.6,.37,.31))
  dx+=.35*inspect+.29*follow+.26*c.filed
  dy+=.81*inspect+.99*follow+.48*c.filed+rows
  if(s.pointer&&!s.still){
    const u=s.pointer.x-x,v=s.pointer.y-y,r=hypot(u,v,38)
    const w=(1-ease(r,87,195))*ease(age,3,.32)*(1-returned)*(1-beat(c.again,0,1.67))
    dx=mix(dx,u/r,w)
    dy=mix(dy,v/r,w)
  }
  dx*=1-meet
  dy*=1-meet
  const a=lean-.19+.18*glance+.19*meet
  const think=c.swing*(1-c.rest)*(1-accent)
  const lid=.23*glance+.27*idle+.24*think
  const blink=s.still?0:max(beat(c.tap,0,.056,.05,.101),beat(age,1.38,1.45,.058,.081),beat(age%5.2,3.57,3.64,.077,.081))
  p.group(x+3.46*dx,y+4.83*dy,a,1,()=>{
    p.eyes(0,0,17.1,dx*cos(a)+dy*sin(a),dy*cos(a)-dx*sin(a),blink,lid)
    for(const k of [-1,1])p.group(k*17,-28+6*lid+5*blink-4*k*(returned+meet-ask),k*.11,1,()=>{
      p.line('M-8 1 Q0 -5 8 -1',3.4)
    })
    p.line('M-9 34 Q1 '+(42+7*max(returned,meet,accent)-8*think)+' 11 33',3.1)
  })
}

export function sign(p,c){
  if(!c)return
  const {room,again,x,y,first,last,accent}=c
  if(room>0){
    p.group(523,99,0,room,()=>{
      p.shape('M-25 -24 L24 -26 26 24 -24 25Z',p.C.white,4.24)
      if(again<1.28)p.line([-16,-1,-4,12,30,-32],7)
      if(first)p.line(last?[-16,-1,-4,12,x-523,y-99]:[-16,-1,x-523,y-99],7)
    })
    rays(p,560,71,.52,accent)
  }
}

// The drawer hides both shoulders on arrival. One hand stays hooked
// over the lip while the other one reaches across to take the pencil.
export function second(p,s,c){
  if(!c)return
  const {rise,turn,lean,drop,swing,bx,by}=c
  p.clip([215,35,591,35,591,494,215,494],()=>{
    p.group(387+c.shift,440+drop,lean,1,()=>{
      p.ctx.translate(-387,-440)
      p.layer('desk.blue',()=>block(p),[278,149,172,355],1.29)
    })
    look(p,s,c)
    const [x,y]=turn(304,347)
    p.line(`M${x} ${y} Q${262+33*(1-rise)} ${419+drop} 342 440`,4.31)
    const [ax,ay]=turn(431,308)
    const elbowX=bx+18+33*c.take-63*swing+65*c.rest
    const soft=c.rest*c.filed
    const elbowY=by+31+22*c.take-18*swing-32*c.rest+52*soft
    p.line(`M${ax} ${ay} C${442+8*swing+19*soft} ${372+drop-105*swing+109*soft} ${elbowX} ${elbowY} ${bx} ${by}`,4.48)
  })
}

// Keep the heel of the hand on the same spot as the fingers uncurl.
function palm(p,x,y,a,k,open){
  if(!open)return grip(p,x,y,a,k)
  p.group(x,y,a,k,()=>{
    const r=9+9*open, h=-10-6*open
    p.shape(`M-10 2 C-12 -6 ${-6-12*open} ${h} ${-4-4*open} ${h}
      Q${-1-4*open} ${h} ${2-7*open} -10 L${2+7*open} ${-10-4*open}
      Q${13+4*open} ${-10-6*open} ${r-4*open} ${-3-4*open}
      Q${13+10*open} ${1-11*open} ${r} ${5-6*open}
      Q${10+14*open} ${12-11*open} ${1+14*open} ${11-4*open} Q-9 10 -10 2Z`,p.C.white,3.5)
    p.line([2+3*open,-3-open,r-4*open,-3-4*open],2.08)
    p.line([3+6*open,4-2*open,r,4-5*open],2.08)
  })
}

export function finish(p,e,gold,k){
  const {take,offer,release,swing,perch,bx,by,angle,nibX,nibY}=e
  const {x,y}=gold
  const d=mix(42*k,pass.grip,offer)
  if(take===1)pencil(p,nibX,nibY,angle,1.2*k,p.C.gold)
  else pencil(p,x-d*sin(gold.angle),y+d*cos(gold.angle),gold.angle,1.2*k,p.C.gold)
  const open=ease(release,.03,.24)
  palm(p,x,y,gold.angle+2.35-.34*open,k*(1.3-.21*open),open)
  if(e.rise>.67){
    const receive=beat(take,.09,.75,.22,.21)
    palm(p,bx,by,angle+.38+swing*.32-.58*receive,1.2*ease(e.rise,.67,.23),receive)
  }
  grip(p,341,443-15*sin(PI*perch),1.52,1.22*perch)
}
