import { ease, mix } from '../paths.js'
import { beat } from './improve-cues.js'
import { grip } from './improve-pen.js'

const { PI, sin, cos, max, abs } = Math

// One visit to the guide. The little figure doubles in size between
// the far rail and the near workbench. The two crews make room.
export const visit = s => beat(s.t,.02,2.01,1.08,1.24)*(1-(s.leave||0))
export const upFront = s => visit(s)>.42
export const aside = t => beat(t,.44,2.22,.47,.41)
export const contact = 1.6
export const fastened = 1.68
const clipScale=1.14
const handle=17

// From the first bite, the clip belongs to the guide. Move the wrist
// and the jaws together through the last few millimetres of the squeeze.
function bite(t) {
  const open=1-ease(t,contact,fastened-contact)
  return {x:122+12*open,y:67-3*open,angle:-.22*open}
}

export function clasp(p,t) {
  const {x,y,angle}=bite(t)
  clip(p,x,y,angle,1-ease(t,fastened,.08),clipScale,ease(t,1.81,.15))
}

// A curved approach over the left ramp, a bound past the crane,
// then a couple of braking steps down the right edge of the board.
export function approach(s,deck) {
  const d=visit(s)
  if(!d)return deck
  const returning=s.t>2
  const run=ease(d,0,.36), ramp=ease(d,.19,.32)
  const quay=ease(d,.37,.38), near=ease(d,.6,.4)
  const a=mix(deck.a,217,run)+95*ease(d,.4,.26)+102*ease(d,.66,.23)+16*near
  const y=86+166*ramp+134*quay+314*near-14*sin(PI*quay)
  const size=1+.39*quay+.48*near
  const rush=sin(PI*d)
  const step=mix(deck.step,9*PI+.2,d)
  const turn=1-2*ease(d,.004,.072)+2*ease(d,.33,.13)-2*ease(d,.79,.15)
  const face=returning ? 1-2*ease(d,.14,.21)+2*ease(d,.345,.09)-2*ease(d,.42,.12) : turn
  return {...deck,a,y,size,step,d,rush,face}
}

// A red spring clip, the same object in the satchel, in the hand and
// on the board. The wire ears part when the jaws snap shut.
export function clip(p,x,y,angle,open=0,size=1,fold=0) {
  const {C,line,shape}=p
  p.group(x,y,angle,size,()=>{
    shape('M-29 -19 L-1 -13 Q5 -11 5 -7 L5 7 Q5 14 -3 14 L-28 20Z',C.red,3.54)
    shape('M-30 -18 Q-26 -21 -24 -18 L-24 19 Q-27 21 -30 20Z',C.coral,2.32)
    line('M-19 -12 L-1 -9',2.45,C.coral)
    line('M-18 15 L0 11',1.64,'#a0241c')
    const u=1-1.76*fold
    const wire='M0 -12 Q'+(18*u)+' '+(-15+5*open)+' '+(26*u)+' '+(-9+4*open)+' Q'+(39*u)+' 0 '+(25*u)+' '+(10-5*open)+' L0 12'
    line(wire,5.5)
    line(wire,2.26,C.white)
  })
}

export function approachWalker(p,s,pose,board) {
  const {C,line,dot,shape}=p
  const {a,y,size,d,step,rush,face}=pose
  const t=s.t
  const near=ease(d,.90,.10)
  const read=near*beat(t,1.01,1.37,.19,.12)
  const nod=near*beat(t,1.33,1.49,.12,.19)
  const press=near*beat(t,1.49,1.78,.19,.21)
  const dip=near*beat(t,1.045,1.13,.052,.11)
  const crouch=3.8*dip+3*nod+5.4*press
  const chest=crouch-2*rush*abs(cos(step))
  const run=rush*sin(step)
  const forward=3.3*rush*face-2.6*read-4*press
  p.group(a,y,0,size,()=>{
    const shade=d<.21?'#79261654':'#5b392638'
    p.oval(0,0,16,2.55,shade,0)
    for(const side of [-1,1]){
      const foot=side*(12*run+6*near)
      const up=max(0,side*cos(step))*rush*9
      line([0,-23+chest,foot*.5+face*(crouch+3*rush),-11-up,foot,-up,foot+5*face,-up-1],2.96)
    }
    const shoulder=-40+chest
    const bagX=-(12-4*near)*face,bagY=-27+chest
    const swing=14*run
    line([forward,shoulder,bagX-4,-35+chest,bagX+swing*.81,-27+chest],2.76)
    shape([forward,-47+chest,6,-22+chest,0,-20+chest,-5,-22+chest,forward,-47+chest],C.cream,2.58)
    line([forward+2,-44+chest,bagX,bagY],1.61)
    p.group(bagX,bagY,.32*run+.15*press,1,()=>{
      shape('M-8 -5 L8 -5 9 6 -8 6 Z','#eaae65',2.16)
      line('M-7 -4 L0 1 7 -4',1.2)
      dot(0,1,1.31)
    })
    // Let go, then glance up at the apprentice raising the reel.
    const reply=near*ease(t,1.78,.13)
    const angle=-.41*near-.28*read+.31*rush*face+.22*nod+.31*reply
    p.group(2*face+1.6*forward+3*reply,-55+chest+2*read+2*nod,angle,1,()=>{
      p.oval(0,0,13.43,12.67,C.white,2.81)
      line('M-1 -13 C6 -19 -1 -22 -4 -18',2.36)
      const x=mix((6.4-1.78*near)*face,5.6,reply),v=-2+2.55*near-2.4*reply
      if(nod>.83)line([x-4,v,x+3,v],1.72)
      else {
        dot(x-3,v,1.71)
        dot(x+3,v-.5,1.71)
      }
      const smile=2.7-3*read+1.6*press+2.4*reply
      line('M'+(x-3)+' 5 Q'+x+' '+(5+smile)+' '+(x+3)+' 5',1.77)
    })

    // Read, nod, take the clip out of the bag. The hand stays on
    // the same wire until the paper relaxes under the jaws.
    const reach=near*beat(t,1.16,1.75,.2,.17)
    const take=ease(t,1.3,.16)
    const squeeze=ease(t,1.485,contact-1.485)
    const hand=reach*(1-take)
    const target=bite(t)
    const [u,v]=board ? board.at(target.x+handle*cos(target.angle),target.y+handle*sin(target.angle)) : [a-32,y-34]
    const hx=mix(4,(u-a)/size,squeeze),hy=mix(-25,(v-y)/size,squeeze)
    const handX=mix(mix(swing-7*near,bagX,hand),hx,reach*take)
    const handY=mix(-28+chest,hy,reach*take)-2*sin(take*PI)*reach
    line('M'+forward+' '+shoulder+' Q'+(handX*.48+4*reach)+' '+(-25+chest)+' '+handX+' '+handY,2.83)
    if(t<contact&&take>0&&near>0){
      const angle=mix(-.66,(board?.angle||0)+target.angle,squeeze)
      const k=take*near/size
      clip(p,handX-handle*k*cos(angle),handY-handle*k*sin(angle),angle,1,clipScale*k)
    }
    if(near>.01)grip(p,handX,handY,3.01,.437*near)
  })
}
