import { blink, pulse, rays, shade, shadow } from './improve-pen.js'
import { age, beat, glance, live, shift, whistle } from './improve-cues.js'
import { approach, approachWalker, upFront } from './improve-owner.js'

const { sin, cos, PI, abs, max } = Math

// The original crossing, after lifting the deck. A separate pair of
// piers has taken over the load from the stubborn leg of the T.
function arches(p) {
  const { C, shape, line, group } = p
  for (const dir of [-1, 1]) {
    group(500, 0, 0, 1, () => {
      p.ctx.scale(dir, 1)
      shadow(p, 162, 302, 47)
      wing(p)
      const foot = 'M135 286 L174 285 185 292 185 304 135 306 124 299 124 290Z'
      shade(p, foot, C.coral, 2.84, 3.21)
      shape('M135 292 L185 292 185 304 135 306Z', C.red, 2.39)
      shade(p, 'M122 120 L134 123 135 293 123 289 Z', '#c5361d', 2.98, 3.53)
      shape('M134 122 L177 122 176 293 135 293 Z', C.red, 3.18)
      line([173,151,172,286], 1.9, '#ff997cc4')
      line([137,146,137,281], 1.4, '#a82910dc')
      p.hatch('M124 138 L176 139 176 152 125 168 Z', 3.88, -.92, 1.47, '#781708af')
      shape('M127 141 L134 163 174 163 184 141Z', C.red, 2.91)
      line('M129 146 L181 146', 1.64, '#a6230ebd')
      for (const x of [142,168]) for (const y of [154,282]) {
        p.dot(x,y,2.4,'#962d15')
        p.dot(x-.61,y-.77,1.08,C.coral)
      }
    })
  }
  shape('M271 92 L288 72 713 72 729 92Z', '#ffb096', 3.13)
  line('M277 88 L722 88', 2, '#fff6dbb3')
  for(let i=0; i<21; i++) line([285+i*21,91,297+i*20,73],1.23,'#9b41244c')
  shape('M271 91 L729 91 730 143 546 143 545 198 455 198 454 143 271 143Z', C.red, 3.89)
  line('M277 96 Q479 93 722 96', 2.36, '#ffc7a6da')
  line('M278 139 L459 139 459 194 540 194 540 139 722 139', 1.76, '#8e280b85')
  for (const x of [286,330,374,418,582,626,670,714]) {
    p.dot(x,115,2.2,'#962d15')
    p.dot(x-.63,114.4,1.2,C.coral)
  }
  for(const y of [60,69]) {
    line([290,y,710,y], 4)
    line([290,y-.5,710,y-.5],1.5,C.cream)
  }
  for (let i = 0; i <= 10; i++) {
    const x = 290 + i * 42
    p.oval(x,77,5.3,1.97,C.stone,1.65)
    p.box(x-2.57,57,5.1,19,C.cream,2.17)
    p.oval(x,56,4.35,4.07,C.white,2.3)
  }
}

export function walkerPose(p, s) {
  const { t } = s
  const u=shift(t),k=live(s)
  const hello=k*max(beat(u,12.42,13.32),beat(age(s,'walker'),.03,.96),beat(age(s,'blue'),.4,1.12))
  const reply = hello
  const stride = t
  const position = sin(stride*.221-.97), dir = cos(stride*.221-.97)>0 ? 1 : -1
  const a = 469 + 116*position, step = (a-350)*PI/20
  const lift = abs(cos(step))*1.82
  const glance = max(pulse(p,t,.57,1.31,.16,.22),pulse(p,t,1.67,2.61,.14,.32),
    k*beat(u,17.09,18.48),whistle(s,.13))
  const profile=p.ease(abs(cos(stride*.221-.97)),0,.15)
  return approach(s,{a,dir,step,lift,reply,glance,hello,profile,y:86,size:1,d:0})
}

function walker(p, s, board) {
  const { C, line, shape, dot } = p
  const pose=walkerPose(p,s)
  if(pose.d)return approachWalker(p,s,pose,board)
  const {a,dir,step,lift,reply,glance:down,hello,profile}=pose
  p.group(a,86,0,1, () => {
    p.ctx.scale(dir,1)
    p.oval(0,0,16,2.4,'#79261654',0)
    for (const k of [-1,1]) {
      const dx = k*12*sin(step), b = Math.max(0,cos(step)*k)
      line([0,-23-lift, dx*.58+b*4,-12-lift, dx,-b*6, dx+6,-b*7-1],3.05)
    }
    p.group(0,-lift,0,1, () => {
      const hand = sin(step)*15
      const x=p.mix(hand,25,reply)+hello*6*sin(14*s.t)
      const y=-28-27*reply-5*hello
      line('M2 -40 Q20 -25 '+x+' '+y,2.93)
      if(reply>.035)p.group(x,y,.23,reply,()=>{
        shape('M-3 -1 Q-7 -6 -3 -12 Q0 -15 1 -11 L1 -7 Q9 -10 8 -4 Q10 1 4 2 L-2 2Z',C.cream,2.36)
        line('M-6 -10 L-11 -14 M6 -12 L10 -17',2.13,C.ink,reply)
      })
      shape('M1 -47 L6 -22 Q2 -19 -5 -22Z',C.cream,2.61)
      line([4,-44,-12*profile,-26],1.62)
      p.group(-12*profile,-27, sin(step)*.27-.42*hello,1, () => {
        shape('M-8 -5 L8 -5 9 6 -8 6 Z','#eaae65',2.16)
        line('M-7 -4 L0 1 7 -4',1.2)
        dot(0,1,1.31)
      })
      line('M0 -40 Q-13 -33 '+(-hand)+' -27',2.88)
      p.group(2,-55+2.35*sin(PI*reply),down*.48-.16*hello,1, () => {
        p.oval(0,0,13.43,12.67,C.white,2.95)
        line('M0 -13 C-6 -19 -1 -21 3 -18',2.5)
        const face=profile*(1-hello)
        dot(7*face-3,-2,1.7)
        dot(7*face+3,-2.75,1.76)
        p.group(7*face,0,0,1,()=>line('M-3 4 Q0 7 3 3',1.91))
      })
    })
  })
}

function builder(p, s) {
  const { t } = s
  const { C, shape, line } = p
  const u=shift(t),k=live(s)
  const answer=k*max(beat(u,12.84,13.68),beat(age(s,'walker'),.37,1.17),beat(age(s,'blue'),.05,.97))
  const wave = answer
  const angle = wave * (.5+.28*sin(t*9)) + answer*(.31+.17*sin(15*t))
  const [dx,dy]=glance(s,'blue',650,56,-.88+1.12*answer,.6-.91*answer,149)
  p.group(655,84, -.031*wave-.077*answer, 1, () => {
    shadow(p,1,0,35)
    shade(p,'M15 -43 L29 -49 30 -9 14 -1Z','#386dd3',2.41,3,-.88)
    shape('M-24 -20 L-13 -27 -1 -27 -1 -43 13 -50 28 -49 15 -43 15 0 -24 0Z',C.sky,2.45)
    shape('M-24 -20 L-2 -20 -2 -43 15 -44 15 -1 -25 -1Z', C.blue, 2.52)
    line('M10 -20 Q25 -4 5 -9',2.51)
    p.eyes(-2,-30,6.43,dx,dy,blink(p,s,1.17))
    p.group(-15,-12,angle*.9,1, () => {
      line('M0 0 Q-18 2 -24 -11 M-24 -11 L-31 -13 M-24 -11 L-28 -18 M-24 -11 L-23 -18',2.79)
    })
  })
}

function hull(p) {
  const { C, shape, oval, line } = p
  shade(p,'M-49 -35 Q-20 -51 49 -46 L23 -22 -23 -18Z','#e7a516',2.41,3.8)
  shape('M-24 -69 L24 -72 26 -28 -23 -24Z', C.gold, 2.62)
  oval(0,-70,24.3,5.01,C.sun,2.2)
  shape('M-11 -71 L-12 -120 Q-3 -124 8 -121 L10 -71 Q-1 -67 -11 -71Z',C.ink,1.82)
  for(const a of [-113,-94,-75]) shape('M-10 '+a+' q8 3 18 0 l0 9 q-10 2 -18 0Z',C.cream,1.2)
  oval(-2,-121,10.72,3.29,C.stone,1.85)
  line('M-8 -117 L-7 -73',1.2,'#ffffff8b')
  shape('M-49 -36 Q6 -28 50 -46 Q49 -21 33 -13 L10 0 -28 -5 Q-42 -9 -49 -36Z',C.gold,2.47)
  p.hatch('M-46 -34 Q-25 -30 11 -34 L10 0 -28 -5 Q-43 -13 -46 -34Z', 3.09,-.87,1.15,'#974d087e')
  line('M-44 -33 Q4 -26 46 -42 M15 -29 Q33 -32 41 -36',1.53,'#fff6b8eb')
  line('M11 -34 L10 -2',1.56)
  for(const x of [-30,-19,33]) oval(x,x>0?-26:-19,2.82,3.4,C.ink,0,1,0)
}

export function steamerPose(p, s) {
  const { t } = s
  const go = p.ease(t, -.68, 4.65)
  // Nose into the arch. The hull grows towards us while the stack
  // skims the underside of Red, even at the crest of a swell.
  const x = 473 + go*13 + 2.1*sin(t*1.14), y = 360 + go*30 + sin(t*2.7)*2.65
  const k = 1.23 + go*.197
  const roll = sin(t*2.25)*.038
  return {go,x,y,k,roll}
}

export function steamerLook(s,{x,y,k}) {
  const reply=live(s)*max(beat(age(s,'bridge'),.12,.84),beat(shift(s.t),27.4,28.27))
  return glance(s,'tug',x,y-k*54,
    (.16+.46*sin(s.t*.71))*(1-reply),-.91-.09*reply,191)
}

function steamer(p, s) {
  const { t } = s
  const pose=steamerPose(p,s)
  const {x,y,k,roll}=pose
  const toot = whistle(s)
  const [dx,dy]=steamerLook(s,pose)
  p.group(x,y,0,k, () => {
    p.oval(0,-4,52,10,'#08347555',0)
    for(const dir of [-1,1]) {
      p.group(0,0,0,1, () => {
        p.ctx.scale(dir,1)
        for(let i=0; i<3; i++){
          const a = (t*.71 + i/3)%1
          p.fade((1-a)*.89, () => {
            const u = 41 + a * 16, v = -14 - a * 24
            p.line([u,v, u+7,v-2, u+10,v-6, u+14,v-5, u+19,v-10], 3.12, p.C.white)
            p.dot(u+8,v-10,1.31,p.C.white)
          })
        }
      })
    }
    p.group(0,0,roll,1, () => {
      const steam = p.ease(t,.4,1.14)
      if(toot>.02)for(const d of [-1,1]){
        // Two short, expanding ink arcs beside the funnel.
        p.group(d*(18+4*toot),-116,0,toot,()=>{
          p.ctx.scale(d,1)
          p.line('M-2 -10 Q6 -2 0 7 M4 -15 Q16 -5 7 11',2.62)
        })
      }
      p.fade(steam, () => {
        for(let i=3; i>=0; i--) {
          const a = ((t+2)*.63 + i*.25)%1
          const u = -2 + 23*a*a, v = -125 - (22+toot*11)*a
          p.fade(1-a*a, () => {
            p.oval(u,v,4+a*7,4+a*6,p.C.white,1.5)
            p.oval(u+1,v+2,3+3*a,2+1.5*a,'#ca976346',0)
          })
        }
      })
      p.layer('improve:tug', () => hull(p), [-55,-130,110,135], 1.65)
      p.eyes(4+3*dx,-54,7.53,dx,dy,max(blink(p,s,.32),toot*.88))
      if(toot>.22)p.oval(5,-41,2.53,3.54*toot,p.C.ink,1.5,1,0)
      else p.line('M1 -43 Q5 -42 10 -44',1.81)
    })
    for(let i=0; i<2; i++) {
      const c = i ? '#fffdf8' : '#214484'
      p.group(0,1+sin(t*3)*1.41, 0, 1, () => {
        p.line('M-48 -11 Q-45 -16 -37 -11 Q-34 -6 -27 -7 Q-22 -13 -17 -7 Q-11 -3 -5 -5 Q0 -11 4 -4 Q11 3 18 -4 Q22 -11 29 -9 Q37 -8 42 -14 Q46 -18 52 -17',i ? 4.64 : 6.72,c)
      })
    }
    p.line('M-18 0 Q-10 -1 -5 2 Q7 7 15 3 Q19 1 24 1',2,p.C.white)
  })
}

// Keep the eyes, brow and mouth registered together as the camera moves
// into the next drawing. The new gaze takes over from the visitor's glance.
export function bridgeFace(p,s,{
  x=498,y=119,r=15.46,tilt=0,weight=1,lookX=0,lookY=0,shut=0,
}={}) {
  const admire = p.ease(s.t, .17, .24)
  const u=shift(s.t)
  const lean=live(s)*max(beat(u,12.16,13.69),beat(age(s,'walker'),.17,1.09))
  const surprise=live(s)*max(beat(age(s,'bridge'),0,.96),beat(age(s,'tug'),.24,.99),beat(u,27.88,28.74))
  const [dx,dy]=glance(s,'bridge',498,119,-.39+.73*admire+.57*lean,1-1.9*lean,252)
  const blinkNow=max(blink(p,s,.98),live(s)*beat(age(s,'bridge'),0,.09,.07,.11))
  p.eyes(x,y,r,dx*weight+lookX,1+(dy-1)*weight+lookY,
    max(blinkNow*weight,shut),(.22*(1-admire)+.57*surprise)*weight,tilt)
  const alert=pulse(p,s.t,.18,.47,.12,.25)*.78
  if(surprise||alert)p.group(x,y,tilt,r/15.46,()=>{
    p.fade(surprise*weight,()=>{
      p.line('M-7 35 Q-3 41 12 38',3.3)
      p.line('M-22 -13 Q-12 -18 -5 -13 M7 -19 Q19 -24 23 -17',2.71)
    })
    rays(p,75,55,2.11,alert*weight)
  })
}

export function crossing(p, s) {
  steamer(p,s)
  p.layer('improve:span', () => arches(p), [153,44,694,285])
  bridgeFace(p,s)
  if(!upFront(s))walker(p,s)
  builder(p,s)
}

export {walker, builder, steamer, arches}

export function wing(p){
  const {C,shape,line}=p
  shadow(p, 258, 251, 51)
  shade(p, 'M199 86 L267 120 291 196 292 239 247 262 226 247 223 176 199 142 Z', '#c69972', 2.45)
  const curve = 'M200 86 Q290 89 302 226 L302 252 265 267 Q262 184 232 178 Q207 173 208 246 L195 246 Z'
  shade(p, curve, '#f2d8be', 2.63, 3.62, 1.14, '#7b442277')
  shape('M195 93 Q291 93 305 232 L320 220 Q302 66 190 73 Z', C.cream, 2.49)
  line('M209 99 Q281 110 299 224', 1.63, '#956340b5')
  for (let i=0; i<10; i++) {
    const a = i / 10, u = 201 + 177 * a - 75 * a * a, v = 94 + 21 * a + 118 * a * a
    line([u, v, u+12, v-19+9*a], 1.45, '#7140227e')
  }
}
