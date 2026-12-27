import { blink, gaze, grip, pencil, pulse, rays, shade, shadow } from './improve-pen.js'
import { age, attention as attend, beat, cupPose, mug } from './improve-cues.js'
import { aside, clasp, contact, fastened, upFront } from './improve-owner.js'
import { walker } from './improve-crossing.js'

const { sin, cos, PI, max, min } = Math

// Two or three syllables, then a held expression. Keep even the open
// vowels small enough to sit in the space under the eyes.
function mouth(p,x,y,angle,width,smile,voice) {
  const open = voice
  p.group(x,y,angle,1,()=>{
    const w=width*(1-.46*open)
    if(open>.06)p.oval(0,1,w,open*5.2,p.C.ink,1.58,1,0)
    else p.line('M'+(-w)+' 0 Q1 '+smile+' '+w+' -1',2.76)
  })
}

function square(p) {
  const { C, line, shape } = p
  shade(p, 'M29 547 L73 569 74 702 31 678 Z', '#e7ac1e', 4.12, 4.1, -.94, '#28180cc9')
  shape('M29 547 L145 522 182 542 73 569 Z', C.sun, 4.22)
  shape('M73 569 L182 542 183 672 74 702 Z', C.gold, 4.12)
  line('M78 572 L174 549', 2.45, '#fffba389')
  line('M79 696 L170 671', 1.86, '#b677127c')
}

function coffee(p, t, sip, tilt, hand) {
  const { C, oval, shape, line } = p
  const {x,y,angle} = cupPose(sip,tilt)
  p.fade(1-sip, () => shadow(p, x, 726, 36, 7))
  p.group(x, y, angle, 1, () => {
    shape('M-16 -12 Q-39 -16 -36 2 Q-34 15 -18 13 L-18 6 Q-29 7 -29 -1 Q-29 -7 -16 -5 Z', C.white, 3.19)
    shape('M-22 -16 Q-23 4 -21 19 Q1 30 21 20 L22 -15 Z', C.cream, 3.65)
    p.hatch('M-20 -13 L-12 -9 -12 23 -20 20Z', 2.8, -.83, 1.22, '#46250d77')
    oval(0, -16, 22, 6, C.white, 3.19)
    oval(1, -15, 17.12, 3.46, C.ink, 0, 1, 0)
    line('M-8 -1 L-14 4 -8 9 M4 -4 L-2 12 M11 -1 L16 4 11 9', 2.78)
    p.fade(1-sip, () => {
      p.group(-6,-31,.2*sin(t*3),1, () => line('M0 0 C8 -10 -11 -12 1 -25', 2.45))
      p.group(6,-32,.26*cos(t*3),.87, () => line('M0 0 C8 -10 -10 -12 1 -24', 2.66))
    })
    if(hand)p.fade(Number(hand),()=>grip(p,-33,1,.14,.76))
  })
}

function drawGuide(p) {
  const { C, line, shape, oval } = p
  const wood = 'M-112 -132 Q-121 -132 -121 -121 L-119 123 Q-118 135 -104 135 L110 135 Q120 135 120 124 L120 -119 Q120 -132 110 -132 Z'
  shade(p, wood, '#dfaa75', 4.48, 4.24, -.82, '#7034096e')
  line('M-114 -123 L-113 124 105 129', 1.95, '#ffe2b789')
  shape('M-103 -117 L106 -116 108 115 Q20 121 -105 118 Z', C.stone, 2.72)
  shape('M-105 -121 Q17 -117 105 -121 L104 114 Q35 108 -107 114 Z', C.white, 3.62, 1, .52)
  shape('M-48 -108 L-48 -126 Q-48 -132 -35 -132 L-23 -132 C-23 -162 24 -162 24 -132 L42 -132 Q50 -132 50 -125 L50 -107 Z', C.gold, 3.88)
  oval(1, -139, 6.15, 6.21, C.cream, 3.29)
  line('M-42 -114 L44 -114', 2.1, C.sun)
  const title = 'review.md', h = 29.8
  p.write(title, -p.width(title,h)/2, -60, h)
  line('M-91 -48 Q0 -53 91 -48', 3.55)
  // The check the previous crew knew to make.
  p.dot(-48, -30, 7.3)
  line('M-48 -22 L-52 -4 M-68 -11 Q-59 -23 -48 -22 L-36 -14 -31 -16 M-51 -6 L-63 7 -70 4 M-51 -6 L-39 6 -33 4', 5.42)
  line('M-79 13 L-79 29 M-15 12 L-15 28 M-71 21 L-24 21 M-64 14 L-71 21 -63 27 M-31 13 L-24 21 -32 28', 3.21)
  line('M29 -22 L71 -24 72 16 31 18 Z', 3.62)
  line('M41 -5 L51 7 78 -33', 6.93)
}

// The same height mark survives the flip from the proposal to the guide.
export function clearance(p,q=1) {
  p.line('M10 91 L10 43 M3 52 L10 43 18 51 M3 82 L10 91 17 82', 3.65, '#ee391f', q)
}

// On the way to port, finish a bite already in progress. The clock of
// the survey (including the empty checkbox) stays where we left it.
export function pressTime(s) {
  return s.t>=contact ? s.t+.36*(s.leave||0) : s.t
}

function amendment(p, t, check, showClearance=true) {
  const { C, ease, line, dot, shape } = p
  const red = '#ee391f'
  // The loose corner lifts off the wood. See its white underside until
  // the clip squeezes the curl and its cast shadow flat together.
  const curl=1-ease(t,contact,fastened-contact)
  const lip=104+38*curl
  const edge=100-32*curl
  const base=104-26*curl
  shape([-95,39,106,35,110,107+8*curl,-95,109,-95,39],'#69401545',0)
  shape('M-97 35 Q-9 31 79 34 Q96 34 '+(104+23*curl)+' '+(34-9*curl)+
    ' L'+lip+' '+edge+' Q'+(104+13*curl)+' '+(100+5*curl)+' '+base+' 100 Q-6 101 -98 104 Z','#fff2c3',2.83)
  if(curl) {
    const tip=104-8*curl,top=100-45*curl
    shape([base,100,tip-12*curl,top+9*curl,lip,edge,base,100],'#864e2059',0)
    const flap='M'+base+' 100 Q'+tip+' '+(100-13*curl)+' '+tip+' '+top+
      ' L'+lip+' '+edge+' Q'+(104+13*curl)+' '+(100+5*curl)+' '+base+' 100 Z'
    shape(flap,C.white,2.83)
    p.hatch(flap,5.24,-.94,1.22,'#815f3a89')
  }
  const boat = ease(t, .35, .39)
  line('M-90 70 L-69 70 M-80 60 L-80 80', 5.47, red, ease(t, .14, .26))
  shape('M-46 74 L-45 60 -38 60 -38 45 -29 45 -29 59 -18 59 -18 75 Z', C.sun, 3.21, boat)
  line('M-36 50 L-31 50 M-36 56 L-30 56', 2.65, C.ink, boat)
  p.fade(boat, () => {
    dot(-37, 67, 2.44)
    dot(-27, 67, 2.44)
  })
  shape('M-58 73 L-5 72 Q-8 83 -18 89 L-48 89 Z', C.gold, 3.17, boat)
  line('M-59 92 Q-52 86 -46 91 Q-40 96 -33 91 Q-24 86 -17 91 Q-11 95 -5 89', 3.18, '#2761bb', boat)
  if(showClearance)clearance(p)
  line('M29 49 L72 47 73 89 30 90 Z', 3.62, C.ink, ease(t,.68,.22))
  line('M40 68 L52 80 78 39', 7.12, C.ink, check)
  if(t>=contact) {
    clasp(p,t)
    rays(p,102,40,-.16,pulse(p,t,fastened,1.76,.04,.135))
  }
}

function helmet(p, x, y, k, tilt) {
  p.group(x, y, tilt, k, () => {
    p.layer('improve:hat', () => {
      const { shape, C, line } = p
      shape('M-47 -5 Q-47 -48 -7 -51 C25 -55 46 -36 46 -6 Z',C.gold,3.98)
      p.hatch('M39 -32 Q26 -10 -17 -14 L-21 -6 44 -6 Q45 -18 39 -32Z',3.3,-1,1.22,'#ac540984')
      shape('M-20 -9 Q-20 -46 1 -52 Q12 -54 16 -48 Q-4 -46 -6 -8 Z', C.sun, 3.34)
      shape('M-55 -13 Q-12 -5 41 -13 Q52 -16 54 -10 Q56 -4 46 -1 Q3 9 -52 0 C-65 -3 -68 -10 -55 -13Z', C.gold,3.84)
      line('M-56 -9 Q-24 -3 0 -6 M-38 -23 Q-36 -33 -28 -37',2.93,'#fffadaee')
      line('M9 -1 L40 -6',2.12,'#ae570d9b')
    }, [-69,-60,131,75], 1.32)
  })
}

function white(p) {
  const { C, shape, line } = p
  shade(p, 'M548 585 L569 566 574 687 548 709Z', '#eddcc8', 3.84)
  shade(p, 'M468 583 L491 564 491 619 468 637Z', '#eddcc8', 3.84)
  shape('M414 574 L438 556 491 564 468 583Z', C.white,3.95)
  shape('M468 637 L491 619 519 625 500 643Z', C.paper,3.84)
  shape('M500 577 L521 558 569 566 548 585Z',C.white,3.84)
  shape('M414 574 L468 583 468 637 500 643 500 577 548 585 548 709 416 684 Z',C.cream,4.19)
  line('M473 638 L499 643',2.58)
  line('M421 680 L544 702',1.64,'#b27b4773')
}

function partner(p) {
  const { C, shape, line } = p
  shade(p, 'M931 521 L964 507 964 557 949 563 949 616 944 649 925 664Z', '#cc391e',3.64)
  shade(p, 'M940 601 L969 588 969 646 942 661Z', '#dc3b22',3.88)
  shape('M850 528 L877 515 964 507 931 521Z', C.coral,3.74)
  shape('M930 562 L964 557 970 588 940 600 930 600Z', C.coral,3.56)
  shape('M850 528 L931 521 932 600 942 599 942 661 886 667 885 583 851 585Z', C.red,4.01)
  line('M856 534 L925 528',2.76,'#ffcaaaab')
  line('M890 663 L938 657',1.88,'#8c1d129d')
}

// Keep the pencil nib and both grips attached to a moving clipboard.
function hold(p, s, show=0) {
  const { t } = s, { ease, mix } = p
  const pass = ease(t,2.26,.46)
  const snap=pulse(p,t,1.58,1.68,.1,.15)
  const x = mix(262,294,pass)-6*show-4*snap, y = 588+12*(1-pass) - 18*sin(PI*pass)-8*show+3*snap
  const angle = -.02 - .09*pass - .056*sin(PI*pass) + .004*sin(t*2.7) + .047*show + .025*snap
  const at = (u,v) => [x+cos(angle)*u-sin(angle)*v, y+sin(angle)*u+cos(angle)*v]
  const [a,b] = at(-119,41), [c,d] = at(119,12)
  const take = ease(t,2.11,.34)
  const [u,v] = [mix(462+40*aside(t),c,take),mix(661-35*aside(t),d,take)-23*sin(PI*take)]
  return {x,y,angle,at, a,b, u,v}
}

// A dispatch supplies the position of the flying letter. Keep looking
// at the last object of interest until the letter actually takes off.
function follow(p,dispatch,eye) {
  if(!dispatch?.look)return eye
  const {x,y,look}=dispatch
  return [p.mix(eye[0],x,look),p.mix(eye[1],y,look)]
}

function mood(p,s,q,withCup=true) {
  const { t } = s
  const { mix, ease } = p
  const {u,k,free,ask,report,startle} = q.crew
  const cup = mug(s), {lift:sip,tilt} = cup
  const gold = age(s,'gold')
  const cross = k*beat(gold,.07,.69,.2,.29)
  const glance = k*max(beat(u,4.49,5.11)*Number(t>=36),beat(u,18.35,18.94),beat(age(s,'cup'),0,.27))
  const point = q.tape*q.pose(at => 1-ease(at,2.4,.31))
  const interest = free*max(beat(u,12.33,13.44),beat(u,27.96,29.24))
  let lookX = mix(200+ease(t,.29,.48)*77,480,ease(t,.86,.21))
  let lookY = mix(658,600,ease(t,.78,.22)) + point*170 - interest*306
  const decision=pulse(p,t,.94,1.91,.11,.14)
  lookX=mix(lookX,416,decision)
  lookY=mix(lookY,533+165*beat(t,1.39,1.72),decision)
  lookX = mix(mix(lookX,215,ask),68,glance)
  lookY = mix(mix(lookY,682,ask),730,glance)
  const [a,b]=follow(p,q.dispatch,attend(s,'gold',116,598,lookX,lookY,ease(t,3.54,.6)))
  const eyebrow = 1 - ease(t,1.76,.39) + .69*point + .98*cross + .78*startle
  const satisfaction = ease(t,1.79,.24)
  const nod=beat(t,1.78,1.91,.13,.21)
  const lean = pulse(p,t,.16,.9,.38,.3) + ask - 1.21*cross + .45*report + 1.24*nod
  p.group(75,701, .053*lean - .038*tilt + (q.dispatch?.lean||0), 1, () => {
    p.group(-75,-701,0,1, () => {
      p.layer('improve:reviewer', () => square(p), [20,510,176,203],1.22)
      const blinkNow=max(blink(p,s,.63),tilt,nod,k*beat(gold,0,.066,.049,.09),q.dispatch?.blink||0)
      const lid=.36+.27*satisfaction-.34*ask-.42*startle+.29*cross
      gaze(p,106+10*ease(t,.97,.45),598,14,-.17,a,b,blinkNow,eyebrow,lid)
      mouth(p,117,627,-.17,9.7,8+4*satisfaction-15*cross,ask*(.5+.5*sin(u*13.4)))
    })
  })
  const reach = ease(t,2.55,.34)
  const hx = cup.x-33*cos(cup.angle)-sin(cup.angle)
  const hy = cup.y-33*sin(cup.angle)+cos(cup.angle)
  p.fade(reach, () => p.line('M38 618 Q'+(12-7*sip)+' '+(670-8*sip)+' '+hx+' '+hy,4.48))
  if(withCup)coffee(p,t,sip,tilt,reach===1 ? 1-ease(s.leave||0,.64,.36) : 0)
  if(reach>0 && reach<1) grip(p, 33+11*(1-reach), 657+43*reach, .14, .76)
}

function write(p,s,board,crew) {
  const { t } = s
  const { ease,mix } = p
  const settle = ease(t,.87,.27)
  const drawPlus = ease(t,.11,.25)
  const trace = ease(t,.37,.32)
  const box=ease(t,.68,.22)
  const xNib = -91+min(1,drawPlus*2)*22-ease(drawPlus,.45,.17)*11+109*trace+43*max(0,min(1,4*box,3-4*box))
  const yNib = 70-10*ease(drawPlus,.4,.19)+20*ease(drawPlus,.67,.3)+sin(trace*PI*6)*12-31*ease(trace,.74,.26)+41*max(0,min(1,4*box-1,4-4*box))
  const [u,v] = board.at(xNib,yNib)
  const leave=s.leave||0
  let x = mix(u,175+4*sin(2*t),settle), y = mix(v,634+3*sin(2*t),settle)-11*sin(PI*settle)
  let angle = mix(-1.95 + .19*sin(17*t),-2.37,settle)
  if(crew) {
    const {u:time,k,free,ask} = crew
    // Two taps on the boat line. A raised pencil asks for quiet.
    const dot = max(beat(time,6.99,7.16,.11,.17),beat(time,7.54,7.69,.13,.14))
    const aim = board.at(-58+10*dot,79+4*dot)
    const mark = ask*ease(time,6.68,.37)
    const wag = max(k*beat(age(s,'gold'),.14,.86,.23,.39),free*beat(time,30,30.77,.25,.35))
    x=mix(mix(x,aim[0],mark),158+4*sin(14*t),wag)
    y=mix(mix(y,aim[1]-12*(1-dot),mark),580,wag)-9*sin(PI*mark)
    angle=mix(mix(angle,-1.92,mark),-3.02-.14*sin(14*t),wag)
    if(leave) {
      const entry=board.at(-91,70)
      x=mix(x,entry[0],leave)
      y=mix(y,entry[1],leave)
      angle=mix(angle,-1.95,leave)
    }
  }
  const handX = x + sin(angle)*31, handY = y - cos(angle)*31
  // The outgoing reviewer changes grip as the guide turns over.
  const elbow=mix(685+6*sin(PI*settle),678,leave)
  p.line('M'+(102-leave)+' 653 Q'+(126-leave)+' '+elbow+' '+handX+' '+handY,4.28-.02*leave)
  pencil(p,x-2*leave*sin(angle),y+2*leave*cos(angle),angle,1.08+.07*leave,p.C.gold)
  grip(p,handX,handY,angle+2.42,.97)
}

function mail(p) {
  const { C,line,shape } = p
  shadow(p,164,740,51,7)
  shape('M121 711 L199 708 211 742 111 746Z',C.coral,3.77)
  shape('M112 745 L147 720 177 721 210 742Z',C.red,2.51)
  shape('M121 711 L199 708 164 732Z',C.coral,3.29)
  line('M118 741 L137 729',1.64,'#ffd7aae9')
}

// Pick up the scarlet rail, guide it into its seat and lift the gold
// masthead with the same stroke. A fresh survey releases the old pose.
const rest={b:0,k:0,draw:0,x:0,y:0,angle:0,dip:0,high:0,nod:0}
function fitOut(p,q,k=q.crew.k) {
  if(q.fade)return fitOut(p,q.before,k*q.fade)
  const b=q.build
  if(!k||!b||b>=1)return rest
  const {x,y}=q.launch
  const rail=p.ease(b,.148,.119), mast=p.ease(b,.247,.291)
  const flag=p.ease(b,.552,.159), home=p.ease(b,.665,.235)
  return {
    b,k,draw:k*(p.ease(b,0,.133)-home),
    x:x+52-48*rail+28*flag,
    y:y-49+8*rail-191*mast-7*flag-10*sin(PI*flag),
    angle:.84+.19*rail+.855*mast-.58*flag,
    dip:k*beat(b,.053,.253,.156,.164),
    high:k*beat(b,.318,.655,.196,.16),
    nod:k*beat(b,.843,.907,.054,.092),
  }
}

export function apprentice(p,s,q,hat=0) {
  const { t }=s,{mix,ease}=p
  const {u,k,free,study:learn,report,check,sight,signal,startle,launch} = q.crew
  const study = q.pose(at => pulse(p,at,2.51,2.99,.16,.17))
  // Follow the hook up to the drum. A moment later the two hard hats
  // dip, one after the other, over the moving boat.
  const hook=launch(at=>beat(at,6.68,7.36,.18,.27))
  const glance=launch(at=>beat(at,8.01,8.68,.17,.22))
  const reply=launch(at=>beat(at,8.32,8.49,.14,.19))
  const agree = free*max(beat(u,11.73,12.41),beat(u,17.74,18.43),beat(u,29.52,30.63))
  const nod = study*q.pose(at => sin((at-2.51)*PI/.52)) + agree*sin(11*u) + reply
  const attention = pulse(p,t,fastened+.07,2.21,.11,.16)
  const proud = max(beat(u,4.36,5.84,.22,.24),learn,free*beat(u,29.78,30.99))
  const read = max(q.pose(at => 1-ease(at,1.29,.21)),study,proud*q.pose(at => ease(at,3.98,.49)))
  const target = mix(494,q.launch.y-18,q.rest*(1-sight))
  const look = mix(q.ty+q.length,target,q.pose(at => ease(at,2.79,.4))*(1-hook))
  const tap=age(s,'white')
  const bounce = a => 4*a*(1-a)
  const surprise = a => bounce(p.ramp(a,.048,.5)) + .17*bounce(p.ramp(a,.55,.18))
  const hop=k*max(surprise(tap),surprise(age(s,'tug')-.23),surprise(u-27.92))
  // Follow the pencil up to the cap, then blink back to the checklist.
  const fit=fitOut(p,q)
  const watch=fit.k*beat(fit.b,.054,.507,.085,.088)
  const peek=watch*fit.high
  const up = 5*attention+sin(t*3)*.65 + 5.2*report + 8.6*startle + 3*peek
  // Follow the owner's face down to the jaws. A quick glance back
  // to the red dimension leads the lift of the reel.
  const face=beat(t,.85,1.41,.2,.17)
  const jaws=beat(t,1.41,fastened+.07,.17,.09)
  const across=max(glance,signal,report)
  const tx = mix(mix(646,358+66*face+24*jaws-87*attention,read),892,max(across,sight))
  const page = mix(look,653-53*face+14*jaws-10*attention,read)
  const ty = mix(mix(page,q.ty+q.length,check),556,across)
  const eye=attend(s,'white',451,606,mix(mix(tx,fit.x,watch),530,startle),
    mix(mix(ty,fit.y,watch),332,startle),max(ease(t,3.98,.33),1-read)*(1-watch))
  const [a,b]=follow(p,q.dispatch,eye)
  // Rock away from the visitor on the planted right corner.
  const wait=aside(t)
  const x=555+6*wait, y=709-up+3*nod
  const lean=.465*wait-.081*attention+(q.dispatch?.lean||0)
  const scale=1-.085*wait
  p.group(x,y,lean,scale, () => {
    p.ctx.translate(-548,-709)
    p.layer('improve:apprentice', () => white(p), [403,545,180,174],1.23)
    const shut = max(t>2.3?blink(p,s,1.97):0,k*beat(tap,.51,.61,.07,.13),q.dispatch?.blink||0,reply)
    const lid = .13 + study*.43 + .48*check + .46*learn - .52*startle
    const aimX=548+((a-x)*cos(lean)+(b-y)*sin(lean))/scale
    const aimY=709+((b-y)*cos(lean)-(a-x)*sin(lean))/scale
    gaze(p,442-5*attention,607+2.5*nod,11.58,.131,aimX,aimY,shut,1.08*attention+.82*report+.65*startle,lid)
    const speak=report*(.54+.46*sin(u*13.4))
    mouth(p,443-4*attention,630,.09,7,5+5*agree+4*attention+6*glance,max(speak,startle*.94))
    helmet(p,456+9*hop,567-up*.81-hat-38*hop,.98,.097+nod*.12+hop*.29-.08*learn-.069*peek)
    rays(p,509,506,.7,hop*.82)
  })

}

export function crewShadows(p) {
  p.layer('improve:shade', () => {
    shadow(p,115,685,80,13,-.04)
    shadow(p,306,722,134,11,-.071)
    shadow(p,498,699,76,13,.1)
    shadow(p,926,660,47,10,-.1)
  }, [11,630,979,117])
}

export function readers(p,s,q) {
  const { t } = s, { ease } = p
  const board = hold(p,s,q.crew.report)
  crewShadows(p)
  mood(p,s,q)

  apprentice(p,s,q)
  p.line('M'+(479+q.dx)+' 662 Q'+(448+q.dx)+' 686 '+board.u+' '+board.v,4.42)
  p.group(board.x, board.y, board.angle, 1, () => {
    p.layer('improve:guide', () => drawGuide(p), [-129,-162,258,305],1.4)
    amendment(p,q.posted?pressTime(s):t,q.check)
  })
  const release = ease(t,2.43,.17)
  p.fade(1-release, () => grip(p,board.a+5*release,board.b+12*release,.14,1))
  grip(p,board.u,board.v,3.12,.99)
  write(p,s,board,q.crew)
  if(!q.posted)p.layer('improve:mail', () => mail(p),[96,697,139,65])
  if(!q.posted&&upFront(s))walker(p,s,board)
}

export function surveyor(p,s,q,hat=0) {
  const { t } = s, { C,mix,ease } = p
  const {u,k,free,report,check,sight,signal,hat:reach,startle,launch} = q.crew
  const tap = age(s,'red')
  const stop = q.pose(at => pulse(p,at,2.4,2.72))
  const draft = q.pose(at => pulse(p,at,2.74,3.98,.33,.32))
  const glance = max(free*beat(u,4.91,5.68,.21,.23),free*beat(u,13.23,14),startle)
  const lift = sin(PI*draft)+signal+.6*sight
  const scribble = draft*q.pose(at => sin(at*22.2))
  const peer = max(draft,sight)
  const across=launch(at=>beat(at,7.67,8.57,.16,.23))
  const look = mix(mix(q.ty+q.length,q.launch.y-18,q.reel)-301*glance,522-q.rise,peer)
  const fit=fitOut(p,q)
  const {draw,dip,high}=fit
  const nod=fit.nod+launch(at=>beat(at,7.98,8.13,.14,.18))
  const sighting=sight*(1-draw)
  // Eyes drop to meet the little face just before it opens its eyes.
  const meet=fit.k*beat(fit.b,.702,.915,.082,.085)
  const target=mix(mix(574,q.launch.x+15,q.reel),451,across)
  const scan=mix(mix(target,827,peer),fit.x,draw)
  const height=mix(mix(look,599,max(signal,report,across)),fit.y,draw)
  const [a,b]=attend(s,'red',881,556,mix(scan,733,meet),mix(height,691,meet),
    (1-draft)*(1-max(draw,meet)))
  // The free hand gets to the brim before the hat tips up.
  const tip = ease(reach,.69,.31)
  const thumb = max(signal,k*beat(tap,.87,1.19,.12,.27))*(1-reach)
  const raise = max(thumb,reach)
  const hx = 939 + 37*thumb + 12*reach + 9*sin(PI*raise)
  const hy = 627 - 72*thumb - 115*reach - 13*tip
  const shoulder=614-lift*4+3*dip-4*high+3*nod
  p.group(904,shoulder,-.075*dip+.03*high-.052*nod,1, () => {
    p.ctx.translate(-904,-614)
    p.layer('improve:partner', () => partner(p), [841,496,140,183],1.28)
    const cross = k*beat(tap,.04,.57,.17,.3)
    const shut = max(blink(p,s,.18),k*beat(tap,.65,.76,.08,.14))
    gaze(p,881,556,12.76,-.103,a,b,shut,.61*stop+.9*reach+.71*check+.82*meet,.35*draft+.69*sighting+.78*cross+.4*dip)
    mouth(p,877,575,-.13,7.3,4+7*thumb-10*cross+5*nod,check*(.45+.4*sin(u*13.8)))
    helmet(p,906,517-hat-10*tip-3*high,.99,-.111-.039*lift-.14*tip+.041*high)
    p.line('M941 575 Q'+(981+7*raise)+' '+(613-58*raise)+' '+hx+' '+hy,4.26)
    if(thumb>.01)p.group(hx+4,hy-2,.09,thumb,()=>{
      p.shape('M-8 0 Q-1 -8 -2 -16 Q-1 -24 4 -19 Q10 -16 5 -1Z',C.white,3.3)
    })
    grip(p,hx,hy,-2.61-.64*raise,.91)
    rays(p,hx-2,hy-22,0,thumb*.74)
  })
  // Finish the handrail. The wrist rolls over as the mast goes up.
  const rail=q.pose(at=>p.ease(at,3.44,.24))
  const stroke=q.pose(at=>p.ease(at,3.66,.31))
  const r=.687+.313*stroke, v=1-r
  const side=v*v*v*556+3*v*v*r*615+3*v*r*r*776+r*r*r*846
  const top=v*v*v*541+3*v*v*r*401+3*v*r*r*396+r*r*r*541
  const aim = 1.67*sin(u*5)*sight
  const restX = mix(782,mix(838+scribble*7,side,rail),draft) - 26*sight + 6*aim
  const restY = mix(621+sin(t*3)*2,mix(556+q.pose(at=>sin(at*28))*3,top,rail)-q.rise,draft) -
    (107+q.rise)*sight + 2*aim + 17*reach
  // Swing the eraser clear of the brim even when a second survey
  // catches the pencil halfway through sighting the arch.
  const x=mix(restX,fit.x,draw)-15*sin(PI*sighting), y=mix(restY,fit.y,draw)
  const angle = mix(mix(.62,-.51,draft)+.12*scribble+1.49*sight-.32*reach,fit.angle,draw)
  const handX = x+33*sin(angle), handY = y-33*cos(angle)
  const bend=1-ease(handY,522,80)
  const elbowX=854-39*bend, elbowY=mix(631-draft*26-sighting*35+39*dip,645,bend)
  p.line('M904 '+shoulder+' Q'+elbowX+' '+elbowY+' '+handX+' '+handY,4.18)
  pencil(p,x,y,angle,1.19,C.blue)
  grip(p,handX,handY,2.92+.25*high-.12*dip,.94)
  rays(p,843,478,-.71,stop)
}

export {square, drawGuide, hold, write, coffee, mail, mood, helmet, white, partner, amendment}
