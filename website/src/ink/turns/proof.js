// The reviewer turns the failed drawing over. On its other face, the guide
// the next crew will use. A hand on the same edge leads the entire turn.
import {ease,ramp,mix} from '../paths.js'
import {clearance} from '../timing.js'
import {footfall,shoes} from '../scurry.js'
import {acting,blueBody,yellowBody,builder,reviewer,desk,coffee,brief,talk,sheet,palm,drawing,sheetPose} from '../scenes/review.js'
import {finding} from '../scenes/review-finding.js'
import {action,blueprint} from '../scenes/improve.js'
import {builder as onDeck} from '../scenes/improve-crossing.js'
import {foreland} from '../scenes/improve-yard.js'
import {crewShadows,hold,mood,drawGuide,amendment,apprentice,surveyor,mail,coffee as coffeeInYard} from '../scenes/improve-crew.js'
import {gaze,pencil,grip} from '../scenes/improve-pen.js'
import {crossing} from './proof-bank.js'
import {retrieve,rise,carry,reach,receive} from './proof-reel.js'

const {sin,cos,abs,max,PI}=Math
const bow=n=>sin(n*PI)
const xform=(p,x,y,theta,size,a,b,paint)=>p.group(x,y,theta,size,()=>{
  p.ctx.translate(-a,-b)
  paint()
})

function platforms(p,u) {
  const pitch=ease(u,.36,.33)
  // The new coping rises from the top of the table.
  if(pitch<1){
    const v=1-pitch
    p.group(504,705,0,1,()=>{
      p.ctx.scale(1-.12*pitch,v)
      p.ctx.translate(-504,-705)
      p.layer('proof:desk',()=>desk(p,false),[14,640,970,156])
    })
  }
  if(u>=.756)return foreland(p)
  for(const side of [-1,1]){
    const q=ease(u,side<0?.396:.454,.302)
    if(q<=0)continue
    const x=side<0?235:890
    p.group(x,704,-side*.044*bow(q),1,()=>{
      p.ctx.scale(.79+.21*q,q)
      p.ctx.translate(-x,-704)
      p.ctx.beginPath()
      p.ctx.rect(side<0?0:660,390,side<0?660:340,444)
      p.ctx.clip()
      foreland(p)
    })
  }
}

function leap(p,s,hi,state,lift,u) {
  const run=ramp(u,.215,.597)
  const f=ease(u,.302,.508)
  if(f>=1)return onDeck(p,hi)
  const release=ease(u,.226,.183)
  const wind=bow(ease(u,.185,.195))
  // A double take, a tiny run-up and a leap. At the top the heels
  // catch up with the body and he hurries along the railing.
  const gait=footfall(run,6,1,.08)
  const k=1-.78*Math.pow(f,.58)
  const flight=ease(run,.23,.26)-ease(run,.65,.23)
  const x=mix(166,655,f)-134*bow(f)+15*wind
  const y=701-617*f-168*bow(f)+6*wind+gait.dy*k*(1-.5*flight)
  const angle=.07*wind-.38*bow(f)+gait.tilt*(1-flight)
  p.group(x,y,angle,k,()=>shoes(p,gait,7,-4,1.08,-.24+.24*f))
  if(f>.885){
    xform(p,x,y,angle,k/.22,655,84,()=>onDeck(p,hi))
    return
  }
  p.group(x,y,angle,k,()=>{
    p.ctx.scale(1+.049*wind,1-.072*wind)
    p.ctx.translate(-166,-701)
    p.layer('proof:blue',()=>blueBody(p),[46,444,242,268])
    if(f<.017)builder(p,s.t,state,lift)
    else{
      gaze(p,224-17*f,522,17.1+10*f,-.06,407-270*f,300+340*f+.02,0,.4*(1-f),.04)
      p.line('M265 571 Q318 '+(568-33*f)+' 310 '+(563-74*f),4.6+f*2)
      palm(p,310,563-74*f)
    }
    if(u>.226){
      const a=mix(365,202,release)-76*f,b=mix(603,647,release)-64*f
      p.line('M236 602 Q'+(a-54+70*f)+' '+(666-64*f)+' '+a+' '+b,4.6+4*f)
      palm(p,a,b)
    }
  })
  if(u>.226&&f<.017)return reach(p,u,x,y,angle,k,wind,f)
}

function clutter(p,s,hi,u) {
  // A small joke downstage. The coffee skates along a freshly levelled
  // surface and just catches up with its owner.
  const w=ease(u,.27,.5),b=bow(w)
  const x=mix(924,68,w)-9*bow(ease(u,.71,.086)),y=mix(661,701,w)+39*b
  if(w<.55)xform(p,x,y,b*.083,1-.081*w,924,661,()=>coffee(p,s.t))
  else xform(p,x,y,-.15*bow(ease(w,.57,.39)),1,68,701,()=>coffeeInYard(p,hi.t,0,0,false))
  const drop=ease(u,.319,.379)
  const mx=mix(257,164,drop)-21*bow(drop),my=mix(682,729,drop)-62*bow(drop)
  if(drop<.45)xform(p,mx,my,-.21*bow(drop),1,257,682,()=>brief(p))
  else xform(p,mx,my,-.25*bow(drop),1,164,729,()=>mail(p))
}
function apprentices(p,hi,u,q) {
  const right=ease(u,.535,.26),white=rise(u)
  const hat=(v)=>78*bow(ease(v,.38,.62))
  if(right>0){
    const b=bow(right)
    xform(p,908+19*b,666-45*b,.13*b,right+.1*b,908,666,()=>surveyor(p,hi,q,hat(right)))
  }
  if(white.up>0){
    xform(p,white.x,white.y,white.a,white.k,489,701,()=>{
      const look=1-ease(u,.706,.069)
      apprentice(p,hi,look?{...q,dispatch:{look,x:585+2*q.dx,y:470}}:q,.52*hat(white.up))
      const board=hold(p,hi)
      p.line('M'+(479+q.dx)+' 662 Q'+(448+q.dx)+' 686 '+board.u+' '+board.v,4.42)
      grip(p,board.u,board.v,3.12,.99)
      receive(p,q,u)
    })
  }
}

function changeSides(p,s,hi,state,lift,u,q,arm) {
  const spin=ease(u,.295,.427)
  const walk=ease(u,.268,.433)
  const arch=bow(walk)
  const old=sheetPose(s,lift),board=hold(p,hi)
  const x=mix(old.x,board.x,spin)+21*bow(spin)
  const y=mix(old.y,board.y,spin)-47*bow(spin)
  const rot=mix(old.a,board.angle,spin)-.12*bow(spin)
  const turn=cos(spin*PI)
  const handX=113*turn-6*spin
  const handY=22+19*spin
  const graspX=x+cos(rot)*handX-sin(rot)*handY
  const graspY=y+sin(rot)*handX+cos(rot)*handY
  const steps=footfall(ramp(u,.253,.462),6,-1,.3)
  const bodyX=mix(767,105,walk)-80*arch-steps.stride*3*steps.body
  const bodyY=mix(586,613,walk)-11*arch+steps.dy
  const bounce=7*bow(ease(walk,.861,.139))
  const shoulderX=mix(bodyX-40,bodyX+17,walk)
  // The left and right cheeks exchange the shadow. The eyes stay on a
  // front plane whose width is independent of the rotation.
  const lean=-.075*arch+steps.tilt
  p.group(bodyX,bodyY+bounce,lean,1,()=>shoes(p,steps,-13,82,1.22,.202-.352*walk))
  if(walk<.03){
    xform(p,bodyX,bodyY,walk,1,767,586,()=>{
      p.layer('proof:yellow',()=>yellowBody(p),[652,477,244,226])
      reviewer(p,s.t,state,lift,true)
    })
  }else if(walk<1){
    p.group(bodyX,bodyY+bounce,lean,1,()=>{
      const v=ease(walk,.152,.625),w=69-14*walk+12*bow(v)
      const depth=mix(55,-44,v)
      const skew=mix(15,-13,v)
      const front=[-w,-49-skew,w,-49+skew,w-5+6*v,83+skew,-w-9+10*v,83-skew,-w,-49-skew]
      const b=depth>0?w:-w,a=depth>0?skew:-skew
      const side=[b,-49+a,b+depth,-77+a,b+depth-2,53+a,b-5+6*v,83+a,b,-49+a]
      p.shape(side,'#e7ac1e',3.65)
      p.hatch(side,5,-.87)
      p.shape([-w,-49-skew,-w+depth,-77-skew,w+depth,-77+skew,w,-49+skew,-w,-49-skew],p.C.sun,4)
      p.shape(front,p.C.gold,4.07)
      const face=mix(-26,5,v)
      gaze(p,face,-4-10*walk,19.5-5.5*walk,.12-.29*v,graspX-bodyX,graspY-bodyY,
        1-ease(abs(spin-.52),0,.072),.72*walk,.87-.51*walk)
      p.line([face+1,17,face+10,21,face+20,15],2.96,p.C.ink,ease(v,.67,.33))
    })
  }else mood(p,hi,q,false)
  const elbowX=mix(bodyX-77,graspX-39,walk)
  const elbowY=mix(bodyY+57,graspY+17,walk)
  if(walk<1)p.line('M'+shoulderX+' '+(bodyY+24)+' Q'+elbowX+' '+elbowY+' '+graspX+' '+graspY,4.44)
  p.group(x,y,rot,1,()=>{
    const edge=sin(PI*spin)
    if(edge>.981)p.shape([-8*edge,-120,9*edge,-118,8*edge,127,-9*edge,124,-8*edge,-120],'#e8c197',2.6)
    if(abs(turn)>=.017){
      p.ctx.save()
      p.ctx.scale(abs(turn),turn>0?1+.49*edge:1)
      if(turn>0)drawing(p,s,lift)
      else{
        p.layer('improve:guide',()=>drawGuide(p),[-129,-162,258,305],1.4)
        amendment(p,hi.t,q.check,false)
      }
      p.ctx.restore()
    }
    // Let the height mark stay legible even when the paper is edge-on.
    finding(p,state.ink,spin)
  })
  const release=ease(hi.t,2.43,.17)
  if(spin<.47)palm(p,graspX,graspY,true)
  else if(release<1)grip(p,graspX+5*release,graspY+12*release,.14)
  const pass=ease(u,.32,.49)
  const up=ease(s.t,1.95,.61)-lift
  const oldX=614+42*up+sin(s.t*2)*1.5,oldY=551-96*up+sin(s.t*31)*2.1*(1-state.ask)
  const [nx,ny]=board.at(-91,70)
  const a=mix(PI/2-.43+up*1.13,PI*2-1.95,pass)+.59*bow(pass)
  const wristX=mix(oldX,nx+sin(a)*31,pass)-133*bow(pass)
  const wristY=mix(oldY,ny-cos(a)*31,pass)+49*bow(pass)
  const sx=bodyX-66+62*walk,sy=bodyY+24+16*walk
  p.line('M'+sx+' '+sy+' Q'+(sx-52+76*walk)+' '+(sy+25-85*up)+' '+wristX+' '+wristY,4.26)
  const nib=mix(54*.97,33,pass)
  pencil(p,wristX-nib*sin(a),wristY+nib*cos(a),a,mix(1.31,1.15,pass),p.C.gold)
  if(pass<.57)palm(p,wristX,wristY)
  else grip(p,wristX,wristY,a+2.42,.97)
  carry(p,q,u,arm,x,y,rot,turn,sin(PI*spin))
}

export function draw({show,ink,low,high,u}){
  if(u<=0)return show(0)
  if(u>=.815)return show(1)
  const {lift,at}=clearance(low.t,u)
  const report=mix(max(3.47,low.t),max(5.39,low.t),ease(u,0,.217))
  const s={...low,lift,report,t:at}
  if(low.action==='test'&&low.since<1.6)s.since=low.since+(1.6-low.since)*ease(u,0,.182)
  const state=acting(s)
  retrieve(state,low,u)
  ink(p=>{
    const q=action(p,high)
    crossing(p,s,high,u,state,lift)
    platforms(p,u)
    if(u>.34){
      const unfold=ease(u,.41,.38)
      if(unfold)xform(p,694,709,.075*bow(unfold),unfold,694,709,()=>blueprint(p,q))
      const shade=ease(u,.47,.29)
      if(shade)p.fade(shade,()=>crewShadows(p))
    }
    const arm=leap(p,s,high,state,lift,u)
    if(u<=.226){
      brief(p)
      yellowBody(p)
      sheet(p,s,state,lift)
      reviewer(p,s.t,state,lift)
      coffee(p,s.t,state)
      const k=1-ease(u,0,.21)
      if(k)xform(p,563,474,-.04*(1-k),k,563,474,()=>talk(p,low.t,state))
    }else{
      apprentices(p,high,u,q)
      changeSides(p,s,high,state,lift,u,q,arm)
      clutter(p,s,high,u)
    }
  })
}
