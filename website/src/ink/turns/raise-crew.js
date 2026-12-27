import {ease,mix} from '../paths.js'
import {builder,crew,yellow,notePose,notepad,reel,cup} from '../scenes/plan-crew.js'
import {builder as offer,reviewer,blueBody,yellowBody,palm,coffee,sheet} from '../scenes/review.js'

const {sin,cos,max,PI}=Math
const bow=q=>sin(q*PI)
const shift=(points,dx,dy,k=1)=>points.map(([x,y])=>[(x+dx)*k,(y+dy)*k])
const morph=(one,two,q)=>one.map(([x,y],j)=>[mix(x,two[j][0],q),mix(y,two[j][1],q)])

// Each body sits down on a planted foot. The other little shoe kicks up
// behind it. Hide the knees inside the blocks when they come to rest.
function steps(p,x,y,phase,pace,direction=1,k=1){
  if(pace<.025)return
  const {C,group,line,oval}=p
  group(x,y,0,k,()=>{
    const stride=cos(phase)*pace
    const bob=sin(phase)**2*pace
    for(const foot of [-1,1]){
      const push=foot*stride
      const lift=max(0,-foot*sin(phase))*pace
      const u=foot*14+direction*push*43
      const v=pace*36+bob*13-lift*27-7
      const knee=foot*13+direction*(push*15+lift*17)
      line([foot*14,-19,knee,v*.48-3,u,v,u+direction*11,v-2],4.6)
      group(u+4*direction,v-1,-direction*.55*lift,pace,()=>{
        oval(0,0,9.3,3.35,C.ink,0,1,0)
      })
    }
    const tick=sin(phase)**4*pace
    if(tick>.18&&Math.abs(direction)>.4)group(-53*direction,17,0,tick,()=>{
      p.ctx.scale(direction,1)
      line('M-16 0 Q-8 -3 0 -2 M-9 7 L1 5',2.4)
    })
  })
}

export function mug(p,s,v,high,state){
  const q=ease(v,.391,.435)
  const x=mix(95,924,q)+15*bow(ease(v,.753,.125))
  const y=mix(613,658,q)+51*ease(v,.33,.109)*(1-q)+4*bow(q)
  if(q<.61)p.group(x,y,-.235*bow(q),1+.47*q,()=>{
    p.ctx.translate(-95,-613)
    cup(p,s.t+.51*v,s)
  })
  else p.group(x,y,.19*bow(ease(v,.564,.258)),.7+.3*q,()=>{
    p.ctx.translate(-924,-658)
    coffee(p,high.t,state)
  })
}

// Rotate the square reviewer through three-quarter view. The side that
// carries the hatching switches when the front is exactly square to us.
function turnHead(p,q){
  const {C,shape,hatch}=p
  const front=morph(shift(crew.reviewer.front,-230,-541),shift([[681,523],[820,552],[810,684],[669,655]],-739,-582),q)
  const [ul,ur,r,l]=front
  const depth=mix(-41,55,q)
  const above=([x,y])=>[x+depth,y-19-12*q]
  const side=depth<0?[l,ul,above(ul),above(l),l]:[ur,r,above(r),above(ur),ur]
  shape(side,'#edb70d',3.73)
  hatch(side,4.8,-.93,1.4)
  shape([ul,above(ul),above(ur),ur,ul],C.sun,3.8)
  shape([...front,ul],C.gold,4.25)
}

function write(p,s,a,Y,high,v,f){
  const {x,y,q,lean,swing}=Y
  const source=notePose(p,s,a)
  const {C,shape,group,line}=p
  const arm=ease(q,.08,.84)
  const up=ease(high.t,1.95,.61)*ease(v,.656,.075)
  const k=sin(PI*arm)
  // The working sketch picks up its red pencil as the page turns. Keep
  // the graphite point on the moving drawing, then let the wrist follow.
  const finish=ease(v,.535,.061)-ease(v,.667,.064)
  const stroke=ease(v,.59,.077)
  const point=f.at(mix(-54,74,stroke),-19-2*stroke)
  const angle=mix(mix(source.angle+lean-PI/2,-.43+up*1.13,arm)+.41*k+.16*swing,-.92+.19*stroke,finish)
  const scale=.43+.54*arm
  const u=source.handX-230,w=source.handY-541
  const handX=mix(x+mix(u*cos(lean)-w*sin(lean),-125+42*up+sin(2*high.t)*1.5,arm)+12*swing,point[0]+54*scale*cos(angle),finish)
  const handY=mix(y+mix(w*cos(lean)+u*sin(lean),-31-96*up+sin(31*high.t)*2.1*(1-ease(high.t,2.31,.31)),arm)+41*k-8*swing,point[1]+54*scale*sin(angle),finish)
  const from=[x+mix(-43,-38,arm)+20*finish,y+mix(49,28,arm)]
  const bend=[x+mix(-28,-91,arm),mix(y+mix(85,53-85*up,arm)+58*k,handY+42,finish)]
  line('M'+from.join(' ')+' Q'+bend.join(' ')+' '+handX+' '+handY,4.3)
  group(handX,handY,angle,scale,()=>{
    shape('M-54 0 L-40 -6 39 -6 39 5 -40 5 Z',C.gold,3.26)
    shape('M-54 0 L-40 -6 -40 6 Z',C.stone,2.1)
    shape('M-54 0 L-48 -2 -47 2 Z',C.ink,2.2)
    shape('M30 -6 L39 -6 39 5 30 5 Z',C.coral,2.6)
  })
  group(handX,handY+1,source.angle*(1-arm),.7+.3*arm,()=>palm(p,0,0))
}

function pocket(v,Y){
  const q=ease(v,.225,.136)
  const x=mix(Y.x+45*cos(Y.lean)-54*sin(Y.lean),267,q)
  const y=mix(Y.y+54*cos(Y.lean)+45*sin(Y.lean),683,q)
  const size=1-q*q,angle=Y.lean*(1-q)-.19*bow(q)
  return {x,y,size,angle,rx:x+(35*cos(angle)-4*sin(angle))*size,ry:y+(4*cos(angle)+35*sin(angle))*size}
}

export function yellowMotion(v){
  const q=ease(v,.225,.509)
  const wind=bow(ease(v,.139,.16))
  const pace=ease(v,.237,.065)-ease(v,.575,.09)
  const phase=PI*(v-.246)/.078
  const swing=sin(phase)*pace
  const brake=bow(ease(v,.611,.123))
  const x=mix(239,739,q)-15*wind+19*brake-4.2*sin(2*phase)*pace
  const y=mix(535,582,q)+8*wind-23*bow(q)-69*bow(ease(q,.325,.67))
    -(14+12*sin(phase)**2)*pace+6*brake
  const lean=-.117*wind+.144*bow(q)+.094*cos(phase-.54)*pace-.18*brake
  return {x,y,q,lean,swing,pace,phase}
}

export function inspector(p,s,a,v,high,state,f,Y) {
  const {x,y,q,lean,pace,phase}=Y
  const aim=ease(q,.16,.78)
  if(q<=0){
    p.group(x,y,lean,1,()=>{
      p.ctx.translate(-239,-535)
      yellow(p,s,{...a,noCup:true})
    })
    return
  }
  if(q>=1){
    p.layer('raise:reviewer',()=>yellowBody(p),[652,477,244,218])
    return ()=>reviewer(p,high.t,state,0)
  }
  const {C,line,group}=p
  steps(p,x-79*sin(lean),y+mix(81,88,aim),phase,pace)
  group(x,y,lean,1,()=>{
    const rock=.045*pace*cos(phase*2)
    p.ctx.scale(1+rock,1-rock)
    turnHead(p,ease(q,.14,.81))
    const b=bow(ease(q,.37,.137))
    const glance=ease(high.t,1.74,.19)-ease(high.t,2.95,.22)
    const late=ease(high.t%8.6,5.24,.15)-ease(high.t%8.6,6.11,.16)
    group(0,0,mix(-.28,.06,aim),1,()=>{
      p.eyes(0,0,mix(13.3,19.5,aim),mix(.73,-.82+.64*late,aim),
        mix(-.72,.45-.42*state.ask-.91*(glance+late),aim),.9*b,mix(0,.23+.64*state.ask-(glance+late)*.2,aim))
      line('M-38 -23 Q-21 -25 -12 -20',3.45,C.ink,aim*(1-state.ask))
      line('M8 -24 Q24 -40 39 -22',4.2,C.ink,aim*state.ask)
    })
  })
  return ()=>write(p,s,a,Y,high,v,f)
}

function block(p,q) {
  const {shape,hatch,C}=p
  const face=morph(shift(crew.blue.front,-243,-173,.69),
    shift([[173,499],[260,470],[279,653],[125,702],[116,602],[180,581]],-225,-522),q)
  const [ul,ur,,foot,heel,elbow]=face
  const off=(point,end)=>[point[0]+mix(-29,end[0],q),point[1]+mix(-12,end[1],q)]
  const rear=off(heel,[-60,-21]),corner=off(elbow,[-63,-22])
  const a=off(ul,[-61,-21]),b=off(ur,[-54,-18])
  for(const d of [[heel,rear,off(foot,[-63,-21]),foot,heel],[ul,a,corner,elbow,ul]]){
    shape(d,'#447de0',3.6)
    hatch(d,5.3,-1,1.55)
  }
  shape([heel,rear,corner,elbow,heel],C.sky,3.4)
  shape([ul,a,b,ur,ul],C.sky,3.6)
  shape([...face,ul],C.blue,4.1)
}

export function blueMotion(v,m){
  const q=ease(v,.602,.273)
  const leave=ease(v,.602,.07)
  const step=ease(v,.646,.077)
  const fall=ease(v,.695,.157)
  const catchUp=bow(ease(v,.795,.08))
  const x=mix(m.reelX-28,169,leave)-30*step+86*fall+13*catchUp
  const y=mix(m.reelY-49,88,leave)+102*step+332*fall-9*bow(step)-34*bow(fall)+10*catchUp
  return {x,y,q,step,fall,catchUp}
}

export function surveyor(p,s,a,v,m,high,state,B){
  const {x,y,q}=B
  if(q<=0){
    // Scuttle back two steps as the ruler is loaded. The spool stays
    // fixed in space even when the blue block ducks to take its weight.
    const k=1-.31*m.q
    const pace=ease(v,.113,.059)-ease(v,.298,.092)
    const phase=PI*(v-.126)/.082
    const push=bow(ease(v,.51,.092))
    const dx=pace*(4*cos(phase)-6)-11*push
    const dy=-pace*(13+10*sin(phase)**2)+10*push
    steps(p,m.reelX-64*k+dx,m.reelY+61*k+dy,phase,pace,-1,k)
    return p.group(m.reelX+dx,m.reelY+dy,0,k,()=>{
      p.ctx.translate(-a.reelX,-a.reelY)
      builder(p,s,{...a,reelX:a.reelX-dx/k,reelY:a.reelY-dy/k,
        tipX:m.hook,tipY:m.height,shake:m.shake,strain:a.strain+.65*push})
    })
  }
  if(q>=1){
    p.layer('raise:builder',()=>blueBody(p),[44,440,249,271])
    return offer(p,high.t,state,0)
  }
  const {group,line,C}=p
  const ready=ease(q,.34,.66)
  const caught=ease(high.t,3.16,.33)
  const brag=ease(high.t,.83,.44)-ease(high.t,3.13,.53)
  const arm=ease(q,.18,.81)
  const phase=PI*(v-.616)/.064
  const pace=ease(v,.605,.057)-ease(v,.787,.061)
  const angle=-.17*bow(q)+.127*sin(2*PI*q)+.07*cos(phase)*pace+.087*B.catchUp
  const free=ease(v,.651,.058)
  const dx=m.reelX-x,dy=m.reelY-y
  const handX=mix(dx*cos(angle)+dy*sin(angle),mix(28,80+44*brag+6*caught,arm)+42*bow(arm),free)
  const handY=mix(dy*cos(angle)-dx*sin(angle),mix(49,-14-26*brag+55*caught,arm)-42*bow(arm),free)
  const footX=mix(-27,-50,q),footY=mix(88,163,q)
  steps(p,x+footX*cos(angle)-footY*sin(angle),y+footY*cos(angle)+footX*sin(angle),phase,pace,2*B.step-1,.72+.28*q)
  group(x,y,angle,1,()=>{
    p.ctx.scale(1+.036*B.catchUp,1-.051*B.catchUp)
    block(p,q)
    const impact=bow(ease(q,.82,.18))
    p.eyes(0,0,mix(9.2,17.1,q),.86,mix(.8,-.07+.39*caught,q),.85*impact,.35*caught*ready,-.27+.21*caught)
    line('M-26 -21 Q-19 -31 -10 -27',3.5,C.ink,ready*(.75*brag+.91*caught))
    line('M10 -31 Q19 -34 26 -26',3.5,C.ink,ready*caught)
    line('M'+mix(20,40,q)+' '+mix(32,49,q)+' Q'+mix(66,75,arm)+' '+mix(28,42-36*brag,arm)+' '+handX+' '+handY,4.3)
    const pack=ease(q,.32,.38)
    if(pack<1)reel(p,s,{...a,reelX:handX,reelY:handY,launch:1+q},.69*(1-pack))
    if(pack>0)group(handX,handY,-.28+brag*.25-caught*.92,pack,()=>{
      p.shape('M-7 3 Q-11 -7 -1 -13 Q6 -15 3 -6 L2 -2 Q14 -6 22 -6 Q33 -8 27 1 Q18 6 8 6 Q-2 9 -7 3 Z','#ffdfab',3.5)
    })
  })
}

export function hold(p,s,a,v,high,state,f,B,Y,draw){
  if(v>=.875)return sheet(p,high,state,0)
  const {C,line,group}=p
  const left=f.at(-119,19)
  const right=f.at(113,22)
  const meet=ease(B.q,.32,.998-.32)
  // A free hand grabs the lifted corner while the other one writes.
  const open=ease(v,.279,.075),pad=pocket(v,Y)
  const catchEdge=ease(v,.456,.094)-ease(v,.633,.083)
  const pass=ease(v,.59,.131)
  const clasp=ease(high.t,.46,.24)*pass
  const slide=ease(v,.551,.089)
  const edge=f.at(118-6*slide,-62+84*slide)
  const sx=Y.x+mix(32,-12,pass),sy=Y.y+mix(32,28,pass)
  const rx=mix(mix(mix(pad.rx,sx+42-17*Y.swing,open),mix(625,right[0],clasp),pass),edge[0],catchEdge)
  const ry=mix(mix(mix(pad.ry,sy+8+15*Y.swing,open),mix(624,right[1],clasp),pass),edge[1],catchEdge)
  const x=mix(B.x+14,left[0],meet)
  const y=mix(B.y+58,left[1],meet)+23*bow(meet)
  if(B.q>0)line('M'+(B.x+11)+' '+(B.y+mix(38,80,B.q))+' Q'+mix(B.x-21,left[0]-53,meet)+' '+mix(B.y+53,659,meet)+' '+x+' '+y,4.6)
  if(Y.q>0)line('M'+sx+' '+sy+' Q'+(rx+mix(-9,51,pass))+' '+mix(sy-22+58*open,646,pass)+' '+rx+' '+ry,4.3)
  if(Y.q>0&&pad.size>0)group(pad.x,pad.y,pad.angle,pad.size,()=>{
    p.ctx.translate(-275,-595)
    notepad(p,notePose(p,s,a).lines,false)
  })
  draw()
  if(B.q>0)group(x,y,f.a*meet,.62+(f.size-.62)*meet,()=>palm(p,0,0))
  if(Y.q>0)group(rx,ry,clasp>.92?0:-1-clasp*.74,.63+.37*open,()=>{
    if(clasp>.92||pass<.78)return palm(p,0,0,pass>.5)
    p.shape('M-8 4 Q-16 -2 -17 -11 Q-16 -16 -12 -13 L-9 -9 C-15 -24 -8 -29 -5 -19 C-4 -28 3 -27 4 -19 Q8 -25 11 -18 Q18 -9 10 5 Q3 13 -8 4 Z','#ffdc9f',3.3)
    line('M-5 -19 L-3 -12 M4 -19 L6 -12',2.47)
  })
}
