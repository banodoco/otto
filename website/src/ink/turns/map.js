// Take the drawing off the easel. The route and the yellow boat are
// registration marks. They never leave the paper, even as the banks rise.
import {ease,ramp,mix} from '../paths.js'
import {elapsed,timings,visionTime} from '../timing.js'
import {boarding,runners,saucer,runAcross,unroll} from './map-runners.js'
import {floor,presenter} from '../scenes/vision.js'
import {easel,book,caption,header,landscape,traveler,boat,surfaceAt,river,voyage,afloat} from '../scenes/vision-board.js'
import {roller,bank,ground,water} from '../scenes/plan-valley.js'
const {sin,cos,PI,max,min}=Math

function stand(p,s,u,hit){
  const {C,group}=p
  const r=ease(u,.01,.305)
  if(r<1){
    const k=1-r
    const x=570+17*sin(r*PI),y=mix(232,303,r)
    group(x-570*k,y-232*k,0,k,()=>{
      p.layer('map:easel',()=>easel(p,{bare:true}),[76,0,878,475])
    })
    for(let i=0;i<3;i++){
      const drift=ease(u,.032+i*.037,.235)
      const z=1-drift
      if(z<=0)continue
      book(p,mix([124,132,143][i],330,drift),mix([431,406,381][i],343,drift)-16*sin(drift*PI),[.039,-.012,.004][i]-.27*sin(PI*drift),
        [1.07,1.02,.96][i]*z,[C.blue,C.gold,C.red][i],[C.sky,C.sun,C.coral][i])
    }
    caption(p,s,1-ease(u,0,.137))
    const fold=ease(u,0,.3)
    const size=1-fold
    if(size>.003){
      const x=mix(202,421,fold),y=mix(377,257,fold)-76*sin(PI*fold)
      group(x,y,.23*sin(PI*fold),size,()=>group(-202,-377,0,1,()=>presenter(p,s.t,hit,1,s)))
    }
  }
}

function page(p,q){
  const {C,line,shape}=p
  const curl=sin(q*PI)
  const l=mix(338,316,q),r=mix(875,893,q),y=mix(50,198,q)
  const x=mix(270,245,q),end=mix(820,904,q)
  const base=mix(396,414,q)-25*curl
  const d='M'+l+' '+y+' Q'+(630+40*curl)+' '+(y-curl*46)+' '+r+' '+(y-3)+
    ' Q'+(r+15*curl+(end-r)/2)+' '+(y+(base-y)*.57)+' '+end+' '+(base+6*(1-q))+
    ' Q562 '+(base-19*curl)+' '+x+' '+base+' Q'+((l+x)*.5-16*curl)+' '+((base+y)*.5)+' '+l+' '+y+' Z'
  const shade=sin(q*PI)
  if(shade>.005){
    const slip=21*shade
    const under=[x,base,x+slip,base+8*shade,end,base+6*(1-q)+slip*.45,end+8*shade,base+6*(1-q),r+slip*.45,y+slip*.15,r,y-3,x,base]
    shape(under,'#ead2b1',3.4)
    p.hatch(under,5,-.83,1.08,'#5126117e')
  }
  shape(d,C.cream,4.4,1,.43)
  if(q>.015){
    p.clip(d,()=>{
      // A warm underside and the crease where the file becomes a plan.
      const centre=595-23*q
      const shadow=42*shade
      if(shadow>1){
        shape([centre,y-18,centre-shadow,y-14,centre-12-shadow,base+5,centre-14,base+4,centre,y-18],'#86580f15',0,1,0)
        line([centre,y-19,centre-14,base],1.6,'#76522e66')
        line([centre+4,y-19,centre-9,base],3.7,'#fffdf291')
      }

      for(let i=0;i<23;i++){
        const a=i/22
        line([mix(l,r,a),y-21,mix(x,end,a),base+6],1.13,'#80563357',ramp(q,.065+i*.009,.48))
      }
      for(let i=0;i<14;i++){
        const v=mix(y+17,base,i/14)
        line('M217 '+v+' Q548 '+(v-37*curl)+' 950 '+v,1.12,'#80563352',ramp(q,.1+i*.019,.49))
      }
    })
  }
  const roll=ease(q,.12,.87)
  if(roll>0)p.group(x-45*.71,base,0,.71,()=>{
    p.ctx.scale((end-x)/659,1)
    p.ctx.translate(0,-584)
    roller(p,584,roll*.329)
  })
  if(q<.67)p.group(0,y-50,0,1,()=>header(p,1-ramp(q,0,.45),1-ease(q,.11,.44)))
  const corner=30*ease(q,.67,.33)
  if(corner>0){
    line([l-11,y+9,l,y-corner*.5,l+2,y],2.65)
    line([r-30,y,r-12,y-3,r-4,y-corner*.48,r,y+2],2.9)
  }
}

function terrain(p,q,tide) {
  const {line,C}=p
  const w=ease(q,.1,.76)
  if(w>0){
    // Blue pigment meets each graphite edge. The wet strip spreads both
    // upstream and downstream out of the original waterline.
    const top=343-w*97,bottom=372+25*w
    const channel='M'+(443-16*w)+' '+top+' Q564 '+(top-6*w)+' '+(680+24*w)+' '+top+
      ' L'+(681+22*w)+' '+bottom+' Q560 '+(bottom-3)+' '+(441-17*w)+' '+bottom+' Z'
    p.clip(channel,()=>p.group(213,0,0,.71,()=>{
      water(p,tide)
      if(w>.45)ground(p,0)
    }))
  }
  if(q<=.1)return
  for(const side of [0,1]){
    const f=ease(q,.097+side*.051,.82)
    if(!f)continue
    const pivot=side?643:368
    const x=mix(side?693:450,213+pivot*.71,f)
    const y=mix(373,392,f)
    p.group(x,y,0,.71,()=>{
      // The three cut courses are still folded flat. Their hinges begin
      // to release once the roll and ink have reached the phone-side edge.
      p.ctx.scale(.82+.18*f,.035+f*.965)
      p.ctx.translate(-pivot,-552)
      p.layer('map:base:'+side,()=>bank(p,0,side),[side?608:62,307,348,280])
    })
  }
}

function inkStudy(p,s,q,hit,tide=0){
  const duration=(timings[1].cue-.026)*timings[1].duration
  const ahead=q*duration
  const t=s.t+ahead
  const flow=s.still?0:ease(t,2.76,.52)*(1-(s.leave||0))
  const surface=surfaceAt(t,flow)
  const left=1-ease(q,.27,.54)
  if(left>0)p.fade(left,()=>{
    p.layer('map:banks',()=>landscape(p,1,true),[288,209,544,175])
    river(p,t,surface,flow)
  })
  terrain(p,q,tide)
  const y=219-.32*q
  for(let i=0;i<11;i++) {
    const x=457+25*i,base=y-3*sin(i*.29)
    p.line([x,base,x+12+sin(i),base+cos(i)*.5],4.7-.91*q)
  }
  p.line([721,y,739,y,723,y-11,739,y,723,y+11],4.83-1.11*q)
  const tug=voyage({...s,t},hit+ahead,flow)
  // Detached steam remembers where the stack was on the unfolding page.
  const project=(pose,ago=0)=>{
    const r=max(0,q-ago/duration)
    const x=mix(pose.x,562.2,r),y=mix(pose.y,345.1,r)
    const angle=mix(pose.angle,.023*sin(s.t*3.2),r)+.066*sin(PI*2*r)
    return {x,y,angle,scale:1-.19*r}
  }
  const pose=project(tug)
  // As the river opens, keep its six central waves against the hull.
  // Tuck the outer ends into the wake where the old banks disappear.
  const shorten=ease(q,.11,.62)
  const wake=!shorten?surface:surfaceAt(t,flow,(i,u,v)=>{
    const n=max(0,min(12,i-4))
    const side=n%2===0?0:n%4===1?-1:1
    return mix(u,pose.x-81+n*13-side,shorten)+' '+mix(v,pose.y+side*5,shorten)
  })
  const steam=mix(tug.steam,.77,q)
  afloat(p,{...tug,...pose,project,steam},wake,1-ease(q,.35,.55))
  p.line(wake,4.4-1.37*q)
}

// Come back from any point in the meeting. Retract the hook and put the
// drawing back in the paper before rolling it up. Idle time, even a minute
// of it, must never be played back at speed.
function putAway(raw,high){
  const rolled=elapsed(1,1)
  const early=!high.arrival&&high.t<1.16
  const rest=early?1.16:high.t
  const duration=.354*ease(rest,rolled,1.66)+(early?.105:0)
  const u=min(1,raw/(1-duration))
  const motion=min(rest,elapsed(1,u))
  // Keep the tide, wind and gentle sways on the time they reached.
  // The paper can fold from its last key pose without resetting the river.
  const top=min(2.58,rest)
  const tide=rest-top
  const pause=tide?.108:0
  const pack=tide?ease(1-raw,0,pause):0
  let t=motion
  if(u===1&&duration>0){
    if(early)t=mix(rest,high.t,ease(raw,1-duration,duration))
    else if(raw>1-pause)t=rest
    else {
      // Save the larger part of this beat for Red’s hop into the ink.
      // The tape has much less distance to go once the hook is released.
      const q=ramp(raw,1-duration,duration-pause)
      const print=min(2.1,top)
      const split=1-.6*(top-print)/.48
      t=q<=split?mix(motion,print,ease(q,0,split)):mix(print,top,ease(q,split,1-split))
    }
  }
  return {u,t,tide,pack,ambient:t+(t<=top?tide:0),leave:tide?pack:ease(1-raw,0,.18)}
}

export function draw({show,ink,low,high,u,back}) {
  if(u===0)return show(0)
  if(u===1)return show(1)
  const raw=u
  const rewind=back?putAway(raw,high):null
  const t=rewind?rewind.t:high.t
  if(rewind)u=rewind.u
  const hit=low.action==='tug'?low.since:Infinity
  const v={...low,t:visionTime(low.t,u)}
  const f=ease(u,.026,timings[1].cue-.026)
  if(u<.32)ink(p=>p.fade(1-ease(u,0,.32),()=>floor(p)))
  if(u<.6)ink(p=>runners(p,v,u,t,hit,true))
  if(f<1)ink(p=>{
    stand(p,v,u,hit)
    if(f>0)page(p,f)
    else header(p)
    if(v.t<2.67){
      landscape(p,v.t)
      traveler(p,v.t,v)
      boat(p,v,hit)
    }else inkStudy(p,v,f,hit,rewind?.tide)
  })
  if(f>=1){
    show(1,null,1,{
      t,labelTime:back?high.t:t,arrival:high.arrival||high.t>1.17||u<.95,board:boarding(u),
      leave:rewind?.leave??high.leave,pack:rewind?.pack,ambient:rewind?.ambient,
      unpluck:back?ease(1-raw,0,.108):0
    })
  }
  if(u<.96)ink(p=>{
    if(v.t>=2.67)runAcross(p,u,t,v)
    unroll(p,v,u,t,f)
    if(u<.862)runners(p,v,u,t,hit,false)
    saucer(p,v,u,t)
  })
}
