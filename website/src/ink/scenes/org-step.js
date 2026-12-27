// The yellow pieces trade places. One slips by, clutching the cup, and
// the courier takes the high road. The bottom edge changes during the turn.
import {ease,mix} from '../paths.js'
import {footfall,shoes} from '../scurry.js'
const {abs,PI,cos,sin,sign,min,hypot}=Math
const seats={
  courier:[-49,150],
  gold:[0,100],
  builder:[-53,200],
  blue:[-13,50],
  apprentice:[0,50],
  red:[0,150]
}

export function approach(b,name,from,to,u,opening){
  if(u<=0||u>=1)return
  const dx=to[0]-from[0],dy=to[1]-from[1],distance=hypot(dx,dy)
  const dir=sign(abs(dx)>40?dx:name==='blue'?1:-1)
  const steps=distance>380?5:distance>210?4:distance>86?3:2
  const f=footfall(u,steps,dir,name==='apprentice'?1.06:0)
  const arch=sin(PI*ease(u))
  const jump=opening&&name==='courier'
  if(jump)b[1]-=arch*59
  if(opening&&name==='apprentice')b[1]+=arch*6
  const light=jump||name==='red'
  if(light)f.body*=1-.76*arch
  const lift=light?1-arch*.6:1
  b[0]-=3.4*f.stride*f.body*dir
  b[1]+=f.dy*b[2]*lift
  b[3]+=f.tilt*lift*.83
  b.steps=f
}

export function scamper(p,name,b){
  if(!b.steps)return
  const f={...b.steps}
  const [x,y,k,a]=b
  let [u,v]=seats[name]
  const turn=name==='red'||name==='courier'
  const roll=turn?ease(-a,.69,.19):0
  if(roll>0){
    // Pivot across the momentarily low corner. Don't slide the shoe
    // through the inside of a turning T.
    u=mix(u,name==='red'?-150:-100,roll)
    v=mix(v,name==='red'?0:47,roll)
    f.body*=1-.9*sin(roll*PI)
  }
  shoes(p,f,x+(u*cos(a)-v*sin(a))*k,y+(u*sin(a)+v*cos(a))*k,min(1.12,k*1.08),a+roll*PI/2)
}

// Offsets from the natural arc at sixths of the run. The two couriers
// part in depth, one above the arm of the other. The cup stays upright.
// Each row follows the cast order, from the yellow bend to the red T.
const passes=[
  [ // From the stack
    [-48, -73, -149, -124, -174, -86, -131, 3, -49, 17],
    [-13, 35, -5, 57, -31, 14, -50, -57, -27, -44],
    [9, -65, 2, -112, -24, -111, -36, -90, -17, -34],
    [3, -8, 1, -2, 33, 2, 54, 1, 28, -15],
    [17, 30, -5, 33, -4, 12, 6, -11, 5, -19],
    [13, 0, 41, -1, 69, -2, 70, -4, 30, -1],
  ],
  [ // Around the loop
    [-32, -8, -78, -26, -83, -34, -53, -24, -18, -8],
    [-35, -28, -91, -67, -113, -71, -78, -29, -27, -1],
    [13, -31, 80, -7, 181, 66, 196, 8, 90, -12],
    [55, -13, 115, 21, 106, 24, 62, 14, 20, 4],
    [17, -22, 47, -26, 56, -20, 42, -10, 16, -3],
    [-16, 19, -59, -19, -119, -52, -142, 27, -69, 37],
  ],
  [ // Into two groups
    [-3, 53, -64, -26, -131, -113, -103, -62, -38, -17],
    [-86, -3, -159, -18, -125, -15, -69, -8, -22, -3],
    [34, 5, 79, 33, 74, 59, 27, -20, 3, -25],
    [17, 10, 51, 28, 81, 45, 81, 48, 36, 22],
    [31, 16, 76, 33, 84, 35, 55, 25, 19, 9],
    [25, 36, 78, 65, 103, 20, 72, -2, 25, -3],
  ],
  [ // Back into the stack
    [-1, -36, 2, -124, 12, -240, -3, -244, -18, -105],
    [-52, -52, -110, -62, -81, 72, -8, 79, -4, 16],
    [9, -35, 27, -72, 17, -86, 2, -105, 9, -88],
    [47, 32, 94, 56, 79, 44, 40, 37, 11, 36],
    [-2, 0, -3, 1, 0, 2, 11, 2, 20, 1],
    [41, -23, 99, -71, 112, -116, 77, -94, 27, -32],
  ],
]

export function dodge(b,i,u,route){
  const marks=passes[route][i]
  const j=Math.min(5,Math.floor(u*6)), t=u*6-j
  for(let n=0;n<2;n++){
    const at=i=>marks[2*i-2+n]||0
    const a=at(j),z=at(j+1)
    const v=j?(z-at(j-1))*.5:0,w=j<5?(at(j+2)-a)*.5:0
    b[n]+=a+t*(v+t*(3*(z-a)-2*v-w+t*(2*(a-z)+v+w)))
  }
}
