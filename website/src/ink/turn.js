import {clamp,ease} from './paths.js'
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
const standard=[0,.36,.34,.37]
const returningButton=[0,.45,.48,.32]
const buttonClear=.51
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
export function composition(trip,dt,stacked=false){
  const {q,from,to,edge}=trip
  const back=to<from
  const button=stacked&&(to===0||to===5)
  const timing=stacked&&from===5?standard:(back?backward:forward)[timings[edge].name]||standard
  const [outAt,outFor,inAt,inFor]=button?returningButton:timing
  let outgoing=1-ease(q,outAt,outFor),incoming=ease(q,inAt,inFor)
  if(trip.preview==='touch'||trip.caption!=null){
    // Paper can stop anywhere under a finger, even between two words.
    // Finish the short exchange of titles independently of the drawing.
    // A few pixels of slack let the hand rest at the crossover.
    const flip=button?buttonClear:inAt-.08
    if(q>flip)trip.nextTitle=true
    else if(q<flip-.04)trip.nextTitle=false
    const direction=trip.nextTitle?1:-1
    // On a fast rewind the rising paper can overtake a timed fade.
    const room=button?ease(q,.33,.14):1
    const phase=trip.caption=Math.min(room,clamp((trip.caption||0)+direction*dt/.16))
    outgoing=1-ease(phase,0,.5)
    incoming=ease(phase,.5,.5)
  }
  // A light movement shows in the ink even on turns that keep the
  // headline while an actor finishes a job.
  outgoing*=1-.15*q/(q+.11)
  return {outgoing,incoming,advance:back?chapters[to].still:elapsed(edge,q)}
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
  // On phones the opening and closing captions include a button. Move
  // the paper into its lower position before the button reappears. The
  // actors and camera keep running on the full, reversible timeline.
  const offset=space.phone&&edge===4?ease(u,0,buttonClear)
    : space.phone&&edge===0?ease(u,1-buttonClear,buttonClear):ease(u)
  const page=edge+offset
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
