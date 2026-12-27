import { clamp, ease, mix } from '../paths.js'
import { skyline, yardLife, carrierX, forkX } from './improve-works.js'
import { arch, guides, vessel } from './improve-plan.js'
import { aboard, slip, afloat } from './sailing.js'
import { crossing, steamerPose, walkerPose } from './improve-crossing.js'
import { yard,foreland } from './improve-yard.js'
import { readers, surveyor } from './improve-crew.js'
import { grip, pulse, rays } from './improve-pen.js'
import { beat, lesson, mug, shift } from './improve-cues.js'
import { aside, fastened } from './improve-owner.js'

const { sin, PI } = Math
const release = 6.74

export const still = 9.65
export const cursor = { measure: 'Measure the next boat' }
export const favorite = 'white'

// The boat drifts off the pencil line into the middle of the opening.
// Picking and the handoff to port follow the same keel as the drawing.
function berth(s,build,now) {
  const boat=slip(s,build)
  const coast=build===1 ? ease(now,release,1.3) : 0
  if(coast){
    const swell=s.still ? 0 : sin((now-release)*1.37)
    boat.x-=coast*(16+9*swell)
    boat.roll+=.022*coast*swell-.033*sin(PI*coast)
  }
  return boat
}

function skiffAt(hit,s) {
  const {build,now}=survey(s)
  return build>.81&&aboard(hit,berth(s,build,now))
}

export function actor(x,y,s) {
  if(s.still)return ''
  const pad = s.small ? 14 : 4
  const hit = (cx,cy,w,h) => Math.abs(x-cx)<w+pad && Math.abs(y-cy)<h+pad
  const cup = mug(s)
  if(hit(cup.x-4,cup.y,29,21))return 'cup'
  if(hit(94,612,66,79))return 'gold'
  const visitor=walkerPose({ease,mix},s)
  if(hit(visitor.a,visitor.y-39*visitor.size,19*visitor.size,36*visitor.size))return 'walker'
  const turn = aside(s.t)
  if(hit(462+88*turn,554-20*turn,52,35)||hit(493+48*turn,639-8*turn,66,58))return 'white'
  if(hit(906,529,57,59)||hit(926,614,41,48))return 'red'
  if(x>620&&x<810&&y>430&&skiffAt(hit,s))return 'skiff'
  if(hit(650,58,34,27))return 'blue'
  if(hit(500,119,229,27)||hit(500,165,46,34))return 'bridge'
  if(hit(carrierX(s.t),335,76,28))return 'porters'
  if(hit(forkX(s.t)-12,294,47,29))return 'fork'
  const tug = steamerPose({ease},s)
  if(hit(tug.x,tug.y-38*tug.k,44*tug.k,36*tug.k)||
     hit(tug.x,tug.y-94*tug.k,12*tug.k,27*tug.k))return 'tug'
  return ''
}

export function pick(x,y,s) {
  if(!s?.still && s?.action==='measure' && s.since<.18)return ''
  const page = x>=143 && x<=425 && y>=438 && y<=738
  const arch = x>=536 && x<=851 && y>=426 && y<=741
  if(arch&&!s?.still&&s&&skiffAt((a,b,w,h)=>Math.abs(a-x)<w+12&&Math.abs(b-y)<h+12,s))return ''
  return page || arch ? 'measure' : ''
}

// The chalk line is the old tug clearance. Leave the fully drawn
// pennant through it for a count before lifting the reel to the mast.
// The pen and the port transition share the same drawing clock.
function surveyTime(at,tall) {
  if(!tall||at<=2.1)return at
  if(at<=2.63)return 2.1
  if(at<3.12)return 2.1+.29*(at-2.63)/.49
  return at-.73
}

function survey(s,previousHeight) {
  const { t } = s
  const active = s.action === 'measure'
  // A measurement chosen in reduced motion already showed its final
  // drawing. Keep that boat afloat until the reader asks for another.
  const since = s.still || s.prev?.still ? Infinity : s.since??Infinity
  const tall = previousHeight ?? (!active || s.count%2===0)
  // An early tap chooses the first survey without skipping the handoff.
  // Subsequent taps reel in from the actual pose, even midway through a drop.
  const retry = active && t-since >= 2.24
  const at = retry ? 1.22+since : t-.92
  const now = surveyTime(at,tall)
  const build = tall ? clamp((now-4.18)/2.4) : 0
  return {since,tall,retry,at,now,build}
}

// A fast run of key presses can outlast the two drawings kept for the
// crossfade. Keep just the physical pose, without retaining their history.
export function snapshot(s) {
  const {rest,rise,tape,length}=action({ease,mix},s)
  return {rest,rise,tape,length}
}

function action(p, s, age = 0, previousHeight) {
  const { t } = s, { ease, mix } = p
  const u = shift(t)
  const {since,tall,retry,at,now,build}=survey(s,previousHeight)
  const winding = since+age
  let before=null
  if(retry && winding<.55)before=s.prev ? action(p,s.prev,winding) :
    action(p,{t:t-since},winding,!tall)
  const held=before && (s.prev?.pose || before)
  const height = tall ? 55*ease(now,2.1,.29) : 0
  const rise = held ? mix(held.rise, height, ease(winding,.11,.44)) : height
  // Give the finished boat a beat. The hook comes home first, then the
  // wrist comes down. A new measurement lifts it from that exact height.
  const reel = tall ? ease(now,release,.44) : 0
  const rest = held ? held.rest*(1-ease(winding,.02,.46)) : tall ? ease(now,7.14,.55) : 0
  const lift = ease(t,2.27,.47)*(1-rest)
  const dx = 28*aside(t)
  // White gets the reel ready with a flick of the wrist as soon as the
  // guide is approved. The hook stays tucked in until the survey.
  const ready=ease(t,fastened+.2,.16)
  const pop=ready-.22*ease(t,fastened+.36,.17)
  const tx = mix(523+dx+44*ready,574,lift)+sin(PI*lift)*31-52*rest
  const ty = mix(659-68*pop,505-rise,lift)-sin(PI*lift)*13+78*rest
  const rewind = ease(winding,.03,.35)
  const tape = held ? mix(held.tape,0,rewind) : (1-reel)*ease(at,tall?2.54:1.76,tall?.58:.63)
  const base = held ? mix(held.length,11,rewind) :
    11 + (209+rise)*tape - 9*pulse(p,now,2.39,2.54,.12,.17)
  // Keep old drawings fading across another tap instead of freezing a
  // partially erased sheet. The newest design waits for the tape to return.
  const fade = before ? 1-ease(winding,0,.15) : 0
  const check = before ? before.check*fade : ease(now,2.4,.28)
  const pose = fn => fade ? mix(fn(now,tall),before.pose(fn),fade) : fn(now,tall)
  // Leave the launch to the little boat and the two pairs of eyes.
  const quiet=pose((at,sail)=>sail ? beat(at,6.45,8.87,.17,.27) : 0)
  const crew = lesson(s,fn=>pose(fn)*(1-quiet))
  crew.launch=fn=>crew.k*pose((at,sail)=>sail ? fn(at) : 0)
  // Only the tug survey keeps the hook in the water.
  const pull = before ? before.pull*fade : tall ? 0 : crew.free * (1-ease(s.leave||0,.25,.49)) *
    (beat(u,9.12,9.87,.42,.3) + .61*beat(u,20.47,20.89,.25,.25))
  const length = before ? base : base - 57*pull
  const launch = berth(s,build,now)
  return { now, build, launch, lift, tx, ty, dx, tape, length, tall, rise, before, check, fade, pose, crew, pull, reel, rest, hot:!s.still && s.hot === 'measure' }
}

export function blueprint(p,q,detached=false) {
  const { now, tall } = q
  if(q.fade) p.fade(q.fade, () => blueprint(p,q.before))
  if(now<1.46)return
  if(now>=4) {
    p.layer(tall?'improve:sail':'improve:tugPlan', () => {
      arch(p,q)
      if(!tall){
        vessel(p,false,1)
        guides(p,q)
      }
    }, [546,361,316,376],1.24)
    if(tall)guides(p,q)
    if(tall&&!detached)afloat(p,q.launch)
  } else {
    arch(p,q)
    if(!detached)vessel(p,tall,p.ease(now,1.56,.54))
    guides(p,q)
  }
}

function tapeMeasure(p, q) {
  const { C, line, shape, oval, group } = p
  const { tx,ty, length, tape } = q
  const impact = q.free ? 0 : Math.max(q.pose(at => pulse(p,at,2.24,2.45,.16,.28)),
    q.tall ? 0 : q.crew.free*(beat(q.crew.u,10.06,10.27)+.6*beat(q.crew.u,21.04,21.21)))
  const handX = tx-16, handY = ty-14
  if(!q.free)line('M'+(529+q.dx)+' 639 Q'+(599+q.dx-88*q.lift)+' '+(666-q.lift*89)+' '+handX+' '+handY,4.36)
  group(tx,ty,0,1, () => {
    // Drop the hooked end past the ticks, without stretching the units.
    shape([8,-4,30,-4,30,length,8,length,8,-4],C.gold,3.45)
    for(let i=0; i*10+4<length; i++) {
      const v = length-6-i*10
      line([10,v, i%5===0 ? 24 : i%2 ? 15 : 19,v],i%5===0 ? 3.2 : 2.4)
    }
    shape([7,length-3,31,length-3,31,length+4,4,length+4,4,length-1,7,length-3],C.stone,2.84)
    shape('M-25 -3 Q-31 -37 1 -42 Q21 -43 26 -20 L30 1 -20 2Z','#d79418',3.3)
    const drum = 'M-25 1 Q-33 -34 -3 -38 Q21 -39 20 -11 L20 2Z'
    shape(drum,C.gold,3.67)
    oval(-3,-17,10.4,10.7,q.hot?C.white:C.sun,3.32)
    line('M-16 -27 Q-13 -32 -6 -32',2.52,C.cream)
    p.group(-3,-17, tape*PI*3.1-PI*q.pull,1, () => line([-4,1,4,0],2.92))
    p.dot(24,-6,2.15)
    p.fade(tape*ease(ty+length,695,23), () => {
      line([1,length+6,10,length+9,27,length+8,46,length+5],3.7,C.white)
      line([13,length+15,24,length+16,29,length+14],1.8,C.white)
    })
    for (const dir of [-1,1]) {
      p.group(19+16*dir,length-9,dir*1.22,1, () => rays(p,0,0,0,impact*.84))
    }
  })
  if(!q.free)grip(p,handX-3,handY,.18,.96)
}

export function draw(p,s) {
  if(s.still)s={...s,t:still,since:Infinity}
  const q = action(p,s)
  yard(p,s)
  skyline(p,s)
  crossing(p,s)
  yardLife(p,s)
  foreland(p)
  blueprint(p,q)
  surveyor(p,s,q)
  readers(p,s,q)
  tapeMeasure(p,q)
}

export {action, tapeMeasure}
