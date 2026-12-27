import { ease, mix } from '../paths.js'
import { arch, guides, vessel } from '../scenes/improve-plan.js'
import { foreland } from '../scenes/improve-yard.js'
import { crewShadows, surveyor, readers, mail, mood, apprentice, write, hold, drawGuide, amendment, pressTime } from '../scenes/improve-crew.js'
import { grip, shadow } from '../scenes/improve-pen.js'
import { tapeMeasure, blueprint } from '../scenes/improve.js'
import { agent } from '../scenes/world-people.js'
import { tape } from '../scenes/world-crossing.js'
import { click } from './port-growth.js'

const {PI,sin,cos,min,max}=Math

// As the tape reels in, rub out the posts of the blueprint from the
// water up. The last line of the drawing fits inside Red's lintel.
export function setOut(p,u,lens,q) {
  if(u>=.756||q.now<1.46&&!q.fade)return
  const erase=ease(u,.01,.208)
  const launched=q.tall&&q.now>=2.1
  if(!erase)return blueprint(p,q,launched)
  if(q.fade)p.fade(q.fade*(1-erase),()=>blueprint(p,q.before))
  if(erase<1){
    const mark=ease(q.now,1.56,.54)*(1-erase)
    if(!launched)vessel(p,q.tall,mark)
    guides(p,{...q,now:mix(min(q.now,3.04),2.37,erase)})
  }
  const grown=ease(q.now,2.93,.77)
  const travel=ease(u,.085,.671)
  if(!travel)return arch(p,q)
  if(!grown)return
  const {shape,hatch,line}=p
  const tint=ease(u,.24,.31)
  const blue='#204996', chalk='#fffaee'
  const center=mix(702,lens.x,travel)
  const w=(a,b)=>mix(a,b*lens.k,travel)
  const y=(a,b)=>mix(a-q.rise,lens.Y(b),travel)
  const at=(a,b,c,d)=>w(a,c)+' '+y(b,d)
  const h=727+q.rise
  const ink='rgb('+[mix(32,42,tint),mix(73,34,tint),mix(150,28,tint)].map(Math.round)+')'
  p.group(center,0,0,1,()=>{
    const left=ease(u,.095,.193), right=ease(u,.155,.252)
    if(left){
      const bottom=y(h,615)+5, top=y(562,513)
      const a=mix(bottom,top,left),b=mix(bottom,top,right)
      const k=sin(left*PI),j=sin(right*PI)
      // Take two small uneven bites out of each side. The tug sails
      // through open water, with no foot of the arch under its keel.
      p.clip([-246,0,246,0,246,b,145,b+6*j,119,b-3*j,91,b+3*j,
        56,b-5*j,-53,a+4*k,-93,a-4*k,-115,a+3*k,-148,a-7*k,-246,a],trace)
    }else trace()
  })
  function trace(){
    const wall='M'+at(134,h,134,615)+' L'+at(86,h,111,615)+' '+at(86,599,111,554)+' Q'+at(86,505,111,523)+' '+at(42,505,108,523)+' L'+at(-42,505,-108,523)+' Q'+at(-86,505,-111,523)+' '+at(-86,599,-111,554)+' L'+at(-86,h,-111,615)+' '+at(-133,h,-134,615)+' '+at(-133,557,-134,504)+' Q'+at(-2,378,0,505)+' '+at(134,557,134,504)+'Z'
    const soffit='M'+at(96,h,125,615)+' L'+at(96,599,125,559)+' Q'+at(96,495,125,511)+' '+at(42,495,111,511)+' L'+at(-42,495,-111,511)+' Q'+at(-96,495,-125,511)+' '+at(-96,599,-125,559)+' L'+at(-96,h,-125,615)
    shape(wall,chalk,3.65,grown,.6,ink)
    hatch(wall,5.68,-1,1.31,tint<.5?'#2e5eab88':'#613a2294',grown)
    line(soffit,2.24,ink,grown)
    for(let i=0;i<=12;i++){
      const a=i/12*PI,b=Math.cos(a)
      const x0=94*b,y0=599-104*sin(a)-6*sin(2*a)**2
      line([w(x0,111*b),y(y0,520),w(130*b,134*b),y(579-110*sin(a),504)],1.7,ink,ease(grown,i/14,.13)*(1-tint))
    }
    for(const dir of [-1,1])for(let n=619;n<h;n+=33){
      const Y=y(n,548+(n-619)*.46)
      line([w(86*dir,111*dir),Y,w(133*dir,134*dir),Y],1.6,ink,grown)
    }
    const cap='M'+at(144,564,136,519)+' C'+at(80,439,77,518)+' '+at(-88,439,-77,518)+' '+at(-144,565,-136,519)+' L'+at(-148,550,-136,503)+' C'+at(-87,418,-77,502)+' '+at(76,414,77,502)+' '+at(148,551,136,503)+'Z'
    shape(cap,chalk,3.83,grown,1,ink)
    const rails=ease(q.now,3.52,.47)*(1-ease(u,.07,.29))
    line('M'+at(-146,541,-136,497)+' C'+at(-87,401,-77,497)+' '+at(74,396,77,497)+' '+at(144,541,136,497),3.16,blue,rails)
    for(let i=0;i<11&&rails;i++){
      const t=i/10,v=1-t
      const x=v*v*v*144+3*v*v*t*74-3*v*t*t*87-t*t*t*146
      const r=v*v*v*541+3*v*v*t*396+3*v*t*t*401+t*t*t*541
      const a=w(x,(1-2*t)*136),b=y(r,497)
      line([a,b-3,a,b+14],2.58,blue,ease(rails,(10-i)/12,.15))
    }
  }
}

// The two drafting piers nest into the waterfront. Each landing and
// its crew share one transform until they set foot on the new shore.
function near(u,lens,right=false) {
  const d=ease(u,right?.117:.116,.428)**1.57
  const k=mix(1,(right?.172:.153)*lens.k,d)
  const baseX=right?904:290
  const baseY=right?669:696
  const x=mix(baseX,lens.X(right?746:185),d)
  const y=mix(baseY,lens.Y(right?541:586),d)+17*sin(d*PI)
  return {x:x-baseX*k,y:y-baseY*k,k}
}

export function deskFloor(p,u,lens) {
  const shut=ease(u,.397,.149)
  if(shut>=1)return
  for(const right of [false,true]) {
    const {x,y,k}=near(u,lens,right)
    const l=right?800:0,r=right?1000:575
    p.group(x,y+(right?682:698)*k*shut,0,k,()=>{
      p.ctx.scale(1,1-shut)
      p.clip([l,374,r,374,r,799,l,799,l,374],()=>foreland(p))
    })
  }
}

// Meet the paper by its lower edge, then cock the board back. Only the
// wood hinges. The two readers stay upright as they duck behind it.
const send={u:.247,x:211,y:553,a:-.28,k:4.79}
const toss=.241, land=.546

function boardPose(u,base) {
  const snap=ease(u,.173,.086)
  const pull=ease(u,.093,.083)-snap
  const fold=ease(u,.254,.157)
  const height=1-.19*pull-fold
  const x=base.x+14*pull-19*snap
  const y=base.y+9*pull-113*(snap-fold)+129*(1-height)
  const angle=base.angle+.136*pull-.104*snap
  const a=cos(angle),b=sin(angle),c=-b*height-.27*fold,d=a*height
  const at=(i,j)=>[x+i*a+j*c,y+i*b+j*d]
  return {at,angle,pull,snap,paint(p,draw){
    p.group(x,y,0,1,()=>{
      p.ctx.transform(a,b,c,d,0,0)
      draw()
    })
  }}
}

// Lift a copy of the tug line out of the guide. Never tick a box the
// crew hasn't reached. The bottom of the slip disappears into the pocket.
function packet(p,u,note,q,t) {
  const {C,shape,line}=p
  const {x,y,k,a,load}=note
  const open=ease(u,.048,.067)-ease(u,.145,.069)
  p.fade(1-load,()=>p.layer('port:postmark',()=>shadow(p,164,740,51,7),[105,725,120,31]))
  p.group(x,y,a,k,()=>{
    const l=mix(-9.6,-12,load),r=mix(9.12,12,load)
    const v=mix(-3.84,-8,load),w=mix(-4.56,-8,load)
    const b=mix(3.6,8,load),h=mix(4.56,8,load)
    const edge=mix(.91,1.66,load)
    const flap=mix(1.2,1.8,load)-open*19
    shape([l,v,r,w,12,b,-12,h,l,v],C.coral,edge)
    if(flap<v)shape([l,v,0,flap,r,w,l,v],C.coral,1.18)
    if(open>0) {
      p.clip([-11,-18,11,-18,11,2,-11,2],()=>p.group(0,6-17*open,0,.54,()=>{
        shape('M-18 -9 L18 -10 18 10 -18 9Z','#fff2c3',1.22)
        const boat=ease(t,.35,.39)
        shape('M-13 2 L-13 -2 -11 -2 -11 -7 -8 -7 -8 -2 -5 -2 -5 2Z',C.sun,1.28,boat)
        line([-11,-5,-8,-5],.96,C.ink,boat)
        shape('M-16 2 L-2 2 -5 6 -13 6Z',C.gold,1.28,boat)
        line('M1 -7 L1 6 M-1 3 L1 6 3 3 M-1 -4 L1 -7 3 -4',1.22,C.red)
        line([6,-5,14,-5,14,4,6,4,6,-5],1.11,C.ink,ease(t,.68,.22))
        line([7,-1,10,2,16,-7],2.42,C.ink,q.check)
      }))
    }
    shape([l,v,0,1.8,r,w,12,b,-12,h,l,v],C.red,mix(.6,1.41,load))
    line([-11,h-.6,-2,-.63,1,-.4,11,b-.6],mix(.44,.97,load))
    if(flap>=v)shape([l,v,0,flap,r,w,l,v],C.coral,mix(.79,1.24,load))
    line([l+2,v+1,r-4,w+1],.66,C.cream,load)
  })
}

function letterPose(u,board,frame) {
  const load=ease(u,.039,.096)
  const [a,b]=board.at(-19,91)
  // Pass through the release with speed, halfway up a longer stroke.
  const lift=2*ease(u,send.u-.07,.14)
  return {
    x:mix(mix(161,a,load),(send.x-frame.x)/frame.k,lift),
    y:mix(mix(727,b,load),(send.y-frame.y)/frame.k,lift),
    a:mix(board.angle*load-.09*sin(load*PI),send.a,lift),
    k:mix(mix(100/24,4.58,load),send.k/frame.k,lift),
    load,
  }
}

// A different hand sends the reel. The fingers keep the axle right up
// to the top of the swing, including a departure in mid-measurement.
function wind(u,q) {
  const ready=ease(u,.044,.117),throwing=ease(u,.185,.092)
  const reel=ease(u,.008,.157)
  return {...q,posted:true,tx:mix(q.tx,599,ready)-84*throwing,
    ty:mix(q.ty,610,ready)-65*throwing,lift:mix(q.lift,1,ready),
    length:mix(q.length,11,reel),tape:q.tape*(1-reel)}
}

function launch(p,u,s,q,frame,back) {
  const base=hold(p,s,q.crew.report)
  const board=boardPose(u,base)
  const {snap,pull}=board
  const note=letterPose(min(u,send.u),board,frame)
  const take=ease(u,.018,.062)
  const duck=ease(u,.198,.127),jump=ease(u,.194,.081)
  const dx=19*duck,dy=4*duck
  const stride=ease(u,.342,.119)
  const wx=-9*ease(u,toss,.091)-141*stride,wy=-12*sin(2*PI*stride)
  const x=mix(note.x,128,jump),y=mix(note.y,275,jump)
  const flinch=sin(PI*ease(u,.192,.095))
  p.fade(1-ease(u,.141,.098),()=>crewShadows(p))
  p.group(dx,dy,0,1,()=>mood(p,s,{...q,dispatch:{
    x:x-dx,y:y-dy,look:take,blink:flinch,lean:.06*pull-.053*snap,
  }}))
  const [a,b]=board.at(118,-9*pull+12)
  const rest=ease(u,.365,.061)
  const hx=mix(mix(base.u,a,ease(u,.019,.106)),384+wx,rest)
  const hy=mix(mix(base.v,b,ease(u,.019,.106)),665+wy,rest)
  p.line('M'+(479+q.dx+wx)+' '+(662+wy)+' Q'+(448+q.dx+wx)+' '+(686+wy-36*snap)+' '+hx+' '+hy,4.42)
  p.group(wx,wy,0,1,()=>apprentice(p,s,{...q,dispatch:{
    x:x-wx,y:y-wy,look:ease(u,.038,.061),blink:sin(PI*ease(u,.221,.078)),
    lean:.113*pull-.117*snap,
  }},9*sin(PI*snap)))
  if(u<.411)board.paint(p,()=>{
    p.layer('improve:guide',()=>drawGuide(p),[-129,-162,258,305],1.4)
    amendment(p,pressTime(s),q.check)
  })
  const free=ease(s.t,2.43,.17)
  p.fade((1-free)*(1-take),()=>grip(p,base.a+5*free,base.b+12*free,.14,1))
  grip(p,hx,hy,3.12-.46*pull,.99)
  // The reviewer hooks the corner with the pencil, then snaps it clear.
  const away=ease(u,.169,.058)
  const pen={at:(i,j)=>{
    const [x,y]=base.at(i,j)
    const a=mix(note.x-39-dx,169,away),b=mix(note.y+6-dy,655,away)
    return [mix(x,a,take),mix(y,b,take)]
  }}
  p.group(dx,dy,0,1,()=>write(p,{...s,leave:max(s.leave||0,take)},pen,q.crew))
  if(u<send.u)packet(p,u,note,q,pressTime(s))
  const spark=sin(PI*ease(u,back?.185:.216,.085))
  click(p,...board.at(-126,-95),-1,spark,23)
  if(u<toss)tapeMeasure(p,q)
  else {
    const drop=ease(u,toss,.095)
    const handX=mix(q.tx-16,560+wx,drop),handY=mix(q.ty-14,647+wy,drop)
    p.line('M'+(529+q.dx+wx)+' '+(639+wy)+' Q'+mix(599+q.dx-88*q.lift,532+wx,drop)+' '+mix(666-q.lift*89,683+wy,drop)+' '+handX+' '+handY,4.36)
    grip(p,handX-3,handY,.18,.96)
  }
}

// Follow the pair to the cafe and the surveyor to the park bench.
// At this size the town can take over their feet for the last steps.
export function desk(p,u,low,q,back,lens) {
  if(u>=.61)return send
  const frame=near(u,lens)
  const other=near(u,lens,true)
  const pose=wind(u,q)
  const lit=low.t<5.7 ? low : {...low,t:low.t+u*.88}
  if(u<.486){
    p.group(other.x,other.y,0,other.k,()=>surveyor(p,lit,pose,10*sin(PI*ease(u,.31,.095))))
    p.group(frame.x,frame.y,0,frame.k,()=>{
      if(u<.017){
        readers(p,lit,pose)
        p.layer('improve:mail',()=>mail(p),[96,697,139,65])
        tapeMeasure(p,pose)
      }else launch(p,u,lit,pose,frame,back)
    })
  }else{
    const q=ease(u,.486,.103)
    const friend=(group,x,y,h,sx,sy,sz,id,face,role)=>{
      const px=mix(group.x+x*group.k,lens.X(sx),q)
      const py=mix(group.y+y*group.k,lens.Y(sy),q)
      agent(p,Math.max(0,lens.time),px,py,mix(h*group.k,lens.k*sz,q),id,face,{
        role,hat:id!=='gold',step:4*PI*q,motion:1-q,up:role==='read'?.97:0,
        steam:true,lean:.068*sin(q*PI)
      })
    }
    friend(frame,119,696,172,156,588,26,'gold',1,'mug')
    friend(frame,335,701,148,213,591,26,'white',-1,'mug')
    friend(other,904,669,173,746,541,35,'red',1,'read')
  }
  return u<send.u?null:send
}

export function rewind(p,u,lens,q){
  if(u<toss)return
  if(u<land){
    const flight=(u-toss)/(land-toss)
    const fall=flight*(1.13-.13*flight)
    const start=near(toss,lens),pose=wind(toss,q)
    const x=mix(start.x+(pose.tx-3)*start.k,lens.X(275),fall)+14*sin(fall*PI)-25*sin(fall*PI*2)
    // The reel spins over the bank and rolls toward the two builders.
    const y=mix(start.y+(pose.ty-17)*start.k,lens.Y(689)-33,fall)-21*sin(fall*PI)
    const k=mix(start.k,lens.k*.437,fall)
    p.group(x,y,-1.61*fall-PI*2*fall,k,()=>{
      p.ctx.translate(3,17)
      tapeMeasure(p,{...q,free:true,tx:0,ty:0,length:11,tape:0})
    })
  }else{
    const out=ease(u,land,.214)
    lens.at(p,()=>{
      const bounce=sin(PI*ease(u,land,.114))
      const roll=33*(1-ease(u,land,.185))/lens.k
      p.group(275,689-roll-6*bounce,.073*sin(out*PI),1,()=>{
        p.ctx.translate(-275,-689)
        tape(p,out)
      })
      click(p,262,683-roll,-1,bounce,9)
    })
  }
}
