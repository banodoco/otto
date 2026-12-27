import {ease,mix} from './paths.js'

// The last beat of each turn already belongs to the new chapter.
// Seconds for the complete trip, then the fraction when that scene comes alive.
export const timings=[
  {name:'hall',duration:1.14,cue:.82},
  {name:'map',duration:1.45,cue:.419},
  {name:'raise',duration:1.415,cue:.50},
  {name:'proof',duration:1.35,cue:.76},
  {name:'port',duration:1.28,cue:.46},
]
export const elapsed=(edge,u)=>Math.max(0,u-timings[edge].cue)*timings[edge].duration

// Fast readers can leave before the tug is on the page.
// Finish the drawing as the easel starts to unfold.
export const visionTime=(t,u)=>mix(t,Math.max(t,2.73),ease(u,0,.157))

// If the reader turns before the boat reaches the bridge, finish the
// crossing, let the stack catch, then lift. Never hold the turn itself.
export function clearance(t,u){
  const early=1-ease(t,1.9,.54)
  const rise=.085+.13*early
  const touch=mix(t,Math.max(t,2.055),ease(u,0,.137))
  const at=mix(touch,Math.max(3.8,t),ease(u,.207*early,.276-.14*early))
  return {at,lift:ease(u,rise,.4-rise)}
}
