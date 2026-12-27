import { canopy, foot, grove, nib, pier, plank, sides } from './world-pen.js'
import { agent } from './world-people.js'
import { seed,hinge } from '../turns/port-growth.js'
import { age, beat, cheer, lesson, round, stay } from './world-life.js'
import { roundAt } from './world-round.js'
import { ease } from '../paths.js'

const { PI, sin, cos, abs }=Math
const centerX=801, centerY=327
// Both rails, wheel contact and the carriage shells use this projection.
// r is distance from the centre of the track. h is actual height above it.
function rail(a,r=0,h=0) {
  return [centerX+(169+r)*cos(a),centerY+(.51*(169+r))*sin(a)-h]
}
function ring(a,b,r=0,h=0,n=12){
  const pts=[]
  for(let i=0;i<=n;i++)pts.push(...rail(a+(b-a)*i/n,r,h))
  return pts
}

function arcade(p,near,q=1) {
  const {C,hatch}=p
  const sweep=q*PI
  const piers=14
  const side=near?1:-1
  // The barrel vaults are drawn from the waterline up, in two courses.
  for(const i of [0,13,1,12,2,11,3,10,4,9,5,8,6,7]){
    const arc=PI/piers
    const center=(near?0:PI)+(i+.5)*arc
    // Both courses leave the western abutment together, one ahead of
    // the other. The last arch rises from its foot before the rail lands.
    const start=near?13-i:i
    const rise=p.ease(q*piers-start,-.79,1.31)
    if(!rise)continue
    const l=center-arc*.5,r=center+arc*.5
    const y=near?53:47
    const [x0,y0]=rail(center,side*10,-y)
    p.ctx.save()
    p.ctx.translate(x0,y0)
    p.ctx.scale(.29+.71*rise,rise)
    p.ctx.translate(-x0,-y0)
    // Keep the buttresses separate while they rise. The finished
    // viaduct uses the original ink, printed as a single piece.
    if(q===1)stone()
    else p.layer('world:vault:'+(near?i:i+piers),stone,[x0-29,y0-y-12,58,y+27],1.26)
    function stone(){
      const inner=[]
      for(let n=0;n<=12;n++){
        const theta=PI*n/12
        inner.push(...rail(center+cos(theta)*arc*.319,side*10,-y+18+sin(theta)*17))
      }
      const w=arc*.319
      const path=[...ring(l,r,side*10,-6,5),...rail(r,side*10,-y),...rail(center+w,side*10,-y),...inner,
        ...rail(center-w,side*10,-y),...rail(l,side*10,-y)]
      const under=[...rail(center+w,side*10,-y),...inner,...rail(center-w,side*10,-y),...rail(center-w,-side*8,-y),
        ...rail(center-w,-side*8,-y+20),...rail(center,-side*8,-y+34),...rail(center+w,-side*8,-y+20),...rail(center+w,-side*8,-y)]
      plank(p,under,'#b3997d',1.18)
      hatch(under,2.4,-1.03,.86)
      plank(p,path,C.stone,1.34)
      hatch(path,2.77,-1.28,.73,'#804b2c88')
      if(i===0||i===13){
        const theta=near?(i===0?0:PI):(i===0?PI:2*PI)
        const foot=[...rail(theta,-side*11,-y),...rail(theta,side*10,-y),...rail(theta,side*10),...rail(theta,-side*11)]
        plank(p,foot,C.stone,1.58)
      }
    }
    p.ctx.restore()
  }
  if(q>=1)return bed(p,near)
  if(q<=0)return
  // Both rails and all their sleepers are fixed. Uncover the track
  // along its elliptical bearing as the next vault comes up beneath it.
  const stop=PI-side*sweep
  const edge=new Path2D()
  edge.moveTo(centerX,centerY+4)
  edge.ellipse(centerX,centerY+4,280,142.8,0,PI+side*.13,stop-side*.048*q**6,near)
  edge.closePath()
  p.clip(edge,()=>p.layer('world:sleepers:'+(near?1:0),()=>bed(p,near),[611,near?321:227,380,110],1.34))
}

function bed(p,near){
  const {C,hatch,line}=p
  const side=near?1:-1
  const a=near?0:PI,b=a+PI
  const rim=[...ring(a,b,side*11,0,66),...ring(b,a,side*11,-9,66)]
  plank(p,rim,C.stone,1.66)
  hatch(rim,2.97,1.48,.61,'#79431c8e')
  plank(p,[...ring(a,b,-12,0,66),...ring(b,a,12,0,66)],C.cream,1.53)
  for(let i=0;i<62;i++){
    const theta=(near?0:PI)+PI*i/62
    nib(p,[...rail(theta,-6),...rail(theta,6)],1.26,'#74401c92')
  }
  for(const dir of sides) {
    const d=ring(a,b,5*dir,.73,82)
    line(d,2.59)
    line(ring(a,b,5*dir,1.03,82),.92,C.cream)
  }
}

export function railBack(p,q=1) {
  if(!q)return
  seed(p,802,288,p.ease(q,.37,.45),()=>p.layer('world:via',()=>{
    grove(p,[[706,266,45],[683,268,28],[728,252,-14],[745,261,40,'poplar'],[890,266,57],[912,279,38],[936,300,44],[957,316,-16]])
  },[654,184,333,146],1.22))
  if(q<1)return arcade(p,false,q)
  p.layer('world:farTrack',()=>arcade(p,false),[607,207,388,185],1.22)
}
export function railFace(p,q=1){
  if(!q)return
  if(q<1)return arcade(p,true,p.ease(q,.015,.985))
  p.layer('world:arcade',()=>arcade(p,true),[611,311,381,172],1.26)
}

function siding(p) {
  const {C,oval,line}=p
  foot(p,801,366,68,12)
  oval(801,358,77,18,C.stone,1.49)
  oval(801,352,77,18,C.cream,1.51)
  for(let i=0;i<18;i++) {
    const x=731+i*8
    nib(p,[x,354,x-3,366],1.47,'#ad6d36')
  }
  for(const y of [355,365]){
    line([729,y,874,y],2.42)
    line([729,y-.52,874,y-.52],.88,C.cream)
  }
}

export function terminals(p,q=1) {
  if(!q)return
  seed(p,660,332,p.ease(q,.14,.73),()=>p.layer('world:platforms',()=>{
    pier(p,[653,334,664,351,698,369,726,370,752,387,785,384,835,390,850,373,877,376,907,364,931,354,945,329],
      [930,302,896,296,864,274,819,259,786,258,765,268,710,298,685,300,669,317],18)
    const {C,oval}=p
    grove(p,[[719,312,51],[882,312,47],[742,302,-19],[860,301,-20]])
    for(const dir of sides){
      const x=801+dir*104
      oval(x,355,43,17,C.stone,1.29)
      oval(x,351,43,15,C.cream,1.29)
      // The thick jamb hides the little wagons as they enter the depot.
      p.group(801,0,0,1,()=>{
        p.ctx.scale(dir,1)
        const face=[73,294,85,301,85,364,73,368,73,294]
        p.shape(face,C.stone,1.46)
        p.hatch(face,2.77,-1.34,.73,'#804b2c88')
        nib(p,[73,294,82,290,93,298,85,301,73,294],1.24,C.ink,C.cream)
        nib(p,[73,294,73,368],2.31)
      })
      canopy(p,x,356,.84)
    }
    grove(p,[[756,382,-17],[775,384,-12],[830,384,-14],[847,378,-17]])
    oval(801,273,66,18,C.stone,1.49)
    oval(801,268,66,17,C.cream,1.48)
  },[640,222,317,191],1.33))
  hinge(p,801,274,p.ease(q,.55,.31),120,65,()=>p.layer('world:station',()=>canopy(p,801,274,1.16),[730,190,144,99],1.33))
  seed(p,801,359,p.ease(q,.59,.35),()=>p.layer('world:siding',()=>siding(p),[718,330,165,52],1.4),.13)
}

// A car is a short bent ribbon in plan, capped at both ends. Project its
// front wall, side with windows, rounded roof and wheelsets independently.
function carriage(p,a,n) {
  const {C}=p
  const r=sin(a)>0?9:-9
  const length=.214
  const left=a-length*.5,right=a+length*.5
  const nose=cos(a)>0?right:left
  const engine=n===0&&nose===right || n===2&&nose===left
  const paint=(d,c,w=1.2)=>nib(p,d,w,C.ink,c)
  // The left and right bogies each follow the curve under the car.
  for(const q of [-1,1]){
    const [x,y]=rail(a+q*.067,r*.73,2)
    p.oval(x,y,1.29+1.91*abs(sin(a)),2.99,C.ink,1)
    p.dot(x,y,1.09,C.stone)
  }
  const side=[...ring(left,right,r,3,4),...ring(right,left,r,23,4)]
  paint(side,C.red,1.61)
  nib(p,ring(left,right,r,6,4),1.37,C.cream)
  nib(p,ring(left,right,r,20.5,4),.84,C.coral)
  for(let i=0;i<3;i++){
    const l=left+.015+i*.064
    paint([...rail(l,r,11.3),...rail(l+.041,r,11.3),...rail(l+.041,r,18.3),...rail(l,r,18.3)],'#2d303a',1)
    nib(p,[...rail(l+.005,r,14),...rail(l+.028,r,17)],.97,C.sky)
  }
  paint([...rail(nose,-r,3),...rail(nose,r,3),...rail(nose,r,23),...rail(nose,-r,23)],C.red,1.47)
  if(engine){
    paint([...rail(nose,-6,10),...rail(nose,6,10),...rail(nose,6,18),...rail(nose,-6,18)],C.ink,1.2)
    nib(p,[...rail(nose,-4,12),...rail(nose,1,16)],1.48,C.sky)
    nib(p,[...rail(nose,-8,5),...rail(nose,8,5)],1.21,C.cream)
    for(const dir of sides)p.dot(...rail(nose,dir*5,7.6),1.25,C.sun)
  }
  paint([...ring(left,right,r,23,4),...ring(right,left,-r,23,4)],C.cream,1.48)
  nib(p,ring(left+.018,right-.018,-r*.52,23,4),1.07,'#e7aa7a')
  nib(p,ring(left+.02,right-.02,r*.53,23,4),1.11,C.coral)
}

export function train(p,s,near,q=1){
  const a=s.t*.46-3.24
  const cars=[a,a-.231,a-.462].map((angle,n)=>({angle,n,depth:sin(angle)}))
  cars.sort((a,b)=>a.depth-b.depth)
  for(const car of cars)if((car.depth>0)===near){
    const arc=Math.acos(-cos(car.angle))/PI
    const onboard=p.ease(q,Math.min(.89,arc+.051),.11)
    seed(p,...rail(car.angle),onboard,()=>carriage(p,car.angle,car.n))
  }
}

// A luggage van in two pieces. The packing case stays put on the flatbed.
function flatbed(p) {
  const {C,box,line,hatch}=p
  foot(p,2,13,38,3)
  plank(p,[-35,1,-29,-6,42,-6,38,1],'#ffe8ba',1.64)
  box(-35,1,73,6,C.red,1.71)
  line([-31,3,33,3],.95,C.cream)
  for(const x of [-25,29]){
    p.oval(x,9,5.48,5.49,C.ink,1.28)
    p.dot(x,9,2.4,C.stone)
    p.dot(x,9,1.27)
  }
  const side=[0,-23,5,-27,5,-4,0,0,0,-23]
  p.shape(side,'#c38640',1.35)
  hatch(side,2.16,-.87,.88)
  plank(p,[-28,-23,-23,-27,5,-27,0,-23],'#fff0c4')
  box(-28,-23,28,23,'#f4c888',1.81)
  box(-25,-20,22,17,null,1.23)
  line([-24,-4,-4,-19],3.71,'#a85c27')
  line([-24,-4,-4,-19],1.39,'#f9d786')
  for(const x of [-19,-10])line([x,-26,x+3,-26],.92,'#994619')
}

function trunk(p) {
  const {C,shape,line,box}=p
  shape('M13 -19 L17 -23 17 -4 13 0 Z','#758436',1.47)
  plank(p,[-14,-19,-10,-23,17,-23,13,-19],'#edf28a',1.42)
  box(-14,-19,27,19,'#bac951',1.78)
  line([-14,-13,13,-13,17,-17],1.09)
  for(const x of [-9,8]){
    line([x,-1,x,-19,x+3.4,-22.3],2.65,'#583018')
    line([x,-11,x,-9],1.85,C.sun)
  }
  box(-3,-14,5,4,C.gold,1.07)
  line('M-4 -23 Q-5 -28 1 -27 Q6 -28 5 -23',2.12)
  line('M16 -14 Q21 -14 20 -10 Q21 -7 16 -7',1.78)
}

function wagon(p,x,u=-13,v=-23.7,turn=0){
  p.group(x,0,0,1,()=>{
    p.layer('world:flatbed',()=>flatbed(p),[-43,-31,88,52],2.5)
    p.group(u,v,turn,1,()=>{
      p.layer('world:trunk',()=>trunk(p),[-18,-32,41,36],2.5)
    })
  })
}

// The first reach of the headpiece knocks the trunk. Only after the
// porter has shifted it can the bar slide above both pieces of baggage.
function gauge(p,rise,stop,clear,knock,arrow){
  const {C,line}=p
  if(rise){
    const top=-37*rise
    const end=-47+stop*20+clear*66-3*knock
    p.box(-51,top,8,-top,C.gold,1.77)
    for(let i=5;i<-top;i+=5)nib(p,[-50,-i,-48+(i%10?0:2),-i],1.15)
    p.fade(rise*arrow,()=>p.group(-36,0,0,rise,()=>{
      line('M0 -3 L0 -33 M-4 -27 L0 -33 4 -27 M-4 -9 L0 -3 4 -9',2.56,'#ee391f')
    }))
    if(stop){
      p.box(-49,top-3.1,end+49,6.2,C.cream,1.75)
      for(let x=-42;x<end-4;x+=12)nib(p,[x,top+1.6,x+2.6,top-1.6],3.04,C.red)
    }
    p.oval(-47,top,4.52,4.52,C.gold,1.64)
    p.dot(-47,top,1.69)
  }
  p.oval(-47,.54,6.12,6.12,C.gold,1.63)
  p.oval(-47,.54,2.82,2.82,C.sun,1.11)
  p.dot(-47,.54,1.1)
}

// Blue has seen this problem before. Look up at the letter, reach for
// the tall case, then give the rising gauge a rather less certain look.
function load(p,s,t,k,clear,surprise,rise){
  const impact=k*beat(t,2.5,.15)
  const letter=k*stay(t,.81,1.02,.12,.1)
  const reach=k*stay(t,1.02,1.29,.17,.13)
  const doubt=k*stay(t,1.27,1.71,.12,.1)
  // Clear the wooden corner before lowering. A retry in the middle of
  // the lift takes the same route back to the stack in reverse.
  const slide=p.ease(t,2.04,.32)
  const hold=Math.max(k*stay(t,1.83,2.61,.18,.19),slide*stay(k,.01,.71,.12,.1))
  const across=p.ease(k,0,.49)*slide
  const down=p.ease(k,.49,.25)*p.ramp(t,2.32,.18)**2
  const lift=Math.max(k*beat(t,1.97,.52),slide*beat(k,0,.63))
  const u=-13+33*across,v=-23.7+23.7*down-5.8*lift-2.6*impact
  const tilt=.11*lift-.046*impact
  const x=25+33*across,y=-7+17*down+2*impact
  agent(p,s.t,x,y,30,'blue',-1,{
    role:'offer',lean:.12*hold-.17*lift+.13*impact-.19*surprise-.14*letter+.17*reach-.08*doubt,jump:5*lift,
    motion:k*sin(across*PI),step:PI*2*across,
    reach:1.75*reach,look:.94-.7*letter,lid:.39*doubt,
    up:-.36-surprise-.54*hold+down*.93-.62*letter-.46*reach+doubt*(.97-.79*rise),wave:clear*(1-hold),
    blink:impact,tool:!!hold,
  })
  wagon(p,0,u,v,tilt)
  if(hold){
    // One hand on the side handle. The other supports the leather corner.
    const handX=u+20+10*tilt,handY=v-10+20*tilt
    p.fade(hold,()=>{
      nib(p,[x-14,y-11-5*lift,handX,handY],2.08)
      p.dot(handX,handY,2.14)
      nib(p,[x+3,y-14-5*lift,x-4,y-6-5*lift,u+10,v-2+10*tilt],2.19)
      p.dot(u+10,v-2+10*tilt,2.21)
    })
  }
}

// If the camera was away when Blue spoke, don't catch just the tail
// of the line on returning. An interrupted visit keeps its old pose.
function firstLetter(s) {
  const from=s.since<.29&&s.prev?s.prev:s
  if(from.t>=round||Number.isFinite(age(from,'rail')))return false
  if(!from.action)return true
  const home={t:from.t-from.since+5.43,live:1}
  return (roundAt(home,4.64).rail?.attempt||0)<=1.1
}

// One line on the first round, or during a visit. If the reader taps
// the question, go straight to the demonstration without echoing it.
function balloon(s,{t,k,chosen}) {
  if(!k||s.still||t<=.985||t>=2.04)return
  if(chosen){
    const before=s.action==='rail'?s.prev:s.prev?.prev
    const was=before?.pose?.jobs?.rail
    if(was?.k&&!was.chosen&&was.t>1.46&&firstLetter(before))return
    for(const key of ['works','harbor']){
      const away=age(s,key)
      if(away<t)k*=1-ease(away,0,.23)
    }
  }else if(!firstLetter(s))return
  const curl=ease(t,1.335,.15)
  const tilt=-.03-.028*curl+.034*beat(t,1.75,.24)
  const size=stay(t,.985,1.86,.13,.18)*k*(chosen?(s.small?.5:.53):1)
  if(size)return {size,tilt,curl,dx:chosen?120:69,dy:chosen?99:111}
}

// The top of the balloon can extend outside the railway's usual bounds.
export function asks(x,y,s){
  if(s.still)return false
  const local={...s,live:1}
  local.post=roundAt(local,4.64)
  const pose=balloon(local,lesson(local,'rail'))
  if(!pose)return false
  const {size,tilt,dx,dy}=pose, pad=s.small?11:4
  const u=(x-842)*cos(tilt)+(y-307)*sin(tilt)-dx*size
  const v=(y-307)*cos(tilt)-(x-842)*sin(tilt)+dy*size
  return Math.hypot(u/(82*size+pad),v/(52*size+pad))<1
}

function question(p,{size,tilt,curl,dx,dy},chosen) {
  p.group(41,-44,tilt,size,()=>{
    p.ctx.translate(dx,-dy)
    // Let the tail of the old Review balloon slip past the awning.
    const body=chosen?'M-48 44':'M-34 44'
    const tail=chosen?'L-120 99 Z':'Q-24 77 -69 111 Q-42 74 -34 44 Z'
    p.shape(body+' C-109 34 -81 -52 6 -51 C119 -51 97 55 -10 46 '+tail,p.C.cream,4.1)
    p.write('fits',-59,20,39)
    // The dot stays put. Blue catches sight of the bar and the old
    // exclamation bends into the question mark from "boats?".
    p.group(-59+p.width('fits',39),-19,.022,39/32,()=>{
      const at=(x,y,u,v)=>p.mix(x,u,curl)+' '+p.mix(y,v,curl)
      p.line('M'+at(15,1,4,8)+' C'+at(14,5,6,-4)+' '+at(13,9,30,0)+' '+
        at(12,13,18,13)+' Q'+at(11,17,9,19)+' '+at(10,22,10,24),3.7)
      p.line('M9 31 L9 32',3.7)
    })
  })
}

// The porter steps back into the shed, returning on the next wagon.
function dispatch(p,s,pass,clear){
  const exit=p.ease(pass,.05,.33)
  const first=p.ease(pass,0,.62), next=119*(1-p.ease(pass,.39,.61))
  p.clip([-73,-70,73,-70,73,18,-73,18],()=>{
    if(exit<1)agent(p,s.t,58+36*exit,10,30,'blue',-1,{
      role:'offer',motion:sin(PI*exit),step:-3*PI*exit,up:.57,wave:clear,
    })
    if(first<1)wagon(p,-119*first,20,0)
    if(next<110){
      agent(p,s.t,next+25,-7,30,'blue',-1,{role:'offer',up:-.36})
      wagon(p,next)
    }
  })
}

function platform(p,s,note){
  const {t,k,chosen}=note
  const {ease}=p
  // On a turn back, bring the wagon home before reversing the lift.
  const trip=chosen?p.ramp(t,3.46,1.83):p.ramp(t,3.11,.51)
  const motion=ease(k,.75,.25)
  const pass=p.ramp(trip,1-motion,motion)
  const rise=ease(k,0,.4)*ease(t,1.29,.34)*(1-ease(pass,.47,.21))
  const stop=rise*ease(t,1.61,.14)
  const surprise=k*beat(t,1.75,.24)
  const clear=stop*ease(t,2.53,.26)*(1-ease(pass,.19,.28))*ease(k,.8,.2)
  const pull=k*beat(t,1.28,.4)
  const nod=k*beat(t,2.82,.31)
  if(!pass)load(p,s,t,k,clear,surprise,rise)
  else if(pass===1)load(p,s,0,0,0,0,0)
  else dispatch(p,s,pass,clear)
  agent(p,s.t+2,-61,13,27,'gold',1,{
    role:'offer',reach:pull*2,lean:-.06*pull-.19*surprise+.12*nod,
    up:-.25-.71*rise+.81*nod,blink:nod,jump:2*pull,wave:surprise,
  })
  gauge(p,rise,stop,clear,surprise,1-ease(pass,0,.08))
  const pose=balloon(s,note)
  if(pose)question(p,pose,chosen)
}

export function stations(p,s,q=1){
  const {t}=s
  const note=lesson(s,'rail')
  const waiting=(1-note.k)*s.live
  const sip=waiting*stay(t%14.72,9.42,10.48,.44,.49)
  const turn=waiting*beat(t%8.76,6.36,.74)
  seed(p,690,356,p.ease(q,.48,.21),()=>agent(p,t,690,356,24,'red',1,{
    role:'mug',jump:cheer(s,'rail',.13)*6,sip,lean:-.08*sip,up:-.73*note.k,
  }))
  seed(p,911,355,p.ease(q,.79,.19),()=>agent(p,t,911,355,24,'white',-1,{
    role:'read',jump:cheer(s,'rail',.35)*5,turn,page:p.ramp(t%8.76,6.36,.74),up:.76-1.42*note.k,
  }))
  seed(p,801,359,p.ease(q,.59,.35),()=>p.group(801,351,0,1,()=>platform(p,s,note)),.13)
}
