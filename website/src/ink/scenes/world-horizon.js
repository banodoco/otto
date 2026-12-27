import { nib, plank, tree, sides, tau } from './world-pen.js'
import { air, drift, gust } from './world-weather.js'

const { sin, cos }=Math
const sepia='#553a27'

function shoal(p,x,y,k){
  const {C,oval,line}=p
  p.group(x,y,0,k,()=>{
    oval(0,0,66,15,'#80aefa',0)
    for(let i=0;i<17;i++){
      const u=sin(i*1.14)*42,v=7+sin(i)*5
      nib(p,[u-5,v,u,v-.78,u+4,v],.92,i%2?C.white:'#3866a8')
    }
    const land='M-53 -6 Q-25 -22 25 -17 L49 -10 53 -4 48 1 32 0 29 5 7 3 -6 6 -29 4 -34 0 -49 -1Z'
    p.shape(land,C.cream,1.21)
    line([-47,-5,-26,0,1,1,25,-2,43,-5],.84,sepia)
  })
}

function roof(p,x,y,w,h,c) {
  const {C}=p
  p.group(x,y,0,1,()=>{
    p.box(0,-h,w,h,C.cream,1.06)
    plank(p,[-1,-h,w*.32,-h-7,w*.76,-h-7,w+1,-h],c,1.11)
    for(let a=3;a<w-1;a+=4)
      for(let b=5;b<h;b+=6)
        nib(p,[a,-b,a,-b+2],1.48,sepia)
  })
}

function farCoast(p){
  const {C,line}=p
  shoal(p,158,142,.87)
  tree(p,136,135,22)
  roof(p,149,136,13,22,C.gold)
  roof(p,162,136,13,32,C.red)
  roof(p,142,138,12,11,C.blue)
  roof(p,178,134,14,18,C.blue)
  tree(p,196,137,19)
  line([168,97,168,91],1.43)
  line([157,95,178,95],1.31)
  line([357,84,357,35],1.18)
  line([347,38,370,38],1.45)
  line('M168 94 Q254 55 357 36',1.05,sepia)
  line('M168 97 Q254 58 357 39',.74,sepia)
  shoal(p,842,146,1.15)
  roof(p,799,138,14,18,C.gold)
  roof(p,826,140,12,25,C.blue)
  roof(p,839,140,21,15,C.red)
  tree(p,860,139,15)
  tree(p,879,136,23)
  for(const [x,h] of [[818,50],[867,38],[891,33]]) {
    plank(p,[x-2,138,x-.78,138-h,x+1,138-h,x+2,138],C.cream,1.08)
  }
  for(const [u,v] of [[788,163],[873,167],[860,162],[838,171],[170,164],[144,162]]){
    nib(p,[u,v,u+5,v-1,u+10,v+.32],.97,C.blue)
  }
}

export function horizon(p) {
  p.layer('world:horizon',()=>p.fade(.84,()=>farCoast(p)),[95,29,833,158],1.14)
}

function turbine(p,x,y,k,t) {
  // The shorter blades turn faster. The rotors keep coasting after a gust.
  const spin=drift(t-.36,x)*(1.23/k)
  p.group(x,y,spin+x,k,()=>{
    for(let i=0;i<3;i++)p.group(0,0,i*tau/3,1,()=>{
      nib(p,[0,0,-2.16,-8,-.25,-24,1.29,-8],1.18,sepia,p.C.cream)
      nib(p,[-.3,-17,-.22,-23.53],1.79,p.C.red)
    })
    p.dot(0,0,2.38,sepia)
    p.dot(-.21,0,1.08,p.C.gold)
  })
}

function skylift(p,t) {
  // A cable car waits a beat at the end of each run, one passenger aboard.
  const a=.5+.5*sin(.41*t-2.52),b=1-a
  const x=b*b*168+2*a*b*254+a*a*357
  const y=b*b*94+2*a*b*55+a*a*36
  p.group(x,y,.072*cos(t*2)-.13*gust(t,x),1,()=>{
    p.line([0,2,0,8],1.17,sepia)
    nib(p,[-4,3.8,4,0],1.48,sepia)
    nib(p,[-9,9,10,9,10,21,-9,21],1.18,sepia,p.C.cream)
    p.box(-5,12,8,7,p.C.gold,1.02)
    p.dot(.3,14.61,.71)
    p.dot(2.1,14.61,.74)
    nib(p,[-11,10,-10,7,10,7,12,10],1.05,sepia,p.C.red)
    nib(p,[-10,17,11,17,9,22,-9,22],1.05,sepia,p.C.red)
  })
}

function gull(p,t,x,y,k) {
  // A few strokes, then glide on the updraft.
  const wind=gust(t,x)
  const tilt=sin(t*4.86)*4.78*(1-wind)-2.94
  p.group(x,y-6*wind,sin(t*.81)*.13+.2*wind,k,()=>{
    for(const dir of sides){
      nib(p,'M0 0 Q'+(dir*4)+' '+(tilt-3)+' '+(dir*9)+' '+tilt,1.49)
    }
  })
}

export function away(p,s) {
  const t=air(s)
  p.fade(.91,()=>{
    skylift(p,t)
    turbine(p,818,88,1,t)
    turbine(p,867,100,.88,t)
    turbine(p,891,105,.61,t)
    for(let i=0;i<3;i++){
      gull(p,t+i,744+76*sin(t*.262+i*.14)+i*17,37+sin(t*.72+i)*8+i*8,.53+.11*i)
    }
    gull(p,t,123+sin(.39*t)*37,86+cos(.65*t)*11,.56)
  })
}
