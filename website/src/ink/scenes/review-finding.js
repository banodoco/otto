import {ease,mix} from '../paths.js'
import {clearance} from './improve-crew.js'

// The left shoulder caught the funnel. Ink this dimension in the same
// coordinates as the guide, then carry it around the turning edge.
const x=-37,y=24
const width=1.19,height=.69
const strokes=[
  // time, horizontal position, vertical position, pen down
  [0,10,91], [.36,10,43,1],
  [.43,3,52], [.51,10,43,1], [.59,18,51,1],
  [.77,3,82], [.86,10,91,1], [1,17,82,1],
]

// Both the graphite tip and the fresh line end at the same point. Lift
// the pen as it crosses back to start the two little arrowheads.
export function tip(q,p){
  for(let i=1;i<strokes.length;i++){
    const [start,a,b]=strokes[i-1]
    const [end,c,d,down]=strokes[i]
    const k=ease(q,start,end-start)
    const u=mix(a,c,k),v=mix(b,d,k)
    if(down&&p&&k>0)p.line([a,b,u,v],3.65,'#ee391f')
    if(q<=end)return [x+(u-10)*width,y+(v-67)*height]
  }
}

export function finding(p,q,spin=0){
  if(q<=0)return
  const flight=ease(spin,.07,.87)
  const lift=Math.sin(flight*Math.PI)
  p.group(mix(x,10,flight),mix(y,67,flight)+9*lift,-.16*lift,1+.26*lift,()=>{
    p.ctx.scale(mix(width,1,flight),mix(height,1,flight))
    p.ctx.translate(-10,-67)
    if(q>=1)clearance(p)
    else tip(q,p)
  })
}
