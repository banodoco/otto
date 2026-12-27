import {ease,ramp,mix} from '../paths.js'
import {riverfront,flag,step,tugPose} from './review-span.js'
import {beat,take,cues,gaze,mugPose,evidence,dialogue} from './review-beats.js'
import {finding,tip} from './review-finding.js'
import {tapeMeasure} from './improve.js'
const {abs,sin,cos,PI,max}=Math

export const still=5.39
export const cursor={
  test:'Try the crossing again',
  fits:'“fits!” Send the walker across',
  boats:'“boats?” Try the tug',
}
export const favorite='gold'

// The boast buckles at the bottom, as if the air's gone out of it.
// Gold's much quieter question just draws back to the tip of its tail.
function balloon(fits,act){
  const phase=fits?act.boast:act.question
  const drop=1-act.presence*(1-ramp(phase,1,1))
  const ink=ramp(phase)
  const open=ink>.29&&drop<.4
  if(fits){
    const q=max(act.argue,.8*act.blue,act.proud)
    const fold=sin(PI*drop)
    return {ink,open,x:333+4*q-51*drop,y:407-4*q+71*drop+13*fold,
      a:-.05+.048*q-.26*drop,size:(1+.055*q)*(1-drop+.17*fold),height:1-.63*fold}
  }
  const q=max(act.annoyed,act.glare,act.reply)
  return {ink,open,x:851-4*q-69*drop,y:416-5*q+78*drop,
    a:.032-.051*q+.13*drop,size:(1+.062*q)*(1-drop),height:1}
}

export function spot(key,s){
  if(key==='hello')return [757,584,190,166]
  if(key==='test')return [505,215,463,277]
  const fits=key==='fits'
  const {open,x,y,size}=balloon(fits,cues(s))
  if(!open)return fits?[201,526,147,136]:[757,584,190,166]
  return [x,y-2,(fits?167:211)*size,(fits?105:111)*size]
}

function local(x,y,pose){
  const dx=x-pose.x,dy=y-pose.y,c=cos(pose.a),d=sin(pose.a)
  return [(dx*c+dy*d)/pose.size,(dy*c-dx*d)/pose.size]
}

function crossing(x,y,s){
  const pad=s.small?19:8
  const hit=(l,t,r,b)=>x>=l-pad&&x<=r+pad&&y>=t-pad&&y<=b+pad
  const {t,arrival}=s
  if(y>=0&&y<105&&(arrival||t>.5)){
    const walker=716-412*step(t,acting(s))
    if(hit(walker-27,12,walker+25,97))return 'walker'
  }
  if((arrival||t>1.17)&&hit(290,192,551,356)){
    const {x:cx,y:cy,a,closing}=tugPose(t,acting(s))
    const [u,v]=local(x,y,{x:cx,y:cy,a,size:closing})
    if(abs(u+27)<14+pad&&v>=-143-pad&&v<=-50+pad||
       abs(u+14)<45+pad&&v>=-64-pad&&v<=-29+pad||
       abs(u)<81+pad&&v>=-42-pad&&v<=4+pad)return 'tug'
  }
  if((arrival||t>.45)&&(hit(276,97,743,181)||hit(447,174,550,251)))return 'red'
  return ''
}

export function actor(x,y,s){
  if(s.still||speech(x,y,s))return ''
  if(y<425)return crossing(x,y,s)
  const pad=s.small?19:8
  const hit=(l,t,r,b)=>x>=l-pad&&x<=r+pad&&y>=t-pad&&y<=b+pad
  if(hit(113,472,264,659)||hit(57,581,167,684)||hit(119,655,221,691))return 'blue'
  if(x>705&&y>568){
    const mug=mugPose(cues(s))
    if(hit(mug.x-24,mug.y-29,mug.x+37,mug.y+24))return 'cup'
  }
  if(hit(678,516,872,652)||hit(742,652,820,679))return 'gold'
  return ''
}

function speech(x,y,s){
  if(y<350||y>499||(y>460&&x<266))return ''
  const pad=s.small?23:9
  const fits=x<510
  const pose=balloon(fits,cues(s))
  if(pose.open){
    const [u,v]=local(x,y,pose)
    const w=fits?81:103,h=(fits?51:55)*pose.height
    const tail=fits?-50:-66
    if((u/(w+pad))**2+((v+2)/(h+pad))**2<=1||
       v>=40&&v<=81+pad*.4&&abs(u-tail+(v-77)*.42)<10+pad)return fits?'fits':'boats'
  }
  return ''
}

export function pick(x,y,s={t:still}){
  const line=speech(x,y,s)
  if(line)return line
  if(y<380){
    const who=crossing(x,y,s)
    return who==='red'||who==='tug'?'test':''
  }
  if(x>235&&x<668&&y>432&&y<725){
    const pad=s.small?23:9
    const [u,v]=local(x,y,sheetPose(s))
    if(abs(u+.18*v)<119+pad&&abs(v)<89+pad)return 'test'
  }
  // Once the balloons are gone the speakers themselves can be asked
  // to make the same case. Keep their individual reactions to a poke.
  if(!s.still&&s.t>4.15&&y>460){
    const who=actor(x,y,s)
    if(who==='blue'||who==='gold'){
      const fits=who==='blue'
      if(!balloon(fits,cues(s)).open)return fits?'fits':'boats'
    }
  }
  return ''
}

function desk(p,withLetter=true,withLegs=true){
  const {C,shape,hatch,line}=p
  if(withLegs)for(const x of [115,844]){
    const a='M'+x+' 712 l33 0 -29 74 -33 0 Z'
    shape(a,C.stone,3.8)
    hatch(a,5,-.87)
    const b='M'+(x+10)+' 711 l29 0 43 75 -33 0 Z'
    shape(b,'#efd2aa',3.6)
    line([x+27,718,x+68,786],1.3,'#765c3a')
  }
  const front='M25 707 L974 706 974 743 Q502 746 24 741 Z'
  shape(front,'#f1d8b7',4)
  hatch(front,6,-.87,1.3,'#67421b61')
  shape('M25 709 L74 653 C325 646 678 648 928 654 L974 706 Q621 713 25 709 Z','#fff2dd',4)
  line('M70 696 C232 695 399 690 552 695 M660 672 Q815 668 932 673 M396 666 Q628 662 699 665',1.8,'#9b79544d')
  hatch('M42 706 L82 659 220 650 196 669 294 675 179 677 103 706 Z',7,-.49,1.4,'#754a294a')
  hatch('M221 687 Q340 671 518 668 Q701 653 866 670 L784 690 Q453 706 221 687 Z',8,-.52,1.6,'#754a2945')
  if(!withLetter)return
  brief(p)
}
export function brief(p){
  const {C,shape,line}=p
  // A working drawing came through the same envelope as the brief.
  shape('M206 694 L217 662 307 665 312 698 Z',C.red,3.25)
  line([217,662,256,685,306,665],3.05)
  line('M211 689 L235 675 M278 679 L303 695',1.48,'#981c12')
}

function coffee(p,t,state={cup:0,sip:0}){
  const {oval,shape,C,line,group}=p
  const {cup,reach}=state
  const {x,y,a,hx,hy}=mugPose(state)
  oval(927,685,30-cup*12,4-2*cup,'#e0c099',0)
  group(x,y,a,1,()=>{
    p.ctx.translate(-924,-658)
    p.layer('review:cup',()=>{
      oval(950,659,16,16,C.cream,3.8)
      oval(948,659,9.3,9,'#f3d9b8',3)
      shape('M899 635 L948 636 949 676 C939 687 905 684 900 677 Z',C.cream,3.7)
      oval(923.6,636,24.7,7.3,C.cream,3.7)
      oval(924,636.5,19,3.8,C.ink,1)
      line('M915 652 L908 658 916 664 M920 666 L926 650 M932 652 L939 657 932 663',2.45)
    },[881,624,104,75])
  })
  if(reach>=1)palm(p,hx,hy,true)
  for(let i=0;i<2;i++){
    const k=sin(t*3+i*8)*5
    const drift=(state.idle||0)*sin(2.4*t+i*3.1)
    const h=1-.83*cup+.12*drift
    group(x-8+i*14+22*sin(a),y-37+17*cup,.09*drift,h,()=>{
      line('M0 0 Q'+(6+k)+' -9 1 -18 T1 -36',2.65,'#30241d')
    })
  }
}

function blueBody(p){
  const {C,shape,line,hatch}=p
  const side='M56 581 L116 601 126 703 62 682 Z'
  const elbow='M112 478 L171 496 178 583 117 563 Z'
  for(const d of [side,elbow]){
    shape(d,'#447de0',3.6)
    hatch(d,5.3,-1,1.55)
  }
  shape('M57 580 L117 559 181 580 116 604 Z',C.sky,3.4)
  shape('M113 478 L206 452 261 470 173 500 Z',C.sky,3.6)
  shape('M116 602 L180 581 173 499 260 470 279 653 125 702 Z',C.blue,4.1)
  line('M180 581 Q172 585 170 588',1.9,'#1713118c')
}

function yellowBody(p){
  const {C,shape,line,hatch}=p
  const sideB='M820 552 L875 520 873 650 810 684 Z'
  shape(sideB,'#edb70d',3.73)
  hatch(sideB,5,-.93,1.4)
  shape('M681 523 L744 493 875 520 820 552 Z',C.sun,3.8)
  shape('M681 523 L820 552 810 684 669 655 Z',C.gold,4.25)
  line('M808 673 Q815 622 816 589',1.6,'#ed910c')
}

function palm(p,x,y,flip=false){
  const {C,shape,line,group}=p
  group(x,y,0,1,()=>{
    if(flip)p.ctx.scale(-1,1)
    shape('M-8 -8 Q-2 -18 9 -10 Q18 -4 9 2 Q13 9 5 10 Q3 19 -8 12 C-16 9 -16 -3 -8 -8 Z','#ffdc9f',3.6)
    line('M3 -3 Q9 -4 10 2 M1 5 Q6 5 7 9',2.6)
  })
}

export function sheetPose(s,lift=0,state=cues(s)){
  const delivery=ease(s.t,.02,.71)
  const sag=ease(s.t,3.22,.41)*(1-lift)
  const {lean,meet,reach,recoil,blue,gold}=state
  const y=594-7*delivery+8*sag-17*lean-14*meet+6*reach+8*recoil-6*blue
  const x=mix(392,484,delivery)+9*lean-11*reach-5*blue+7*gold
  const a=-.21+.239*delivery-.077*sag+.085*lean+.1*reach-.089*meet+.074*recoil+.053*blue-.04*gold
  const size=.83+.17*delivery
  return {x,y,a,size}
}

function onPaper(pose,u,v){
  const {x,y,a,size}=pose
  return [x+size*(u*cos(a)-v*sin(a)),y+size*(v*cos(a)+u*sin(a))]
}

export function drawing(p,s,lift){
  const {C,line,shape,ramp}=p
  const d='M-98 -83 Q-60 -90 -15 -79 Q19 -72 48 -83 Q88 -90 132 -80 L107 88 Q60 73 16 83 Q-13 94 -48 88 Q-84 78 -134 92 Z'
  shape(d,C.cream,3.9)
  line('M-21 -69 L-35 77 M63 -73 L45 68',1.5,'#c4a97e8f')
  line('M-96 4 L-60 3 -63 49 M66 49 L68 3 98 4',3.2)
  const q=s.arrival?1:ramp(s.t,.03,.35)
  shape('M-69 -20 L76 -21 71 3 19 2 15 37 -15 37 -13 2 -71 3 Z',C.coral,3.1,q)
  line('M-70 47 Q-60 42 -46 47 T-19 46 T4 46 T34 45 T60 45 T82 44 M-63 56 Q-51 49 -39 56 T-12 56 T21 55 T47 55 T81 55',2.6,C.ink,q)
  if(s.arrival||s.t>.35)flag(p,3,-34,0,.62,1-lift)
}

function sheet(p,s,state,lift){
  const {C,line,shape,group}=p
  const pose=sheetPose(s,lift,state)
  const {x,y,a,size}=pose
  // The two hands are attached to opposite folds, even during the turn.
  const left=onPaper(pose,-119,19),right=onPaper(pose,113,22)
  line('M236 602 Q'+(left[0]-53)+' 659 '+left.join(' '),4.6)
  const {reach}=state
  const {hx,hy}=mugPose(state)
  const clasp=max(reach,ease(s.t,.46,.24))
  const rx=mix(mix(625,right[0],clasp),hx,reach)
  const ry=mix(mix(624,right[1],clasp),hy,reach)+sin(PI*reach)*54
  line('M727 '+(610+11*max(state.lean,state.meet,state.trace))+' Q'+mix(rx+51,794,reach)+' '+(646+27*reach)+' '+rx+' '+ry,4.6)
  group(x,y,a,size,()=>{
    drawing(p,s,lift)
    // On the return to plan, let the ink lift from the page as a whole,
    // even if Gold was still drawing when the reader went back.
    if(state.ink)p.fade(s.report==null?1-ease(s.leave||0,.06,.27):1,()=>finding(p,state.ink))
    palm(p,-119,19)
  })
  if(state.point||state.reel)explain(p,s.t,state,lift)
  if(reach>=1)return
  if(clasp>.92)palm(p,rx,ry,true)
  else group(rx,ry,-1-clasp*.74,1,()=>{
    shape('M-8 4 Q-16 -2 -17 -11 Q-16 -16 -12 -13 L-9 -9 C-15 -24 -8 -29 -5 -19 C-4 -28 3 -27 4 -19 Q8 -25 11 -18 Q18 -9 10 5 Q3 13 -8 4 Z','#ffdc9f',3.3)
    line('M-5 -19 L-3 -12 M4 -19 L6 -12',2.47)
  })
}

function finger(p,open){
  // The index stays extended as the other fingers uncurl into a shrug.
  const length=18+7*open
  p.shape('M-7 3 Q-11 -7 -1 -13 Q6 -15 3 -6 L2 -2 Q14 -6 22 -6 Q33 -8 27 1 Q'+
    length+' '+(6+9*open)+' 8 '+(6+8*open)+' Q-2 '+(9+3*open)+' -7 3 Z','#ffdfab',3.5)
  if(open>.1){
    p.line('M25 2 Q21 4 15 3 M22 7 L14 7',2.45,p.C.ink,open)
  }
}

function builder(p,t,state,lift){
  const {C,line,group,eyes}=p
  const {idle,inspect,lean,meet,recoil,blue,gold,proud,reply,look}=state
  const u=take(t)
  const caught=ease(t,3.16,.33)
  // From the traveler to Gold, one last check of the actual boat,
  // then the realization. Let the eyebrow lag the glance.
  const glance=beat(t,1.57,.14,2.24,.11)+beat(t,2.88,.12,3.26,.12)
  const brag=max(proud,beat(t,.83,.44,2.06,.31))
  const doubt=beat(t,2.19,.25,3.24,.29)
  const idea=idle*beat(u,16.98,.25,17.92,.49)
  const check=idle*(beat(u,6,.22,8.52,.24)+beat(u,18.02,.16,20.18,.32)+beat(u,31.39,.25,32.51,.26))
  const aside=idle*(beat(u,9.52,.23,10.48,.21)+beat(u,15.26,.21,16.31,.21)+beat(u,28.22,.16,28.99,.23))
  const page=max(meet,lean,.8*inspect,state.follow,state.mark)
  const up=max(check*(1-page),idea)
  const listen=state.listen*(1-max(blue,state.follow,state.mark))
  const frank=max(aside*(1-listen),blue)
  const blink=max(1-ramp(abs((t+.97)%4.8-4.1),0,.085),.78*recoil,state.hush*beat(u,11.51,.09,11.62,.11))
  const [dx,dy,lid]=gaze(state,225,522,
    mix(.86-.31*glance-.33*up+.15*gold,0,frank),
    mix(-.07-.75*glance+.39*caught+.39*page-1.11*up-.34*gold-.76*state.offer,0,frank),
    mix(.35*caught+.27*inspect-.27*up-.21*meet,.09,frank),1-max(blue,state.follow,state.mark))
  group(225-6*frank,522+6*page-2*up+4*gold-4*listen*look,-.27+.21*caught+.17*doubt+.14*page-.12*up+.15*blue-.16*listen*look,1,()=>{
    // Follow the satchel. Only after the demonstration do they look at
    // one another, with two very different opinions of the result.
    const track=mix(.99,.33+.37*state.across,look)
    eyes(0,0,17.1,mix(dx,track,listen),mix(dy,.19-1.15*look,listen),blink,mix(lid,.07+.59*reply*(1-look),listen))
    line('M-26 -21 Q-19 -31 -10 -27',3.5,C.ink,max(blue,doubt,.75*brag+.91*caught))
    line('M10 -31 Q19 -34 26 -26',3.5,C.ink,caught*(1-inspect))
  })
  if(!state.point&&!state.reel)explain(p,t,state,lift)
  flag(p,143,449,-.45,.87,max(brag,idea,.82*blue))
}

// One contact point shared by the eraser and the top of the glove.
const stopHand=state=>[469-19*state.press,442+34*state.press]

function explain(p,t,state,lift){
  const {inspect,meet,recoil,argue,annoyed,blue,gold,point}=state
  const u=take(t)
  const display=state.proud*(1-max(point,state.reel))
  const caught=ease(t,3.16,.33)*(1-display)
  const brag=max(display,beat(t,.83,.44,2.08,.43))
  const offer=max(argue,blue,display)
  const {reel,snap,follow}=state
  const think=inspect*(1-max(blue,gold,state.mark))
  const indicate=point*(1-blue)
  const join=ease(u,26.91,.54)
  // Point to the new arrow. Later, run a finger along the width, then
  // return to the bottom of the T.
  const pose=sheetPose({t},lift,state)
  const [tx,ty]=onPaper(pose,
    mix(mix(-70+32*ease(u,6.82,.81),-33+31*join,meet),-53,follow),
    mix(mix(-9,33,meet),34,follow))
  const a=mix(mix(-.28+brag*.25-caught*.92-1.37*think+.96*argue+.27*blue,.17,indicate),-.14,state.offer)
  const center=305+44*brag+6*caught
  let x=mix(center-54*think+23*offer+8*annoyed-22*gold,tx-27*cos(a),indicate)
  const arc=48*sin(PI*follow)*ease(follow,0,.4)
  let y=mix(508-26*brag+55*caught+9*think-max(63*argue,46*blue*(1-brag))-11*gold,ty-27*sin(a),indicate)-21*recoil-arc
  const elbow=564-36*brag+35*think-29*offer-44*indicate-59*follow-45*state.offer
  const bend=300+16*indicate+14*think
  const from=571+21*think
  if(state.offer){
    const [px,py]=stopHand(state)
    x=mix(x,px-19,state.offer)
    y=mix(y,py+8,state.offer)
  }
  if(!reel){
    p.line('M265 '+from+' Q'+bend+' '+elbow+' '+x+' '+y,4.35)
    return p.group(x,y,a,1,()=>finger(p,max(offer,annoyed)))
  }
  // Curl the elbow around the back of the block. The hand comes out with
  // the reel, turns it a quarter turn and sets the hook at the waterline.
  const pocket=ease(reel,0,.32),liftOut=ease(reel,.32,.68)
  const measure=ease(reel,.66,.34)
  const [hx,hy]=onPaper(pose,-87-16*snap,-46-12*snap)
  const ax=mix(mix((265+2*bend)/3,334,pocket),296,liftOut)
  const ay=mix(mix((from+2*elbow)/3,617,pocket),502,liftOut)
  const bx=mix(mix((x+2*bend)/3,323,pocket),349,liftOut)
  const by=mix(mix((y+2*elbow)/3,542,pocket),488,liftOut)
  x=mix(mix(x,229,pocket),hx,liftOut)
  y=mix(mix(y,577,pocket),hy,liftOut)-32*sin(PI*liftOut)
  // When leaving mid-gesture the finger can be in front of Blue's face.
  const front=state.pocketing?117*(1-ease(pocket,.21,.69)):0
  p.clip([260-front,470,279-front,653,540,653,540,448-front,260-front,448-front],()=>{
    p.line('M265 '+from+' C'+[ax,ay,bx,by,x,y].join(' '),4.35)
    if(!liftOut)return p.group(x,y,a,1,()=>finger(p,max(offer,annoyed)))
    p.group(x,y,mix(-1.43,pose.a,liftOut)+.12*snap,.82,()=>{
      tapeMeasure(p,{tx:26,ty:20,length:10+80*measure,tape:measure,pull:0,free:true})
      palm(p,0,0)
    })
  })
}

function reviewer(p,t,state,lift,faceOnly=false){
  const {C,line,shape,group,eyes}=p
  const {ask,idle,reach,cup,sip,lean,trace,meet,recoil,annoyed,gold,glare,wag,blue}=state
  const u=take(t)
  const glance=ease(t,1.74,.19)-ease(t,2.95,.22)
  const late=idle*(beat(u,5.24,.15,6.11,.16)+beat(u,18.75,.2,20.56,.23)+beat(u,30.96,.21,32.42,.16))
  const aside=idle*(beat(u,9.97,.24,10.94,.18)+beat(u,16.56,.15,17.42,.24)+beat(u,28.59,.18,29.3,.27))
  const page=max(trace,lean,meet)
  const thirsty=reach*(1-cup)
  const blink=max(1-ramp(abs((t+.33)%5.4-2.67),0,.096),sip,.75*recoil)
  const {look,reply}=state
  const listen=state.listen*(1-max(gold,sip,state.mark))
  const skeptical=max(annoyed,blue,listen)
  const [dx,dy,lid]=gaze(state,739,582,
    mix(mix(-.82+.64*late,.97,thirsty),0,max(gold,aside)),
    mix(.45-.42*ask-.91*(glance+late)+.47*page+.58*thirsty-.2*blue-.53*state.hush,.06,gold),
    mix(.23+ask*.64-glance*.2-.68*late-.44*page-.48*reach-.44*aside,.06+.87*glare,gold),
    1-max(sip,gold,state.mark))
  group(739+11*thirsty-4*page+6*gold,582+5*page-5*cup+5*glare,
    .12-.17*page-.18*skeptical+.17*glare,1,()=>{
    const track=mix(-.99,-.75+.62*state.across,look)
    eyes(0,0,19.5,mix(dx,track,listen),mix(dy,-.13-.79*look,listen),blink,mix(lid,.76-.45*look,listen),-.06)
    line('M8 -24 Q24 -40 39 -22',4.2,C.ink,ask*(1-page)*(1-glare))
    line('M-38 -23 Q-21 -25 -12 -20',3.55,C.ink,max(1-ask,page,aside))
    if(glare>0)line('M-34 -21 L-7 -10 M9 -10 Q24 -13 33 -21',3.9,C.ink,glare)
  })
  if(faceOnly)return

  const up=ease(t,1.95,.61)-lift
  const compare=ease(u,7.44,.47)-ease(u,8.35,.27)+ease(u,22.94,.54)
  const rap=idle*(beat(u,22.57,.14,22.81,.1)+beat(u,23.48,.13,23.72,.1))
  const lower=max(state.mark,trace*(1-gold))
  const [uPen,vPen]=state.mark?tip(state.ink):[
    mix(35-9*compare,31-29*ease(u,26.99,.51),meet),mix(6+37*compare-9*rap,33,meet)]
  const [tx,ty]=onPaper(sheetPose({t},lift,state),uPen,vPen)
  const point=reply*(1-max(gold,reach))
  let a=mix(-.43+up*1.13-.41*reach+.21*annoyed+.64*gold+.24*wag+.22*point,-.73+.24*meet+.19*state.mark,lower)
  let x=mix(614+42*up+sin(t*2)*1.5+17*reach-21*late+14*wag-29*point,tx+54*.97*cos(a),lower)
  let y=mix(551-96*up+sin(t*31)*2.1*(1-ask)+38*reach+25*gold-10*late-11*annoyed,ty+54*.97*sin(a),lower)-19*recoil
  if(state.hush){
    const [px,py]=stopHand(state)
    const eraser=PI-.52-.25*state.press
    a=mix(a,eraser,state.hush)
    x=mix(x,px-38*cos(eraser),state.hush)
    y=mix(y,py-38*sin(eraser),state.hush)-36*sin(PI*state.hush)
  }
  line('M'+(701-8*page)+' '+(610+8*page)+' Q'+(648-30*lower)+' '+(635-85*up-39*lower+11*reach-116*state.hush)+' '+x+' '+y,4.3)
  group(x,y,a,.97,()=>{
    shape('M-54 0 L-40 -6 39 -6 39 5 -40 5 Z',C.gold,3.26)
    shape('M-54 0 L-40 -6 -40 6 Z',C.stone,2.1)
    shape('M-54 0 L-48 -2 -47 2 Z',C.ink,2.2)
    shape('M30 -6 L39 -6 39 5 30 5 Z',C.coral,2.6)
  })
  palm(p,x,y+1)
  if(meet>0)flag(p,tx,ty-15,-.1,.65,beat(u,27.47,.085,27.72,.13)*meet*(1-max(gold,blue)))
}

function talk(p,t,act){
  const {C,write,shape,group}=p
  // A fast exit can advance the tug and pen independently. Never start a
  // fresh line in the middle of turning the drawing over.
  if(act.reporting)act={...act,...dialogue({t})}
  for(const fits of [true,false]){
    const {ink,x,y,a,size,height}=balloon(fits,act)
    if(!ink||size<.02)continue
    group(x,y,a,size,()=>{
      if(fits){
        p.ctx.scale(1,height)
        shape('M-36 45 C-109 34 -81 -52 6 -51 C119 -51 97 55 -14 46 L-53 77 Z',C.cream,4.1,ramp(ink,0,.62))
        write('fits!',-53,21,39,ramp(ink,.3,.7))
      }else{
        shape('M-57 43 C-143 22 -92 -54 7 -55 C137 -54 136 50 -30 47 L-70 79 Z',C.cream,4.15,ramp(ink,0,.62))
        write('boats?',-77,17,34,ramp(ink,.3,.7))
      }
    })
  }
}

// Retain the starting pose of a second attempt, never the whole history.
export function snapshot(s){
  const {approach,wince,bump,effort,knock,deadpan,proud,reply,look,boast,question}=acting(s)
  return {...evidence(s),boat:{approach,wince,bump,effort,knock,deadpan},
    proud,reply,look,boast,question,blocked:blocked(s)}
}

function blocked(s){
  if(!s.still||!s.action||s.action==='fits')return false
  if(!s.prev)return !!(s.count%2)
  return s.prev.action!==s.action||!s.prev.pose?.blocked
}

export function acting(s){
  const {t}=s
  const {walk,right,trial,dry,before,blend}=evidence(s)
  const cue=cues(s)
  const lift=s.lift||0
  const stay=1-(s.leave||0)
  const push=!s.still&&trial>=0&&trial<1.6&&t>2
  // Gold needs only a few inches, one knock and a long, level look.
  const short=dry&&push
  const impact=s.blocked?.04:push?trial-(short?.29:.55):t-1.98
  const effort=s.blocked&&!dry?1:push&&!short?beat(trial,0,.2,.49,.5):0
  const reverse=short?.31*beat(trial,0,.16,.17,.12):push?.44*beat(trial,0,.21,.23,.32):0
  const boat={
    approach:ease(t,1.31,.68)-reverse,
    wince:beat(impact,-.027,.058,.135,.13),
    bump:sin(ramp(impact,.075,short?.23:.36)*PI),
    knock:short?beat(impact,-.036,.046,.16,.13):s.blocked&&dry?1:0,
    deadpan:short?beat(impact,.2,.12,.87,.24):s.still&&dry&&!s.blocked?1:0,
    effort,
  }
  if(before&&blend<.15){
    for(const key of Object.keys(boat))boat[key]=mix(before[key],boat[key],ease(blend,0,.15))
  }
  if(push&&(dry||s.action==='fits')&&stay<1){
    boat.approach=mix(1,boat.approach,stay)
    for(const key of ['wince','bump','knock','deadpan','effort'])boat[key]*=stay
  }
  // First let the incoming traveler land. Each subsequent invitation
  // crosses from whichever bank the last walk reached.
  const progress=s.still?1:ease(walk,.17,1.15)
  const across=(right?progress:1-progress)*(1-lift)
  const march=s.still?cue.proud:stay*beat(walk,.03,.17,1.26,.23)
  const salute=s.still?cue.proud:stay*beat(walk,.92,.19,1.51,.35)
  return {
    ...cue,...boat,across,home:1-across,march,reverse:right?march:0,
    wave:max(cue.wave,salute),wrist:cue.wrist+salute*6*sin(t*19),
    peer:cue.peer*(1-march),hitch:max(cue.hitch,march*.54),
    caught:ease(t,2.19,.25)-.33*lift,
    ask:ease(t,2.31,.31),
  }
}

export function draw(p,s){
  if(s.still)s={...s,t:still,blocked:blocked(s)}
  const {t}=s
  const lift=s.lift||0
  const state=acting(s)
  riverfront(p,t,state,lift,s.arrival)
  p.fade(1-ease(lift,.39,.61),()=>{
    p.layer('review:desk',()=>{
      desk(p)
      blueBody(p)
      yellowBody(p)
    },[13,442,977,354])
    builder(p,t,state,lift)
    sheet(p,s,state,lift)
    reviewer(p,t,state,lift)
    coffee(p,t,state)
    p.fade(1-ease(lift,0,.43),()=>talk(p,t,state))
  })
}

export {desk,coffee,blueBody,yellowBody,builder,sheet,reviewer,palm,talk}
