import {ease, mix} from '../paths.js'
import {shoes} from '../scurry.js'

const {abs, max, sin, cos, exp} = Math

// The apprentice discovers the line just as the courier folds the note.
// On later visits only a pointer or keyboard focus wakes it.
export function junction(s,f) {
  if(s.still || f.page || f.mail<4 || f.parting)return
  const live=(1-(s.leave||0))*(f.retract??1)
  if(!live)return
  const t=f.mail-8.31
  const first=t>=0&&t<1.8&&!(f.transfer?.before||f).carrying
  const point=s.pointer
  const near=point ? (1-ease(abs(point.x-480),70,194))*
    (1-ease(abs(point.y-565),17,42)) : Number(s.hot==='shuffle')
  if(!first&&!near)return
  const hover=live*near*ease(f.mail,4,.32)
  const weight=first?live:0
  const reach=weight*(ease(t,.18,.39)-ease(t,1.02,.43))
  const strain=weight*ease(t,.65,.21)
  const loose=max(0,t-.97)
  // The wrist keeps coming down for two frames after the fingers open.
  const drop=strain*(1-ease(loose,.14,.23))
  const spring=strain*cos(27*loose)*exp(-5*loose)*(1-ease(loose,.49,.19))
  const bow=21*spring-hover*(11+(point?3*sin(s.t*8):0))*(1-reach)
  const snap=weight*(ease(t,.98,.08)-ease(t,1.12,.13))
  return {t,weight,reach,drop,bow,hover,snap}
}

export function grip({t,reach,drop,bow},[bx,by,k]) {
  // Local to the white piece. Swing wide of the eyes on the way up.
  return (pose,kind)=>{
    const angle=-1.34+.20*drop
    const x=(480-bx)/k-14*cos(angle)
    const y=(565-by+(t<.97?bow:25*drop))/k-14*sin(angle)
    const arc=sin(reach*Math.PI), swing=arc*(1.2-.8*reach)
    const arm=[-165,-36,-85,y+4+60*drop,x,y,angle]
    for(let i=0;i<arm.length;i++)pose[i+2]=mix(pose[i+2],arm[i],reach)
    pose[3]+=20*arc
    pose[4]-=(68+45*reach)*swing
    pose[5]+=16*arc
    pose[6]-=132*swing
    pose[7]+=19*sin(2*Math.PI*reach)
    pose[8]-=.91*arc
    return reach>.21 && (t<.55||t>.97||reach<.96)?'open':kind
  }
}

// Two pairs of heels set down a fraction apart. Clear the first stride
// of a shuffle or a turn before the next pair of shoes hits the ground.
export function brace(s,f,{t,weight}) {
  const room=weight*(1-ease(s.leave||0,0,.058))*(1-ease(f.transfer?.since||0,0,.068))
  if(!room||t<.87||t>1.63)return
  f.blocks={...f.blocks}
  for(const name of ['blue','gold']){
    const blue=name==='blue'
    const body=room*(ease(t,blue?.87:1.04,.13)-ease(t,blue?1.22:1.36,.27))
    if(!body)continue
    const b=f.blocks[name]=f.blocks[name].slice()
    b[1]-=body*14
    b[3]+=body*(blue?.026:-.027)
    b.brace=body
  }
}

export function accent(p,{pose:{pull},blocks},q) {
  for(const name of ['blue','gold']){
    const b=blocks[name]
    if(!b.brace)continue
    const [x,y,k,a]=b
    const blue=name==='blue'
    const step={body:b.brace*.87,phase:Math.PI/2,up:0,dir:1}
    shoes(p,step,x-(blue?11:0),y+k*(blue?50:100),k,a)
  }
  if(pull.snap>0)p.line('M462 541 L451 523 M483 536 Q485 523 483 512 M503 542 L516 527',4,p.C.ink,q*pull.snap)
}

export function watchLine(s,name,mood,{t,weight,drop,bow,hover}) {
  const white=name==='apprentice', blue=name==='blue'
  if(!white&&!blue&&name!=='gold')return
  const busy=s.poke===name || (white?s.poke==='gold'||s.poke==='blue':s.poke===(blue?'apprentice':'courier'))
  const reaction=busy?ease(s.sincePoke,1.02,.48):1
  const beat=(start,end)=>weight*(ease(t,start,.11)-ease(t,end,.19))
  const see=white?max(beat(0,1.1),hover*.82):blue?beat(.81,1.24):beat(1,1.49)
  const look=see*reaction
  if(!look)return
  mood.target[0]=mix(mood.target[0],480,look)
  mood.target[1]=mix(mood.target[1],565+bow,look)
  mood.attention=(mood.attention??1)*(1-look)
  mood.nod=(mood.nod||0)+look*(white?6*drop-3:-4)
  mood.surprise+=look*(white?.43*beat(.93,1.12):.61*beat(1,1.14))
  mood.tiltBy+=look*(white?-.15*drop:blue?.15:-.12)
  mood.brow+=look*(blue?-5:5)
  if(white)mood.lid+=.77*drop*beat(.69,.88)*reaction
}
