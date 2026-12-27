import { ease, mix } from '../paths.js'

const { sin, PI, max, hypot }=Math

// Keep the clock of the post in step with the walk across the bridge.
export const pace=.212
export const round=2*PI/pace
export const beat=(t,start,length)=>t>start&&t<start+length?sin(PI*ease(t,start,length)):0
export const stay=(t,a,b,inTime=.17,outTime=.26)=>ease(t,a,inTime)*(1-ease(t,b,outTime))

export function knock(s,id){
  return s.poke===id&&s.live?s.sincePoke:Infinity
}

// A close pointer wins over what the character was doing. Beyond arm's
// length the smaller people get back to their own errands first.
export function gaze(s,x,y,dx,dy,r=124){
  if(!s.eye)return [dx,dy]
  const u=s.eye.x-x,v=s.eye.y-y
  const d=hypot(u,v)
  const q=(1-ease(d,r*.47,r*.53))*s.live
  const len=max(d*.92,r*.153)
  return [mix(dx,u/len,q),mix(dy,v/len,q)]
}

// Every neighborhood has its own clock. A shared review is an event on
// that clock, including when a second neighborhood has already been chosen.
export function age(s,key){
  const time=s.actions?.[key]??(s.action===key?s.since:Infinity)
  return Number.isFinite(time)?(s.still?9:time):Infinity
}

export function cheer(s,key,delay=0){
  return beat(age(s,key),3.41+delay,.48)*s.live
}

// Letters on the regular circuit are proposals. Crews try them locally
// without changing the flag. Only the reader can send one for adoption.
export function lesson(s,key){
  const a=age(s,key)
  if(s.still&&Number.isFinite(a))return {t:2.77,k:1,chosen:true,settled:true}
  if(a<.29){
    const was=s.prev?.pose?.jobs?.[key]
    if(was?.k)return {...was,k:was.k*s.live*(1-ease(a,0,.29))}
    const visit=s.post?.[key]
    if(visit?.attempt)return {t:visit.attempt,k:visit.reach,chosen:false,settled:false}
  }
  if(a<5.8){
    return {t:a,k:s.live*stay(a,0,5.51,.21,.29),chosen:true,settled:false}
  }
  const visit=s.post?.[key]
  if(visit?.attempt)return {t:visit.attempt,k:visit.reach,chosen:false,settled:false}
  return {t:0,k:0,chosen:false,settled:false}
}
