import {ease} from './paths.js'
import {chapters} from './catalog.js'
import {timings,elapsed} from './timing.js'
import {draw as hall} from './turns/hall.js'
import {draw as map} from './turns/map.js'
import {draw as raise} from './turns/raise.js'
import {draw as proof} from './turns/proof.js'
import {draw as port} from './turns/port.js'

const drawings=[hall,map,raise,proof,port]

// Each pair gives the start and duration of a fade, in fractions of a turn.
// On the way back in, keep the short harbor title until the waterfront
// clears the last word of the wider heading. The camera never waits.
const standard=[.08,.28,.34,.37]
const forward={map:[.205,.235,.41,.37],proof:[.60,.19,.735,.22]}
const backward={port:[.29,.32,.60,.29]}

export function turn(from,to) {
  const edge=Math.min(from,to),near=Math.abs(to-from)===1
  const duration=near?timings[edge].duration:0
  return {from,to,edge,near,duration,q:0,sign:1}
}
export const arriving = trip=>trip.sign===1 ? trip.to : trip.from
export const departing = trip=>trip.sign===1 ? trip.from : trip.to

// Reversing in flight changes the sign of a single clock. Both directions
// visit the very same poses, including the first few beats of the next scene.
export function composition(trip){
  const {q,from,to,edge}=trip
  const back=to<from
  const [outAt,outFor,inAt,inFor]=(back?backward:forward)[timings[edge].name]||standard
  return {
    outgoing:1-ease(q,outAt,outFor),
    incoming:ease(q,inAt,inFor),
    advance:back?chapters[to].still:elapsed(edge,q),
  }
}

export function crossing(space,trip,start,end){
  const {from,to,q,edge}=trip
  const back=from>to
  const u=back?1-q:q
  const low=back?end:start,high=back?start:end
  // Fold a private glance or sip back into its registered pose as the
  // character takes off. Running this backwards restores the exact gesture.
  low.leave=ease(u,0,.18)
  high.leave=ease(1-u,0,.18)
  const page=edge+ease(u)
  function show(offset,compose,alpha=1,flags){
    if(alpha<=0)return
    const scene=chapters[edge+offset]
    const s=offset?high:low
    space.at(page,p=>{
      const draw=()=>scene.draw(p,flags?{...s,...flags}:s)
      if(compose)compose(p,draw)
      else draw()
    },alpha)
  }
  const ink=(draw,opacity=1)=>space.at(page,draw,opacity)
  drawings[edge]({show,ink,u,low,high,back})
}
