import { ease, mix } from '../paths.js'
import { agent, mail } from '../scenes/world-people.js'
import { sides, nib } from '../scenes/world-pen.js'
import { click, seed } from './port-growth.js'

const {sin,cos,abs,max,PI}=Math

// Six or eight footfalls in a short journey. Plant a foot, pivot over
// it, lift the heel and transfer the weight. The last stride stops short.
export function run(p,t,x,y,h,id,dir,q,opt={}){
  const step=(opt.steps||7)*q*PI
  const motion=sin(PI*q)**.55
  const trail=sin(PI*q)
  const tip=sin(step)
  const bow=.1*motion-.165*sin(PI*ease(q,.79,.21))
  const sx=x+dir*motion*tip*h*.038
  const sy=y-h*motion*(.037+.034*cos(step))
  const kick=max(0,abs(tip)-.24)
  if(trail>.06){
    const len=h*trail
    for(let i=0;i<2;i++){
      const a=sx-dir*h*.6
      const b=sy-h*(i?.19:.064)
      const line=[a,b,a-len*dir*(i?.22:.41)*kick,b+kick*(i?-1:1)]
      nib(p,line,2.52,p.C.cream)
      nib(p,line,1.14,p.C.ink)
    }
  }
  agent(p,t,sx,sy,h,id,dir,{...opt,step,motion,lean:bow,up:-.13-.36*trail})
}

function arc(p,x,y,u,v,q,k) {
  const leap=sin(q*PI)
  mail(p,mix(x,u,q),mix(y,v,q)-leap*37,k+.25*leap,.25*sin(2*PI*q))
}

// One letter comes off the rail and lands at the foot of the stairs.
// The same white runner takes the chair under the little parasol.
export function relay(p,s,d,hand){
  const t=s.relayAt??s.t, rise=ease(t,1.34,.26), runUp=ease(t,1.51,.76)
  const turn=ease(t,2.26,.41),sit=ease(t,2.69,.2)
  const path=ease(t,1.21,.97)
  const x=500+50*Math.sqrt(path)*(1-runUp)+10*runUp-67*turn+8*sin(runUp*PI)
  const y=483-147*path-43*turn
  const h=mix(32,23,runUp)*rise
  if(!rise)return
  if(sit===1)return agent(p,s.t,443,293,23,'white',1,{role:'mug'})
  const dash=.63*runUp+.37*turn
  run(p,s.t,x,y,h,'white',sit>.3?1:-1,dash,{role:sit>.17?'mug':'offer',steps:11})
  // An unfinished handoff can come back down the steps. Once the copy
  // is inside, leave it there. The courier takes a new one from a pocket.
  if(s.action||s.returning&&s.t>2.4)return
  const pass=ease(t,1.36,.33)
  const knock=ease(t,2.08,.32)
  if(pass>0&&pass<1){
    const [a,b]=hand(s.t)
    arc(p,a,b,x-17,y-h*.64,pass,.887)
  }else if(pass&&knock<1) {
    const heldX=x-h*.55,heldY=y-h*.64
    const scale=1-ease(knock,.67,.33)
    mail(p,mix(heldX,500,knock),mix(heldY,310,knock)-12*sin(knock*PI),.9*scale,.19*sin(dash*PI*11))
  }
  click(p,500,311,1,sin(PI*ease(t,2.22,.25)),11)
}

// Two crews race away from the same landing. A foot always arrives
// after its arch. On the way back they join the usual walking circuit.
export function branches(p,s,d){
  const {t}=s
  for(const dir of sides){
    const phase=t*.64*dir+dir*.6
    const home=cos(phase)*dir
    const a=sin(phase)*48, b=sin(phase)*39
    for(const upper of [false,true]){
      const q=upper?d.north:dir<0?d.west:d.east
      if(q<=0)continue
      const k=upper?21:28
      const id=upper?(dir>0?'red':'blue'):(dir>0?'blue':'gold')
      const role=upper?'carry':'mail'
      const age=t+(upper?-dir:dir)
      const walk=upper?b:a
      const x0=500+dir*(upper?152:137),y0=upper?240:361
      const X=x0+walk,Y=y0+walk*walk*(upper?.005:.006)
      const depart=upper?2.75:dir<0?2.17:2.33
      const t0=d.t-depart
      const trip=ease(t0,0,upper?.77:.79)
      const slow=ease(t0,1.015,.58)
      const feet=ease(t0,.84,.17)
      // Measure from the outside pier. The west runner climbs with
      // the deck until the harbour roof reaches its final height.
      const span=mix(-62,58,trip)
      const x=500+dir*((upper?152:132)+81+q*(span-81))
      const lift=upper&&dir<0?d.slope*(81-span):0
      const y=(upper?256:378)+Math.sqrt(q)*(-29+.0061*span*span+lift)
      if(slow===1){
        agent(p,age,X,Y,k,id,home,{step:t*(upper?5:7),motion:abs(cos(phase)),role})
      }else if(t0>0){
        const scale=ease(t0,0,.15)
        const place=mix(x,X,slow),level=mix(y,Y,slow)
        const forward=feet<.48?dir:home
        const send=ease(t0,.69,.28)
        const jump=sin(PI*ease(t0,.83,.21))
        const offer=upper||send===0||slow>.8?role:'offer'
        const path=.75*trip+.25*slow
        run(p,age,place,level-jump*5,k*scale,id,forward,path,{role:offer,steps:9})
        if(send>0&&send<1&&!upper){
          arc(p,x+dir*18,y-16,x+dir*59,y-38,send,.67*(1-ease(send,.72,.28)))
        }
        click(p,x+dir*13,y-25,dir,jump,7)
      }
    }
  }
}
