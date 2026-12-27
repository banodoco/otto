import { nib, random, tau, sides } from './world-pen.js'
import { drift, front } from './world-weather.js'
import { blink, rays } from './world-people.js'
import { beat, gaze, knock, round, stay } from './world-life.js'

const { sin, cos, PI, max }=Math
const basin='M35 345 Q50 311 101 307 Q146 334 197 218 Q172 179 221 159 Q324 108 489 124 Q745 76 788 152 Q803 173 785 224 Q819 260 919 284 Q994 348 982 419 Q967 479 925 507 Q912 555 788 595 L698 684 Q695 718 638 745 Q613 788 513 785 Q341 785 303 728 L130 589 Q86 546 47 497 Q-11 466 33 418 Q16 398 35 345Z'
const colors=['#002c8384','#bde3ff6e','#effbff70','#3373d6c9','#2550ab8a','#a4deff83','#1848a05c']
const rand=random(552)
const slicks=Array.from({length:193},()=>[rand()*950+25,143+rand()*638,rand()*8+2,rand()*tau])

function ripple(c,x,y,len,high,phase=0) {
  c.moveTo(x,y)
  c.quadraticCurveTo(x+len*.28,y-high,x+len*.54,y+phase)
  c.quadraticCurveTo(x+len*.77,y+high,x+len,y+.14)
}

// A small hand-engraved field can be stepped across the basin. Long
// reflections, the shore pigment and all moving glints use world space.
function waveField(p){
  const c=p.ctx, r=random(84)
  c.lineCap='round'
  for(let i=0;i<colors.length;i++) {
    c.strokeStyle=colors[i]
    c.lineWidth=.85+(i%3)*.51
    c.beginPath()
    for(let y=-10+i;y<180;y+=10) {
      for(let x=-42+r()*25;x<251;x+=24+34*r()){
        const u=x+r()*22, v=y+r()*4, n=5+r()*26
        ripple(c,u,v,n,.7+r()*2.58,r()-.5)
        if(r()>.65)ripple(c,u+n,v+.14,4+r()*9,1.3)
      }
    }
    c.stroke()
  }
  for(const col of ['#ffffff69','#002b7742']){
    c.fillStyle=col
    c.beginPath()
    for(let i=0;i<156;i++)c.rect(r()*250,r()*180,.65+r()*3.2,.36+r()*.91)
    c.fill()
  }
}

function swells(p) {
  const {C,shape,clip,ctx:c}=p
  shape(basin,'#4385fb',0)
  const r=random(101)
  clip(basin,()=>{
    for(let j=0;j<4;j++)for(let i=-1;i<4;i++){
      p.group(i*250+55*j,80+180*j,0,1,()=>{
        p.layer('world:field',()=>waveField(p),[0,0,250,180])
      })
    }
    c.beginPath()
    c.strokeStyle='#d2e6ffa0'
    c.lineWidth=.89
    for(let i=0;i<320;i++)ripple(c,14+965*r(),140+644*r(),8+12*r(),.85)
    c.stroke()
  })
  // Stray pieces of dry pigment keep the water's edge from becoming a bezel.
  p.line(basin,3.8,'#5e9affaf')
  p.line(basin,1.43,'#e1f4ff96')
  for(let i=0;i<44;i++) {
    const a=PI*r(), u=500+136*cos(a), v=750+37*sin(a)
    nib(p,[u-4,v,u+3,v+.28,u+7,v-.65],.82,i%2?C.blue:'#2042ad')
  }
}

export function sea(p) {
  p.layer('world:sea',()=>swells(p),[7,80,985,714])
}

export function glints(p,t) {
  p.clip(basin,()=>{
    const c=p.ctx
    c.lineCap='round'
    c.beginPath()
    for(const [x,y,w,phase] of slicks) {
      const q=t*.97+phase
      ripple(c,x+3.1*sin(q),y+cos(q*.8),w*(1+.78*sin(q)),1.78)
    }
    c.strokeStyle='#efffffbd'
    c.lineWidth=1.36
    c.stroke()
  })
}

function cloud(p) {
  const {C,shape,hatch}=p
  shape('M-42 2 C-43 -2 -38 -6 -32 -6 Q-27 -17 -16 -12 Q-9 -27 4 -23 Q14 -22 18 -12 Q26 -16 29 -6 Q42 -6 43 2 Q40 8 25 7 Q17 13 9 10 Q0 16 -9 11 Q-19 14 -26 9 Q-39 9 -42 2Z',C.white,1.33)
  hatch('M-40 1 Q-26 -6 -15 3 Q7 -3 25 3 L38 3 Q32 7 26 6 Q17 13 9 9 Q0 16 -10 10 Q-20 13 -25 8 Q-31 10 -40 1Z',2.16,-.71,.89,'#df90518c')
}

// Each cloud bank dwindles to a wisp while a new one gathers to windward.
// The low banks pass in front of the quays, keeping clear of the walkers.
// [left edge, starting center, travel, height, size, speed]
const far=[[57,137,156,53,.96,4.52],[766,888,155,55,.82,3.83],[865,905,77,202,.71,5.08]]
const near=[[43,79,56,558,.88,6.83],[873,878,64,572,1.13,7.35],[697,740,137,702,1.01,8.36]]

function breeze(p,t){
  const x=front(t)
  if(x<88||x>958)return
  const east=x>500
  const a=east?p.ease(x,639,72)*(1-p.ease(x,884,74)):p.ease(x,88,57)*(1-p.ease(x,264,75))
  if(!a)return
  const y=25+6*sin(x*.023)
  p.fade(a,()=>p.group(x,y,.12*cos(x*.023),east?.82:1,()=>{
    nib(p,'M-63 2 C-43 5 -19 -3 -7 -1 C5 1 4 9 -3 8 C-12 7 -8 -9 12 -5 Q22 -4 27 -6',1.45,'#755545a3')
    nib(p,'M-44 8 Q-31 7 -23 5 M-70 2 L-77 1 M31 -7 L36 -8',1.26,'#9b614582')
  }))
}

export function sky(p,t,foreground=false){
  if(!foreground)breeze(p,t)
  for(const [left,start,travel,y,k,speed] of foreground?near:far){
    const u=(start-left+speed*drift(t,start))%travel
    const grow=p.ease(u,0,Math.min(speed*3.4,travel*.24))
    const draw=(dist,size)=>{
      if(!size)return
      const height=y+3.45*sin(.47*t+y)+.047*(dist-travel*.5)
      p.fade(p.ease(size,0,.68),()=>p.group(left+dist,height,0,k*(.24+.76*size),()=>{
        p.layer('world:cloud',()=>cloud(p),[-45,-26,91,44],1.27)
      }))
    }
    draw(u,grow)
    if(grow<1)draw(u+travel,1-grow)
  }
}

// One round-headed puff unfurls over the lip and curls down to the
// windward sheet. The tail lingers a fraction longer over the funnel.
function fairWind(p,x,y,k,roll,sail){
  const {C,mix,ease}=p
  const {at}=sail
  const a=x+119*k*sin(roll),b=y-119*k*cos(roll)
  const u=sail.x+sail.k*(130*sin(sail.roll)-19)
  const v=sail.y-130*sail.k*cos(sail.roll)
  for(let i=2;i>=0;i--){
    const q=ease(at,.43+i*.079,.63)
    if(q<=0||q>=1)continue
    const w=sin(PI*q)
    const cx=mix(a,u,q)+(i===1?3:-2)*w
    const cy=mix(b,v,q)-(36-7*i)*w
    const r=ease(q,0,.29)*(1-ease(q,.82,.18))
    if(i){
      p.oval(cx,cy,r*(11-2.6*i),r*(10-2.6*i),C.white,1.35)
      continue
    }
    p.group(cx,cy,q*1.52-.52,1.08*r,()=>{
      nib(p,'M-23 4 Q-16 2 -14 -3 Q-12 -9 -7 -8 C-4 -18 13 -17 14 -8 C25 -7 25 8 15 9 C11 17 -2 14 -5 9 Q-11 11 -14 7 Q-20 8 -23 4Z',1.8,C.ink,C.white)
      nib(p,'M3 9 C-5 5 0 -7 7 -4 Q12 -2 9 2',1.53,'#754321')
      nib(p,'M-11 5 Q-8 7 -5 4 M7 10 Q12 11 14 6',1.63,'#e69b66')
    })
  }
}

// The boiler, stack and entire painted hull roll about the waterline.
// Steam is released at the moving lip, then goes its own way in the wind.
export function tug(p,t,x,y,k,roll,hero=false,steam=1,s=null,watch=0,sail=null){
  const {line,C,shape,eyes,oval,hatch}=p
  const tap=s?knock(s,'tug'):Infinity
  const natural=t%round-26.67
  const at=sail?.at??Infinity
  const look=sail?s.live*stay(at,0,1.89,.16,.32):0
  const blow=look*stay(at,.34,.65,.14,.19)
  const sound=hero&&s?s.live*max(beat(tap,0,.62),.56*beat(natural,0,.59)):0
  const reply=hero&&s?s.live*stay(knock(s,'bridge'),.32,.93):0
  if(at<1.22&&at>.43)p.fade(look*steam,()=>fairWind(p,x,y,k,roll,sail))
  p.group(x,y,roll,k,()=>{
    if(sound>0){
      p.fade(sound,()=>{
        for(const dir of sides){
          const a=dir<0?-2.91:-.75
          rays(p,0,-117,20+6*sound,2,C.cream,a,a+.41)
        }
      })
    }
    if(steam>0) p.fade(steam*(1-look*stay(at,.14,1.04,.25,.42)),()=>{
      const gust=sin(t*3.1)
      const puff=(t*.63)%1
      p.fade(sin(PI*puff),()=>{
        oval(18+16*puff,-138-11*puff,5.6+3*puff,5.9+3*puff,C.white,1.14)
      })
      p.group(0,-122,gust*.14,1+.059*gust,()=>{
        shape('M-3 -1 Q-6 -6 -2 -9 Q1 -13 5 -11 Q7 -19 13 -17 C19 -24 26 -18 25 -12 Q24 -7 17 -8 Q16 -5 11 -5 Q9 -1 4 -2 Q1 0 -3 -1Z',C.white,1.28)
        line('M7 -5 Q8 -8 12 -7 M-1 -5 L1 -7',.96,'#db9472ad')
      })
      if(hero&&s&&s.live){
        const q=p.ease(tap<1.46?tap:natural,.07,1.31)
        if(q>0&&q<1)p.fade(s.live*sin(q*PI),()=>{
          oval(-25*q,-125-31*q,4+4*q,4+3*q,C.white,1.14)
          oval(-9*q,-124-21*q,4.2,4.8,C.white,1.12)
          oval(27*q,-132-20*q,4+2*q,4+2*q,C.white,1.05)
        })
      }
    })
    p.layer('world:tug:paint',()=>{
      shape('M-43 -39 Q-1 -54 43 -39 Q28 -19 0 -19 Q-36 -19 -43 -39Z','#dd8c10',2.34)
      hatch('M-43 -39 Q-1 -54 43 -39 Q28 -19 0 -19 Q-36 -19 -43 -39Z',2.3,-.74,1)
      shape('M-25 -65 Q-1 -74 24 -65 L25 -21 -25 -21Z',C.gold,2.38)
      oval(0,-65,24,4.35,C.sun,2.07)
      shape('M-10 -66 L-10 -118 Q0 -122 10 -118 L10 -66 Q0 -63 -10 -66Z',C.ink,1.95)
      for(const h of [-109,-90,-71]){
        shape('M-9 '+h+' q9 2 18 0 l0 8 q-9 2 -18 0Z',C.white,.97)
      }
      oval(0,-118,10.48,3.21,C.stone,2.03)
      line([-7,-115,-7,-75],.97,'#fff8df75')
      hatch('M-24 -62 L-18 -62 -18 -27 -24 -27 Z',2,-.92,.74,'#8149118f')
      shape('M-44 -39 Q-7 -26 44 -39 Q42 -16 27 -10 L0 2 -30 -10 Q-42 -15 -44 -39Z',C.gold,2.27)
      hatch('M-42 -35 Q-21 -31 0 -30 L0 -1 Q-31 -9 -35 -16Z',3.3,-.87,1.16,'#a13d1072')
      line('M-41 -36 Q-5 -24 42 -37',1.68,C.sun)
      line('M0 -29 Q-2 -18 0 -3',1.43)
      line('M8 -24 Q26 -26 36 -29',1.51,C.white)
      for(const a of sides) oval(a*29,-20,2.5,2.81,C.ink,1)
    },[-47,-123,94,128],1.84)
    // On the return trip the town clock stays put while the hull recedes.
    // Let the visible clearance, then the grin, lead the eyes back down.
    const clear=hero?p.ease(k,.798,.065):1
    const side=hero?p.mix(.14,cos(t*.98)*.91,clear):cos(t+x)*.91
    const down=hero?-1+clear*.96:-.42
    const [xg,yg]=hero&&s?gaze(s,x,y-52*k,side,down,226):[side,down]
    const dx=p.mix(p.mix(xg,-.95,watch),1,look)
    const dy=p.mix(p.mix(yg,-.85,watch),.25+.28*stay(at,.93,1.72,.5,.32),look)
    const shut=max(blink(t+1.48+x*.002)*(1-look),sound*(1-look),blow)
    eyes(3.9*dx/.91+2.55*look,-52.1,7.23+.46*look,dx,p.mix(dy,-.98,reply),shut,0,-.055)
    if(hero) {
      const grin=p.ease(k,.792,.027)
      const toot=max(sound*(1-look),blow)
      if(toot>.22)oval(7*look,-40,1.4+toot,1.6+toot,C.ink,.95)
      else nib(p,`M${-4+4*look} -41 Q${5*look} ${-42+8*grin+look} ${5+6*look} -41`,1.24)
      if(grin>0&&grin<1)p.fade(sin(grin*PI),()=>rays(p,12,-114,21,3,C.ink,-1.08,-.12))
    }
  })
}

export function wake(p,t,x,y,k,front) {
  const {C}=p
  p.group(x,y,0,k,()=>{
    for(const dir of sides){
      p.group(0,0,0,1,()=>{
        p.ctx.scale(dir,1)
        if(front) {
          const u=sin(t*5+dir)*1.8
          nib(p,'M-.3 2 Q10 -8 16 -6 Q16 -13 26 -11 Q30 -18 35 -16 C44 -27 55 '+(-24+u)+' 51 -17 Q47 -13 42 -15 Q38 -8 34 -9 Q30 -5 26 -6 Q19 2 13 1 Q4 8 -.3 5',1.13,'#254980',C.white)
          for(let i=0;i<6;i++)p.dot(9+i*6,-2-i*2.9+1.1*cos(t*5+dir+i),1.05,'#649dff')
          nib(p,[0,12,10+u,11,15,8,21,9,28+u,5],1.91,C.white)
        } else {
          for(let i=0;i<4;i++){
            // Ridges fan out and break up as they travel astern.
            const phase=t*3.5+i*1.72+dir
            const x0=37-i*1.7,y0=-12-i*10
            const dx=40-4*i+2*cos(phase)
            const dy=-18-7*i+2*sin(phase)
            const path=new Path2D()
            for(let j=0;j<=12;j++){
              const v=j/12
              const u=x0+v*dx,h=y0+dy*(1.64*v-.64*v*v)+sin(phase-j*1.8)*.72
              const r=4.2-v*2.7+.46*cos(phase-j*1.9)
              path.moveTo(u+r,h)
              path.arc(u,h,r,0,tau)
              if(!(j%4)) p.dot(u+4+3*sin(phase),h-7+2*cos(phase),1.26-.6*v,C.white)
            }
            p.ctx.fillStyle=C.white
            p.ctx.fill(path)
          }
          p.oval(0,-16,44,16,'#0c3f9880',0,1,0)
        }
      })
    }
  })
}
