import { ease, mix } from '../paths.js'
import { carriers } from '../scenes/improve-works.js'
import { builder, walkerPose, walker } from '../scenes/improve-crossing.js'
import { hold } from '../scenes/improve-crew.js'
import { upFront, visit } from '../scenes/improve-owner.js'
import { schedule, survey } from '../scenes/world-crossing.js'
import { sides, mirror, nib, foot } from '../scenes/world-pen.js'
import { blink, traveler, agent, mail, hardHat } from '../scenes/world-people.js'
import { seed,click } from './port-growth.js'

const { PI,cos,sin,abs,max,atan2,hypot,round }=Math

// Swing the plank end for end. Blue ducks behind red as the plan
// unrolls over the plank, then they lower it together to read it.
export function porters(p,u,lens,low,high){
  const turn=ease(u,.12,.58), move=ease(u,.012,.81)
  if(!move)return carriers(p,low)
  if(move===1)return lens.at(p,()=>survey(p,high.t))
  const t=low.t+.86*u, run=.5+.5*sin(t*.253-.95)
  const {C,shape,line}=p
  const xa=136+run*88, ya=360+6*run
  // When the plank is still near the end of the pier, take a longer
  // first stride. This leaves the outside of the bend free for the post.
  const across=max(0,191-xa)*sin(PI*ease(u,.146,.414))
  const x=mix(xa,lens.X(292),move)-18*sin(PI*move)+across+22*sin(PI*ease(u,.277,.327))
  const y=mix(ya,lens.Y(664),move)
  const half=mix(54,lens.k*43,move), swing=sin(PI*turn)
  const depth=39*swing
  const at=d=>[x+d*half*cos(PI*turn),y+d*depth+6*d*lens.k*move]
  const [rx,ry]=at(-1), [bx,by]=at(1)
  const old={}
  const steps=move*PI*7
  carriers(p,{...low,t},(dir,porter)=>{old[dir]=porter},steps)
  function worker(dir){
    const [a,b]=at(dir)
    const z=mix(1,lens.k*1.625,move)*(1+dir*swing*.105)
    if(turn<.47){
      p.group(a,b,-.097*dir*swing,z,()=>{
        old[dir]()
        line([-dir*5,-32,-dir*18,-19,-dir*17,-23],2.65)
        const crown=ease(turn,.086,.31)
        seed(p,0,-49,crown,()=>p.group(0,-1,-.027,1.73,()=>hardHat(p)))
        click(p,dir*22,-64,dir,sin(PI*crown),7)
      })
    }else{
      const k=ease(turn,.47,.42)
      const stride=1-ease(move,.78,.22)
      const age=dir<0?.52:0
      agent(p,high.t+age,a,b,z*32,dir<0?'red':'blue',dir,{
        hat:true,lean:dir*.1+stride*.088,up:dir<0?.7:.9,role:'map',
        step:steps+dir*.42,motion:stride,profile:.19+.81*k,
      })
    }
  }
  worker(-1)
  // At the narrowest part of the turn, the nearest shoulder takes
  // the weight. The plank passes behind the blue porter's head.
  const shoulder=swing>.54
  if(!shoulder)worker(1)
  const roll=ease(u,.37,.31)
  const lift=mix(24,lens.k*15,move)+9*swing
  const width=hypot(bx-rx,by-ry)*.5
  const angle=atan2(by-ry,bx-rx)
  const landing=-.05+.05*sin(high.t*1.1)
  p.group(x,y-lift,mix(angle,landing+PI,roll),1,()=>{
    const w=width*.903,h=5.5+move*3
    if(roll<1){
      shape([-w,-h,w,-h,w,h,-w,h,-w,-h],'#e3ac63',2.4)
      line([-w+6,-2,w*.15,-3,w-9,-1],1.33,'#845121')
    }
    const a=width*.74
    if(roll){
      const size=mix(1,lens.k,move)
      p.group(0,0,PI,size,()=>{
        const r=mix(11,32,roll)
        const h=14*roll
        shape('M'+(-r+7)+' '+(-h)+' Q2 '+(-h+4*roll)+' '+r+' '+(-h-3*roll)+' L'+(r-9)+' '+h+' Q-11 '+(h+6*roll)+' '+(-r-3)+' '+(h-4*roll)+'Z',C.white,1.72)
        line([-22,-8,19,-9,15,7,-27,6,-22,-8],.85,'#4d7cc4',roll)
        line([-7,-8,-12,6,6,6,10,-8],.85,'#4d7cc4',roll)
        line([-23,-4,18,-5],.72,'#4d7cc4',roll)
        line([-25,0,17,0],.73,'#4d7cc4',roll)
      })
    }
    for(const dir of sides){
      const xx=dir*mix(a,27*lens.k,roll)
      const yy=9*lens.k*roll
      if(roll<1)line([dir*width,-8,dir*width,6,xx,yy],2.42)
      p.oval(xx,yy,mix(4.7,3.59*lens.k,roll),mix(4.43,2.85*lens.k,roll),C.cream,2.14)
      line([xx-2,yy,xx+2,yy],1.13)
    }
  })
  if(shoulder)worker(1)
  click(p,x+36*lens.k,y-lift-17*lens.k,1,sin(PI*ease(u,.525,.192)),10)
}

// Both walk cycles are specified at the feet. Count half-steps between
// them, let the traveller turn to follow the post, and let the satchel lag.
function crossingOnFoot(p,low,t,u,lens,offset,dir,pace,profile,front=false) {
  // If interrupted at the guide, come up the ramp first. The same
  // pose passes behind the crane before resuming the crossing.
  if(visit({...low,leave:0})){
    low={...low,leave:ease(u,0,.29)}
    u=max(0,(u-.29)/.71)
  }
  if(upFront(low)!==front)return
  const pitch=458/342
  const start=walkerPose(p,low)
  const a=500+(start.a-500)/pitch,b=413+offset
  const q=ease(u,.03,.77), stride=ease(u,.035,.83)
  const x=mix(a,b,stride)
  const y=mix(512-33/pitch,481,q)
  const end=offset*PI/21*dir
  const cycles=max(1,round(abs(a-b)/43))
  const step=mix(start.step,end+2*PI*(cycles+round((start.step-end)/(2*PI))),stride)
  const look=1-ease(t,1.6,1.4)
  if(!q)return p.group(500-500/pitch,512-119/pitch,0,1/pitch,()=>walker(p,low,front?hold(p,low):null))
  if(stride===1)return p.group(x,y,0,1,()=>{
    mirror(p,dir)
    traveler(p,t,0,0,end,pace,look)
  })
  const way=b<a-19?-1:1
  const ahead=mix(mix(start.dir,way,ease(u,.09,.18)),dir*profile,ease(u,.51,.23))
  const turn=sin(PI*stride)
  const speed=mix(1,pace,q)+turn*(1-pace)*q
  const kick=sin(step),bob=abs(cos(step))*speed*mix(1.82,2.8,q)
  const k=mix(1/pitch,1,q)
  const {line,dot,shape,C}=p
  p.group(x,y,0,k,()=>{
    foot(p,0,0,19,3.2)
    for(const side of sides){
      const swing=side*kick*speed
      const lift=max(0,-cos(step)*side)*7*speed
      const a=side*6*q+swing*12
      nib(p,[0,-23-3*q-bob,a*.55+lift,-13-lift,a,-1.7-lift],3.05)
      nib(p,[a,-1.46-lift,a+5.23*ahead,-1.46-lift-swing*1.7],3.64)
    }
    p.group(0,-bob,.038*kick*q,1,()=>{
      const arm=-9.2*kick*speed
      const wave=mix(start.reply,max(0,1-abs(t-1.67)/1.07),q)
      const hand=ahead*(10+arm+wave*(11-arm+wave*sin(t*16)*5)),base=-28+3*speed*kick-wave*27
      nib(p,[2,-46,10*ahead+.66*arm,-34-7*wave,hand,base],2.58)
      p.oval(hand,base,2.25,2.45,C.cream,1.74)
      shape([-2,-46,2,-47,6,-27,-3,-26,-2,-46],C.white,2.71)
      const bag=-11*ahead+5*sin(PI*2*stride)
      line([4,-45,bag,-34],2.1)
      p.group(bag,mix(-27,-32,q),ahead*(-.32+speed*.25*sin(step-.46)),1,()=>{
        shape('M-9 -6 L9 -6 11 8 -9 9Z','#efb466',2.03)
        line([-8,-5,-.4,2,9,-5],.97)
        dot(0,1.5,1.5)
      })
      nib(p,[ahead,-44,-10*ahead,-40,bag-arm*.24,-34],2.1)
      const tilt=mix(start.glance*.48,look*.24-.1*profile,q)-.27*turn
      p.group(3*ahead,-55-4*q,ahead*tilt+.03*sin(step),1,()=>{
        line('M-3 -12 C-10 -14 -8 -22 -3 -19 Q1 -17 -5 -12 M-3 -13 Q-3 -18 3 -18',1.9)
        p.oval(0,0,13.43,12.77,C.white,2.51)
        const tx=6*ahead,ty=-2+look*1.77*q-2.2*turn
        if(blink(t+1.52)*q<.5){
          dot(tx-3.4,ty+.4,1.48)
          dot(tx+3,ty,1.46)
        }else nib(p,[tx-3,-.2,tx+3,-.2],1.66)
        line([tx-2,5,tx,6,tx+3,4],1.44)
      })
    })
  })
}

export function returnFromGuide(p,u,lens,low,high) {
  if(u>=.29||!upFront({...low,leave:0}))return
  lens.at(p,()=>crossingOnFoot(p,low,high.t,u,lens,...schedule(high.t),true))
}

export function crowd(p,u,lens,low,high,back) {
  const {t}=high
  const [offset,dir,pace,profile]=schedule(t)
  const x=413+offset
  let caught=null
  const board=p.ctx.getTransform().inverse()
  const catchPost=(p,x,y,k,a)=>{
    if(u>=contact(back))mail(p,x,y,k,a)
    const m=board.multiply(p.ctx.getTransform())
    const point=m.transformPoint({x,y})
    const orientation=m.a<0?-1:1
    caught={x:point.x,y:point.y,k:hypot(m.a,m.b)*k,a:atan2(orientation*m.b,orientation*m.a)+a*orientation}
  }
  lens.at(p,()=>{
    const exit=ease(u,.015,.39)
    if(exit<1){
      const x=616+82*exit
      const y=486+53*exit*exit-16*sin(exit*PI)
      p.group(x,y,exit*.25,(1-exit**3)*342/458,()=>{
        p.ctx.translate(-655,-84)
        builder(p,{...low,t:low.t+u})
      })
    }
    const gold=ease(u,.332,.385)
    const white=ease(u,.29,.39)
    const look=1-ease(t,1.6,1.4)
    if(white)agent(p,t,mix(303,x-57,white),481+39*(1-white)**3,35*ease(u,.29,.141),'white',dir,{
      role:'carry',step:offset*.42*dir+4*PI*white,motion:mix(1,pace,white),profile,up:-.6,
      lean:.168*sin(PI*white),
    })
    crossingOnFoot(p,low,t,u,lens,offset,dir,pace,profile)
    const {face,up,reach,lean,jump}=postPose(u,back,dir*profile)
    if(gold)agent(p,t,mix(696,x+80,gold),480+54*(1-gold)**4,48*ease(u,.332,.121),'gold',face<0?-1:1,{
      role:'mail',step:offset*.32*dir+8*PI*gold,motion:mix(1,pace,gold),profile:abs(face),
      up:look*.3-.91*sin(gold*PI)+up,lean:.19*sin(PI*gold)+lean,reach,jump,
      letter:catchPost,
    })
  })
  return caught
}

function cubic(a,b,c,d,q) {
  const h=1-q
  return h*h*h*a+3*h*h*q*b+3*h*q*q*c+q*q*q*d
}

// Look down to the desk, turn through the chest, wind up and flick the
// wrist. On a return the walking direction may already be leftwards.
const contact=back=>back?.81:.895
function postPose(u,back,heading) {
  if(!back) {
    const follow=sin(PI*ease(u,.683,.21))
    const take=sin(PI*ease(u,.811,.154))
    return {face:mix(-1,heading,ease(u,.602,.119)),lean:-.09*follow,
      up:-1.21*follow,reach:.86*take}
  }
  const turn=ease(u,.86,.129)
  const face=mix(-1,heading,turn)
  const wind=sin(PI*ease(u,.816,.107))
  const snap=sin(PI*ease(u,.728,.159))
  const lower=.66*sin(PI*turn)*max(0,heading)
  return {face,lean:.109*snap-.18*wind,reach:1.75*snap-.83*wind-lower,
    up:.61*wind-1.11*snap,jump:2.9*snap}
}

// The send clears the near shoulder and the traveller's curl before
// falling into the moving hand. Back leaves that hand on a steeper arc.
export function letter(p,u,target,post,back) {
  const end=contact(back)
  const touch=sin(PI*ease(u,end-.042,.104))
  if(target&&touch>.005) {
    const side=back?-1:1
    click(p,target.x+side*22,target.y-13,side,touch,13)
  }
  if(u>=end)return
  const {C,line}=p
  const q=(u-post.u)/(end-post.u)
  const take=ease(u,.48,.21)
  const tx=mix(578,target?.x??578,take),ty=mix(249,target?.y??249,take)
  const A=t=>{
    if(t<.274) {
      const a=t/.274
      return [cubic(post.x,67,61,61,a),cubic(post.y,453,388,279,a)]
    }
    if(t<.61) {
      const b=(t-.274)/.336
      return [cubic(61,61,119,292,b),cubic(279,145,54,54,b)]
    }
    const r=(t-.61)/.39
    return [cubic(292,473,tx+(back?-15:76),tx,r),cubic(54,54,ty-158,ty,r)]
  }
  const [x,y]=A(q)
  const tilt=mix(post.a,take*(target?.a||0),q)-.93*sin(2*PI*q)-.11*sin(4*PI*q)
  const k=mix(post.k,mix(1.665,target?.k||1.665,take),q*(1.55-.55*q))
  const age=back?1-q:q
  const tail=.206*(1-ease(age,.81,.19))
  const path=f=>A(back?1-f:f)
  for(let f=max(0,age-tail);f<age-.053;f+=.021){
    const d=[...path(f),...path(f+.008)]
    line(d,3.54,C.cream)
    line(d,1.88,'#594333')
  }
  mail(p,x,y,k,tilt)
}
