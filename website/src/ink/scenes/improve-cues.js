import { ease, mix } from '../paths.js'

const { max, hypot, sin, PI } = Math

// The first handoff happens just once. Leave the last few seconds of
// the shift free so a visitor can interrupt without competing for the eye.
export const shift = t => t < 4 ? t : 4 + (t - 4) % 32
export const live = s => s.still ? 0 : 1 - (s.leave || 0)
export const age = (s,id) => !s.still && s.poke === id ? s.sincePoke??Infinity : Infinity
export const beat = (t,a,b,r=.15,f=.23) => ease(t,a,r) - ease(t,b,f)

// The tug calls twice. The sound reaches the people on shore a beat later.
export function whistle(s,delay=0) {
  const call = t => beat(t,.02,.17,.1,.16) + .91*beat(t,.36,.65,.13,.23)
  return live(s)*max(call(shift(s.t)-27.72-delay),call(age(s,'tug')-delay))
}

export function mug(s) {
  const u = shift(s.t)
  const tapped = age(s,'cup')*1.52
  const sip = (a,b,r,f) => live(s)*max(
    beat(u-4.84,a,b,r,f)*Number(s.t>=36), beat(u-18.66,a,b,r,f), beat(tapped,a,b,r,f))
  const ready = ease(s.t,2.52,.29)
  return cupPose(ready*sip(0,1.07,.54,.48),ready*sip(.47,.94,.21,.23))
}

export function cupPose(lift,tilt) {
  const bend = sin(PI*lift)
  return {lift,tilt, x:68+24*lift-10*bend, y:701-65*lift-11*bend, angle:.39*tilt-.1*bend}
}

// The guide, apprentice and surveyor all have the same drawing to look at.
// Stagger eye, hand and reply. The tape has priority during a fresh survey.
export function lesson(s,pose) {
  const u = shift(s.t), k = live(s)
  const free = k*pose(at => ease(at,4.02,.37))
  const white = age(s,'white'), red = age(s,'red')
  const ask = free*max(beat(u,6.53,8.14,.28,.4),beat(u,22.64,23.68,.22,.38))
  const study = free*max(beat(u,6.98,8.52),beat(u,22.91,23.58))
  const report = free*max(beat(u,8.33,9.21),beat(u,21.64,22.58))
  const check = free*max(beat(u,8.77,10.43),beat(u,20.33,21.34))
  const sight = free*max(beat(u,9.87,11.19,.47,.42),beat(u,19.96,21.42,.51,.36))
  const signal = free*max(beat(u,11.37,12.25,.25,.44),beat(u,17.2,18.05,.24,.31))
  const hat = k*max(beat(red,.065,.69,.27,.39),beat(u,28.59,29.52,.32,.4))
  const startle = max(beat(white,0,.68,.12,.27),beat(u,27.92,28.71,.16,.28),
    beat(age(s,'tug'),.23,.94,.18,.26))*k
  return {u,k,free,ask,study,report,check,sight,signal,hat,startle}
}

// Look towards a nearby visitor. On a tap, keep eye contact long enough
// for the reply even after the pointer has moved on.
export function attention(s,id,x,y,u,v,available=1,range=215) {
  const eye = s.pointer
  const watch = live(s)*available
  if(eye && watch){
    const near = watch*(1-ease(hypot(eye.x-x,eye.y-y),range*.36,range))
    u=mix(u,eye.x,near)
    v=mix(v,eye.y,near)
  }
  const who = live(s)*beat(age(s,id),.08,.83,.09,.31)
  if(who) {
    u=mix(u,s.pokedAt?.x??x,who)
    v=mix(v,s.pokedAt?.y??y,who)
  }
  return [u,v]
}

// For the smaller faces whose eyes sit in a local coordinate system.
export function glance(s,id,x,y,dx,dy,range) {
  const [u,v]=attention(s,id,x,y,x+56*dx,y+56*dy,1,range)
  return [(u-x)/max(56,Math.abs(u-x)),(v-y)/max(56,Math.abs(v-y))]
}
