import {ease,mix,clamp} from '../paths.js'
import {footfall,shoes} from '../scurry.js'
import {crowd} from '../scenes/vision.js'
import {coffee,mug,block,watch,redWrist,emphasis} from '../scenes/vision-crowd.js'
import {cup,fist} from '../scenes/plan-crew.js'
import {roller} from '../scenes/plan-valley.js'
import {traveler} from '../scenes/vision-board.js'

const {sin,cos,PI,max,abs}=Math

// Registration at each end of the run. The same six bodies leave the meeting.
// Two take the survey, the others duck under a rolled edge of the plan.
const cast=[
  // name       eyes + foot    on page   lead   land  rise lane beats dir sole
  ['builder',   183,711, 260,318, .113,.743,104,-69,5,1,  -34,-28,-.38],
  ['courier',   421,603, 306,512, .019,.479, 38,-49,3,-1, 20,-6,-.19],
  ['apprentice',670,625, 761,501, .044,.493, 52, 33,3,1,  45,-15,.21],
  ['note',      796,777, 822,503, .034,.468, 12, 42,4,1, 39,-31,.19],
  ['reviewer',  308,788, 239,629, .173,.861, 27,-90,6,-1,-10,-35,-.28],
]
const isolate=Object.fromEntries(cast.map(([name])=>[name,{k:0}]))

function paper(t) {
  const grow=ease(t,0,.81),k=.71+.29*grow
  const base=(at)=>1-ease(t,at,.32)-.075*(ease(t,at+.19,.14)-ease(t,at+.33,.125))
  const ledge=.71*(59*base(.12)+72*base(.223)+61*base(.326))
  const right=.71*(58*base(.178)+74*base(.281)+64*base(.384))
  return {k,ledge,right,left:213*(1-grow)}
}

export function boarding(u){
  return {blue:u<.743,walker:u<.776,gold:u<.861,cup:u<.94}
}

export function runners(p,s,u,t,hit,behind) {
  const departure={red:{k:0}},feet={}
  const {left,k:scale,ledge}=paper(t)
  for(const [name,x,y,u0,v0,start,finish,h,drift,steps,dir,dx,dy,slope] of cast){
    const landing=name==='builder'||name==='reviewer'
    const v=clamp((u-start)/(finish-start))
    if(landing===behind||v===1){
      departure[name]={k:0}
      continue
    }
    const a=left+scale*u0,b=scale*(v0+(name==='builder'?ledge:0))
    const f=footfall(v,steps,dir)
    const q=ease(v),arc=sin(PI*q)
    // The survey crew takes the final length in a single bound. Land
    // feet first, then let the spine and hat catch up with the step.
    const toe=ease(v,.41,.42),hop=sin(PI*toe)
    const kick=landing?(name==='builder'?hop*51:hop*23):0
    // The nearest runners must start in their chairs too. Their shorter
    // anticipation previously began before this turn had even started.
    const brace=max(0,start-.081),look=max(0,start-.092)
    const pull=sin(PI*ease(u,brace,start+.049-brace))
    const lean=-.077*dir*pull+f.tilt-arc*dir*.129
    const tx=mix(x,a,q)+drift*arc-4*pull*dir
    const ty=mix(y,b,q)-h*arc-kick+f.dy+2*pull
    const size=mix(1,(name==='builder'?.96:.862)*scale,q)
    const k=landing?size:1-.39*ease(v,.44,.53)
    const see=ease(u,look,start+.002-look)
    departure[name]={x:tx-x,y:ty-y,k,a:lean,intent:[x+(a-x+drift)*2,y+(b-y)*1.6,see]}
    feet[name]={tx,ty,f,dx,dy,slope,lean,k}
  }
  crowd(p,{...s,packed:true,departure},hit,(name,seated)=>{
    const {tx,ty,f,dx,dy,slope,lean,k}=feet[name]
    if(f.body>0)p.group(tx,ty,lean,k,()=>shoes(p,f,dx,dy,1,slope))
    seated()
  })
}

export function saucer(p,s,u,t) {
  if(u>=.94)return
  const {k,left}=paper(t)
  const c=coffee(p,s.t)
  const q=ease(u,.191,.749),arc=sin(q*PI)
  const bob=sin(PI*ease(u,.495,.212))+sin(PI*ease(u,.739,.166))*.39
  const x=mix(c.cx,left+95*k,q)-22*arc
  const y=mix(c.cy,613*k,q)+26*arc-bob*52
  const theta=-.062*arc+.23*sin(q*PI*3)*arc
  if(q<.565){
    p.group(x,y,theta,1-.23*q,()=>{
      p.ctx.translate(-c.cx,-c.cy)
      mug(p,s.t,c)
    })
  }else{
    p.group(x,y,theta,k,()=>{
      p.ctx.translate(-95,-613)
      cup(p,t)
    })
  }
}

// The little figure actually uses the pencilled route. Feet tread on its
// dashed line. The satchel swings one beat behind, even at the last stop.
export function runAcross(p,u,t,s){
  if(u>=.776)return
  const r=ease(u,.097,.634)
  const {k,left,right}=paper(t)
  const destinationX=left+731*k, destinationY=(301+right)*k
  const first=ease(u,.153,.144)
  const last=ease(u,.566,.21)
  const x=mix(418,destinationX,r)+42*sin(PI*r)
  const y=mix(257,217,first)+last*(destinationY-217)-sin(PI*last)*44
  const phase=PI*7.5*r
  const hurry=ease(r,0,.092)-ease(r,.798,.19)
  const h=abs(cos(phase))*9*hurry+sin(PI*first)*20
  const stride=sin(phase)*hurry
  const size=mix(1,k*1.25,last)-.137*sin(PI*r)
  if(u<=.097){
    p.clip([350,119,451,119,451,294,350,294],()=>traveler(p,1.4,s))
    return
  }
  const {shape,C,line,oval,dot}=p
  p.group(x,y-h,0,size,()=>{
    const lean=8*hurry+4*last
    for(const dir of [-1,1]){
      const foot=dir*(9+stride*20)+lean-8*last
      const up=max(0,cos(phase)*dir)*20*hurry
      const knee=24*hurry+dir*(5+14*stride)+6*last
      line([dir*4,-25,knee,-11-up*.52,foot,-up,foot+dir*6-7*last,-up-hurry*3],3.64)
    }
    p.group(2,-24,.153*hurry+.025*last,1,()=>{
      shape('M-3 -32 L5 -32 L7 3 -8 3 Z',C.cream,3.54)
      const elbow=-13-8*stride
      const sx=-21+48*ease(u,.618,.14)
      line([2,-29,-10,elbow,sx,-3+11*stride],3.8)
      p.group(sx,-3+11*stride,.18+.21*stride,1,()=>{
        shape('M-10 -10 L11 -10 11 8 -10 8 Z',C.cream,3.3)
        line('M-9 -5 L0 1 11 -6',2.62)
      })
      const hx=18-16*stride-39*last
      line([0,-31,10-8*stride,-16,hx,-17-9*stride],3.7)
      const rad=15+6*last
      const head=-48-4*last
      oval(1,head,rad,rad,C.cream,3.9)
      line('M-2 '+(head-rad)+' q-8 -10 4 -11',2.9)
      const turn=ease(u,.578,.133)
      for(const d of [1,-1])dot(5+5*d-turn*11,head-1+last,2.4)
      line([4-12*turn,head+6,10-12*turn,head+6],2.42)
    })
    if(first<.9)line('M-22 -95 L-33 -107 M-7 -103 L-12 -116 M2 -105 L10 -115',3.76,C.ink,1-first)
  })
}

// Red catches the curled edge a beat before it opens. The roll runs away
// with him. When it straightens he's a tiny sketch, waiting to pop back up.
export function unroll(p,s,u,t,f) {
  if(u>=.853)return
  const {left,k}=paper(t)
  const roll=720-136*(1-ease(t,.03,.77))
  const lip=f>=1?roll*k:mix(396,414,f)-25*sin(PI*f)
  const v=clamp((u-.04)/.352),q=ease(v)
  const rhythm=footfall(v,4,1,.32)
  const take=ease(u,.261,.142)
  const release=ease(u,.57,.181)
  const slip=ease(u,.647,.224)
  const size=mix(1,.761,q)-.21*slip
  const grip=take*(1-release)
  const pose=sin(PI*take)
  const drag=sin(PI*release)
  // Carry the actual lean, glance and wrists out of the conversation, even
  // if the roll arrives in the middle of a boast or a whistle.
  const sit=1-ease(u,.033,.163)
  let seat
  if(sit)crowd(p,{...s,departure:isolate},s.action==='tug'?s.since:Infinity,
    (_name,_draw,from)=>{seat=from})
  const lean=seat?seat.angle*sit:0
  const x=mix(558,left+742*k,q)-8*sin(PI*q)+137*slip-13*sin(lean)
  const y=mix(793,lip+size*209,q)+rhythm.dy-31*pose+12*drag
  const angle=rhythm.tilt-.18*sin(PI*q)-.085*take+.251*drag-.045*slip+lean
  const base=y-slip*192-(seat?(5*seat.lift+9*seat.jump)*sit:0)+13*(cos(lean)-1)
  const reach=1-.22*slip
  const lo=sin(PI*ease(u,.505,.138))
  const reel=()=>p.group(left,0,0,k,()=>{
    p.clip([510,350,966,350,966,780,510,780],()=>roller(p,roll,1-ease(t,.03,.77)))
  })
  // Feed the sheet over the actor in depth, including the dark, curled seam.
  const body=()=>{
    p.group(x,base,angle,size,()=>{
      shoes(p,rhythm,-8,-6,1,.15)
      p.ctx.scale(1,reach)
      p.ctx.translate(-558,-793)
      block(p,'red')
      if(seat){
        const {targetX,targetY,blink,brow,lid,headTilt,face,frown,accent}=seat
        watch(p,'red',mix(581,targetX,sit),mix(308,targetY,sit),blink*sit,brow*sit,lid*sit,headTilt*sit,face*sit,frown*sit)
        emphasis(p,566,603,-.03,accent*sit)
        return
      }
      const caught=ease(u,.482,.065)
      watch(p,'red',mix(581,695,release),mix(308,834,caught),lo*.28,caught,.34*lo)
    })
    const c=cos(lean),r=sin(lean)
    const X=(a,b)=>x+size*(a*c-b*r)
    const Y=(a,b)=>base+size*(a*r+b*c)*reach
    for(const dir of [-1,1]){
      const [dx,dy,raised,wrist]=redWrist(s,dir,seat?seat.lift*sit:0,seat?.free)
      const elbowX=X(dir*31-7,dir*4-75),elbowY=Y(dir*31-7,dir*4-75)
      const spread=sin(PI*release)
      const a=dir*(63+19*grip+spread*22+dx)-4,b=-119+dir*8+dy
      const handX=X(a,b)
      const handY=mix(Y(a,b),lip+11,grip)-pose*13-13*spread
      const bendX=mix(handX+dir*(13+25*grip),X(dir*57-7,-72-raised*10),sit)
      const bendY=mix(elbowY+4-20*grip,Y(dir*57-7,-72-raised*10),sit)
      p.line('M'+elbowX+' '+elbowY+' Q'+bendX+' '+bendY+' '+handX+' '+handY,4.1*size)
      if(grip>.34)fist(p,handX,handY,-1.47+.23*dir,p.C.cream,size)
      else p.group(handX,handY,mix(wrist,.41*dir,s.leave||0)+lean,size,()=>p.line('M0 0 Q-8 -3 -9 -12 M0 0 Q-1 -8 0 -17 M0 0 Q7 -3 9 -11',3.8))
    }
  }
  if(release<=.001)body()
  else{
    const seam=lip-8*k*slip
    p.clip([0,seam,1000,seam,1000,818,0,818],body)
    if(u>.694)reel()
  }
}
