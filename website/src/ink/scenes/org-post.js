// The addressed side of the letter always faces the cast. Screen-left
// gloves hold its left edge and screen-right gloves its right edge.
import { ease, mix, ramp } from '../paths.js'
import { delivered, handoff } from './org-life.js'

const {PI, sin, cos, max, min}=Math
const pairs=[
  ['builder','courier',423],['courier','red',410],['builder','courier',279],
]

// Keep the paper tucked against a spare tile on the way back into the
// stack. Blue moves it out of the way of the other hand as the arm lowers.
function tuck(page,blocks,u) {
  const [x,y,k,a]=blocks[pairs[page][0]]
  const dx=page===1?98:page===2?54:4+71*u
  const dy=page===1?61:page===2?56:51+21*u
  const turn=a+(page===1?PI/2:0)
  return {
    x:x+k*(dx*cos(turn)-dy*sin(turn)), y:y+k*(dx*sin(turn)+dy*cos(turn)),
    q:min(.98,.51+k*.36), a:turn+.14-.29*u,
  }
}

function between(a,b,u) {
  return {x:mix(a.x,b.x,u),y:mix(a.y,b.y,u),a:mix(a.a,b.a,u),q:mix(a.q,b.q,u)}
}

function grasp(letter,who) {
  const {x,y,q,a}=letter
  return {who,x:x-53*q*cos(a),y:y-53*q*sin(a),reach:1,grip:true,flex:1}
}

// Take the weight below the incoming edge, dropping the wrist a little
// before bringing the envelope to the chest. The courier runs *behind*
// the first throw. Coming back, it flicks up over the courier's shoulder.
function arc(page,t,start,fold) {
  const up=page===2
  const [release,catchAt,ex,ey,lift]=[
    [.106,.287,301,265,26],[.151,.507,419,435,24],[.135,.391,233,153,62],
  ][page]
  const prog=ramp(t,release,catchAt-release)
  const air=4*prog*(1-prog)
  const dip=ease(t,0,.075)
  const flick=ease(t,.065,release-.025)
  const leading=start.take.grip&&!start.send.grip
  // An immediate repeat starts at the chest. Guide the toss through the
  // same clear space above the courier, regardless of the initial reach.
  const tx=up?max(382,start.x-(leading?21:61)):start.x-(leading?33:27)
  const ty=up?min(368,start.y-38):page===1?383:start.y+2
  const launch={
    x:mix(start.x,tx,flick),y:mix(start.y+11*dip,ty,flick),
    q:mix(start.q,.92,flick), a:start.a+.21*dip-.35*flick,
  }
  const last={x:ex,y:ey,a:up?-.09:.22,q:.91}
  const note=between(launch,last,prog)
  note.y-=lift*air
  note.a+=(up?-.36:.24)*air
  const settle=ease(t,catchAt,page===0?.139:.265)
  const land=sin(PI*ease(t,catchAt,.155))
  const target=between(note,fold,settle)
  target.x-=land*(up?14:7)
  target.y+=land*(up?11:15)
  target.a+=.137*land
  return {target,release,catchAt,air,last}
}

function run({blocks,pose,transfer:{before,page,since:t}}) {
  const start=post(before)
  const [from,to]=pairs[page]
  const fold=tuck(page,blocks,pose.u)
  if(!start) {
    // An early keyboard shuffle can predate the first delivery.
    const q=ease(t,.72,.3)
    if(q<=0)return null
    const [x,y,k]=blocks[from]
    const origin={x:x+k*(page===1?155:94),y:y+k*(page===1?96:105),a:0,q:0}
    const note=between(origin,fold,q)
    return {...note,send:{...grasp(note,from),reach:q},take:{who:to,x:fold.x,y:fold.y,reach:0}}
  }
  if(t<=0)return start
  const same=start.send.who===from && start.send.grip
  const {target,release,catchAt,air,last}=arc(page,t,start,fold)
  const letter=same?between(start,fold,ease(t,0,.32)):target
  const source=start.take.grip&&!start.send.grip?start.take:start.send
  const follow=ease(t,.015,.118)-ease(t,catchAt+.09,.252)
  const grip=grasp(letter,from)
  const reach=ease(t,catchAt-.232,.209)
  // Two right hands are briefly out together. Keep the throwing hand
  // attached to the old shoulder after the other palm has taken over.
  function outgoing(h,sign) {
    const giving=h===source&&h.grip&&!same
    const free=giving?release:0
    const drop=ease(t,free,.199)
    const hold=giving && t<release
    const carry=min(t/release,1)
    const gone=ease(t,free,h.who==='red'?.073:.119)
    const [x0,y0]=before.blocks[h.who]
    const [x,y]=blocks[h.who]
    const fx=sign*53*(letter.q*cos(letter.a)-start.q*cos(start.a))
    const fy=sign*53*(letter.q*sin(letter.a)-start.q*sin(start.a))
    const lift=giving?(1-gone):0
    return {...h,grip:hold,reach:mix(h.reach,giving?1:h.reach,carry)*(1-drop),
      x:h.x+mix((x-x0)*.81,letter.x-start.x+fx,lift),
      y:h.y+mix((y-y0)*.81,letter.y-start.y+fy,lift),
    }
  }
  const give=outgoing(start.send,-1)
  const take=outgoing(start.take,1)
  let send=give, spare
  if(same || t>=release) {
    send=grip
    if(!same && t<catchAt) {
      send={...grasp(last,from),reach,grip:false}
      send.y+=19*(1-reach)
    }
    if(give.who!==from && give.reach>0)spare=give
  }
  return {
    ...letter,send,take,spare,
    open:(start.open||0)*(1-ease(t,.06,.12)),paper:(start.paper||0)*(1-ease(t,0,.104)),checked:start.checked,
    accent:(start.accent||0)*(1-ease(t,0,.13)),
    run:{from:source.who,to:from,follow,air:same?0:air},
  }
}

export function post(f) {
  if(f.transfer)return run(f)
  const {page,mail:time,blocks,pose,carrying}=f
  const age=time-3.85
  if(age<=0&&!carrying)return null
  const [from,to,cy]=pairs[page]
  if(time>delivered)return handoff(time,page,from,to,cy,1)
  const q=ease(age,0,.33)
  const send=ease(age,0,.61)
  const take=ease(age,.41,.42)
  const touch=ease(age,1.79,.32)
  const release=ease(age,2.08,.32)
  const pass=ease(age,1.98,.54)
  const [bx,by,k]=blocks[from]
  const a=.132-.307*pass
  const initial=carrying?tuck(page,blocks,pose.u):{
    x:bx+k*(page===1?155:94)+53*q*cos(a),
    y:by+k*(page===1?96:105)+53*q*sin(a),a,q,
  }
  const note=between(initial,{x:499+38*pass,y:cy+8*pass,a,q:carrying?1:q},send)
  note.y-=(carrying?17:24)*sin(send*PI)
  const {x,y}=note, dx=53*note.q*cos(note.a), dy=53*note.q*sin(note.a)
  return {
    ...note,accent:send*(1-pass),checked:carrying?1:undefined,
    send:{who:from,x:x-dx-30*release,y:y-dy+10*release,reach:carrying?1:send,grip:release<.12,flex:carrying?1-send:0},
    take:{who:to,x:x+dx+31*(1-touch),y:y+dy+9*(1-touch),reach:take,grip:touch>.79},
  }
}
