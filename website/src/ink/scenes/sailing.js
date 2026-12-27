import { air } from './world-weather.js'
import { clamp, ease, mix } from '../paths.js'
import { skiff, skiffLook, skiffWake } from './skiff.js'
import { beat, stay } from './world-life.js'

const { sin, cos, PI, hypot, max }=Math

// Pose is always measured from the keel. The mast, sails, eyes and burst
// of spray stay in the same little coordinate system on both rivers.
export function afloat(p,pose) {
  const {x,y,k,roll,t,build}=pose
  if(k<=.001)return
  p.group(x,y,roll,k,()=>{
    skiff(p,t,build,pose)
    skiffWake(p,t,build,pose)
  })
}

function trim(s,x,y,k,live,tap=s.poke==='skiff'?s.sincePoke:Infinity) {
  const breeze=live*(ease(tap,0,.18)-ease(tap,.3,.78))
  const point=s.eye||s.pointer||(tap<.73&&s.pokedAt)
  const pose={still:s.still,breeze}
  if(!live||!point)return pose
  const a=point.x-x-14*k,b=point.y-y+19*k
  const r=hypot(a,b)
  const look=live*(1-ease(r,175*k,111*k))
  if(look){
    pose.dx=mix(.56,a/max(28*k,r),look)
    pose.dy=mix(-.27,b/max(28*k,r),look)
  }
  return pose
}

export function slip(s,build) {
  const {t}=s
  const run=s.still?0:ease(build,.77,.23)
  const rig=trim(s,718,710,1,run*(1-(s.leave||0)))
  const jump=sin(PI*ease(build,.83,.17))
  const wind=rig.breeze
  return {...rig,t:air(s),build,k:1,
    x:718+run*(2.1*sin(t*1.41)+1.2)-3*wind,
    y:710+run*(2.27*sin(t*3.11)-4*wind)-3.51*jump,
    roll:run*(.022*sin(t*2.15)-.035*wind)-.018*jump}
}

// Wait for Red's salute and the first letter. One tap can ask for an
// encore as the skiff coasts, without cancelling a puff already in flight.
const opening=2.92, duration=2.31
const startAt=(call,t)=>call?.next<=t?call.next:call?.start??opening
export function windCall(call,t,who){
  if(who!=='tug'&&who!=='skiff')return call
  // An early tap can trim the sail while the tug is clearing Red.
  if(t<opening){
    if(who==='skiff'&&t-(call?.trim??-Infinity)>=1.08)return {trim:t}
    return call
  }
  const start=startAt(call,t)
  const end=start+duration
  if(t>=end)return {start:t}
  if(t<start+.43)return call
  return {start,next:end}
}

// The tug gives the sailboat the starboard half of the new channel.
// Keep the two pennants apart and leave the pair room to bob independently.
export function anchorage(s,time=s.t){
  const {t}=s
  const out=ease(time,.28,2.4)
  const drift=s.still?0:1
  const x=557+9*out+drift*4.4*sin(t*1.2)
  const y=713+34*out+drift*(2.74*sin(t*1.97)+1.15*sin(t*3.2))
  const k=.511+.078*out
  const roll=drift*(.034*sin(t*1.34+.5)+.011*sin(t*2.76))
  const live=drift*(s.live||0)
  const call=s.pauses??windCall(null,t-s.sincePoke,s.poke)
  const age=t-startAt(call,t)
  const at=live&&age>=0&&age<duration?age:Infinity
  const rig=trim(s,x,y,k,live,t-(call?.trim??-Infinity))
  const pose={...rig,t:air(s),build:1,k,x:x-3.1*rig.breeze,y:y-3.9*rig.breeze,
    roll:roll-.063*rig.breeze,at}
  if(at===Infinity)return pose

  // A lull draws the smaller boat astern. Roll first as the gust hits
  // the cloth, then run down the wave and right the mast on the crest.
  const lag=live*stay(at,.06,.98,.65,.49)
  const run=live*stay(at,.98,1.58,.49,.73)
  const heel=live*stay(at,.86,1.06,.19,.33)
  const rock=live*(beat(at,1.33,.41)-.46*beat(at,1.72,.46))
  const fill=live*stay(at,.85,1.15,.17,.55)
  return {...pose,
    x:pose.x+(551-pose.x)*lag+(565-pose.x)*run,
    y:pose.y+(734-pose.y)*lag+(767-pose.y)*run,
    k:k-.02*lag+.061*run,
    roll:pose.roll*(1-lag-run)-.053*lag+.188*heel-.08*rock,
    slack:lag*(1-fill),fill,
    snap:live*stay(at,.94,1.18,.13,.31),
    spray:live*stay(at,1,1.37,.19,.41),
    attend:live*stay(at,.09,1.93,.16,.29),
    follow:stay(at,.59,1.02,.34,.23),
    squeeze:beat(at,1.06,.22),
    joy:live*stay(at,.92,1.79,.15,.44)}
}

export function aboard(hit,{x,y,k,roll,at}){
  if(at===undefined)return hit(x,y-23*k,57*k,25*k)||hit(x+6*k,y-105*k,48*k,57*k)||hit(x+13*k,y-192*k,24*k,39*k)
  const a=k*cos(roll),b=k*sin(roll)
  const deck=(u,v,w,h)=>hit(x+u*a-v*b,y+u*b+v*a,w*k,h*k)
  return deck(0,-24,60,25)||deck(6,-86,53,36)||deck(8,-146,35,28)||
    deck(4,-191,17,23)||deck(18,-224,22,14)
}

// Keep the drawing attached to the water while its chalk arch is lifted
// away. If the reader turns early, finish the outstanding steps on the way.
export function passagePose(u,lens,q,high,time) {
  const from=q.launch
  const to=anchorage(high,time)
  const carry=q.tall&&q.now>=2.1
  const out=ease(u,.046,.832)
  const heel=sin(PI*out)
  const begin=carry?1:ease(u,.21,.33)
  if(!begin)return
  const build=carry?clamp(q.build+ease(u,.061,.651)):ease(u,.215,.565)
  const x=mix(from.x,lens.X(to.x),out)-14*heel
  const y=mix(from.y,lens.Y(to.y),out)+39*heel
  const k=mix(from.k,lens.k*to.k,out)*begin
  const roll=mix(from.roll,to.roll,out)+.069*sin(2*PI*out)-.048*heel
  const t=mix(from.t,to.t,out)
  const breeze=from.breeze*(1-out)+.64*heel
  const [x0,y0]=skiffLook(from.t,from),[x1,y1]=skiffLook(to.t,to)
  return {x,y,k,roll,t,build,breeze,
    dx:mix(mix(x0,-.7,out),x1,ease(u,.61,.3)),dy:mix(y0,y1,out)}
}

export function castOff(p,u,lens,q,high,time) {
  const pose=passagePose(u,lens,q,high,time)
  if(pose)afloat(p,pose)
}
