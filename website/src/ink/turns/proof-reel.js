import {ease,mix,ramp} from '../paths.js'
import {cues} from '../scenes/review-beats.js'
import {palm} from '../scenes/review.js'
import {tapeMeasure} from '../scenes/improve.js'

const {sin,cos,PI}=Math
const bow=t=>sin(PI*t)

// Keep the tool in Blue's hand if we leave during the demonstration.
// Otherwise the same pocket reach sets the hook against the new line.
export function retrieve(state,low,u){
  const reach=ease(u,0,.136)
  const from=reach<1?cues({...low,leave:0}):state
  state.reel=mix(from.reel,1,reach)
  state.snap=from.snap*(1-reach)
  state.pocketing=from.reel===0&&reach<1
}

export function rise(u){
  const up=ease(u,.514,.278),b=bow(up)
  return {up,x:489+10*b,y:701-37*b,a:-.16*b,k:up+.095*b}
}

function at({x,y,a,k},i,j){
  return [x+k*(i*cos(a)-j*sin(a)),y+k*(i*sin(a)+j*cos(a))]
}

const catchAt=.698
const end=rise(catchAt)
const catchX=q=>592+2.42*q.dx
const catchY=549

// Empty glove first, then a little give at the elbow. On the way
// back, wind in the actual measurement, even halfway through a retry.
export function receive(p,q,u){
  if(u>=.802)return tapeMeasure(p,q)
  if(u>=catchAt){
    const rest=ease(u,catchAt,.104),strip=ease(u,.715,.087)
    return tapeMeasure(p,{...q,tx:mix(catchX(q),q.tx,rest),ty:mix(catchY,q.ty,rest)+23*bow(rest),
      tape:q.tape*strip,length:mix(11,q.length,strip),pull:q.pull*strip,
      pose:fn=>q.pose(fn)*strip})
  }
  const up=ease(u,.545,.109)
  const x=mix(553,catchX(q)-16,up),y=mix(646,catchY-14,up)
  p.line('M'+(529+q.dx)+' 639 Q'+(599+q.dx-88*q.lift)+' '+(666-q.lift*89)+' '+x+' '+y,4.36)
  p.group(x-3,y,.18,1.08,()=>{
    p.shape('M-9 5 Q-17 -2 -12 -14 Q-9 -18 -6 -11 L-5 -6 Q4 -7 10 -11 Q19 -14 14 -6 Q11 3 6 9 Q-5 13 -9 5 Z',p.C.white,3.54)
    p.line('M11 -4 L6 -2 M9 1 L5 3',2.2)
  })
}

// The same corner passes from left to right as the sheet turns. Its
// flick lifts the hook clear, right over the waiting glove.
export function carry(p,q,u,arm,x,y,rot,turn,edge){
  if(u>=catchAt)return
  const [stopX,stopY]=at(end,catchX(q)-489,catchY-701)
  const set=ease(u,.226,.083),fly=ramp(u,.488,catchAt-.488)
  const width=mix(.82,.94,set)-(.94-end.k)*ease(fly,.44,.56)
  const length=mix(90,34,set)-23*ease(fly,.02,.69)
  const a=rot*(1-fly)-.11*set*(1-fly)+.34*bow(fly)+end.a*fly
  const left=mix(-87+26*.82,-98*turn,set)
  const top=mix(-46+20*.82,-66-40*edge,set)
  const rx=mix(x+left*cos(rot)-top*sin(rot),stopX,fly)+15*bow(fly)
  const ry=mix(y+left*sin(rot)+top*cos(rot),stopY,fly*fly)-6*bow(fly)
  p.group(rx,ry,a,width,()=>{
    tapeMeasure(p,{tx:0,ty:0,free:true,length,tape:(length-11)/79,pull:0,hot:q.hot})
  })
  if(arm){
    const [hx,hy]=at({x:rx,y:ry,k:width,a},-26,-20)
    arm(hx,hy,a,width)
  }
}

// The upper arm stays on the running block while the fingers are
// still on the tape. Fold back into the existing leap.
export function reach(p,u,x,y,angle,k,wind,f){
  const release=ease(u,.29,.05)
  const onBlue=(i,j)=>at({x,y,a:angle,k},(i-166)*(1+.049*wind),(j-701)*(1-.072*wind))
  const [x0,y0]=onBlue(265,571),[cx,cy]=onBlue(318,568-33*f),[ex,ey]=onBlue(310,563-74*f)
  const push=ease(u,.226,.02)
  const sx=mix(265,x0,push),sy=mix(571,y0,push)
  return (hx,hy,a,w)=>{
    const wx=mix(hx,ex,release),wy=mix(hy,ey,release)-13*bow(release)
    const ax=mix(296,(sx+2*cx)/3,release),ay=mix(502,(sy+2*cy)/3,release)
    const bx=mix(349,(ex+2*cx)/3,release),by=mix(488,(ey+2*cy)/3,release)
    p.line('M'+sx+' '+sy+' C'+[ax,ay,bx,by,wx,wy].join(' '),4.4*k)
    p.group(wx,wy,mix(a,angle,release),mix(w,k,release),()=>palm(p,0,0))
  }
}
