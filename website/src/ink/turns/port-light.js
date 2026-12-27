import { ease, mix } from '../paths.js'
import { buildersYard, stackSteam } from '../scenes/improve-works.js'
import { perspective, unfold } from '../scenes/world-lens.js'
import { foot, grove, pier } from '../scenes/world-pen.js'
import { districts, seed } from './port-growth.js'

function lantern(p) {
  const {C,oval,line,shape}=p
  oval(89,166,23,5,C.cream,1.54)
  shape('M72 166 L73 145 Q89 140 105 145 L106 166 Q88 173 72 166Z',C.gold,1.87)
  oval(89,155,8,7.7,C.sun,1)
  oval(89,155,4.62,5.1,C.white,0)
  for(const a of [-1,1]) {
    const x=89+11*a
    line([x,146,x,166],1.58)
    line([x+7*a,147,x+7*a,166],1.18)
  }
  shape('M70 144 Q86 116 108 144 Q91 148 70 144Z',C.red,1.48)
  line('M79 138 Q82 135 88 135',1.72,C.white)
  line([89,131,89,126],1.49)
  p.dot(89,125,2.77)
}

function tower(p) {
  p.layer('world:light',()=>{
    foot(p,90,281,34)
    stack(p,1,1)
    grove(p,[[85,310,40],[56,322,-16]])
  },[25,115,126,227],1.23)
}

// The quay reaches out to meet the light. The gap closes with zero
// relative velocity, leaving the foot locked to the original dock.
function berth(q) {
  const fall=q*(.74+.26*q)
  const gap=(1-q)**2
  const near=1-ease(q,0,.48)
  return {x:323-234*q-295*gap-68*near,y:360-79*fall+202*gap-106*near,
    w:q+(.93-.04*near)*(1-q),h:fall+(1.12-.3*near)*(1-q)}
}

// One stone ledge carries the striped shaft. Its right-hand return
// goes under the growing harbor, then the ledge tucks under the pier.
export function ledge(p,q,u) {
  const step=ease(u,.33,.15)*(1-ease(q,.61,.29))
  if(!step)return
  const {x,y,w,h}=berth(q)
  p.group(x,y,0,step,()=>{
    p.ctx.scale(w,h)
    p.layer('port:ledge',()=>{
      pier(p,[-58,12,-32,37,8,42,49,26,91,16,136,-21],
        [143,-48,118,-66,82,-65,31,-39,-12,-35,-50,-15],18)
    },[-65,-81,220,149],1.35)
  })
}

function place(p,x,y,w,h,draw) {
  p.group(x,y,0,1,()=>{
    p.ctx.scale(w,h)
    p.ctx.translate(-89,-281)
    draw()
  })
}

// Switch drawing order in open air. A very early return can have a
// shorter camera move, so wait for the stone to clear the front bank.
const handoff=.548
export function atLight(p,q,draw) {
  if(q===1)return draw()
  const {x,y,w,h}=berth(q)
  place(p,x,y,w,h,draw)
}
export function harborLight(p,q,u) {
  if(u>=handoff)atLight(p,q,()=>tower(p))
}

// Pull two more bands out of the brickwork. The iron smoke lip flares
// into the gallery, then the lantern rises through it like a telescope.
function stack(p,r,cap) {
  const {C,shape,oval,hatch,clip}=p
  const w=(a,b)=>mix(a,b,r)
  const tint=r===1?C.red:'#'+[w(239,255),w(99,73),w(74,43)].map(v=>Math.round(v).toString(16)).join('')
  // Keep the pen in the coordinates of the original drawing at either
  // end. In between, the collar opens before the foot swings square.
  const x=w(138.5,89),lip=w(39,170),base=w(114,281)
  const side=w(2/3,1),rise=w(75/111,1)
  p.group(89,281,0,1,()=>{
    p.ctx.scale(1/side,1/rise)
    p.ctx.translate(-x,-base)
    const edge=(extra=0)=>{
      const l=w(122,65)-extra
      return 'M'+l+' '+base+' L'+(w(127,75)-extra)+' '+lip+' '+(w(150,103)+extra)+' '+lip+' '+(w(155,114)+extra)+' '+w(108,281)+' Q'+w(146,92)+' '+w(115,292)+' '+l+' '+base+'Z'
    }
    const wall=edge()
    shape(wall,C.cream,w(2.7,1.83))
    const turn=ease(r,0,.26)
    clip(turn===1?wall:edge((1-turn)*3),()=>{
      const band=(l,t,c,b,d,e,m,f,y)=>{
        const top=w(t,y),bottom=w(t+16,y+17)
        if(top>base)return ''
        return 'M'+w(l,65)+' '+top+' Q'+w(c,89)+' '+w(b,y+6)+' '+w(d,115)+' '+top+' L'+w(e,115)+' '+bottom+' Q'+w(m,90)+' '+w(t+20,y+23)+' '+w(f,65)+' '+bottom+'Z'
      }
      const a=band(126,45,136,50,151,151,140,125,168)
      const b=band(124,77,137,81,153,154,136,123,200)
      const width=w(1.97,1.08)
      if(r===1){
        shape(a,tint,width)
        shape(b,tint,width)
      } else shape(a+' '+b,tint,width)
      for(const y of [234,268]){
        const top=w(y-115,y)
        if(top<=base)shape('M'+w(122,65)+' '+top+' q24 6 50 0 l0 17 q-25 6 -50 0Z',tint,width)
      }
      hatch([w(127,62),w(44,169),w(134,83),w(45,169),w(131,76),w(111,290),w(122,64),w(112,291)],r<.4?3.04:2.42,-.85,.94)
      p.line([w(147,99),w(47,178),w(152,108),w(104,276)],1.21,'#fffed9ac',r)
    })
    oval(x,lip,w(11.75,23),w(3.55,5),C.stone,w(2.49,1.53))
  })
  if(cap===1)return lantern(p)
  if(cap>0)p.group(89,170,0,1,()=>{
    p.ctx.scale(1,cap)
    p.ctx.translate(-89,-170)
    lantern(p)
  })
}

export function yardLight(p,u,t,lens) {
  if(u>=handoff)return
  if(u<=.045) {
    p.layer('improve:brick',()=>buildersYard(p),[19,26,203,191])
    return stackSteam(p,t)
  }
  const q=districts(unfold(lens.time)).docks
  const pull=ease(u,.045,.371)
  const fold=ease(u,.12,.215)
  const release=ease(u,.287,.23)
  const [a,b]=perspective(lens.time)
  const dock=berth(q)
  const x=mix(138.5+53*pull,lens.X(500+a*(dock.x-500)),release)
  const y=mix(114+101*pull,lens.Y(512+b*(dock.y-512)),release)
  const w=mix(2/3+.09*pull,a*lens.k*dock.w,release)
  const h=mix(75/111,b*lens.k*dock.h,release)
  if(fold<1)p.group(x,y,0,1,()=>{
    p.ctx.transform(1-.91*fold,0,.24*fold*(1-fold),1-fold,0,0)
    p.ctx.translate(-138.5,-114)
    p.layer('port:office',()=>buildersYard(p,false),[19,76,203,141])
  })
  const r=ease(u,.071,.236)
  const cap=ease(u,.185,.17)
  place(p,x,y,w,h,()=>{
    if(u>=.496)return tower(p)
    seed(p,90,281,ease(u,.22,.11),()=>foot(p,90,281,34))
    stack(p,r,cap)
    seed(p,88,281,ease(u,.315,.163),()=>p.layer('port:oak',()=>grove(p,[[85,310,40]]),[47,259,76,63],1.23),.12)
    seed(p,74,291,ease(u,.391,.105),()=>p.layer('port:bush',()=>grove(p,[[56,322,-16]]),[34,298,45,34],1.23))
  })
  if(u<.19)p.group(x,y-111*h,0,1,()=>{
    p.ctx.translate(-138.5,-39)
    stackSteam(p,t,1-ease(u,.045,.145))
  })
}
