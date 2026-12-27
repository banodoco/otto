import { ease, mix } from '../ink/paths.js'
import { grip, pencil } from '../ink/scenes/improve-pen.js'
import { exchange, finish } from './second.js'

const { sin, cos, PI, max, min, hypot, floor } = Math
const scale=.94, base=594*(1-scale)
const beat=(t,a,b,r=.14,f=.22)=>ease(t,a,r)-ease(t,b,f)
const since=(s,key)=>s.still?Infinity:s.actions?.[key]??(s.poke===key?s.sincePoke:null)??Infinity

// The gaze leads the hand from one subject to the next.
const poses=[
  //   x    y     lid   brow    lean    hand x,y   wrist  smile
  [ 430, 281,    .12,   .5,    .004,    284,428, -2.55,    11 ],
  [ 620, 260,      0,   .2,   -.032,    271,390, -2.89,     6 ],
  [ 430, 310,    .49,  1.4,   -.052,    223,522, -1.72,    -4 ],
  [ 584, 314,    .31,  -.9,    .046,    211,518, -2.69,     0 ],
  [ 677, 287,    .04,   .6,    .022,    225,519,   .01,     8 ],
  [ 616, 258,    .22,   .1,   -.017,    281,412, -2.66,    17 ],
]

function cues(s){
  const t=s.still?3:s.t, age=s.age??t, u=t%28
  const e=exchange(s)
  const i=min(floor(s.phase),4), q=s.phase-i
  const a=poses[i], b=poses[i+1]
  const move=(j,delay=.14,duration=.72)=>mix(a[j],b[j],ease(q,delay,duration))
  const on=j=>1-ease(Math.abs(s.phase-j),.1,.76)
  const tap=since(s,'gold'), call=beat(tap,0,1.08,.12,.34)
  const cross=s.repeat?call:0, hello=call-cross
  const wink=hello*beat(tap,.31,.52,.064,.11)
  const warn=cross*ease(tap,.075,.22)
  const wag=cross?beat(tap,.2,.77,.15,.28)*sin((tap-.2)*15):0

  const busy=e?e.rise*max(1-ease(e.age,4.4,.51),beat(e.again,0,1.82)):0
  const drink=since(s,'cup')
  const sip=(...args)=>s.still?0:max((1-busy)*beat(u-14.32,...args),beat(drink,...args))
  const reach=sip(0,1.42,.24,.28)
  const lift=sip(.24,1.1,.4,.32)
  const tilt=sip(.61,.91,.2,.23)
  const glance=sip(0,.35,.13,.17)
  const free=s.still?0:1-max(reach,call,busy)

  // Leave a beat before looking at the audience.
  const letter=age%10.8-2.45, stamp=age-1.47
  const watch=(scene,when,key)=>(...args)=>free*on(scene)*max(
    beat(when,...args),beat(since(s,key),...args))
  const inbox=watch(2,letter,'letter'), done=watch(4,stamp,'stamp')
  const land=inbox(-.045,.06,.10,.26), press=done(-.045,.06,.10,.32)
  const flinch=max(inbox(-.03,.05,.06,.1),done(-.03,.12,.064,.13))
  const source=free*on(0)
  const file=source*beat(since(s,'files'),0,.4)
  const show=max(file,source*beat(since(s,'letter'),0,.4))
  const fold=source*beat(t%8.7,4.55,5.5,.51,.73)*(1-show)
  const down=max(inbox(-.61,.39),done(-.3,.3),fold)
  const look=max(inbox(.39,1.48),done(.35,1.29))
  const meet=max(look,free*max(on(0)*beat(t,.53,1.65,.13,.18),
    beat(u,7.23,8.39),beat(u,20.23,21.03))*(1-down))
  const aside=on(0)*(1-ease(t,1.34,.73))
  const note=free*max(aside,beat(u,23.16,24.21,.56,.63))
  const read=free*max(on(0)*(1-ease(t,.53,.13)),beat(u,22.96,24.37))
  const nod=hello*beat(tap,.27,.49,.16,.29)+press+(e?.accent??0)
  const lean=move(4)+.004*sin(2.34*t)+.046*note-.054*reach+.03*lift+.04*nod-.04*cross-.027*land
  const turn=(x,y)=>[101+(x-101)*cos(lean)-(y-594)*sin(lean),594+(x-101)*sin(lean)+(y-594)*cos(lean)]
  const [fx,fy]=turn(166,454)
  const [mx,my]=turn(165,497)

  // Turn the rim about the lips. The handle follows, then the wrist.
  const arc=sin(PI*lift), angle=.43*tilt-.08*arc
  const cup={
    x:mix(74,mx-14*cos(angle)-23*sin(angle),lift)-19*arc,
    y:mix(588,my-14*sin(angle)+23*cos(angle),lift)-15*arc,
    angle, lift,
  }
  const blink=max(beat(u%5.6,4.04,4.12,.063,.106)*(1-call),tilt,
    beat(tap,0,.068,.052,.09),flinch)
  // Both strokes are registered to the nib. If we arrive at a later
  // chapter, the pencil is already clear and the check is complete.
  const write=t+.76*ease(s.phase,0,.4)
  const mark=ease(write,.06,.085), check=ease(write,.15,.23)
  const nibX=218+6*mark+19*check, nibY=591+5*mark-16*check
  const touch=1-ease(write,.39,.36)
  const hx=mix(move(5),226,note), hy=mix(move(6),522,note)
  const flick=wink*(1-ease(hy,428,58))
  const wrist=mix(mix(move(7),-.04,note),-2.85,warn)+.042*sin(2.3*t)+.24*wag-.24*flick
  const hand={
    x:mix(mix(hx,282,warn)+7*wag+1.6*sin(1.86*t),nibX+42*sin(wrist),touch),
    y:mix(mix(hy,422,warn)-9*flick+9*press-9*land+10*fold-7*show+2*cos(2.1*t),nibY-42*cos(wrist),touch),
    angle:wrist,
  }
  // Swing the eraser out past the cheek on the way up.
  const swing=(1-touch)*(1-ease(hand.y-42*cos(wrist),501,26))
  hand.x+=swing*max(0,230-hand.x-42*sin(wrist))
  if(e){
    const {offer,release,pass}=e
    const home=144+28*note-13*flick-6*e.accent
    hand.x=mix(hand.x,(pass.x+21*release)/scale,offer)+13*sin(PI*offer)
    hand.y=mix(hand.y,(pass.y+home*release-base)/scale,offer)
    hand.angle=mix(hand.angle,pass.angle+.17*release*wag,offer)
  }
  return {e,busy,t,reach,mark,check,fx,fy,mx,my,lean,turn,hand,cup,
    glance,blink,nod,meet,call,cross,wink,read,
    lid:move(2),brow:move(3)+.46*show,smile:move(8),
    x:mix(move(0,.05,.6),779,file),y:mix(move(1,.05,.6),523,down)}
}

export function hostHit(x,y,s){
  x/=scale
  y=(y-base)/scale
  if(x>320||y<249||y>650)return ''
  const {cup,hand}=cues(s)
  const pad=s.small?19:4
  if(Math.abs(x-cup.x+7)<39+pad&&Math.abs(y-cup.y)<33+pad){
    return cup.lift||since(s,'cup')<1.6?'':'cup'
  }
  if(x>=39-pad&&x<=245+pad&&y>=350-pad&&y<=600+pad)return 'gold'
  if(x>=143-pad&&x<=258+pad&&y>=569&&y<=611+pad)return 'gold'
  if(hypot(hand.x-x,hand.y-y)<45+pad)return 'gold'
  return ''
}

function square(p){
  const {C,shape,line,hatch}=p
  const side='M43 379 L90 405 93 594 45 564 Z'
  shape(side,'#e7ac1e',4.6)
  hatch(side,5.1,-.94,1.58,'#29170cbe')
  shape('M43 379 L182 353 241 375 90 405 Z',C.sun,4.62)
  shape('M90 405 L241 375 244 564 93 594 Z',C.gold,4.91)
  line('M97 409 L229 380',2.92,'#fffa9aaa')
  line('M99 586 L219 561',2.19,'#9b610f71')
}

function note(p,c){
  const {C,line,shape}=p
  shape('M169 579 L260 573 246 611 147 618 Z','#80461033',0)
  shape('M161 574 Q216 575 258 569 L244 605 Q199 612 142 611 Z',C.white,3.8)
  line('M177 584 L214 583 M171 596 L203 595',2.98)
  if(c.check)line([218,591,224,596,224+19*c.check,596-16*c.check],4.24)
  else line([218,591,218+6*c.mark,591+5*c.mark],4.24)
}

function face(p,s,c){
  const {fx,fy,mx,my,lean,blink,wink,call,cross,meet,read,glance,nod}=c
  const x=fx*scale,y=fy*scale+base
  const d=hypot(c.x-x,c.y-y)
  let dx=(c.x-x)/d,dy=(c.y-y)/d
  if(c.e){
    const giving=c.e.offer*(1-c.e.release)
    dx=mix(dx,.68-.23*giving,c.e.rise)
    dy=mix(dy,-.72-.17*giving,c.e.rise)
  }
  dx=mix(mix(dx,.32,read),-.62,glance)
  dy=mix(mix(dy,.96,read),.78,glance)
  if(s.pointer&&!s.still){
    const u=s.pointer.x-x,v=s.pointer.y-y,r=hypot(u,v,41)
    const w=(1-ease(r,104,224))*(1-c.busy)
    dx=mix(dx,u/r,w)
    dy=mix(dy,v/r,w)
  }
  const aside=max(meet,call,c.cup.lift)
  dx*=1-aside
  dy*=1-aside
  const a=lean-.176+.09*aside+.1*cross
  const lid=mix(mix(c.lid,.14+.68*cross,call),.19,read)
  const brow=mix(c.brow,1.32,aside)
  p.group(fx+7*dx-4*aside,fy+7*dy+8*nod+5*cross,a,1,()=>{
    const draw=shut=>p.eyes(0,0,20.8,dx*cos(a)+dy*sin(a),dy*cos(a)-dx*sin(a),shut,lid)
    if(wink){
      p.clip([-46,-26,0,-26,0,26,-46,26],()=>draw(max(blink,wink)))
      p.clip([0,-26,46,-26,46,26,0,26],()=>draw(blink))
    }else draw(blink)
    for(const k of [-1,1]){
      const up=-34-k*brow*5+12*lid+7*blink
      p.group(k*21,up,k*(.09-.59*cross),1,()=>p.line('M-11 0 Q-1 -8 12 -1',3.95))
    }
  })
  p.group(mx+6*dx-3*aside,my+4*dy+4*nod,a,1,()=>{
    const smile=mix(c.smile+4*meet,18-25*cross,call)
    p.line('M-12 0 Q-2 '+smile+' 12 -2',3.65)
  })
}

function mug(p){
  const {C,shape,oval,line}=p
  shape('M-22 -15 Q-46 -19 -44 3 Q-42 19 -21 16 L-21 7 Q-35 9 -35 -1 Q-35 -9 -21 -7 Z',C.white,3.72)
  shape('M-27 -20 L-25 23 Q-5 35 25 25 L27 -19 Z',C.cream,4.1)
  p.hatch('M-24 -14 L-16 -9 -15 26 -23 23Z',3.7,-.91,1.36,'#46250d77')
  oval(0,-20,27,7.7,C.white,3.82)
  oval(1,-19,21.3,4.38,C.ink,0,1,0)
  line('M-9 -2 L-16 5 -9 11 M4 -5 L-3 15 M12 -1 L19 5 12 11',3.16)
}

function coffee(p,c){
  const {oval,line}=p
  const {x,y,lift,angle}=c.cup
  const [ax,ay]=c.turn(47,451)
  const arc=sin(PI*c.reach)
  const [hipX,hipY]=c.turn(65,493)
  const hx=mix(hipX,x-41*cos(angle)-sin(angle),c.reach)-22*arc
  const hy=mix(hipY,y-41*sin(angle)+cos(angle),c.reach)
  line(`M${ax} ${ay} Q${2+13*c.reach} ${502+44*c.reach} ${hx} ${hy}`,4.84)
  p.fade(1-lift,()=>oval(71,618,43,6,'#56280d3c',0,1,0))
  p.group(x,y,angle,1,()=>{
    p.layer('desk.mug',()=>mug(p),[-50,-35,84,72],1.38)
    p.fade(1-ease(lift,0,.54),()=>{
      const steam=d=>{line(d,7,'#fff3b7c1');line(d,2.95)}
      p.group(-7,-37,.18*sin(c.t*2.4),1,()=>steam('M0 0 C9 -10 -12 -16 1 -31'))
      p.group(8,-38,.17*cos(c.t*2.4),.84,()=>steam('M0 0 C11 -11 -12 -14 0 -29'))
    })
  })
  grip(p,hx,hy,.1+angle,1.19)
}

function draw(p,s,c){
  const {hand:{x,y,angle},lean}=c
  p.hatch('M42 570 L103 599 75 610 214 601 273 561 150 561 Z',4.7,-.56,1.48,'#3f210f91')
  p.group(101,594,lean,1,()=>{
    p.ctx.translate(-101,-594)
    p.layer('desk.gold',()=>square(p),[36,339,214,264],1.28)
  })
  note(p,c)
  face(p,s,c)
  const [ax,ay]=c.turn(242,477)
  const low=ease(y,451,94)
  p.line(`M${ax} ${ay} C${291+13*low} ${514-12*low} 314 ${482+92*low} ${x} ${y}`,4.87)
  if(!c.e){
    pencil(p,x-42*sin(angle),y+42*cos(angle),angle,1.20,p.C.gold)
    grip(p,x,y,angle+2.35,1.3)
  }
  coffee(p,c)
}

export function host(p,s){
  const c=cues(s)
  p.group(0,base,0,scale,()=>draw(p,s,c))
  if(c.e)finish(p,c.e,{x:c.hand.x*scale,y:c.hand.y*scale+base,angle:c.hand.angle},scale)
}
