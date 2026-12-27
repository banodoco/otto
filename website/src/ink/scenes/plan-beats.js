import {ease} from '../paths.js'

const {max,min,sin,PI} = Math

// Keep the first catch and the rising paper T a one-time event. From there
// the crew has time for two measurements and a coffee before starting over.
export const take = t => t<4 ? t : 4+(t-4)%31
export const active = s => s.still ? 0 : 1-(s.leave||0)
export const beat = (t,start,rise,end,fall) => ease(t,start,rise)-ease(t,end,fall)
export const age = (s,id) => !s.still && s.poke===id ? s.sincePoke??Infinity : Infinity
const previous = (s,id) => !s.still && s.prevPoke ? age(s.prevPoke,id) : Infinity
const cupSpeed=2.08

export function breeze(t) {
  const u = take(t)
  return beat(u,15.48,.46,16.58,.81) + .62*beat(u,28.03,.22,29.03,.55)
}

export function whistle(t,s={},delay=0) {
  const u=take(t-delay)
  const toot = v => beat(v,0,.13,.19,.24)+.84*beat(v,.4,.16,.68,.38)
  return active(s)*max(toot(u-12.14),toot(u-29.53),toot(age(s,'tug')-delay))
}

// Put the pencil through the first loop before letting go. In a page
// turn release the props in reverse order, even during the actual sip.
export function coffee(s) {
  const u=take(s.t)-23.62, poke=age(s,'cup')*cupSpeed, prev=previous(s,'cup')*cupSpeed
  const k=active(s)
  const motion=(start,rise,end,fall)=>max(beat(u,start,rise,end,fall),beat(poke,start,rise,end,fall),
    beat(prev,start,rise,end,fall))
  const park=motion(0,.27,2.7,.32)*ease(k,0,.26)
  const reach=motion(.28,.39,2.3,.39)*ease(k,.21,.33)
  const lift=motion(.68,.53,1.81,.48)*ease(k,.54,.46)
  const sip=motion(1.13,.27,1.68,.22)*lift
  const x=95+99*lift-8*sin(PI*lift)+10*sip
  const y=613-44*lift-18*sin(PI*lift)+2*sip
  const angle=.047+.24*sip-.09*sin(PI*lift)
  return {park,reach,lift,sip,x,y,angle}
}

// Merge time away from the paper as it happens. Retain at most one
// notebook cycle, even if a visitor keeps interrupting for several minutes.
export function interrupt(pauses,t,key) {
  if(key!=='cup'&&key!=='gold'&&key!=='tape')return pauses
  const gap=key==='cup'?0:key==='gold'?.02:.07
  const start=t+gap,end=start+(key==='cup'?3.02/cupSpeed:key==='gold'?1.25:.75)
  const next=pauses?.filter(([,to])=>to>t-31)??[]
  const last=next.at(-1)
  if(last&&start<=last[1])next[next.length-1]=[min(start,last[0]),max(end,last[1])]
  else next.push([start,end])
  return next
}

// A page has a little clock of its own. Subtract the union of the times
// the point was away from the paper, including a second tap mid-stroke.
// Seeking backwards or lifting the sheet must recover the same marks.
export function pageTime(s,a) {
  const {t}=s
  const u=take(t), epoch=t-u
  // Keep the current sheet right up to the start of the next page flip.
  const start=u<9.24 ? (epoch ? epoch+.32 : 3.41) : epoch+(u<21.32 ? 9.79 : u<30.77 ? 21.87 : 31.32)
  const fresh=start>4
  const v=t-start
  if(s.still || v<=-.55 || (!s.pauses && !s.poke && !s.prevPoke && !s.action))return {fresh,v}
  const begin=start-(fresh?.55:.21)
  const pauses=[]
  function pause(at,duration) {
    if(at<t && at+duration>begin)pauses.push([max(begin,at),min(t,at+duration)])
  }
  if(s.pauses){
    for(const [from,to] of s.pauses)pause(from,to-from)
  }else{
    // One-off studio poses and natural departure snapshots.
    for(const tap of [s,s.prevPoke]) {
      if(!tap)continue
      const at=t-tap.sincePoke
      if(tap.poke==='cup')pause(at,3.02/cupSpeed)
      if(tap.poke==='gold')pause(at+.02,1.25)
    }
    if(s.action==='tape')pause((s.prev?.t??t-a.hit)+.07,.75)
    if(s.prev?.action==='tape')pause(s.prev.t-s.prev.since+.07,.75)
  }
  if(!pauses.length)return {fresh,v}
  // A late first note can run into the ensuing question, and a late
  // third note into coffee. Neither can overtake a half-written line.
  if(!fresh)pause(5.08,1.49)
  if(u>=21.32 && u<30.77)pause(epoch+23.62,3.02)
  let end=begin, held=0
  for(const [from,to] of pauses.sort((a,b)=>a[0]-b[0])){
    held+=max(0,to-max(from,end))
    end=max(end,to)
  }
  return {fresh,v:v-held}
}

export function cues(s) {
  const u=take(s.t), k=active(s)
  const blue=age(s,'blue'), walker=age(s,'walker'), flag=age(s,'flag')
  const tug=age(s,'tug'), gold=age(s,'gold'), red=age(s,'red'), prev=previous(s,'gold')
  const ask=k*max(beat(u,5.08,.27,6.15,.42),beat(u,19.69,.2,20.36,.27),
    beat(gold,.02,.15,.94,.33),beat(prev,.02,.15,.94,.33))
  const offer=k*max(beat(u,5.57,.28,6.34,.4),beat(u,18.42,.35,19.72,.38),
    beat(gold,.48,.26,1.12,.32),beat(prev,.48,.26,1.12,.32))
  const horn=k*max(beat(u,12.29,.19,13.43,.2),beat(u,29.71,.15,30.82,.29),
    beat(tug,.14,.12,.87,.31))
  const signal=k*max(beat(u,15.83,.23,16.98,.33),beat(u,27.28,.25,28.51,.27),
    beat(walker,.04,.16,.92,.29),beat(flag,.16,.2,.96,.29))
  const gust=k*max(breeze(s.t),beat(flag,0,.17,.69,.56))
  return {u, k, blue, walker, flag, tug, gold, red, ask, offer, horn, signal, gust}
}

// One end eases forward. The corresponding change in tension doesn't
// reach the person holding the other end until a fraction of a beat later.
export function retake(c) {
  const {u,blue,walker}=c
  const k=c.k*ease(u,1.55,.41)
  const pass=u-7.57, again=u-20.93, last=u-28.14
  const a=beat(pass,.04,.47,.77,.24)
  const b=beat(again,0,.29,.49,.21)
  const coda=beat(last,.06,.26,.56,.14)
  const pay=k*max(a,.56*b,.87*coda,.53*beat(blue,.04,.13,.23,.17))
  const slack=k*max(beat(pass,.11,.44,.76,.25),.61*beat(again,.12,.24,.5,.21),
    .88*beat(last,.12,.25,.56,.14),.52*beat(blue,.08,.14,.25,.19))
  const pull=k*max(beat(pass,.68,.28,1.16,.5),.64*beat(again,.43,.22,.85,.58),
    beat(last,.45,.24,.97,.45),.67*beat(blue,.24,.17,.55,.49),.46*beat(walker,.47,.16,.84,.37))
  const echo = t => t>0 && t<.69 ? 10*sin(PI*t*6)*(1-t/.69)**4 : 0
  const rebound=k*(echo(pass-1.01)+.61*echo(again-.71)+echo(last-.70)+.43*echo(blue-.44))
  return {pay,slack,heave:pull,rebound}
}
