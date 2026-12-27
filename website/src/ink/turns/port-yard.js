import { ease, mix } from '../paths.js'
import { yard, water, ripples, bollard as iron } from '../scenes/improve-yard.js'
import { warehouse, crane, depot, flag, hoist, supplies, forklift, forkX } from '../scenes/improve-works.js'
import { yardLight } from './port-light.js'
import { grass } from '../scenes/improve-pen.js'
import { stoneEdges, foothills, promenade, smallStories } from '../scenes/world-crossing.js'
import { bollard, crate, pier, sides } from '../scenes/world-pen.js'
import { sea, glints } from '../scenes/world-water.js'
import { river, distant } from '../scenes/world.js'
import { unfold } from '../scenes/world-lens.js'
import { chick } from '../scenes/world-people.js'
import { seed, hinge, basin, poolRim } from './port-growth.js'

const {sin,PI}=Math

// Match every corner, including the little returns in the stone. The
// fixed course counts keep the individual blocks intact on the bends.
const quays=[
  {
    edge:[31,324,58,338,42,358,101,377,92,403,168,424,186,418,207,411,236,402,258,411,330,388,324,376,385,354,377,339,402,330,402,319,402,306,402,298],
    rim:[345,271,280,173,169,159,107,183,85,212,96,246,40,265,38,276,36,286,34,296,33,312,31,324],
  },{
    edge:[599,293,599,325,621,320,627,327,669,315,703,318,752,329,782,355,841,414,902,435,891,419,960,393,958,369,980,353,979,304,928,285],
    rim:[928,285,941,250,907,228,918,206,782,165,696,176],
  },
]

// Survey the two banks once, in the same order as the little eddies
// in the sea. Preserve the two corners behind the drafting table.
const bank=[
  [0,500,313],[4,539,317],[8,570,320],[11,606,313],[15,635,311],[18,670,320],
  [36,847,405],[54,911,710],[59,874,750],[63,807,766],[72,691,774],[81,592,776],
  [90,495,752],[110,202,457],[122,329,329],[126,352,316],[129,388,316],[134,416,320],
  [138,454,315],[144,500,313],
]
const bendPoints=poolRim(.83).map((_,i,rim)=>{
  const n=bank.findIndex(item=>item[0]>i)
  const [a,x,y]=bank[n-1],[b,v,w]=bank[n]
  const [dx,dy]=rim[(i+108)%144]
  return [mix(x,v,(i-a)/(b-a)),mix(y,w,(i-a)/(b-a)),dx,dy]
})
function channel(p,u,lens,t,clock,growth) {
  const phase=ease(u,.062,.865)
  if(phase===1)return lens.at(p,()=>river(p,clock,growth,lens.time))
  if(growth>1.21)lens.at(p,()=>river(p,clock,growth,lens.time,true))
  const bend=sin(PI*phase)
  const X=(x,a)=>mix(x,lens.X(a),phase)+16*bend
  const Y=(y,b)=>mix(y,lens.Y(b),phase)
  // The straight edges are deliberately tucked under the desks in the
  // yard. Uncurl them as the hands take the board out of the picture.
  const shore=ease(u,.067,.314)
  const spread=ease(u,.11,.73)
  const pool=basin(growth,lens.y/(512*lens.k))
  const sx=mix(573,lens.X(497),spread)+24*bend
  const w=mix(357,lens.k*pool.width,spread)
  const top=mix(304,lens.Y(pool.top),phase)-38*bend
  const foot=mix(775,lens.Y(pool.foot),phase)+64*bend
  const sy=(top+foot)*.5,h=(foot-top)*.5
  const outline=[]
  for(const [x,y,a,b] of bendPoints){
    outline.push(mix(x,sx+w*a,shore),mix(y,sy+h*b,shore))
  }
  outline.push(outline[0],outline[1])
  const current=ease(u,.27,.54)
  if(current<1){
    p.clip(outline,()=>p.layer('world:channel',()=>water(p,'M100 210L973 210 973 795 100 795Z'),[112,222,849,570]))
    p.line(outline,2,'#325db9',1-current)
  }
  p.fade(1-current,()=>ripples(p,t+u*.98,outline))
  if(current)p.clip(outline,()=>p.fade(current,()=>{
    p.group(X(0,0),Y(0,0),0,mix(1,lens.k,phase),()=>{ sea(p); glints(p,clock) })
  }))
}

export function shores(p,u,lens,low,high,boat){
  const q=ease(u,.016,.79)
  if(!q){
    yard(p,low)
    return
  }
  const time=lens.time,growth=unfold(time)
  const reveal=ease(growth,1.46,2.78)
  channel(p,u,lens,low.t,high.t,growth)
  lens.at(p,()=>distant(p,{...high,turn:u},growth,time))
  boat.aft()
  lens.at(p,()=>{
    for(let i=0;i<2;i++){
      const a=quays[i],b=stoneEdges(p,i,reveal)
      const shape=(d,f)=>d.map((v,j)=>{
        const center=j%2?lens.y:lens.x
        const old=(v-center)/lens.k+(j%2?512:500)
        return mix(old,f[j],q)
      })
      pier(p,shape(a.edge,b.edge),shape(a.rim,b.rim),mix((i?18:31)/lens.k,31,q),mix((i?15:25)/lens.k,20,q),b.course,ease(q,0,.62))
    }
    if(u<.95)foothills(p,ease(u,.31,.64))
    else p.layer('world:gardens',()=>foothills(p),[210,450,560,269],1.47)
  })
  for(const dir of sides){
    const A=dir<0?[367,345,.9,384,660,1.15]:[659,308,.86,620,655,1.13]
    const x=mix(A[0],lens.X(A[3]),q), y=mix(A[1],lens.Y(A[4]),q)
    if(q<.4)iron(p,x,y,mix(A[2],1.13,q))
    else bollard(p,x,y,mix(1.34,A[5]*lens.k,q))
  }
  const patch=1-ease(u,.12,.19)
  if(patch)for(const d of sides)grass(p,mix(d<0?75:938,d<0?122:858,q),mix(d<0?339:371,499,q),patch*.6)
  for(const [x,y,a,b,h,start] of [[894,349,666,615,25,.205],[866,353,650,619,22,.31]]){
    const run=ease(u,start,.43)
    const jump=sin(PI*run)
    if(!run)continue
    const end=ease(run,0,.2)
    p.group(mix(x,lens.X(a),run),mix(y,lens.Y(b),run)-47*jump,-.14*jump,end*mix(1.3,lens.k,run),()=>crate(p,0,0,h))
  }
  lens.at(p,()=>{
    promenade(p,reveal,ease(u,.48,.27))
    smallStories(p,{...high,offShift:u<.61,live:1-(high.leave||0)},reveal)
  })
  const t=high.t
  for(const [x,y,size,delay] of [[679+sin(t*.66)*10,646,.98,.614],[698+sin(t*.66-.42)*8,644,.64,.706]]){
    const hop=ease(u,delay,.21)
    if(!hop)continue
    const a=sin(hop*PI)
    chick(p,t+(size<.8?2:0),lens.X(x)+22*(1-hop),lens.Y(y)-a*21,lens.k*size*hop,-1)
  }
}

// Back the last crate into the blue shed while the quay is still under
// the wheels. Only when the shutter catches can the roof fold away.
function garage(p,s,u){
  const {shape,line}=p
  const run=ease(u,.007,.221)
  const gate=ease(u,0,.074)*(1-ease(u,.216,.088))
  const x=forkX(s.t),y=315+x*.01
  const a=26*gate,b=256-46*gate
  if(gate>0){
    shape([834-a,255-3*gate,834-a,b-3*gate,834+a,b+2*gate,834+a,258+2*gate],'#52372c',1.8*gate)
  }
  if(u<.304){
    const park=()=>{
      const arc=sin(run*PI)
      p.group(mix(x,841,run)+arc*6,mix(y,254,run)+3*arc,.028*arc,1-.56*run,()=>{
        p.ctx.translate(-x,-y)
        forklift(p,s)
      })
    }
    if(u<.216)park()
    else p.clip([806,b-3,864,b+2,864,264,806,266],park)
  }
  const close=ease(u,.216,.088)
  if(close)p.fade(close,()=>{
    const bar=b-4*close
    shape([806,198,861,203,861,bar+4,806,bar-1],'#b3926c',1.81)
    for(let i=203;i<bar-2;i+=6.2)line([808,i,859,i+5],1.22)
  })
}

// The striped stack stays up while the two sheds fold away.
export function yardBack(p,u,s,lens) {
  const settle=ease(u,.03,.43)
  const t=s.t+1.23*u
  yardLight(p,u,t,lens)
  p.group(0,126*settle,0,1,()=>{
    hinge(p,843,262,1-ease(u,.23,.231),149,116,()=>{
      p.layer('improve:depot',()=>depot(p),[773,89,196,202])
      flag(p,t,866,139,1.11)
      garage(p,{...s,t},u)
    })
  })
}

export function yardFront(p,u,s) {
  const advance=138*ease(u,0,.53)
  const t=s.t+1.23*u
  p.group(0,advance,0,1,()=>{
    hinge(p,122,298,1-ease(u,.006,.285),162,141,()=>p.layer('improve:plant',()=>warehouse(p),[10,142,201,187]),-1)
    hinge(p,196,319,1-ease(u,.025,.29),58,181,()=>{
      p.layer('improve:crane',()=>crane(p),[137,105,168,230])
      hoist(p,t)
    },1)
    seed(p,882,338,1-ease(u,.03,.29),()=>p.layer('improve:stock',()=>supplies(p),[276,213,699,201]))
  })
}
