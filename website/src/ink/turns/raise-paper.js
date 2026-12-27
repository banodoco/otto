import {ease,mix} from '../paths.js'
import {annotation} from '../scenes/plan.js'
import {paper} from '../scenes/plan-valley.js'
import {proposal,foremanPose} from '../scenes/plan-crew.js'
import {sheetPose,desk,drawing as reviewDrawing} from '../scenes/review.js'
import {flag} from '../scenes/review-span.js'

const {sin,cos,PI}=Math

export function flyingSheet(v,high) {
  const turn=ease(v,.29,.45)
  const to=sheetPose(high)
  const x=mix(869,to.x,turn)
  const y=mix(653,to.y,turn)+13*sin(PI*turn)
  const a=turn*to.a-.091*sin(PI*turn)
  const size=mix(1,to.size,turn)+.052*sin(PI*turn)
  const at=(u,v)=>[x+size*(u*cos(a)-v*sin(a)),y+size*(v*cos(a)+u*sin(a))]
  return {x,y,a,size,at,turn}
}

export function table(p,v) {
  const rise=ease(v,.235,.34)
  if(!rise)return
  if(rise===1)return p.layer('raise:desk',()=>desk(p),[16,637,970,158])
  const arch=sin(PI*rise)
  p.group(500,709+10*(1-rise)-9*arch,0,1,()=>{
    p.ctx.translate(-500,-709)
    // Two pairs of card legs kick open under the curling cover. The
    // second pair follows a beat behind the one nearest the runner.
    for(const [x,start] of [[115,.298],[844,.349]]){
      const kick=ease(v,start,.221)
      if(!kick)continue
      const lift=sin(kick*PI/2),flare=sin(kick*PI)
      const y=712+74*lift, rear=x-29*lift-33*flare,front=x+10+43*lift+31*flare
      const a=[x,712,x+33,712,rear+33,y,rear,y,x,712]
      p.shape(a,p.C.stone,3.8)
      p.hatch(a,5,-.87)
      p.shape([x+10,711,x+39,711,front+29,y,front-4,y,x+10,711],'#efd2aa',3.6)
      p.line([x+27,718,front+15,y],1.3,'#765c3a')
    }
    p.group(500,709,0,1,()=>{
      p.ctx.transform(1,0,.25*arch,rise+.23*arch,0,0)
      p.ctx.translate(-500,-709)
      p.layer('raise:apron',()=>desk(p,true,false),[16,637,970,116])
    })
  })
}

function graph(p){
  p.layer('plan:paper',()=>paper(p),[0,245,1000,505])
}

const foldStart=.218
// Four panels. The rear edge tucks under, then the three blank panels
// concertina behind the one bearing the surveyor's cross section.
export function folds(p,s,a,v,f){
  if(v<=foldStart){
    graph(p)
    annotation(p,s,'label')
    proposal(p,s,a,'sketch')
    return
  }
  const pitch=ease(v,foldStart,.218)
  if(v>=.598)return
  const lift=sin(PI*pitch),roll=ease(v,.254,.491)
  // Follow the moving left seam of the marked corner. Each neighbour
  // shares two hinge points, even when the folds are moving out of phase.
  const seamX=744+27*roll,seamY=553+17*roll
  const hinges=[ease(v,.218,.303),ease(v,.255,.3),ease(v,.295,.303)]
  const edges=[[0],[0],[0],[seamX,seamY]]
  for(let i=2;i>=0;i--){
    const height=(i%2?7:-71)*sin(PI*hinges[i])
    edges[i]=[edges[i+1][0]-248*cos(hinges[i]*PI/2),seamY+height]
  }
  const {x,y,a:angle,size}=f
  p.group(x,y,angle,size,()=>{
    p.ctx.translate(-869,-653)
    for(let i=0;i<4;i++){
      const left=i*248, right=left+248
      if(i===3&&pitch>=1)continue
      const [x0,y0]=edges[i],hinge=hinges[i]??hinges[2]
      const flat=i===3?1:(edges[i+1][0]-x0)/248
      if(flat<.003)continue
      const slope=i===3?0:(edges[i+1][1]-y0)/248
      p.group(x0,y0,0,1,()=>{
        p.ctx.transform(flat,slope,-36*roll/167,1+8*roll/167,0,0)
        p.ctx.translate(-left,-553)
        if(pitch<.965)p.group(0,553,0,1,()=>{
          p.ctx.transform(1,0,-.045*lift,cos(PI*.5*pitch),0,0)
          p.ctx.translate(0,-553)
          p.clip([left,240,right+1,240,right+1,554,left,554],()=>graph(p))
        })
        if(i<3)p.clip([left,552,right+1,552,right+1,760,left,760],()=>{
          graph(p)
          if(!i)annotation(p,s,'label')
          if(i%2===0&&hinge>0)p.hatch([i?left:51,554,right,554,right,720,i?left:71,721],6,-.84,1.08,'#7c523661',sin(PI*hinge))
        })
        if(i>0)p.line([left,552,left,720],2.65,'#5d432f',ease(hinge,.03,.35))
        if(pitch>0&&i!==3)p.line([i?left+3:51,553,right-2,553],2.5,'#473424',pitch)
      })
    }
  })
}

function drawing(p,s,a,q,v){
  const {C,shape,line}=p
  if(q<=0)return proposal(p,s,a,'sketch')
  const solid=ease(v,.59,.11)
  const outline=[[-53,-24],[55,-24],[55,-10],[10,-10],[10,29],[-10,29],[-10,-10],[-53,-10],[-53,-24]]
  const target=[[-69,-20],[76,-21],[71,3],[19,2],[15,37],[-15,37],[-13,2],[-71,3],[-69,-20]]
  const mark=outline.map(([x,y],j)=>[mix(x,target[j][0],q),mix(y,target[j][1],q)])
  const emphasis=foremanPose(p,s,a).emphasis
  if(emphasis>0&&solid<1)p.fade(.14*emphasis,()=>shape(mark,C.red,0))
  shape(mark,C.coral,0,solid)
  line(mark,mix(3.85,3.1,q))
  line('M-96 4 L-60 3 -63 49 M66 49 L68 3 98 4',3.2,C.ink,q)
  line('M-75 3 L-62 3 M-56 3 L-45 3 M-38 3 L-32 3 L-29 13 M-27 21 L-24 29 M-17 29 L16 29 M24 29 L27 21 M29 13 L32 3 L39 3 M46 3 L57 3 M64 3 L75 3',3.15,C.ink,1-q)
  line('M-70 47 Q-60 42 -46 47 T-19 46 T4 46 T34 45 T60 45 T82 44 M-63 56 Q-51 49 -39 56 T-12 56 T21 55 T47 55 T81 55',2.6,C.ink,solid)
  flag(p,3,-34,0,.62,mix(emphasis,1,q))
}

export function markedCorner(p,s,a,v,f){
  if(v<=foldStart)return
  const turn=ease(v,.254,.491)
  const hinge=ease(v,foldStart,.17)
  const {x,y,a:angle,size}=f
  p.group(x,y,angle,size,()=>{
    if(turn>=1)return reviewDrawing(p,{arrival:true},0)
    const m=(a,b)=>mix(a,b,turn)
    const ul=[m(-125,-98),m(-100,-83)]
    const top='M'+ul.join(' ')+' Q'+[
      m(-63,-60),m(-100,-90),m(-15,-15),m(-100,-79),m(21,19),m(-100,-72),m(51,48),m(-100,-83),
      m(84,88),m(-100,-90),m(105,132),m(-100,-80)].join(' ')
    const bottom='L'+[m(114,107),m(15,88)].join(' ')+' Q'+[
      m(116,60),m(73,73),m(27,16),m(69,83),m(-19,-13),m(68,94),m(-49,-48),m(68,88),m(-87,-84),m(68,78),m(-125,-134),m(67,92)].join(' ')
    const d=top+' '+bottom+' Z'
    p.shape(d,p.C.cream,0,1,.56)
    if(turn<1)p.clip(d,()=>{
      const k=1-turn
      for(let i=-3;i<4;i++){
        const a=i*41-17
        p.line([a-13,-101,a+1,74],1.29,'#80695636',k)
        const y=i*34-18
        p.line([-139,y,121,y-4],1.22,'#80695638',k)
      }
      p.hatch('M-154 74 L32 50 L122 9 L135 91 Z',4.5,-.56,1,'#7f553b30',k)
    })
    p.line(top+' '+bottom,3.9)
    p.line([m(-125,-134),m(67,92),...ul],3.9,p.C.ink,hinge)
    if(turn<1)p.group(84,54,0,1-turn,()=>{
      p.shape('M-64 14 Q-5 11 9 -38 L30 -24 Q19 26 -64 14 Z','#ecdac4',3.2)
      p.hatch('M-64 14 Q-5 11 9 -38 L30 -24 Q19 26 -64 14 Z',4.7,-.94,1.15,'#39231470')
    })
    p.line('M-21 -69 L-35 77 M63 -73 L45 68',1.5,'#c4a97e8f',turn)
    const q=ease(v,.328,.272)
    if(q>0)drawing(p,s,a,q,v)
    else p.group(-869,-653,0,1,()=>proposal(p,s,a,'sketch'))
  })
}
