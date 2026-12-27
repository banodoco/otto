import { clamp,ease,mix } from '../paths.js'
import { timings } from '../timing.js'

// One camera, looking down the same channel from the crew's desk through
// the last roofs. Zero on the town's clock falls inside the page turn.
// No pause, second zoom or change of direction at the section boundary.
const {duration,cue}=timings[4]
const lead=duration*cue
const travel=1.76
const lastRoof=1.668
export const bridgeTime=u=>duration*(u-cue)
export const landing=bridgeTime(1)

// A late return covers just the distance left in the lens, even after
// several minutes in town. Reserve extra room only for an open close-up.
export function returnPath(t,zoom){
  const extra=clamp((t-landing)/(travel-duration))*(travel-duration)
  const wide=duration/(duration+extra)
  const split=wide*(1-.19*zoom)
  return {split,wide,end:Math.min(t,lastRoof)}
}

export function track(t){
  const at=t+lead
  const settle=ease(at,0,1.64)
  const q=clamp(at/travel)
  const pass=1-(1-q)**3*(1+3*q)
  const k=mix(458/342,1,settle)
  const y=mix(119,512,pass)
  return {x:500,y,k}
}

// The far bank is already as wide as the two yards. The fold at the
// bridge opens mostly in depth, keeping its far edge inside the page.
export function perspective(t){
  const {y,k}=track(t)
  const h=y/(512*k)
  return [(.81+.19*y/512)/k,h]
}

export function upriver(p,t,paint){
  const [w,h]=perspective(t)
  if(h>=1)return paint()
  p.group(500,512,0,1,()=>{
    p.ctx.scale(w,h)
    p.ctx.translate(-500,-512)
    paint()
  })
}

// A growing branch reaches the next workshop while the front is still
// moving. The spreading water must never arrive a scene ahead of the land.
export function unfold(t){
  const q=clamp((t+.516)/(lastRoof+.516))
  return 1.16+3.48*(1-(1-q)**2.32)
}
