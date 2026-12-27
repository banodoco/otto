// The workshops are a cut paper insert. Each tab stands up on its own score.
// The projection of the free edge changes sign just after it reaches vertical.
import {ease, ramp} from '../paths.js'
import {stackSteam,buildersYard,warehouse,depot,flag,crane,hoist,supplies,carriers,forklift,skyline,yardLife} from '../scenes/improve-works.js'

const {sin,cos,PI}=Math
function stand(p,u,at,span,x,y,w,skew,paint){
  const t=ramp(u,at,span)
  if(!t)return
  if(t===1)return paint()
  const swing=ease(t,0,.76)
  const rock=sin(PI*ease(t,.47,.53))*.14
  const angle=swing*(PI/2)+rock
  const h=sin(angle)+rock*.39
  const d=cos(angle)
  const width=1-.23*d*d
  // A scored line, then a short triangular shadow cast on the ground.
  const gate=ease(t,0,.16)-ease(t,.48,.42)
  const left=x-w*width/2,right=x+w*width/2
  if(gate>.02){
    const shift=-skew*d*w*.44
    p.fade(gate,()=>{
      p.shape([left,y-1,right,y-1,right+shift,y+10,left+shift,y+11,left,y-1],'#78553542',0,1,0)
      p.line([left-1,y+1,x,y-1,right+4,y],2.42,'#51321ea1')
    })
  }
  p.group(x,y,.019*skew*sin(t*PI),1,()=>{
    p.ctx.transform(width,0,skew*.41*d,h,0,0)
    p.ctx.translate(-x,-y)
    paint()
  })
}

export function popRoof(p,s,u){
  if(u>=.707)return skyline(p,s)
  stand(p,u,.403,.256,137,198,161,-.71,()=>{
    p.layer('improve:brick',()=>buildersYard(p),[19,26,203,191])
    stackSteam(p,s.t,ease(u,.54,.145))
  })
  stand(p,u,.463,.244,866,256,158,.76,()=>{
    p.layer('improve:depot',()=>depot(p),[773,89,196,202])
    flag(p,s.t,866,139,1.11)
  })
}

export function popYard(p,s,u){
  if(u>=.814)return yardLife(p,s)
  stand(p,u,.469,.245,132,299,150,-.98,()=>{
    p.layer('improve:plant',()=>warehouse(p),[10,142,201,187])
  })
  stand(p,u,.527,.273,195,315,68,.93,()=>{
    p.layer('improve:crane',()=>crane(p),[137,105,168,230])
    hoist(p,s.t)
  })
  stand(p,u,.553,.226,818,361,144,.45,()=>{
    p.layer('improve:stock',()=>supplies(p),[276,213,699,201])
  })

  // The workers step off the sheet at a different tempo than the machinery.
  const q=ease(u,.589,.214)
  if(q>0)p.group(133+47*q,334+26*q-12*sin(q*PI),-.1*sin(q*PI),q+.115*sin(q*PI),()=>{
    p.ctx.translate(-180,-360)
    carriers(p,s,null,-8*(1-q))
  })
  const a=ease(u,.603,.211)
  if(a>0)p.group(838-72*a,242+105*a-4*sin(PI*a*3),-.097*sin(PI*a),a+.132*sin(a*PI),()=>{
    p.ctx.translate(-766,-347)
    forklift(p,s)
  })
}
