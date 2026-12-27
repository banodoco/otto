import { vessel } from './improve-plan.js'
import { nib } from './world-pen.js'
import { drift, gust } from './world-weather.js'
import { ease } from '../paths.js'

const { sin, PI } = Math
const berth = 566

// Each piece comes off the chalk pattern. The rail drops on from the
// opposite end to the plank and the mast steps through the finished deck.
function timbers(p, b) {
  const { C, shape, line, ease, group, dot } = p
  const keel=ease(b,0,.15), plank=ease(b,.065,.154), rail=ease(b,.148,.142)
  const deck=ease(b,.117,.127)
  group(-10*(1-keel),0,.15*(1-keel),keel,()=>{
    shape('M-51 -19 Q-32 -8 48 -19 Q44 -6 33 0 L-30 1 Q-43 -3 -51 -19Z','#b9341a',3.3)
  })
  if(plank)group(-51*(1-plank),-27*(1-plank),-.28*(1-plank),plank+.075*sin(PI*plank),()=>{
    shape('M-56 -37 Q6 -27 59 -43 Q55 -12 34 -3 Q-3 1 -33 -4 Q-51 -9 -56 -37Z',C.gold,3.54)
    const side='M-53 -33 L-4 -28 -8 -2 Q-50 -1 -53 -33Z'
    p.hatch(side,3.58,-.92,1.3,'#7f390569')
    line('M-4 -29 L-8 -2',1.8)
    line('M-50 -29 Q-25 -24 -10 -25 M35 -30 L53 -35',1.8,'#fff6b8')
    for(const x of [-35,-22]) {
      dot(x,-16,3.5)
      dot(x-.68,-17,1.39,C.cream)
    }
  })
  if(deck)group(6*(1-deck),-30*(1-deck)-4,.22*(1-deck),deck,()=>{
    shape('M-57 -38 Q-30 -48 60 -45 L50 -32 -27 -28Z','#dc802a',2.93)
    line('M-49 -38 Q-17 -44 43 -43',2.1,C.sun)
    line('M-26 -40 L-19 -32 M17 -42 L25 -32',1.34,'#6d3423')
    p.oval(0,-37,10,3.6,C.cream,2.4)
  })
  if(rail)group(52*(1-rail),-45*(1-rail)-4,.22*(1-rail),rail+.06*sin(PI*rail),()=>{
    shape('M-60 -40 Q6 -25 62 -46 L59 -36 Q6 -14 -57 -31Z',C.red,3.28)
    line('M-55 -37 Q-26 -30 -4 -31 M34 -35 L57 -42',1.84,'#ffb991')
    for(const [x,y,at] of [[51,-38,.222],[-9,-29,.245],[-50,-34,.267]])dot(x,y,1.69*ease(b,at,.03))
  })
}

function step(p,b) {
  const { C, line, dot, ease }=p
  const lift=ease(b,.247,.291)
  if(!lift)return
  const y=-41-191*lift
  line([-.5,-41,0,y],7.85)
  line([0,-41,0,y],3.14,'#f8c770')
  line([-.4,-42,-.4,y],1.28,C.cream)
  const cap=ease(b,.247,.038)
  dot(0,y,5.02*cap)
  dot(0,y-.48,2.86*cap,C.gold)
  dot(-.8,y-1.6,1.17*cap,C.white)
}

// A ripple leaves the luff, deepens in the fold and snaps out of the
// free corner. The two edges of the pennant travel a little out of phase.
function pennant(p,t,b,wind,{slack=0,snap=0}) {
  const unfurl=p.ease(b,.571,.213)
  if(!unfurl)return
  const {C,shape}=p
  const kick=sin(PI*p.ease(b,.718,.19))
  const phase=5.28*drift(t,berth)+.64*sin(2.42*t)+2*unfurl
  const a=sin(phase)*(2.68+wind)+slack*4-4*snap
  const c=sin(phase-1.86)*(4.18+wind*1.6)+slack*8-6*snap
  const x=35+3.45*wind+2.32*sin(phase-2.97)+6*kick+7*snap-10*slack
  const y=10+sin(phase-3.74)*5.17+2.11*sin(t*4.12)-wind*5.8-8*kick+17*slack-16*snap
  const fold=2*sin(phase-3)
  p.group(2,-231,.84*(1-unfurl),unfurl,()=>{
    shape(`M0 0 C8 ${a-3} 12 ${c-1} 18 ${c+2} C24 ${c+5} ${x-6} ${y+fold} ${x} ${y}
      C${x-6} ${y+5+fold} 25 ${c+16} 18 ${c+15} C12 ${c+14} 7 ${a+15} 0 20Z`,C.red,2.87)
    nib(p,`M4 3 Q9 ${a-.4} 14 ${c+4.5}`,1.72,'#ffb498')
    nib(p,`M16 ${c+11} Q20 ${c+14} 24 ${c+11}`,1.64,'#aa3616')
  })
}

// Keep the pencil marks registered to the canvas as the edge bows out.
// Only the boundary moves. The two sheets of hatching can be reused.
function shadow(p,d,right,billow) {
  const cloth=billow?'M-6 -151 L78 -151 78 10 -6 10Z':'M4 -151 L68 -151 68 10 4 10Z'
  p.clip(new Path2D(d),()=>{
    p.shape(cloth,right?'#7db1ff52':'#c7945582',0,1,0)
    if(right)p.hatch(cloth,4.93,-.84,1.05,'#30569194')
    else p.hatch(cloth,4.55,.86,1.06,'#68381e7c')
  })
}

// The two sails go up one after the other. The foot stays tied down.
// The clew lifts, the leech rounds out and only then does the cloth fill.
function canvas(p,t,b,wind,right,{slack=0,fill:billow=0}) {
  const { C,shape,line,ease }=p
  const hoist=right?ease(b,.43,.27):ease(b,.55,.25)
  if(!hoist)return
  const full=right?ease(b,.609,.243):ease(b,.743,.175)
  const snap=sin(PI*ease(b,right?.732:.791,.195))
  const wave=sin(t*2.7+(right?.04:1.04))+.45*sin(t*4.1-1.25)
  const push=full*(wind+.24*wave)+snap
  const h=hoist*(right?147:124)
  const x=p.mix(6,right?54:47,ease(hoist,0,.068))+full*2+push*3-12*slack+(right?6:-4)*billow
  const y=(right?-3:-1.8)-push*4-full*wave*1.46+4*slack-9*billow
  // The windward sheet tightens first. A deep arc in the leeward
  // sail carries the blue seam out with it, then spills the air.
  const bend=right?23+21*full+push*11-21*slack+34*billow:24-8*full-push*4-12*billow
  const fill=right?C.white:'#fff6e2'
  const luff=right?6:7
  p.group(0,right?-59:-56,0,1,()=>{
    if(!right)p.ctx.scale(-1,1)
    const base=right?14:15
    p.fade(ease(hoist,.035,.068),()=>{
      nib(p,[x-2,y,base+32,base+1],2.08)
      nib(p,[0,2,x+1,y+1],4.7)
      nib(p,[1,2,x,y+1],1.5,'#dc9d47')
    })
    nib(p,[1,1-h,luff,1-h],2.44)
    const sail=`M${luff} ${-h} Q${bend} ${-.64*h} ${x} ${y}
      Q${x*.62} ${6+full*2+y} ${luff+1} 0Z`
    shape(sail,fill,0)
    if(h>12)p.clip(sail,()=>{
      const inset=x-12, seam=-h*.657
      if(right) {
        const edge=`M11 ${seam} Q${bend*.81} ${seam*.53} ${inset} ${y-7} Q26 ${y-4} 8 -8`
        const shade=edge+` L7 6 ${x+5} 3 ${x+2} ${-h} 6 ${-h} Q31 ${seam} 11 ${seam}Z`
        shadow(p,shade,true,billow)
        p.ctx.setLineDash([4.3,1.91])
        nib(p,edge,1.89,'#315888')
        p.ctx.setLineDash([])
        nib(p,`M8 ${seam-7} Q19 ${seam-4} 33 ${seam-12} M11 ${-h*.34} Q28 ${-h*.29} 49 ${-h*.37}`,1.17,'#17325157')
      } else {
        const fold=`M4 ${-h} L10 ${-h} Q8 ${-.35*h} 20 -8 Q31 -5 ${x} ${y-9} L${x} 3 6 6Z`
        shadow(p,fold,false)
        nib(p,`M11 ${-h*.29} Q28 ${-.26*h} 40 ${-h*.35} M10 ${-h*.56} L25 ${-h*.59}`,1.37,'#57321482')
      }
      if(hoist<1) {
        const slack=1-hoist
        line(`M3 -2 Q21 ${-20*slack} 37 -1 M16 -1 Q36 ${-13*slack} 55 -4`,2*slack,'#735e47')
      }
    })
    line(sail,3.25)
    p.dot(x-3,y-1.9,1.66)
    p.dot(luff+3,-2.14,1.58)
  })
}

// A return through the bridge can begin halfway through an idle glance.
export function skiffLook(t,{dx,dy,breeze=0,still}) {
  if(still)return [.65,-.34]
  const glance=ease(t%8.91,3.01,.24)-ease(t%8.91,4.52,.23)
  return [dx??.62-1.44*glance,dy??-.16-.39*glance-.52*breeze]
}

function face(p,t,b,opts) {
  const {blink,breeze=0,still,attend=0,follow=0,squeeze=0,joy=0}=opts
  const { ease,mix }=p
  const awake=ease(b,.754,.079)
  const forward=ease(b,.865,.09)
  const [lookX,lookY]=skiffLook(t,opts)
  const shut=still?0:blink??ease(t%4.73,2.8,.064)-ease(t%4.73,2.87,.097)
  const u=mix(mix(.15,lookX,forward),-.99+.72*follow,attend)
  const v=mix(mix(-.96,lookY,forward),-.32-.68*follow,attend)
  const glanceBack=attend*(1-follow)
  p.eyes(15+1.91*u-6*glanceBack,-18.68+v*.78,8.2+.63*attend,u,v,
    1-awake*(1-mix(shut,squeeze,attend)),0,-.061)
  const grin=still?0:Math.max(breeze,joy)
  const smile=ease(b,.822,.094)
  p.line(`M${11-6*glanceBack} -8 Q${16-6*glanceBack} ${-3+grin} ${22-6*glanceBack} -9`,2.1,p.C.ink,smile)
  if(grin>0)p.oval(16-6*glanceBack,-6.72,4.14*grin*smile,2.05*grin*smile,p.C.ink,0)
}

export function skiff(p,t,build,opts={}) {
  const {ease}=p
  const pattern=()=>p.group(-718,-710,0,1,()=>vessel(p,true,1))
  if(build<=0)return pattern()
  if(opts.still)t=1.1
  const wind=opts.still?.35:.14+.58*gust(t,berth)+.86*(opts.breeze||0)
  if(build<.79) {
    const deck=4-46*ease(build,.14,.15)
    p.clip([-64,-239,64,-239,64,deck,-64,deck],()=>{
      p.fade(1-.48*ease(build,.249,.23)-.52*ease(build,.555,.235),pattern)
    })
  }
  if(build<.3)timbers(p,build)
  else p.layer('skiff:hull',()=>timbers(p,1),[-64,-53,130,58],1.65)
  step(p,build)
  canvas(p,t,build,wind,true,opts)
  canvas(p,t,build,wind,false,opts)
  pennant(p,t,build,wind,opts)
  if(build>.7)p.fade(ease(build,.7,.038),()=>face(p,t,build,opts))
}

export function skiffWake(p,t,build,opts={}) {
  const underway=p.ease(build,.118,.181)
  if(!underway)return
  const {C,line}=p
  if(opts.still)t=1.1
  const run=p.ease(build,.78,.22)
  const rush=opts.spray||0
  const spray=opts.still?0:.28*gust(t-.2,berth)+(opts.breeze||0)+1.62*rush
  const splash=(run===1?0:sin(PI*run))+spray
  const crest='M-47 -5 Q-42 -8 -38 -3 Q-35 0 -29 -2 Q-24 -5 -17 -1 Q-11 2 -7 0 Q-1 -3 6 1 Q15 6 22 1 Q29 -4 36 -2 Q41 -1 46 -7 Q50 -12 57 -9'
  if(rush)p.group(-37,-6,-opts.roll,rush,()=>{
    nib(p,'M4 3 Q-7 1 -11 -4 Q-21 -4 -21 -11 Q-32 -11 -33 -21 Q-24 -16 -18 -18 Q-8 -16 -7 -10 Q-2 -13 4 -8',1.73,'#254980',C.white)
    nib(p,'M-6 7 Q-26 4 -36 -6 M-31 -26 Q-37 -29 -38 -34',3.44,C.white)
    p.dot(-29,-30,2.67,C.white)
  })
  p.group(0,.71+run*sin(t*3.71)*1.31,0,underway,()=>{
    nib(p,crest,7.11,'#1c478f')
    line(crest,4.94,C.white)
  })
  if(!run)return
  p.group(-9+6*sin(t*2.19),8+1.56*sin(t*3.1),0,run,()=>{
    line('M-36 -1 Q-29 -4 -23 0 M-16 0 Q-7 -4 2 0 Q9 4 22 0',2.13,C.white)
  })
  for(let i=0;i<3;i++) {
    const phase=t*1.07+i/3
    const u=phase-Math.floor(phase)
    const k=sin(u*PI)*run
    p.group(-38-u*13,-2-u*9,-.26,.78*k,()=>line('M-10 -2 Q-5 -6 2 -1',3.8,C.white))
    const height=7+13*splash
    const r=i===2?2.45*splash:2.21+splash
    p.dot(50+u*(12+4*splash),-9+u*5-k*height,r*k,C.white)
  }
}
