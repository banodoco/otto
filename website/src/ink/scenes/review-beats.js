import {ease,mix,ramp} from '../paths.js'

const {PI,sin,max,min,hypot}=Math
export const beat=(t,start,rise,end,fall)=>ease(t,start,rise)-ease(t,end,fall)
export const take=t=>t<4?t:4+(t-4)%30

// Keep the first crossing intact if the reader taps the span on the way in.
// On a retry the walker needs a head start. The stack hits just as they land.
const start=s=>s.prev?.t??s.t-s.since
const retort=s=>s.action==='boats'||start(s)>=1.98?s.action:''
const headStart=.74

// Each line has an ink stroke (0–1) and a release (1–2). A quick interruption
// can finish a word already in progress, or let the other speaker cut it short.
export function dialogue(s){
  if(s.still)return {boast:1,question:1}
  // The trip to the guide can hurry a second attempt. Speech stays
  // on the reader's clock so no stray lines start during the turn.
  const age=s.actions?.[s.action]??s.since??Infinity
  // Tapping the first boast still leaves room for Gold's original reply.
  const action=retort(s)
  const fits=action==='fits',boats=action==='boats',retry=action==='test'
  const t=retry?age+1.98-headStart-.55:s.t
  const prev=s.prev?.pose
  function line(from,at,end,fall){
    const drop=ease(at,end,fall)
    if(drop===1)return 0
    if(!from||retry&&age>=.16)return ramp(at,0,.4)+drop
    if(at<0)return age<.16?mix(from,2,ease(age,0,.16)):0
    return mix(from,1+drop,ease(age,0,.18))
  }
  const boast=line(prev?.boast,boats?-1:fits?age:t-.93,fits?1.26:1.12,.34)
  const question=line(prev?.question,fits?-1:boats?age:t-2.46,1.42,.27)
  return {boast,question}
}

// A reply can interrupt a sentence, but it doesn't move the traveler or
// the tug back to the start. Keep one clock for each piece of evidence.
export function evidence(s){
  const prev=s.prev?.pose
  const age=s.since??Infinity
  const fits=s.action==='fits'
  const retry=retort(s)==='test'&&!s.still
  const depart=(fits||retry)&&(s.still||(prev?.walk??Infinity)>=1.32)
  const wait=depart?max(0,2.1-start(s)):0
  const walk=depart?age-wait:age+(prev?.walk??Infinity)
  const right=depart?!prev?.right:!!prev?.right
  const dry=fits?prev?.dry:s.action==='boats'
  const trial=fits?age+(prev?.trial??Infinity):retry?age-headStart:dry||s.still?age:Infinity
  const before=fits?prev?.before:prev?.trial<1.6?prev.boat:null
  const blend=fits?age+(prev?.blend??Infinity):age
  return {walk,right,dry,trial,before,blend}
}

// These are all numbers. The trip back to the measuring table winds the
// performance down to zero, then hands the drawing back to the surveyor.
export function cues(s){
  const u=take(s.t)
  const k=s.still?0:(1-(s.leave||0))*(1-(s.lift||0))
  const line=s.since??Infinity
  const last=s.prev?.pose
  // Take over the gesture where the other speaker left it. In particular,
  // neither hand drops the paper between two quick retorts.
  const rise=s.still?1:ease(line,0,.16)
  const up=s.still?1:1-ease(line,1.34,.42)
  const enter=(from,to)=>(s.still?1:k)*mix(from||0,to,rise)
  const retry=retort(s)==='test'&&!s.still
  const proud=enter(last?.proud,s.action==='fits'?up:retry?1-ease(line,1.37,.31):0)
  const reply=enter(last?.reply,s.action==='boats'?up:retry?beat(line,1.4,.28,3.04,.38):0)
  const listen=proud+reply
  const look=s.still?proud:enter(last?.look,1-ease(line,s.action==='boats'?.43:retry?1.54:1.04,.17))
  const idle=k*ease(s.t,4,.41)
  const quiet=idle*(1-listen)
  const age=id=>s.poke===id&&s.sincePoke<1.6?s.sincePoke:2
  const touch=id=>k*beat(age(id),0,.14,.95,.39)
  const blue=touch('blue'),gold=touch('gold')
  const glare=k*beat(age('gold'),.16,.22,.93,.35)
  const wag=glare*sin(17*age('gold'))
  const mug=age('cup')*2.74
  // Blue has a second explanation. Gold turns the pencil round and
  // gently puts that hand down with the eraser.
  const free=quiet*(1-max(blue,gold))
  const offer=free*beat(u,10.85,.48,11.88,.42)
  const hush=free*beat(u,11.06,.39,11.81,.46)
  const press=ease(u,11.47,.26)
  const hold=(start,rise,end,fall)=>max(beat(u-12.5,start,rise,end,fall),beat(mug,start,rise,end,fall))
  // Return the coffee to the table before the grip goes back to the paper.
  // This order matters when leaving in the middle of a sip.
  const reach=hold(0,.62,3.04,.68)*ease(k,0,.53)
  const cup=hold(.67,.68,2.38,.61)*ease(k,.53,.47)
  const sip=cup*hold(1.41,.4,2.02,.29)
  // When the reader turns straight to the guide, finish the stroke on
  // the turning sheet. Going back to the proposal unwinds it instead.
  const writing=s.report??s.t
  const keep=s.report==null?1-(s.leave||0):1
  const ink=s.still?1:ramp(writing,4.02,.81)
  const mark=s.still?Number(!!s.blocked):beat(writing,3.47,.52,4.92,.34)*keep
  // The pen can finish a report on a quick exit. Only reach for the
  // reel on the builder's own clock. Going back, pocket it before takeoff.
  const reel=s.still?0:min(ramp(s.t,3.47,.49),1-ramp(writing,4.31,.58))*ramp(keep,.28,.72)
  const snap=reel?beat(writing,4.3,.09,4.41,.2):0
  const follow=s.still?mark:beat(s.t,4.7,.24,5.08,.31)*k
  const lean=max(.82*mark,quiet*(beat(u,6,.68,8.89,.59)+beat(u,21.64,.78,24.02,.57)))
  const meet=quiet*beat(u,26.01,.71,27.75,.48)
  const point=max(follow,meet,quiet*beat(u,6.14,.63,8.27,.53))
  const recoil=quiet*beat(u,27.75,.21,27.99,.41)
  const trace=max(mark,quiet*(beat(u,7.06,.5,8.92,.52)+beat(u,21.95,.71,24.22,.58)+beat(u,26.15,.84,27.72,.42)))
  const argue=quiet*(beat(u,10.7,.34,11.72,.43)+beat(u,17.29,.49,18.64,.61)+beat(u,29.3,.51,30.05,.51))
  const inspect=quiet*(beat(u,4.4,.51,5.84,.48)+beat(u,12.02,.37,12.97,.46)+beat(u,14.01,.51,15.95,.58)+beat(u,21.36,.63,23.72,.49))
  const annoyed=quiet*(beat(u,11.3,.3,12.12,.34)+beat(u,30.03,.31,31.25,.44))
  // The traveler's feet return to the same point during the reverse
  // crossing. Keep the wave on the scene clock while that step rewinds.
  const wave=max(touch('walker'),idle*beat(u,18.05,.44,19.36,.53))
  const peer=idle*(beat(u,7.3,.52,9.37,.59)+beat(u,23.72,.35,25.9,.52))
  const hitch=idle*(beat(u,11.73,.14,11.94,.37)+beat(u,28.28,.21,28.55,.33))
  const focus=k*ease(s.t,3.66,.35)*(s.pointer?1:0)
  return {
    ...dialogue(s),presence:s.report==null?1-(s.leave||0):1,reporting:Number(s.report!=null&&!retort(s)),
    idle,reach,cup,sip,lean,trace,meet,point,recoil,argue,inspect,annoyed,mark,ink,follow,reel,snap,offer,hush,press,
    blue,gold,glare,wag,tug:touch('tug'),red:touch('red'),proud,reply,listen,look,
    wave,peer,hitch,wrist:wave*6*sin(14*s.t),
    focus,px:s.pointer?.x??0,py:s.pointer?.y??0,
  }
}

export function gaze(s,x,y,dx,dy,lid,attention=1){
  if(!s.focus)return [dx,dy,lid]
  const a=s.px-x,b=s.py-y,d=hypot(a,b,47)
  const q=attention*s.focus*(1-ease(d,89,255))
  return [mix(dx,a/d,q),mix(dy,b/d,q),mix(lid,.07,q)]
}

export function mugPose(s){
  const arc=sin(PI*s.cup)
  const x=924-151*s.cup-9*s.sip
  const y=658-32*s.cup-14*arc-4*s.sip
  const a=-.095*arc-.39*s.sip
  return {x,y,a,hx:x+35*Math.cos(a),hy:y+35*sin(a)}
}
