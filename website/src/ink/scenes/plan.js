import {ease,mix,clamp} from '../paths.js'
import { valley } from './plan-valley.js'
import { builder, traveler, accent, observers, proposal } from './plan-crew.js'
import { beat, coffee, cues, retake } from './plan-beats.js'

export { interrupt } from './plan-beats.js'
export const still = 2.74
export const cursor = { tape: 'Pluck the measuring tape' }
export const favorite = 'gold'
const { abs, sin, cos, exp, max, min, hypot, PI } = Math

export function actor(x,y,s) {
  const { t }=s
  if(s.still || t<.82) return ''
  const pad=s.small?19:7
  const inBox=(l,r,top,bottom)=>x>=l-pad && x<=r+pad && y>=top-pad && y<=bottom+pad
  if(!s.board?.blue && (inBox(184,296,119,259) || inBox(131,298,231,304) ||
      t>.88 && inBox(272,330,215,269))) return 'blue'
  if(!s.board?.walker) {
    const head=t<1.53?725:789
    if(hypot(x-head,y-211)<33+pad || inBox(693,784,235,298)) return 'walker'
    if(inBox(849,941,150,221)) return 'flag'
  }
  if(!s.board?.gold && t>.96) {
    const mug=coffee(s)
    if(!s.board?.cup && inBox(mug.x-30,mug.x+19,mug.y-21,mug.y+18)) return 'cup'
    if(inBox(152,281,487,620)||inBox(255,323,556,619)) return 'gold'
  }
  if(!s.board?.gold && t>2.42 && (inBox(582,779,484,568) || inBox(609,725,553,657))) return 'red'
  if(inBox(423,545,476,520)||inBox(451,515,427,483)||inBox(480,547,394,435)) return 'tug'
  return ''
}

function flick(p,age) {
  if (age<0 || age>1.5) return 0
  if (age<.18) return p.ease(age,0,.18)
  const t = age-.18
  return exp(-4.3*t)*cos(32*t)
}

export function movement(p,s) {
  const { t,ambient=t } = s
  const { mix, ease } = p
  const c=cues(s)
  const { pay,slack,heave,rebound }=retake(c)
  const stillHit = s.still && s.action==='tape' && s.since>=4.7
  const hit = stillHit ? (s.count%2 ? .18 : Infinity) : s.action==='tape' ? min(s.since,max(0,t-1.72)) : Infinity
  const prev = s.prev?.action==='tape' && !stillHit ? hit+s.prev.since : Infinity
  const tight=1-(s.unpluck||0)
  const pluck = tight*(flick(p,hit)+flick(p,prev)*(1-ease(hit,0,.13)))
  const shake = tight*(ease(hit,.07,.15)-ease(hit,.26,.56))
  const launch = ease(t,.94,.46)
  const wind = ease(t,.77,.15)-ease(t,.93,.12)
  const throwOut = ease(t,.93,.15)-ease(t,1.08,.32)
  const caught = ease(t,1.34,.07)
  const pull = ease(t,1.39,.31)
  const strain = ease(t,1.56,.14)-ease(t,1.71,.32)+.86*shake
  const glance = max(c.k*beat(t%7.25,4.23,.23,5.29,.21),tight*beat(hit,0,.12,.88,.27),slack)
  const reelX = 300 + 29*throwOut-19*wind+6*strain+13*pay-6*heave
  const reelY = 244 - 6*throwOut+9*wind+3*pluck+.9*sin(ambient*2.35)+9*pay-4*heave
  const tipX = mix(reelX+27,673,launch)+62*pull+6*strain-13*slack+11*heave
  const tipY = mix(reelY,228,launch)-50*sin(launch*PI)+17*pull+2*pluck+1.5*sin(ambient*2.15)*pull+5*slack-5*heave
  const ring = t<1.67?0:14*sin((t-1.67)*25)*exp(-6.3*(t-1.67))
  const sag = 42*launch*(1-pull)+2*pull+ring + 60*pluck + 28*slack*(1-shake)-rebound
  return { launch, throwOut, wind, strain, shake, pull, glance, reelX, reelY, tipX, tipY,
    caught, sag, hit, c, pay, slack, heave, rebound }
}

export function pick(x,y,s) {
  if (s.t < 1.62 || x<259 || x>760) return ''
  const {reelX,reelY,tipX,tipY,sag}=movement({ease,mix},s)
  const q=clamp((x-reelX-16)/(tipX-reelX-16))
  const at=mix(reelY,tipY,q)+4*q*(1-q)*sag
  return min(abs(y-246),abs(y-at)) < (s.small ? 58 : 40) ? 'tape' : ''
}

export function spot(key,s) {
  if(key==='hello')return [224,551,168,188]
  const {reelX,reelY,tipX,tipY,sag}=movement({ease,mix},s)
  return [(reelX+tipX)/2,(reelY+tipY+sag)/2,tipX-reelX+86,74+abs(sag)]
}

// A strip paid out from the left with its zero at the hook. Integrate along
// the curve so each tick follows the length and local direction of the tape.
export function tape(p,s,a) {
  const { C,line,shape,group } = p
  const { reelX, reelY, tipX, tipY, sag, hit, shake } = a
  if (tipX - reelX < 32) return
  const start = reelX + 16
  const width = tipX-start
  const point = q => {
    const center = 4*q*(1-q)
    const x = start + q*width
    const y = p.mix(reelY,tipY,q)+sag*center
    return [x,y]
  }
  const upper = [], lower = [], marks = []
  const thick = !s.still && s.hot==='tape'?12:10.4
  let next = 7
  let prev = point(1), travel = 0
  for (let i=0;i<=36;i++) {
    const pos = point(1-i/36)
    const [x,y] = pos
    travel += hypot(x-prev[0],y-prev[1])
    while (travel>=next) {
      const dx=prev[0]-x, dy=prev[1]-y
      const u=(travel-next)/hypot(dx,dy)
      marks.push([x+u*dx,y+u*dy,Math.atan2(dy,dx)])
      next += 13
    }
    upper.push(x,y-thick)
    lower.unshift(x,y+thick)
    prev=pos
  }
  const band = [...upper,...lower,upper[0],upper[1]]
  shape(band,C.gold,3.8)
  line(lower.map((n,i)=>i%2?n-3.8:n),2.6,'#ffe978bd')
  for (const [j,[x,y,theta]] of marks.entries()) group(x,y,theta,1, () => {
    const mark = j%5===0?12.4:j%2===0?8.7:5.7
    line([0,-thick+1,0,-thick+mark],2.42)
  })
  shape([tipX-4,tipY-11,tipX+2,tipY-11,tipX+3,tipY+15,tipX-4,tipY+15,tipX-4,tipY-11],'#c9b89d',2.93)
  if (hit<.92) {
    const q = (1-(s.unpluck||0))*(p.ease(hit,.18,.12)-p.ease(hit,.52,.33))
    const [x,y]=point(.53)
    accent(p,x-19,y+26,PI+.44,q)
    accent(p,x+35,y+24,PI-.68,q*.86)
  }
  accent(p,tipX-28,tipY-24,-.69,shake*.9)
}

// Carry the direction of the easel drawing through the fold. Each dash
// disappears as the brass end of the ruler passes it.
export function sketch(p,t,tip) {
  if (t>1.54) return
  const turn = p.ease(t,0,.81)
  const y = p.mix(308,237,turn)
  for (let i=0;i<11;i++) {
    const x = p.mix(344+35*i,354+27*i,turn)
    const opacity = 1-p.ease(tip,x-46,23)
    const baseline = y-3*sin(i*.29)
    p.fade(opacity, () => {
      p.line([x,baseline,x+12+sin(i),baseline+cos(i)*.5],4.6-.99*turn)
    })
  }
  const x = p.mix(741,654,turn)
  p.fade(1-p.ease(tip,x-57,26), () => {
    p.line([x-17,y,x,y,x-17,y-11,x,y,x-17,y+11],4.8-.9*turn)
  })
}

export function annotation(p,s,part='both') {
  const { t } = s, { C, line, write, group, ramp } = p
  if(part!=='gap') group(70,684,-.054,1, () => {
    const q = ramp(t,.63,.54)
    write('plan.md',0,0,32,q)
    write('plan.md',.92,.1,32,q)
    line('M-8 19 Q81 11 162 17',4,C.ink,ramp(t,1.15,.22))
  })
  if(part==='label'||s.still) return
  p.fade(1-p.ease(s.labelTime??t,3.54,.42),()=>{
    group(465,86,-.106,1, () => {
      write('gap.',0,0,36,ramp(t,1.18,.43))
    })
    line('M518 106 Q502 149 507 197 M496 180 L507 198 L519 178',4.2,C.ink,ramp(t,1.56,.34))
  })
}

export function draw(p,s) {
  if(s.still)s={...s,t:still,hot:'',pointer:null}
  const a = movement(p,s)
  valley(p,s,(left,right) => {
    sketch(p,s.t,a.tipX*p.ease(s.t,.88,.14))
    tape(p,s,a)
    if(!s.board?.blue)p.group(0,left,0,1, () => builder(p,s,a))
    if(!s.board?.walker)p.group(0,right,0,1, () => traveler(p,s,a))
    annotation(p,s)
    // Print the little T as it slips under the roll, even while the
    // observer who will sit alongside it is still running into position.
    if(s.board?.gold)proposal(p,s,a,'sketch')
    else observers(p,s,{...a,noCup:s.board?.cup})
  })
}
