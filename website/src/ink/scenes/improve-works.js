import { blink, grass, shade, shadow } from './improve-pen.js'
import { ease } from '../paths.js'
import { age, beat, glance, live, shift } from './improve-cues.js'

const { sin, cos, PI, floor, abs, max } = Math

function sapling(p, x, y, h, shrub = false) {
  const { shape, line, dot, clip } = p
  let seed = 37524 * x + 2242 * y
  const rand = () => (seed = (Math.imul(seed,1664525) + 1013904223) >>> 0) / 4294967296
  p.group(x,y,0,h/80, () => {
    shadow(p,0,0,shrub?33:26)
    const v = shrub ? -27 : -50, rx = shrub ? 52 : 37
    function point(a,r){
      return [cos(a)*r*rx, v+sin(a)*r*32]
    }
    const start = point(0,.84)
    let d = 'M'+start.join(' ')
    const n = 17 + floor(rand()*5)
    for (let i=0; i<n; i++) {
      const a = i*PI*2/n
      const end = i===n-1 ? start : point(a+2*PI/n,.72+rand()*.21)
      d += ' Q'+point(a+PI/n,1.08+rand()*.25).join(' ')+' '+end.join(' ')
    }
    shape(d+'Z', '#d2ce64', maxStroke(h))
    clip(d, () => {
      for(let i=0; i<8; i++) {
        const [u,w] = point(i*.37-.43,.89)
        p.oval(u,w,12+rand()*8,9+rand()*7,'#7169216b',0,1,0)
      }
      for(let i=0; i<280; i++){
        const [u,w] = point(rand()*PI*2,Math.sqrt(rand()))
        const color = rand()>.37 ? '#2b290eac' : '#fff3b7cc'
        if (rand()<.4) line([u-1,w+1,u+1,w-1],1.3,color)
        else dot(u,w,.38+rand()*.98,color)
      }
    })
    if (!shrub) {
      shape('M-4 0 L-2 -34 -13 -50 0 -41 5 -61 4 -29 16 -41 4 -24 4 0Z','#996130',maxStroke(h)*.81)
      line('M-8 -44 L-22 -48 M0 -40 L-6 -54 M11 -36 L13 -49 M14 -40 L24 -42',2.45)
      line('M-2 -2 L-1 -25',1.45,'#ffd5879e')
    }
  })
}
function maxStroke(h) { return Math.min(5,2.4*80/h) }

function gust(t) {
  const u=shift(t)
  return max(beat(u,12.04,13.43,.44,.77),beat(u,27.14,28.47,.38,.72))
}

// Each little cloud keeps the wind it caught at the lip. The same gust
// crosses the river and lifts the red pennant a beat later.
const vapour=[
  'M-8 3 Q-14 -1 -8 -4 Q-8 -9 -3 -7 C0 -13 8 -9 8 -4 Q16 -2 10 3 Q8 8 3 6 C0 11 -7 8 -8 3Z',
  'M-10 2 Q-13 -4 -6 -5 C-5 -11 2 -10 3 -8 Q11 -10 10 -3 C15 1 11 7 6 6 Q1 11 -3 6 Q-9 8 -10 2Z',
]
const puffOffsets=[0,.23,.5,.76]
export function stackSteam(p,t,strength=1) {
  if(strength<=0)return
  const pulse=.39*t
  p.fade(strength,()=>{
    p.group(138.5,39,.14*sin(4.09*t),.94+.12*sin(8*PI*pulse),()=>{
      p.shape('M-4 0 Q-3 -3 -6 -6 C-8 -10 -4 -14 -1 -13 Q2 -19 8 -14 Q14 -10 8 -6 Q4 -5 4 0',p.C.white,2.02,1,0,'#61483a')
    })
    for(let i=puffOffsets.length-1;i>=0;i--){
      const f=(pulse+puffOffsets[i])%1
      const release=t-f/.39
      const wind=gust(release+1.34)
      const x=138.5+9*f+(63+28*wind+8*sin(.83*release))*f*f
      const y=35-14.4*(1-(1-f)**3)+1.4*sin(3*release)*sin(PI*f)
      const size=.47+.79*f+.07*sin(8*f+i)
      p.fade(ease(f,0,.14)*(1-ease(f,.48,.51)),()=>{
        p.group(x,y,.23*sin(5*f+i),size,()=>{
          p.shape(vapour[i%2],p.C.white,2.19,1,0,'#503a30')
          p.line('M-6 2 Q-4 6 1 4 M4 3 L7 2',1.72,'#e1c5ae')
        })
      })
    }
  })
}

function flag(p,t,x,y,k) {
  const { line,C,shape } = p
  p.group(x,y,0,k, () => {
    p.oval(0,0,6,2.35,C.stone,2)
    line([0,-51,0,-1],4.7)
    line([0,-48,0,-2],1.52,C.cream)
    p.dot(0,-51,3.54)
    // Both hems follow one fold as it rolls from the pole to the tip.
    const wind=gust(t), wave=5.1*t+.57*sin(1.38*t)+.21*sin(2.94*t)
    const a=2.3*sin(wave), b=(3.53+.8*wind)*sin(wave-1.58)
    const slope=-2.21*cos(wave-1.58), c=(5.18+1.99*wind)*sin(wave-3.54)
    const tip=36+5.88*wind-2.23*sin(wave-1.58)**2
    const fly=-40-5*wind+(6.6+1.6*wind)*sin(wave-4.9)+1.46*sin(1.94*wave+1.6)
    shape('M2 -49 C7 '+(-49+a)+' 12 '+(-45+b-slope)+' 17 '+(-44+b)+
      ' C22 '+(-43+b+slope)+' '+(tip-8)+' '+(-40+c)+' '+tip+' '+fly+
      ' C'+(tip-8)+' '+(-37+c)+' 22 '+(-32+b+slope)+' 17 '+(-31+b)+
      ' C12 '+(-30+b-slope)+' 7 '+(-27+a)+' 2 -25Z',C.red,2.27)
    line([5,-46+.5*a,12,-42+b-slope,17,-41+b],1.75,C.coral)
    line([6,-29+.5*a,13,-33+b-.7*slope,20,-35+b+.6*slope],1.49,'#bd361d')
  })
}

function buildersYard(p,chimney=true) {
  const { C,shape,line,hatch,oval } = p
  // Chimney and brick office behind the sawtooth roof.
  shade(p,'M76 127 L109 110 110 187 78 191Z',C.stone,2.44)
  shape('M75 127 L101 109 197 91 214 103 110 134Z',C.cream,2.33)
  shape('M109 134 L213 103 214 189 107 204Z','#f66749',2.58)
  for(let i=0; i<4; i++){
    const x=119+23*i, y=140-6.57*i
    shape([x,y,x+12,y-4,x+12,y+13,x,y+17,x,y],C.sun,2.02)
    line([x+3,y,x+3,y+11],1.32,'#fff9e9bd')
  }
  if(chimney) {
    shape('M122 114 L127 39 150 39 155 108 Q146 115 122 114Z',C.cream,2.7)
    const stack='M126 45 Q136 50 151 45 L151 61 Q140 65 125 61Z M124 77 Q137 81 153 77 L154 93 Q136 97 123 93Z'
    shape(stack,'#ef634a',1.97)
    hatch('M127 44 L134 45 131 111 122 112Z',3.04,-.82,.94)
    oval(138.5,39,11.75,3.55,C.stone,2.49)
  }
  shade(p,'M49 161 L81 151 107 159 107 202 49 221Z',C.stone,2.38)
  shape('M49 161 L86 153 108 157 67 166 Z',C.cream,2.53)
  sapling(p,78,158,66)
}

function depot(p) {
  const { C,shape,line } = p
  shape('M786 194 L850 147 Q887 95 945 135 L881 182 Q823 142 786 194Z','#99bdff',2.66)
  for(let j=1; j<4; j++) p.group(j*16,-11.75*j,0,1, () =>
    line('M786 194 Q823 142 881 182',1.64,'#294f92'))
  line('M839 155 Q857 133 888 134',2.2,'#ddecffb8')
  shape('M786 194 Q823 142 881 182 L881 265 787 251Z',C.cream,2.88)
  shade(p,'M881 182 L945 135 946 246 881 265Z','#f8e9d8',2.64,4.4,-1.03,'#8e4a2473')
  for(let i=0; i<3; i++){
    const x=892+15*i,y=192-6*i
    shape([x,y,x+13,y-6,x+13,y+12,x,y+18,x,y],C.sun,1.91)
    line([x+3,y,x+3,y+11],1.31,C.white)
  }
  shade(p,'M805 255 L805 197 862 202 862 262 Z','#ad9274',2.33,3,.04)
  p.box(821,230,34,32,'#5d452f',1.93)
  line('M809 227 L860 232 M810 222 L860 227 M810 215 L859 220 M810 209 L858 214',1.77)
}

function warehouse(p) {
  const { C,line,shape } = p
  shadow(p,118,301,60,8,-.12)
  sapling(p,56,271,67)
  shade(p,'M53 210 L82 219 82 304 53 292Z','#f4e3d3',2.49)
  shape('M53 210 L80 219 130 171 106 164Z M103 212 L136 221 162 169 145 161Z M142 218 L168 216 199 161 172 154Z',C.blue,2.65)
  shape('M81 218 L120 169 120 206 161 168 161 198 201 161 202 285 80 305Z',C.cream,2.78)
  for(let i=0;i<3;i++){
    const x=89+36*i,y=222-5*i
    shape([x,y,x+25,y-3,x+25,y+13,x,y+16,x,y],C.sun,2.28)
    line([x+12,y,x+12,y+13],1.88)
    line([x+2,y+2,x+10,y+1],1.41,C.white)
  }
  shade(p,'M110 300 L110 258 173 248 173 289Z','#d9c7b5',2.55,3.2,-1)
  for(let i=0; i<5; i++)line([112,264+i*7,171,254+i*7],1.9)
  sapling(p,82,308,31,true)
}

export function skyline(p,s) {
  p.layer('improve:brick', () => buildersYard(p), [19,26,203,191])
  stackSteam(p,s.t)
  p.layer('improve:depot', () => depot(p), [773,89,196,202])
  flag(p,s.t,866,139,1.11)
}

export function yardLife(p,s) {
  p.layer('improve:plant', () => warehouse(p), [10,142,201,187])
  p.layer('improve:crane', () => crane(p), [137,105,168,230])
  p.layer('improve:stock', () => supplies(p), [276,213,699,201])
  hoist(p,s.t)
  carriers(p,s)
  forklift(p,s)
}

export function crate(p,x,y,k=1) {
  const { C,line,shape } = p
  p.group(x,y,0,k, () => {
    shade(p,'M-19 -34 L-5 -39 19 -35 10 -28 10 0 -19 -5Z','#e7ad6d',2.21,3.54,-1,'#9750258b')
    shade(p,'M10 -29 L19 -35 19 -6 10 0Z','#bd7539',2.2,3.5,-1)
    shape('M-19 -34 L-6 -40 19 -35 10 -29Z','#ffe4b9',2.19)
    line('M-16 -30 L6 -26 6 -5 -16 -9Z M-15 -10 L5 -26',1.45,'#7c360f')
    p.box(-14,-26,10,8,C.white,1.43)
    line([-12,-20,-9,-24,-6,-22],1.22)
  })
}

function crane(p) {
  const { shape,C,line,dot } = p
  shadow(p,196,318,37)
  shade(p,'M168 300 L219 294 227 298 228 315 209 321 166 319Z',C.stone,2.38)
  shape('M168 300 L209 303 209 321 166 319Z',C.cream,2.28)
  shape('M178 293 L178 157 208 157 208 293Z', C.cream,2.82)
  for(const w of [8.78,4.24]){
    const c = w===8.78 ? C.ink : C.gold
    line('M182 287 L204 265 182 242 204 217 182 194 204 171',w,c)
    line('M181 160 L181 291 M205 160 L205 291',w,c)
  }
  shade(p,'M209 164 L216 160 216 291 209 295Z','#d5921a',2.44,2.93)
  shape('M171 289 L210 291 217 288 221 296 210 301 170 298Z',C.gold,2.21)
  shape('M157 128 L275 141 291 157 274 167 161 153Z',C.gold,2.81)
  for(let i=0; i<5; i++){
    const x=171+i*21,y=134+2.35*i
    shape([x,y,x+19,y+2,x+10,y+16,x,y],C.cream,1.97)
  }
  shade(p,'M147 128 L168 124 169 152 156 156 144 153Z','#efb426',2.37,3.52)
  shape('M147 127 L160 128 160 156 144 154Z',C.gold,2.34)
  shape('M185 130 L193 112 202 113 211 135Z',C.gold,2.27)
  line('M162 128 L193 112 274 141',1.76)
  shape('M262 167 L278 169 278 177 261 177Z',C.gold,2.11)
  for (const x of [266,273]) dot(x,172,1.3)
}

function hoist(p,t) {
  const { line, C } = p
  // The winch idles at each end. The weight keeps swinging a little
  // after the motor stops, then settles on the quay.
  const settle=ease(t,4,.9)
  const cycle=.5+.5*sin(t*.77*ease(t,2.12,1.62))
  const lift=p.mix(cycle*38-30,-35+55*ease(cycle,.086,.81),settle)
  const contact=ease(lift,15,5)
  const sway = sin(t*1.72)*(3.35+settle*2.7)*(1-contact)
  p.oval(270+sway,310,24-contact*4,5,'#4029182e',0)
  line([267,177,267+sway,231+lift,271+sway,231+lift,271,177],1.86)
  p.group(269+sway,231+lift, p.mix(.026*sin(t*1.46),-sway*.012,settle),1, () => {
    p.oval(0,0,6.51,6.74,C.gold,2.35)
    p.dot(0,0,2.45)
    line('M-19 24 L0 7 19 24 M0 7 L8 26',2.37)
    crate(p,0,59)
  })
}

export const carrierX = t => 180+44*sin(t*.253-.95)
export const forkX = t => {
  const u=sin(t*.47)
  return 787+19*u+ease(t,4,.64)*(34*ease(u,-.76,1.56)-14-19*u)
}

// Two porters share the weight and occasionally miss a step.
export function carriers(p,s,pose=null,stride=0) {
  const { t } = s, { C,line,shape } = p
  const walk = carrierX(t), run = (walk-136)/88
  const angle = walk*.21+stride
  const u=shift(t), knock=age(s,'porters')
  const tip=a=>beat(a,.05,.27,.15,.19)-.68*beat(a,.32,.61,.16,.28)
  const tilt = live(s)*(knock<1.17 ? tip(knock) : tip(u-6.02)+tip(u-18.2)+tip(u-31.23))
  const pitch=.14*tilt
  p.group(walk,360+6*run, .013*sin(angle), 1, () => {
    for(const k of [-1,1]) {
      const a = angle + k*.42
      const porter=() => {
        p.oval(0,1,19,4.7,'#40291833',0)
        for(const j of [-1,1]){
          const x=j*11*sin(a), y = -1-Math.max(0,6*j*cos(a))
          line([j*4,-19, x*.58+2,-9,x,y,x+4,y-1],2.96)
        }
        p.group(0,-abs(cos(a))*2+k*5*tilt,k*.13*tilt,1, () => {
          if(k<0){
            shade(p,'M13 -50 L22 -54 22 -39 12 -35 12 -17 5 -15 5 -39Z','#bc371b',2.21,2.8)
            shape('M-18 -51 L-10 -54 22 -54 15 -50 12 -38 4 -14 -9 -15Z',C.coral,2.09)
            shape('M-18 -51 L15 -50 15 -35 6 -35 5 -15 -10 -15 -10 -36 -19 -36Z',C.red,2.38)
          } else {
            shade(p,'M10 -52 L19 -55 20 -19 11 -15Z','#3164be',2.29,2.81)
            shape('M-6 -51 L1 -55 19 -55 11 -52Z',C.sky,2.13)
            shape('M-6 -52 L11 -52 11 -15 -21 -15 -21 -30 -6 -30Z',C.blue,2.31)
          }
          const [dx,dy]=glance(s,'porters',walk+k*54,319,-k,-.23+.82*tilt,139)
          p.eyes(k<0 ? 3 : 1,-42,5.25,dx,dy,blink(p,s,1.49+k*.53))
        })
      }
      if(pose)pose(k,porter)
      else p.group(k*54,0,0,1,porter)
    }
    if(pose)return
    p.group(0,0,pitch,1,()=>{
      const bar = 'M-48 -29 L50 -29 48 -18 -49 -18 Z'
      shape(bar,'#e3ac63',2.23)
      line('M-43 -25 Q-15 -29 1 -24 M6 -22 L36 -23',1.07,'#845121')
      for(const d of [-1,1]) {
        const x = 56*d
        line('M'+x+' -32 Q'+x+' -13 '+(x*.69)+' -22',2.46)
        p.oval(x*.69,-23,4.7,4.43,C.cream,2.14)
        line([x*.69-2,-23,x*.69+1,-23],1.13)
      }
    })
  })
}

function supplies(p) {
  sapling(p,936,302,66)
  sapling(p,906,305,27,true)
  sapling(p,747,258,20,true)
  sapling(p,704,282,30,true)
  grass(p,863,288,.57)
  grass(p,302,286,.42)
  shadow(p,890,346,45,8)
  crate(p,894,349,.91)
  crate(p,866,353,.95)
  crate(p,892,318,.83)
  // Keep the barrier clear of the new bridge's silhouette.
  p.group(70,4,0,1,()=>{
    shadow(p,805,396,47)
    for(const a of [771,841]) {
      p.shape([a,355,a+16,395,a+9,395,a+2,375,a-8,397,a-14,397,a,355],p.C.cream,2.4)
    }
    p.shape('M766 358 L846 355 848 374 763 377Z',p.C.gold,2.49)
    for(let i=0; i<4; i++) {
      const x=765+i*20, y=376-i*.72
      p.shape([x,y,x+10,y-18,x+20,y-18,x+10,y,x,y],p.C.ink,1)
    }
    for(const a of [771,841]) p.oval(a,361-(a-771)*.04,3.8,3.86,p.C.cream,1.71)
  })
}

function forklift(p,s){
  const { C,line,oval,shape } = p
  const x = forkX(s.t)
  const tap=age(s,'fork')
  const raise=live(s)*beat(tap,0,.7,.39,.61)
  const load=live(s)*ease(s.t,4,.7)*ease(x,777,14)
  const lift = p.mix(sin(s.t*.75)*6,12,load)-26*raise
  const [dx,dy]=glance(s,'fork',x,285,-1+1.91*load,.3-.9*raise,133)
  p.group(x,315+x*.01,0,1, () => {
    p.oval(-10,1,54,5.88,'#71431c33',0)
    line('M-16 -23 L-10 -58 21 -58 27 -21',6.73)
    line('M-16 -23 L-10 -58 21 -58 27 -21',2.45,C.gold)
    shape('M-8 -45 L13 -46 13 -16 -8 -15 Z',C.gold,2.14)
    p.eyes(-2,-37,4.24,dx,dy,blink(p,s,1.28))
    line('M-11 -25 L-17 -32 M-19 -31 L-13 -35 M5 -29 L-15 -32',2.12)
    shape('M-25 -22 L19 -22 21 -31 36 -30 36 -8 -25 -8Z',C.gold,2.41)
    line([-24,-8,-24,-61],6.35)
    line([-24,-8,-24,-61],2.19,'#9b8a78')
    line([-26,-18+lift,-65,-18+lift],4.15)
    for(const a of [-14,22]) {
      oval(a,-8,9,9,C.ink,1.57)
      oval(a,-8,5.52,5.48,C.gold,1.51)
      line([a,-8,a+4*sin(x/8),-8+4*cos(x/8)],1.86)
    }
    crate(p,-45,-20+lift,.87)
  })
}

export {buildersYard, warehouse, flag, depot, crane, hoist, supplies, forklift}
