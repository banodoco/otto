// All of the new streets start at a point of contact. The road takes a
// bearing, then the masonry settles, then the little things on it move.
import {ease, mix} from '../paths.js'
import { nib } from '../scenes/world-pen.js'

const {sin,cos,PI,min,max}=Math

// A scored card lies almost flat until the tongue underneath draws
// tight. The top passes vertical a few degrees, then the stop catches.
// The back stays pinned along the full bottom edge, including the turn.
export function hinge(p,x,y,q,w,h,draw,side=1,face=true) {
  if(q<=0)return
  if(q>=1)return draw()
  const pull=ease(q,.03,.64)
  const spring=.089*sin(PI*ease(q,.51,.25))-.034*sin(PI*ease(q,.76,.24))
  const angle=(pull+spring)*PI/2
  const height=sin(angle)+.28*spring
  const pitch=cos(angle)
  const brace=Math.max(0,pitch)
  const dx=h*pitch*.26*side
  const lock=sin(PI*ease(q,.49,.43))
  if(face&&q>.019){
    const tip=h*height
    const half=w*.47
    p.oval(x+dx*.42,y+1,w*(.28+brace*.36),max(.01,h*.045*brace),'#68401d3d',0)
    if(brace>.015){
      for(const d of [-1,1]){
        const a=x+d*half
        const b=a+d*(min(w*.17,21)*brace)
        const c=a+dx*.77
        const foot=y-min(13,tip*.14)
        const fold=[a,y,b,foot,c,y-tip*.76,a,y]
        nib(p,fold,1.18,p.C.ink,d===side?'#f0c897':p.C.cream)
        nib(p,[b,foot,(a+c)*.5,y-tip*.38],.91,'#855a35')
      }
    }
    nib(p,[x-half,y+1,x+half,y+1],1.6,'#64351cb2')
  }
  if(height>.001){
    p.group(x,y,0,1,()=>{
      p.ctx.transform(1,0,-.26*pitch*side,height,0,0)
      p.ctx.translate(-x,-y)
      draw()
    })
  }
  if(lock>.002&&face)click(p,x+side*w*.49,y-h*.78,side,lock,h*.12)
}

// Two alternating pressure marks at the last tooth of each fold.
export function click(p,x,y,side,q,r=10) {
  if(q<=0)return
  for(let i=0;i<2;i++){
    const a=side*(i?.84:.29), len=r*(i?.75:1)
    const at=v=>[x+sin(a)*v,y-cos(a)*v]
    const d=[...at(4+len*(1-q)),...at(4+len)]
    nib(p,d,3.54,p.C.cream)
    nib(p,d,1.87,p.C.ink)
  }
}

// Hinge a section at ground level. The top sways back a fraction on
// landing. Architecture stays plumb, branches catch a little more wind.
export function seed(p,x,y,q,draw,lean=0) {
  if(q<=0)return
  if(q>=1)return draw()
  const settle=sin(PI*q)
  const sway=lean*settle*(1.5-2*q)
  const k=q+settle*q*(lean?.46:.28)
  p.group(x,y,sway,k,()=>{
    p.ctx.scale(1-settle*(lean?.27:.06),1+.09*settle)
    p.ctx.translate(-x,-y)
    draw()
  })
}

// Extend a level surface or a span. Work on one end can already begin
// while the leading end is still being laid.
export function reach(p,x,y,q,draw,across=false){
  if(q<=0)return
  if(q>=1)return draw()
  const breadth=Math.sqrt(q)
  p.group(x,y,0,1,()=>{
    p.ctx.scale(across?q:breadth,across?breadth:q)
    p.ctx.translate(-x,-y)
    draw()
  })
}

// Both banks open towards the square. The west span rides up with the
// dock and the trees come over the ridge ahead of the workshops.
// On return, seek this same construction clock without rewinding the
// occupants' clocks or sending the train backwards at high speed.
export function districts(t) {
  return {
    t, street:ease(t,1.21,.94), square:ease(t,1.89,.92),
    west:ease(t,1.33,.89), east:ease(t,1.4,.91),
    north:ease(t,1.65,1.01), slope:.44*(1-ease(t,2.52,.62)),
    docks:ease(t,1.31,2.62), rail:ease(t,1.57,2.64),
    terrace:ease(t,1.72,1.58), works:ease(t,2.35,2.23), coast:ease(t,3.53,1.1),
  }
}

// A common edge lets the last bend of the channel become the first
// pool without moving any point at the join.
const contour=Array.from({length:144},(_,i)=>{
  const a=i/144*2*PI
  const r=1+.016*sin(a*7)+.008*sin(a*21)+.006*sin(a*43)+.008*sin(i*7.38)
  return [cos(a),sin(a),r]
})
export function poolRim(exp){
  const point=v=>Math.sign(v)*Math.abs(v)**exp
  return contour.map(([x,y,r])=>[r*point(x),r*point(y)])
}
const rims={.83:poolRim(.83),.76:poolRim(.76),.88:poolRim(.88)}

// Both banks share one waterline all the way through the camera move.
export function basin(t,h){
  const lower=ease(t,1.05,2), tide=ease(t,3.59,1.04)
  const north=ease(t,1.14,1.72)
  return {
    top:512-(4+202*north)*h,
    foot:736+16*lower+62*tide,
    width:126+32*lower+139*tide,
    north,tide,
  }
}

// Each tributary shares the sea's pigment and glints. The little eddies
// at the bends carry the wet edge along with the spreading river.
export function tributaries(p,t,draw,upper,[w,h]){
  if(t>=4.63)return draw()
  const edge=new Path2D()
  function pool(x,y,w,h,exp=.88){
    if(w<.1||h<.1)return
    const rim=rims[exp]
    for(let i=0;i<rim.length;i++){
      const u=x+w*rim[i][0], v=y+h*rim[i][1]
      if(i)edge.lineTo(u,v)
      else edge.moveTo(u,v)
    }
    edge.closePath()
  }
  const {top,foot,width,north,tide}=basin(t,h)
  const project=(x,y,r,d,e)=>pool(500+(x-500)*w,512+(y-512)*h,r*w,d*h,e)
  // Reach the first row of piers before opening the distant sea.
  const shore=ease(t,1.82,1.14), far=ease(t,2.73,1.82)
  const arch=ease(t,1.54,1.35), span=Math.sqrt(arch)
  if(!upper)pool(497,(top+foot)/2,width,(foot-top)/2,.83)
  project(500,491-148*north,144*north,133*north)
  project(500,350-85*shore-68*far,324*Math.sqrt(shore)+43*far,127*shore+51*far)
  for(const dir of [-1,1]){
    const branch=ease(t,dir<0?1.36:1.39,2.48), extent=Math.sqrt(branch)
    project(500+dir*164,378-93*arch,130*span,118*span)
    project(500+dir*(203+58*branch),415-29*branch,
      209*extent+70*tide,extent*(166+126*tide),.76)
  }
  p.clip(edge,draw)
}
