import {clamp,ease} from './paths.js'

// Scrub the same drawings the keyboard plays. A light pull can expose a few
// frames without changing the address or announcing another chapter.
export function pull(trip, pixels, device, height) {
  const span=Math.min(480,Math.max(240,height*.5))
  const aim=clamp(Math.abs(pixels)/span)
  if(trip.preview!==device||Math.abs(aim-trip.aim)>.001)trip.idle=0
  trip.preview=device
  trip.aim=aim
}

// Inertial events add energy to this turn only. WheelBurst decides whether
// a later push is a new request. Never bank up distance for the next turn.
export function push(trip, pixels, height) {
  trip.aim=clamp((trip.aim||0)+Math.abs(pixels)/Math.max(320,height*.52))
}

export function release(trip, sign, device) {
  trip.sign=sign
  trip.device=device
  trip.preview=null
  trip.speed=Math.max(0,sign*(trip.velocity||0))
  if(device==='wheel'&&!trip.speed)trip.speed=1.36
  if(device!=='wheel'||sign<0)trip.aim=0
}

export function advanceTurn(trip, dt) {
  if(!trip.preview&&!trip.device) {
    trip.q=clamp(trip.q+dt/trip.duration*trip.sign)
    return
  }
  // Limit jumps on wake or after a missed paint. For ordinary movements
  // follow the finger within a frame. Cap only the speed of a large flick.
  dt=Math.min(.05,dt)
  if(trip.preview)trip.idle+=dt
  if(trip.preview==='wheel'&&trip.idle>.14)release(trip,-1,'cancel')
  if(trip.preview){
    const distance=trip.aim-trip.q
    const step=Math.min(Math.abs(distance)*-Math.expm1(-dt/.016),dt*2.35)
    const delta=Math.sign(distance)*step
    trip.velocity=dt?delta/dt:0
    trip.q+=delta
    return
  }
  // Keep the release tangent continuous. More finger travel means less of
  // the choreography left to play. Short, abandoned pulls return quickly.
  const back=trip.sign<0
  const remaining=back?trip.q:1-trip.q
  const wheel=trip.device==='wheel'
  const speed=wheel?1.18+clamp((trip.aim-trip.q)*4)*.64:1.75
  const rate=trip.device==='cancel'?42:16
  trip.speed+=(speed-trip.speed)*-Math.expm1(-dt*rate)
  // The last part of a forward turn is already the new illustration.
  // Match its clock as we land, including the fraction of a frame past
  // the join. The harbor camera should never stop and start again.
  const flowing=!back&&trip.to>trip.from
  const limit=flowing ? 1/trip.duration+1.6*ease(remaining,0,.24)
    : Math.sqrt(2*rate*remaining)
  trip.velocity=trip.sign*Math.min(trip.speed,limit)
  const q=trip.q+trip.velocity*dt
  trip.q=clamp(q)
  if(flowing&&q>1)trip.extra=(q-1)/trip.velocity
}
