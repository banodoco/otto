import {ease,mix} from '../paths.js'
import {tape} from '../scenes/plan.js'
import {crew,fist,foremanPose,proposal,traveler} from '../scenes/plan-crew.js'
import {bridge,commuter,flag} from '../scenes/review-span.js'
import {ascent} from './raise-valley.js'

const {sin,cos,PI,max}=Math
const bow=v=>sin(PI*v)

// The hook and reel define the deck, including the recoil. Keep the two
// ends in local coordinates for the hands all the way up the banks.
export function survey(v,a){
  const q=ascent(v),pull=ease(v,.14,.245)
  const impact=ease(v,.29,.104)-ease(v,.394,.156)
  const reelX=mix(a.reelX,250,pull)
  const reelY=mix(a.reelY,104,q)+4*bow(pull)
  const hook=mix(a.tipX,749,pull)
  const height=mix(a.tipY,104,q)
  const close=ease(v,.523,.135)
  const tipX=mix(hook,reelX+20,close)
  const tipY=height-24*bow(close)
  const sag=a.sag*(1-pull)+27*bow(pull)-20*impact+18*bow(close)
  return {...a,reelX,reelY,tipX,tipY,hook,height,sag,close,impact,q,pull:1,
    shake:a.shake*(1-pull),hit:pull>.34?Infinity:a.hit}
}

export function lineUp(p,s,v,m){
  if(m.close<1)tape(p,s,m)
  if(m.close>0&&m.close<1){
    const a=bow(m.close)
    p.group(m.tipX,m.tipY,0,a,()=>{
      p.line('M14 -8 Q42 -12 70 -4 M23 3 Q34 1 43 2',2.9)
    })
  }
}

// A heavy block springs up against the underside of the tape. Its
// original eight corners are still the eight corners of the final T.
const planFace=crew.red.front.map(([x,y])=>[x-666,y-536])
const spanFace=[[-229,-29],[238,-29],[238,32],[46,32],[44,102],[-57,102],[-58,32],[-229,32]]
function cut(p,stretch,lunge){
  const {C,shape,hatch,line}=p
  const face=planFace.map(([x,y],i)=>[
    mix(x,spanFace[i][0]+(i===0||i===7?-1:i===1||i===2?1:0)*lunge,stretch),
    mix(y,spanFace[i][1],stretch),
  ])
  const [ul,ur,r,s,f]=face
  const upper=[ul,[ul[0]+mix(31,22,stretch),ul[1]-20-3*stretch],
    [ur[0]+mix(31,-23,stretch),ur[1]-20-3*stretch],ur,ul]
  for(const [a,b] of [[ur,r],[s,f]]){
    const dx=31*(1-stretch)
    if(dx<.9)continue
    const plane=[a,[a[0]+dx,a[1]-20],[b[0]+dx,b[1]-20],b,a]
    shape(plane,'#df3e26',3.65)
    hatch(plane,4.35,-.92,1.34,'#251917ba')
  }
  shape(upper,C.coral,3.8)
  line([ul[0]+7,ul[1]-4,ur[0]-10,ur[1]-5],2,'#ffe9cc')
  shape([...face,ul],C.red,4.4)
  if(stretch>.52)for(let j=0;j<7;j++){
    const q=ease(stretch,.52,.45)
    const x=ul[0]+7+j*9,y=ur[0]-61+j*9
    line([x,25,x+6,15],1.28,'#984126',q)
    line([y,26,y+6,17],1.28,'#984126',q)
  }
}

export function foreman(p,s,a,v,m,high,state) {
  const {C,line,group,ease,mix}=p
  const spring=ease(v,.104,.25)
  const crouch=ease(v,0,.104)-ease(v,.104,.118)
  const stretch=ease(v,.34,.237)
  const grab=ease(v,.114,.201)
  const land=ease(v,.551,.097)
  const drop=8*bow(land)
  if(spring===0){
    group(650,656,-.043*crouch,1,()=>{
      p.ctx.scale(1+.077*crouch,1-.142*crouch)
      p.ctx.translate(-650,-656)
      proposal(p,s,a,'actor')
    })
    return
  }
  if(land===1)return bridge(p,max(.87,high.t),state,0)
  const pose=foremanPose(p,s,a)
  const x=mix(666+120*pose.tilt-3.3*crouch,505,spring)+10*bow(spring)
  const y=mix(536-pose.hop,.5*(m.reelY+m.height)+m.sag+45,spring)+drop
  const lean=(pose.tilt-.043*crouch)*(1-spring)-.195*bow(spring)+.011*bow(stretch)
  const tall=1-.142*crouch+.1*bow(spring)-.083*m.impact-.035*bow(land)
  if(spring<.56){
    group(650,656,0,1-ease(spring,0,.56),()=>{
      p.hatch('M-97 -8 L-33 -30 L81 -9 L95 4 L38 19 L-37 11 Z',5,-.46,1.17,'#402614a3')
      p.hatch('M-85 -4 L22 -13 L53 -1 L31 11 L-32 7 Z',4.8,-.49,1.13,'#291c13ab')
    })
  }
  if(grab>.07&&spring<1){
    group(x,y,lean,bow(spring),()=>{
      line('M-36 145 L-25 168 M-25 132 Q-17 153 -4 178 M15 137 L25 157',3.15)
    })
  }
  group(x,y+crouch*16.5,lean,1,()=>{
    p.ctx.scale(1+.077*crouch,tall)
    cut(p,stretch,8*bow(land))
    const look=pose.look*(1-grab)
    const squint=ease(v,.305,.04)-ease(v,.356,.049)
    const blink=squint+.83*bow(land)
    const dx=mix(mix(-.43,.93,look),0,stretch)
    const dy=mix(mix(-.89,.38,look),.23,stretch)
    group(3*dx*(1-stretch),3*dy*(1-stretch),(.19-.12*look)*(1-stretch),1,()=>{
      p.eyes(0,0,mix(13.6,18.3,stretch),dx,dy,blink,.33*pose.proud*(1-grab))
      for(const side of [-1,1]){
        const xx=side*14
        line([xx-7,-19-2*side,xx,-21-2*side,xx+7,-19-2*side],2.65,C.ink,1-stretch)
      }
    })
  })
  // Both mitts hook over the ruler and run outwards to its stops.
  // Leave them for the next pass so the brass tape occludes the arms.
}

export function grip(p,s,a,v,m){
  if(v<=.104||v>=.566)return
  const pose=foremanPose(p,s,a)
  const spring=ease(v,.104,.25)
  const grab=ease(v,.119,.23)
  const stretch=ease(v,.34,.237)
  const release=ease(v,.487,.052)
  if(release>=1)return
  const x=mix(666+120*pose.tilt,505,spring)+10*bow(spring)
  const rail=.5*(m.reelY+m.height)+m.sag
  const y=mix(536-pose.hop,rail+45,spring)+17*(1-ease(v,.104,.118))
  for(const side of [-1,1]){
    const from=x+side*(35+139*stretch)
    const reach=side<0?-45:41+74*pose.point
    const stop=505+side*(92+128*stretch)
    const k=(stop-m.reelX-16)/(m.tipX-m.reelX-16)
    const hook=mix(m.reelY,m.tipY,k)+4*k*(1-k)*m.sag
    const xx=mix(mix(x+reach,stop,grab),from,release)
    const yy=mix(mix(y+60,hook,grab)-26*bow(grab),y+22,release)
    const elbow=mix(98,132,grab)+124*stretch
    const bend=mix(y+47,rail+36,grab)
    p.line('M'+from+' '+(y+22)+' Q'+mix(x+side*elbow,from,release)+' '+bend+' '+xx+' '+yy,3.95*(1-release*.6))
    fist(p,xx,yy,side<0?.35:PI-.35,p.C.cream,(.86+.25*grab)*(1-release))
  }
}

export function impact(p,v){
  const bump=ease(v,.565,.048)-ease(v,.648,.065)
  if(bump<=0)return
  flag(p,264,135,-1,.86,bump)
  flag(p,756,136,.95,.86,bump)
}

// The traveler's shoes stay on the lip until the tape is released. The
// satchel lags behind the little step up to the new deck.
export function climber(p,s,a,v,m,high,state){
  const q=ease(v,.512,.204)
  if(q>=1){
    const t=.76+(max(.76,Math.min(2.5,high.t))-.76)*ease(v,.713,.262)
    return commuter(p,t,0,state)
  }
  const {C,group,line,shape,oval,mix}=p
  const z=1-m.q*.29
  if(!q){
    return group(m.hook,m.height,0,z,()=>{
      p.ctx.translate(-a.tipX,-a.tipY)
      traveler(p,s,{...a,noSocks:true,shake:m.shake})
    })
  }
  const k=sin(PI*q)
  const startX=m.hook+(721-a.tipX)*z
  const startY=m.height+(304-a.tipY)*z
  const x=mix(startX,716,q)+14*k,y=mix(startY,105,q)-19*k
  const n=mix(z,.81,q)
  group(x,y,-.13*k,n,()=>{
    const hip=mix(25,4,q),head=mix(68,-5,q),neck=mix(56,-3,q)
    const body=mix(-26,-38,q)
    for(const side of [-1,1]){
      const foot=mix(side<0?-26:22,side*7.4,q)
      const lift=side<0?15*k:4*k
      line([hip,body,(hip+foot)*.5-6,-16-10*k,foot,-lift,foot-8,-lift-1],4.7)
    }
    const bagX=mix(49,17,q)+21*k
    line([neck,-61,bagX+8,-48,bagX,-37],3.7)
    group(bagX,-39+6*k,.25-.55*q-.6*k,1,()=>{
      shape('M-11 -7 L12 -8 12 11 -10 12 Z','#ffce83',3.5)
      p.dot(1,-1,2.1)
    })
    line([hip,body,neck,-63],5.4)
    line([neck,-61,neck-16,-47-5*k,mix(14,-23,q),mix(-59,-41,q)],3.7)
    group(head,mix(-91,-84,q),.14-.14*q,1,()=>{
      const r=mix(28,20,q)
      oval(0,0,r,r,C.white,3.9)
      line('M0 '+(-r)+' Q-5 '+(-r-14)+' '+mix(14,0,q)+' '+(-r-11),3.7)
      const eyes=1-ease(q,.38,.55)
      if(eyes>.1)p.eyes(-7,0,7.36*eyes,-.84,.35,k*.6)
      const dot=2.9*ease(q,.17,.48)
      p.dot(-3,-1,dot);p.dot(-13,-2,dot)
      line([-11,10,-4,10],2.5)
    })
  })
}
