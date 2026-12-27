import { nib, plank, foot, mirror, sides } from './world-pen.js'
import { beat, stay } from './world-life.js'

const { sin, cos, abs, max, min, PI }=Math
export const blink=(time,period=5.1)=>max(0,1-abs((time+.11)%period-.108)*10.4)

export function mail(p,x,y,k=1,angle=0) {
  const {C,line,shape}=p
  p.group(x,y,angle,k,()=>p.layer('world:mail',()=>{
    shape('M-12 -8 L12 -8 12 8 -12 8 Z',C.red,1.66)
    line([-11,7,-2,-.63,1,-.4,11,7],.97)
    shape('M-12 -8 L-.2 1.8 12 -8Z',C.coral,1.24)
    line([-9,-7,7,-7],.66,C.cream)
  },[-15,-11,30,22],2.7))
}

const forms={
  red:['M-14 -28 L13 -28 13 -19 6 -19 6 -6 -5 -6 -5 -19 -14 -19 Z',
    'M-14 -28 L-10 -31 17 -31 13 -28 Z','M13 -28 L17 -31 17 -22 13 -19Z M6 -6 L10 -9 10 -19 6 -19 Z'],
  blue:['M-11 -29 L3 -29 3 -17 11 -17 11 -6 -11 -6Z',
    'M-11 -29 L-6 -32 8 -32 3 -29Z M3 -17 L8 -20 16 -20 11 -17Z','M3 -29 L8 -32 8 -20 3 -17Z M11 -17 L16 -20 16 -9 11 -6 Z'],
  gold:['M-11 -28 L10 -28 10 -6 -11 -6Z','M-11 -28 L-6 -31 15 -31 10 -28 Z','M10 -28 L15 -31 15 -9 10 -6Z'],
  white:['M-12 -29 L2 -29 2 -19 11 -19 11 -6 -12 -6Z','M-12 -29 L-7 -32 7 -32 2 -29Z M2 -19 L7 -22 15 -22 11 -19Z','M2 -29 L7 -32 7 -22 2 -19Z M11 -19 L15 -22 15 -9 11 -6Z'],
}

function block(p,id) {
  const {C,shape,hatch}=p
  const shade={red:'#c23522',blue:'#2e5ccc',gold:'#eca617',white:'#d5bda3'}
  const light={red:C.coral,blue:C.sky,gold:C.sun,white:C.white}
  const [front,top,side]=forms[id]
  shape(side,shade[id],1.53)
  hatch(side,1.98,-.84,.85)
  shape(top,light[id],1.34)
  shape(front,C[id],1.83)
}

// A dozen little figures share the same four solids. In a crowd even a
// single pair of eyes is drawn hundreds of times a second. Draw the open
// rims with the solid, keeping both pupils free to follow the reader.
function body(p,id,profile,look,up,blink,lid) {
  const x=(id==='red'?4:id==='gold'?3:-2.3)*profile
  const y=id==='red'?-23.1:-22.3
  const r=id==='red'?3.18:3.37
  const open=profile===1&&!blink&&!lid
  p.layer('world:citizen:'+id+(open?':open':''),()=>{
    block(p,id)
    if(open)for(const d of sides)p.oval(x+d*r*.97,y-.034*r*d,r,1.04*r,p.C.white,.85)
  },[-17,-35,37,32],2.7)
  if(!open)return p.eyes(x,y,r,look*profile,up,blink,lid)
  const c=p.ctx
  c.beginPath()
  for(const d of sides){
    const dx=look*.57-d*.09,dy=up*.56
    // Keep the pupils inside the rim on an extreme glance.
    const k=Math.min(1,.57/Math.sqrt(dx*dx+dy*dy))
    const a=x+r*(d*.97+dx*k),b=y+r*(dy*k-.034*d)
    c.moveTo(a+.46*r,b)
    c.arc(a,b,.46*r,0,2*PI)
  }
  c.fillStyle=p.C.ink
  c.fill()
}

function helmet(p) {
  const {C,line,shape,hatch}=p
  const hat='M-12 -30 Q-11 -42 1 -42 Q10 -42 12 -32 L16 -31 Q19 -26 -12 -28Z'
  shape(hat,C.gold,1.72)
  hatch('M-11 -31 Q-10 -39 -3 -41 Q-8 -36 -6 -30Z',1.8,-.81,.68,'#65310c')
  line('M-3 -41 Q2 -43 4 -31 M-1 -41 Q4 -43 6 -31 M-12 -31 Q0 -29 13 -32',1.01)
  line('M7 -37 L9 -33',1.46,C.cream)
}

export function hardHat(p) {
  p.layer('world:hardhat',()=>helmet(p),[-15,-45,36,21],2.7)
}

// One pace is a half cycle. Positions are in foot space so the supporting
// foot can be planted while the other swings through a full stride.
function feet(p,step,bob,amount) {
  for(const a of sides){
    const kick=sin(step)*a*amount
    const lift=max(0,-cos(step)*a)*3.76*amount
    const x=a*4+kick*6
    nib(p,[a*4,-8+bob,a*4+4*kick+lift*.54,-4+bob-lift*.64,x,-.92-lift],2.08)
    nib(p,[x-.7,-.94-lift,x+3.1,-.94-lift-kick],2.78)
  }
}

function coffee(p,t,x,y,opt){
  const {C,oval}=p
  p.group(x,y,-.68*(opt.sip||0),1,()=>{
    oval(4,-2,3,2,C.cream,1.16)
    p.box(-3,-6,7,7,C.white,1.18)
    oval(.3,-6,3.8,1.18,'#73422a',1)
  })
  if(opt.steam){
    for(let i=0;i<2;i++){
      const u=(t*.63+i*.5)%1
      const base=y-7-11*u
      p.fade(.64*sin(PI*u)*(1-(opt.sip||0)),()=>nib(p,
        [x,base,x+1.6*sin(8*u),base-3,x-1,base-6],1.27))
    }
  }
}

export function agent(p,t,x,y,h,id,face=1,opt={}) {
  const {C,group,line}=p
  const {step=0, motion=0, reach=0, jump=0, role='',hat, lean=0, up=0, look=.94, profile=1}=opt
  const phase=t+x*.091+y*.17
  const wave=sin(phase*3.16)
  const bob=-.36*sin(phase*2)-motion*abs(cos(step))*1.78
  const short=id==='red'
  group(x,y,0,h/32,()=>{
    mirror(p,face)
    if(!motion&&!jump)p.layer('world:standing',()=>{
      foot(p,0,0,12,1.88)
      feet(p,0,0,0)
    },[-13,-11,29,15],2.7)
    else foot(p,0,0,12,1.88)
    group(0,-jump,0,1,()=>{
      if(motion||jump)feet(p,step,bob,motion)
      group(0,bob,lean+.041*sin(phase*1.7)+sin(step)*.047*motion,1,()=>{
        const sway=cos(step)*4*motion
        const base=short?6:11
        if(role==='wave') {
          const end=wave*3.3-19
          nib(p,[-base+2,-15,-16,-13,end,-23],2.06)
          p.dot(end,-23,1.95)
        } else if(opt.wave) {
          const q=opt.wave
          const end=p.mix(-base-3-sway,-21+4*sin(phase*14),q)
          const height=p.mix(-9+wave,-28+2*wave,q)
          nib(p,[-base+1,-16,-base-4-sway*.31-3*q,-11-4*q,end,height],2.08)
          p.dot(end,height,1.83)
        } else if(!opt.tool) {
          nib(p,[-base+1,-16,-base-4-sway*.31,-11,-base-3-sway,-9+wave],1.96)
          p.dot(-base-3-sway,-9+wave,1.57)
        }
        body(p,id,profile,look,up,max(blink(phase),opt.blink||0),opt.lid||0)
        if(hat){
          if(opt.hatLift)group(0,-29-7*opt.hatLift,-.24*opt.hatLift,1,()=>{
            p.ctx.translate(0,29)
            hardHat(p)
          })
          else hardHat(p)
        }
        const hold=role==='mail'?profile*23.6-6.6:role==='map'?11:17+3.4*reach
        let handX=role?hold:base+2+sway
        let handY=role==='map'?(short?-11.6:-18.5):role?-15.4-.9*wave-5*reach+4.4*(1-profile):-9-wave
        if(role==='mug'){
          handX+=8*(opt.toast||0)-9*(opt.sip||0)
          handY-=6*(opt.toast||0)+2*(opt.sip||0)
        }
        if(role==='read')handY-=7*(opt.turn||0)
        if(role==='carry')handY-=8*(opt.toss||0)
        if(role==='map')nib(p,[base-6,-15,base+1,-12,handX,handY],2)
        else nib(p,[base-2,-15,base+3,-10,handX,handY],2.12)
        if(role==='mail') (opt.letter||mail)(p,handX+6.6,handY-2,.66,.08*wave)
        if(role==='read') {
          const turn=opt.turn||0
          group(12,-15+wave*.63-4*turn,.08*wave-.22*turn,.9,()=>{
            plank(p,[-7,-6,3,-4,12,-7,11,6,2,9,-7,6],C.white)
            line([2,-4,2,8],.97)
            line([-5,-2,0,-1],.86,C.blue)
            line([5,-1,10,-3],.8)
            line([4,1,10,0],.78)
            if(turn){
              const edge=2+10*cos(PI*opt.page)
              plank(p,[2,-4,edge,-6-7*turn,edge,6-4*turn,2,8],C.white,1.05)
              nib(p,[2,-4,edge,-6-7*turn],1.24,C.blue)
            }
          })
          nib(p,[-6,-14,-2,-8,8,-11-4*turn],1.87)
        } else if(role==='mug') {
          coffee(p,phase,handX,handY,opt)
        } else if(role==='carry'){
          const toss=opt.toss||0
          const u=profile*13.5-6.5+5*toss, v=wave+(1-profile)*3.11
          group(u+6,v-14-26*toss,.64*toss,1,()=>{
            p.box(-6,-6,13,12,'#efbf81',1.52)
            line([-2,-5,-2,-1],2.26,C.white)
          })
          nib(p,[-6,-12,-1,-8,u+4,-11-8*toss],1.9)
        }
        p.dot(handX,handY,1.69)
      })
    })
  })
}

export function exchange(p,t,x,y,h,idx,opt={}) {
  const k=h/32
  const {left='blue', right='gold', mailInHand=true, jump=0, look=0, live=1}=opt
  const phase=(t+idx*2.07)%(7.1+idx*.73)
  const pass=(stay(phase,1.64,4.71+idx*.55,.72,.83)*2-1)*live
  const lift=live*(1-pass*pass)
  const toss=max(jump,beat(phase,4.71+idx*.55,.83)*live)
  for(const side of sides){
    const show=max(0,side*pass)
    agent(p,t+side,x+side*25*k,y,h,side<0?left:right,-side,{
      role:'offer', reach:lift*.72+show*.31+toss*.42, jump:jump*(side<0?7:4),
      lean:-side*(.096*lift+.06*show-.15*jump), up:.54*show-toss-look,wave:jump,
    })
  }
  if(mailInHand)mail(p,x+pass*7.7*k,y-(17+lift*3.35+toss*11)*k,(.7+.13*toss)*k,pass*.2)
}

// The traveller can watch the tug pass, turn back to wave, and walk on.
// The bag sits on its own strap, lagging half a step behind the hip.
export function traveler(p,t,x,y,step,speed,lookDown,opt={}) {
  const {group,line,C,shape,oval,dot}=p
  const {hello=0,nod=0,spring=0,hold=0,read=0}=opt
  const kick=sin(step), bob=abs(cos(step))*speed*2.8
  const wave=max(hello,1-abs(t-1.67)/1.07)
  const profile=p.ease(speed,0,.2)
  const right=wave*sin(t*16)
  foot(p,x,y,19,3.2)
  group(x,y,0,1,()=>{
    for(const dir of sides) {
      const knee=dir*kick*speed
      const lift=max(0,-cos(step)*dir)*7*speed
      const a=dir*6+knee*12
      nib(p,[0,-26-bob,a*.55+lift,-13-lift,a,-1.7-lift],3.05)
      nib(p,[a,-1.46-lift,a+5.23,-1.46-lift-knee*1.7],3.64)
    }
    group(0,-bob,.038*kick,1,()=>{
      const arm=-9.2*kick*speed
      const x=p.mix(10+arm+wave*(11-arm+right*5),28-3*read,hold)
      const y=p.mix(-28+3*speed*kick-wave*27,-49+bob+8*read,hold)
      nib(p,[2,-46,10+.66*arm+7*hold,-34-7*wave,x,y],2.58)
      oval(x,y,2.25,2.45,C.cream,1.74)
      shape('M-2 -46 L2 -47 Q5 -40 6 -27 L-3 -26Z',C.white,2.71)
      line([4,-45,-11*profile,-34],2.1)
      group(-11*profile,-32,-.32*profile+speed*.25*sin(step-.46)+spring*.32,1,()=>{
        shape('M-9 -6 L9 -6 11 8 -9 9Z','#efb466',2.03)
        line([-8,-5,-.4,2,9,-5],.97)
        dot(0,1.5,1.5)
      })
      nib(p,[1,-44,-10,-40,-10-arm*.24,-34],2.1)
      group(3*profile,-59-3*spring+2*nod,lookDown*.24-.1*profile+.03*sin(step)+.22*nod-.17*spring,1,()=>{
        const face=6*(opt.face??profile)
        line('M-3 -12 C-10 -14 -8 -22 -3 -19 Q1 -17 -5 -12 M-3 -13 Q-3 -18 3 -18',1.9)
        oval(0,0,13.43,12.77,C.white,2.51)
        if(blink(t+1.52)<.5) {
          dot(face-3.4,-1.6+lookDown*1.77,1.48)
          dot(face+3,-2+lookDown*1.77,1.46)
        } else nib(p,[face-3,-.2,face+3,-.2],1.66)
        group(face,0,0,1,()=>{
          if(hello>.03)shape('M-3 4 Q0 5 3 4 Q0 '+(6+5*hello)+' -3 4Z',C.ink,1)
          else line('M-2 5 Q0 7 3 4',1.22)
        })
      })
    })
  })
}

export function chick(p,t,x,y,k=1,dir=1,hop=0) {
  p.group(x,y,0,k,()=>{
    mirror(p,dir)
    const {C,shape,dot,line}=p
    const peck=min(1,max(0,sin(t*1.8+x)-.71)*3.7)*(1-hop)
    foot(p,0,0,9,1.48)
    p.ctx.translate(0,-13*hop)
    for(const i of sides)line([i*3,-5,i*3,-1,i*3+2,0],1.61)
    p.group(0,-8,.42*peck-.21*hop,1,()=>{
      shape('M-7 -3 Q-2 -12 6 -9 Q11 -8 10 -2 L13 -1 9 0 Q7 7 0 6 Q-9 5 -11 -2 Z',C.gold,1.41)
      if(hop)nib(p,[-6,-6*hop,-3,1,0,0],1.37)
      else line('M-6 0 Q-3 3 0 0',1.1)
      dot(6,-4,1.12)
    })
  })
}

export function rays(p,x,y,r,n=5,col=p.C.ink,start=-2.56,end=-.71){
  for(let i=0;i<n;i++) {
    const a=start+i*(end-start)/(n-1)
    const d=r*(1.3+.14*sin(i*8))
    nib(p,[x+r*cos(a),y+r*sin(a),x+d*cos(a),y+d*sin(a)],1.9,col)
  }
}
