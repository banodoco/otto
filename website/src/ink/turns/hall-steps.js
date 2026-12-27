// A step is measured between the two soles, independently of the scene
// clock. Sample the floor at each landing. The toe stays nailed to that
// exact mark while the body rolls over it and the other knee comes up.
import { ease, mix, clamp, ramp } from '../paths.js'
import { approach, corner } from './hall-actors.js'

const { PI, sin, cos, abs, min, max, floor } = Math

// Start, stop, steps, lower edge, lead foot, direction, clearance, bank.
// The square minces to save the coffee, the apprentice scampers through,
// blue takes a single startled two-step and the T leaps the second row.
const gait = {
  gold:       [.026,.58,5,2, 1, 1,24,.054],
  apprentice: [.075,.65,6,6,-1, 1,27,.082],
  blue:       [.151,.46,2,4, 1, 1,21,.092],
  builder:    [.099,.54,4,2,-1,-1,27,.083],
  courier:    [.071,.52,4,4, 1,-1,29,.081],
  red:        [.017,.71,6,4,-1, 1,29,.105],
}

function hip(d,edge,sign) {
  const [rx,ry] = corner(d,edge), [lx,ly] = corner(d,edge+1)
  const t = .5+sign*min(.255,22/(rx-lx))
  const dx = (mix(lx,rx,t)-d.tx)*d.k/d.unit
  const dy = (mix(ly,ry,t)-d.ty)*d.k/d.unit
  return [d.x+dx*cos(d.a)-dy*sin(d.a),d.y+dx*sin(d.a)+dy*cos(d.a)]
}

export function scurry(who,f,u) {
  const d = approach(who,f,u)
  const [first,end,steps,edge,lead,way,height,lean] = gait[who]
  const start = who===f.thrower ? .151 : f.blocks[who].steps ? max(first,.095) : first
  const count = ramp(u,start,end-start)*steps
  const gate = ease(count,0,.62)-ease(count,steps-.71,.71)
  const clear = f.pose.u<.04 && who!=='red' ? ease(u,.118,.074) : 1
  const run = gate*clear*(1-ease(abs(d.a),.59,.48))
  d.run = run
  d.rock = 0
  d.press = 0
  if (run<=0)return d
  const sideways = d.tx-f.blocks[who][0]
  const heading = who==='red' ? 1-2*ease(u,.268,.108) :
    abs(sideways)>60 ? Math.sign(sideways) : way
  const sweep = sin(PI*count)
  const flank = cos(PI*count)
  const flight = who==='red' ? d.push*(ease(u,.22,.096)-ease(u,.51,.1)) : 0
  const stride = run*(1-flight)
  const lift = run*height*(.73+.41*sweep*sweep)
  const rock = lean*(stride*flank*lead + .54*run*heading)
  const angle = d.a+rock
  const top = who==='red' ? (150*abs(sin(angle))+50*cos(angle)+16)*d.k + 17 :
    who==='gold'||who==='builder' ? (100*abs(sin(angle))+100*cos(angle)+17)*d.k+12 : 0
  d.x -= stride*3.4*sweep*flank*heading
  d.y -= lift*(1-.66*flight)
  d.y += max(0,top-d.y)*ease(u,0,.068)
  d.a += rock
  d.rock = stride*sweep*lead
  d.press = stride*(flank*flank-.41)*.048
  d.feet = []
  for (const sign of [-1,1]) {
    const i = sign===lead ? 0 : 1
    const last = 2*floor((count-i)/2)+i
    const reach = ease(count,last+.32,1.36)
    const toe = sin(PI*reach)
    const mark = index => {
      const t = mix(start,end,clamp(index/steps))
      return hip(approach(who,f,t),edge,sign)
    }
    const before = mark(last), after = mark(last+2)
    const [x,y] = hip(d,edge,sign)
    const pinX = mix(before[0],after[0],reach)
    const pinY = mix(before[1],after[1],reach)
    // Keep a bent knee through the fastest parts of a turn. In the leap
    // both heels are pulled in, with the back foot trailing a little longer.
    const delta = max(-42,min(42,pinX-x))
    const dx = run*mix(delta,sign*23-12,flight)
    const drop = max(11,min(43,pinY-y+5))
    const dy = run*mix(max(10,drop-24*toe),19+5*sign,flight)
    const angle = heading*(.81*sin(PI*2*reach)-.43*toe) + flight*sign*.47
    d.feet.push({x,y,dx,dy,heading,angle,toe,ground:stride*(1-toe)})
  }
  return d
}

export function footsteps(p,d) {
  if(!d.feet)return
  const {C,line,shape,group} = p
  for(const {x,y,dx,dy,heading,angle,toe,ground} of d.feet) {
    const tx = x+dx, ty = y+dy
    const knee = heading*(6+9*toe)*d.run
    if(ground>.16) {
      group(tx,ty,0,ground,()=>{
        line('M-25 2 Q-6 1 17 2 M-9 5 L9 4',2.1,'#563823ab')
        if(ground>.82) line([-heading*19,-2,-heading*27,-8],2.65)
      })
    }
    line('M'+x+' '+(y-8)+' Q'+[x+dx*.5+knee,y+dy*.39,tx,ty-4*d.run].join(' '),4.3)
    group(tx,ty,angle,d.run,()=>{
      if(heading<0)p.ctx.scale(-1,1)
      shape('M-4 -1 Q-6 -11 0 -11 L5 -8 C14 -14 24 -7 17 -3 Q9 1 -4 -1 Z',C.ink,1.4)
      line('M6 -7 Q10 -9 14 -7',1.45,C.cream)
    })
  }
}

// The pass unfolds in reactions. The square checks the rim of the cup.
// The apprentice nods to the note taker, then ducks as the red cap dives.
export function glance(d,travel,letter) {
  const {who,x,y,u} = d
  const {red,gold,apprentice,blue} = travel
  const look = (tx,ty,at,until) => {
    const q = ease(u,at,.065)-ease(u,until,.079)
    return [mix(letter.focus[0],tx,q),mix(letter.focus[1],ty,q)]
  }
  switch(who) {
    case 'gold': return look(x+93,y+58,.172,.364)
    case 'builder': return look(gold.x,gold.y-25,.292,.414)
    case 'courier': return look(red.x,red.y,.196,.358)
    case 'blue': return look(apprentice.x,apprentice.y,.126,.26)
    case 'red': return look(letter.x,letter.y,.232,.451)
    case 'apprentice': return u<.295 ? letter.thrower===who?letter.focus:look(blue.x,blue.y,.04,.216) : look(red.x,red.y,.295,.539)
  }
}
