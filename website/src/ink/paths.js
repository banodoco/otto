// Take an artist's centre line and walk it with a slightly soft pencil.
// Displacement is in paper space, so the marks stay still when the pen lifts.
const tau = Math.PI * 2
const { sin, cos, hypot, min, max, abs, ceil } = Math
export const clamp = x => x > 1 ? 1 : x < 0 ? 0 : x
export const mix = (a,b,t) => a+(b-a)*t
export const ramp = (time, start=0, duration=1) => duration > 0 ? clamp((time-start)/duration) : Number(time >= start)
export function ease(time,start=0,duration=1) {
  const x = ramp(time,start,duration)
  return x*x*(3-2*x)
}

const tokens = /[a-zA-Z]|[-+]?(?:\d*\.\d+|\d+\.?)(?:e[-+]?\d+)?/gi
function walk(d, add, stride) {
  if(typeof d !== 'string'){
    if(typeof d[0] !== 'number'){
      for(const [x,y] of d) add(x,y)
    }else{
      for(let j=0;j<d.length;j+=2)add(d[j],d[j+1])
    }
    return
  }
  const seq=d.match(tokens) || []
  let i=0, cmd='M', x=0,y=0, x0=0,y0=0, prevX=0,prevY=0
  function coordinate(base, rel) {return Number(seq[i++])+(rel?base:0)}
  while (i<seq.length) {
    if (/[a-zA-Z]/.test(seq[i][0])) cmd=seq[i++]
    const key=cmd.toUpperCase(), rel=cmd!==key
    if(key==='Z') {
      x=x0; y=y0; add(x,y); cmd='M'
      continue
    }
    if(key==='H'||key==='V') {
      if(key==='H')x=coordinate(x,rel)
      else y=coordinate(y,rel)
      add(x,y)
      continue
    }
    const a=coordinate(x,rel),b=coordinate(y,rel)
    if(key==='M'||key==='L'){
      x=a; y=b
      if(key==='M'){
        x0=x; y0=y
        cmd=rel?'l':'L'
      }
      add(x,y,key==='M')
    } else if (key==='C'||key==='Q'||key==='S'||key==='T') {
      const cubic = key==='C'||key==='S', simple = key==='S'||key==='T'
      const x1=simple?2*x-prevX:a, y1=simple?2*y-prevY:b
      const x2=simple?a:coordinate(x,rel), y2=simple?b:coordinate(y,rel)
      const x3=cubic?coordinate(x,rel):x2, y3=cubic?coordinate(y,rel):y2
      const perimeter=hypot(x1-x,y1-y)+hypot(x2-x1,y2-y1)+hypot(x3-x2,y3-y2)
      const count=min(300,max(4,ceil(perimeter/(5.15*stride))))
      for(let j=1;j<=count;j++) {
        const k=j/count, h=1-k
        if(cubic) {
          const A=h*h*h,B=3*h*h*k,C=3*h*k*k,D=k*k*k
          add(A*x+B*x1+C*x2+D*x3, A*y+B*y1+C*y2+D*y3)
        } else {
          add(h*h*x+2*k*h*x1+k*k*x2,h*h*y+2*h*k*y1+k*k*y2)
        }
      }
      x=x3; y=y3; prevX=cubic?x2:x1; prevY=cubic?y2:y1
      continue
    } else {
      throw new Error('Unsupported pen path command '+key)
    }
    prevX=x; prevY=y
  }
}

function prepare(d,stride) {
  // Ink guided by arc length. Small irregularities have no clock.
  const path = new Path2D()
  let x=0,y=0, s=0
  let l=Infinity,r=-Infinity,u=Infinity,b=-Infinity
  const pts=[]
  walk(d,(a,h,move=false)=>{
    if(!Number.isFinite(a+h))throw new Error('Invalid pen coordinates: '+d)
    if(pts.length===0||move){
      pts.push({x:a,y:h,s,move:true})
    }else{
      const len=hypot(a-x,h-y)
      if(len>0){
        const N=min(300,max(1,ceil(len/(5.72*stride))))
        for(let i=1;i<=N;i++) {
          pts.push({x:mix(x,a,i/N),y:mix(y,h,i/N),s:s+len*i/N,move:false})
        }
        s+=len
      }
    }
    x=a; y=h
  },stride)
  const phase=pts.length ? sin(pts[0].x*.027 + pts[0].y*.015)*3.1 : 0
  let j=0
  for(const z of pts) {
    const k=z.s, t=k+phase*7
    const a=min(1,k*.15,(s-k)*.15,s/78)
    const fx=sin(.043*t+phase)*.54+cos(.164*t)*.22+sin(t*.618)*.155
    const fy=cos(.059*t-phase)*.51+sin(.225*t)*.195+cos(.883*t)*.148
    z.x+=a*fx
    z.y+=a*fy
    if(z.move||j===0)path.moveTo(z.x,z.y)
    else path.lineTo(z.x,z.y)
    j++
    l=min(l,z.x);r=max(r,z.x);u=min(u,z.y);b=max(b,z.y)
  }
  return {path,pts,len:s,l,r,u,b,phase}
}

// Curves for articulated poses keep changing. Keep the commonly used subset
// across frames and recycle the least-used generation as a unit.
export function makePaths(stride=1) {
  let current = new Map(), prev = new Map()
  function get(d) {
    if (d && d.path && d.pts) return d
    const key=typeof d==='string'?d:d.join(',')
    const cached=current.get(key)
    if(cached) return cached
    let shape=prev.get(key)
    if(!shape) shape=prepare(d,stride)
    if(current.size>=2300/stride){prev=current;current=new Map()}
    current.set(key,shape)
    return shape
  }
  return get
}

// Partly drawn marks use distance rather than advancing one control point per
// frame. The two tiny accelerations represent a hand changing direction.
export function trace(g,q) {
  if(q>=1)return g.path
  const end=g.len*clamp(q+sin(tau*q*1.5)*.021*sin(Math.PI*q)-sin(tau*q)*.046)
  const out=new Path2D()
  let last
  for(const z of g.pts){
    if(z.s>end && last){
      const frac=(end-last.s)/(z.s-last.s)
      out.lineTo(mix(last.x,z.x,frac),mix(last.y,z.y,frac))
      break
    }
    if(z.move||!last)out.moveTo(z.x,z.y)
    else out.lineTo(z.x,z.y)
    last=z
  }
  return out
}

// A second silhouette around the centre line gives the pen pressure.
// Construct once and reuse on all later frames.
export function pressure(g) {
  if(g.body)return g.body
  const pts=g.pts,hull=new Path2D()
  for(let f=0;f<pts.length;){
    let last=f
    while(last+1<pts.length&&!pts[last+1].move)last++
    const right=[],joins=[]
    for(let i=f;i<=last;i++){
      const v=pts[i],a=pts[max(f,i-1)],b=pts[min(last,i+1)]
      const tx=b.x-a.x,ty=b.y-a.y
      const n=hypot(tx,ty)||1, k=v.s+g.phase
      const lift=min(1,(v.s-pts[f].s)*.1,(pts[last].s-v.s)*.1)
      const w=g.width*(.78+.22*lift)*(.508+.056*sin(k*.112)+.032*sin(k*.515)+.044*cos(k*.07))
      const x=ty/n*w,y=-tx/n*w
      // Round the nib at the tip and on fast changes of direction. Keeping
      // these caps in the silhouette avoids stroking the same path twice.
      if(i===f||i===last||
        (v.x-a.x)*(b.x-v.x)+(v.y-a.y)*(b.y-v.y)<.8*(v.s-a.s)*(b.s-v.s))joins.push([v,w])
      if(i===f)hull.moveTo(v.x+x,v.y+y)
      else hull.lineTo(v.x+x,v.y+y)
      right.push(v.x-x,v.y-y)
    }
    for(let i=right.length-2;i>=0;i-=2)hull.lineTo(right[i],right[i+1])
    hull.closePath()
    for(const [v,w] of joins) {
      hull.moveTo(v.x+w,v.y)
      hull.arc(v.x,v.y,w,0,tau)
      hull.closePath()
    }
    f=last+1
  }
  g.body=hull
  return hull
}

// The pencil lays in pigment diagonally. Its torn leading edge is made up of
// the ends of small individual strokes. It never scrolls across the pigment.
export function fillEdge(g, q) {
  const path=new Path2D()
  const top=g.u-5,bottom=g.b+5,left=g.l-5,right=g.r+5,h=bottom-top
  const width=right-left
  const edge=(width+h*.67+12)*q-5
  path.moveTo(left,top);path.lineTo(left,bottom)
  path.lineTo(left+edge-h*.67,bottom)
  for(let y=h;y>=-4;y-=2){
    path.lineTo(left+edge-y*.67+sin(y*2.7)*3.4+sin(y*.42+g.phase)*3.6, top+y)
  }
  path.closePath()
  return path
}

export function hatching(g, step, angle) {
  if(g.lines && g.step===step && g.angle===angle)return g.lines
  const {l,u,b,r}=g,cx=(l+r)/2,cy=(u+b)/2
  const dr=hypot((r-l)/2,(b-u)/2)+2,dx=cos(angle),dy=sin(angle)
  const path = new Path2D()
  for(let j=-dr;j<=dr;j+=max(.8,step)){
    let m=j+sin(j*3.7)*step*.09
    path.moveTo(cx-m*dy-dr*dx,cy+m*dx-dr*dy)
    path.quadraticCurveTo(cx-m*dy+sin(m)*.65,cy+m*dx+cos(m*.4)*1.1,
      cx-m*dy+dr*dx+cos(j*5),cy+m*dx+dr*dy+sin(j*8)*1.2)
  }
  g.step=step;g.angle=angle;g.lines=path
  return path
}
