import {git} from '../ink/scenes/vision-board.js'
import {drawTug} from '../ink/scenes/vision-tug.js'
import {shade} from '../ink/scenes/improve-pen.js'
import {skiff} from '../ink/scenes/skiff.js'

const {sin,PI}=Math

function github(p,x,y,k){
  p.group(x-12*k,y-12*k,0,k,()=>{
    p.ctx.fillStyle=p.C.ink
    p.ctx.fill(new Path2D(git))
  })
}

export function twoWays(p,q){
  // The same little stamp as on the vision board.
  p.group(593,113,-.037*q,1-.48*(1-q),()=>{
    p.fade(q,()=>p.layer('desk.git',()=>{
      github(p,0,0,5.73)
      p.line('M-99 -23 Q-114 -23 -129 -30 M-90 -45 Q-100 -53 -109 -64 M-71 -63 L-79 -84 M93 -29 L121 -43 M78 -53 Q92 -63 95 -73 M99 -5 L116 -5',4.2)
    },[-140,-91,275,171],1.22))
  })
  const {ease,line,C}=p, a=ease(q,.12,.87)
  line('M499 129 Q423 132 404 211',4.4,C.ink,a)
  line('M380 186 L403 215 Q418 199 435 196',4.1,C.ink,ease(a,.68,.32))
  line('M684 124 Q771 127 787 207',4.4,C.ink,a)
  line('M759 190 L787 211 Q794 189 808 180',4.25,C.ink,ease(a,.68,.32))
}

// The envelope has two faces. Lift its flap, slip the report between
// them and keep the fold on the outside as the page rises.
function pocket(p,open){
  const {shape,C,line,hatch}=p
  if(open){
    shape('M-114 -57 Q-65 -118 -5 -140 Q2 -145 10 -140 Q67 -116 115 -55 L113 48 -111 47Z',C.coral,4.7)
    hatch('M-113 -53 Q-49 -116 -2 -136 L111 -56 112 -22 -107 -14Z',6,-.87,1.3,'#962d1973')
    line('M-99 -56 L99 -55',2.94)
  }else{
    shape('M-113 -64 Q3 -63 114 -60 L112 63 Q-12 62 -116 66Z',C.red,4.8)
    shade(p,'M-114 -63 Q-12 4 -14 10 L-116 65Z','#ec4228',3.65,5,-.87,'#8e271878')
  }
}

function flap(p,open){
  const {C,shape,hatch,line}=p
  shape('M-113 -59 Q-62 -15 -3 7 Q48 -13 114 -59 L113 66 Q8 64 -114 68Z',C.red,4.9)
  hatch('M-111 -51 L-22 4 -110 61Z',5.7,-1.03,1.48,'#84191997')
  line('M-112 65 L-42 -8 M47 -15 L112 64',3.6)
  line('M-101 56 L-53 51 M67 -9 L102 -43 M104 -46 L104 14',2.3,'#ffc399')
  if(!open)lid(p)
}

function lid({shape,C,line}){
    shape('M-115 -64 Q-10 -66 115 -61 C91 -37 32 12 3 19 Q-4 22 -17 14 Q-52 -5 -115 -64Z',C.red,4.47)
    line('M-94 -54 L62 -52',2.8,'#ffc2a3')
    line('M-8 22 Q12 34 71 -16',3.1,'#871814')
}

export function closed(p){
  p.layer('desk.envelope',()=>{
    pocket(p,false)
    flap(p,false)
  },[-123,-73,246,152],1.25)
}

function leaf(p){
  const {shape,C}=p
  shape('M-66 -81 Q-28 -84 32 -83 L68 -46 67 83 Q6 81 -70 83Z',C.white,4.6)
  shade(p,'M32 -83 L68 -46 31 -44 Q35 -63 32 -83Z',C.stone,4.2,5.2)
}

export function note(p,q){
  p.layer('desk.sheet',()=>{
    leaf(p)
    p.line('M-46 -50 L2 -51 M-45 -31 L38 -32 M-47 -10 L22 -10',4.2)
    p.shape('M-41 19 L-12 20 -13 49 -41 48Z',p.C.white,3.54)
    p.line('M0 37 L40 35',4.2)
  },[-78,-91,155,183],1.26)
  p.line('M-35 28 Q-29 34 -23 44 Q-12 23 0 14',5,p.C.ink,q)
}

export function deskPaper(p,name,show=1,marked=0){
  // Origin in the centre of a 512 by 322 plate. A folded corner tells
  // it apart from the stiff board in the first part of the story.
  const {shape,line,C,group,width,write}=p
  p.layer('desk.paper',()=>{
    shade(p,'M-244 -157 L199 -151 259 -102 255 170 -243 161Z',C.stone,4,5.3,-.88,'#847365a1')
    shape('M-253 -162 Q-66 -159 201 -160 L251 -107 Q248 21 251 158 Q20 151 -254 157 Q-248 -17 -253 -162Z',C.white,4.4,1,.28)
    shade(p,'M201 -161 Q203 -132 197 -107 L251 -107Z',C.stone,4.1,5.4)
  },[-265,-176,537,354],1.27)
  if(name&&show>0){
    group(-219+91*marked,-107,-.027,1,()=>{
      const size=name==='review.md'?35:38
      write(name,0,0,size,show)
      write(name,.72,.72,size,show)
      const w=width(name,size)
      line('M-6 14 Q59 10 '+w+' 13',3.47,C.ink,p.ease(show,.6,.4))
    })
    github(p,150,-115,2.24*show)
  }
}

// A sketch that moves. These are the two riverbanks on the original
// vision board, redrawn to suit a sheet of paper that fits in the box.
function banks(p,q){
  const {C,hatch,line,shape}=p
  const cliff=(d,u)=>{
    shape(d,'#f1e7d9',3.6,u)
    hatch(d,5.1,-.91,2.21,'#261e19',u)
  }
  cliff('M-215 119 L-199 26 Q-162 25 -109 27 L-121 117Z',q)
  cliff('M118 118 L121 26 Q168 21 208 23 L215 118Z',q)
  line('M145 23 L128 12 M146 21 L148 6 M148 22 L165 3 M155 23 L175 17 M-187 26 L-195 13 M-183 24 L-181 13',2.5,C.ink,q)
}

export function water(p,t,x,y,k=1){
  p.group(x,y,0,k,()=>{
    p.layer('desk.tide',()=>{
      p.shape('M-129 -14 C-103 -31 -84 -7 -61 -18 Q-43 -27 -19 -15 Q-9 -10 14 -16 Q31 -22 55 -14 C75 -6 106 -31 132 -14 L137 14 Q72 21 29 18 L-134 19Z',p.C.blue,3.23)
      p.hatch('M-131 -6 Q-55 1 36 2 L134 -3 135 14 -130 19Z',5.73,-.6,1.8,'#264f984a')
    },[-142,-28,290,56])
    const shift=sin(t*1.94)*8
    for(const [x,y,a] of [[-98,4,1],[-45,11,-1],[49,8,-1],[92,1,1]]){
      p.group(x+shift*a,y+.79*shift*.24,0,.98,()=>{
        p.line('M-11 0 Q-3 -5 1 -2 Q9 2 17 -2',2.98,p.C.cream)
      })
    }
  })
}

function pilgrim(p,x,y,t){
  const {C,line,oval,dot}=p
  p.group(x,y,.021*sin(t*3),1,()=>{
    line('M0 -43 L1 -15 M-9 0 L0 -17 13 -2 M0 -32 Q-10 -39 -16 -31 Q-18 -26 -12 -24',3.8)
    p.group(0,-32,.38*sin(4*t),1,()=>{
      line('M0 0 L15 -4 23 -18',3.8)
      line('M22 -18 L23 -25 M22 -18 L28 -24',2.8)
    })
    oval(0,-55,16.9,17.1,C.white,3.64)
    dot(0,-57,2.2);dot(12,-56,2.15)
    line('M2 -50 Q6 -45 11 -49 M-8 -72 L-14 -78 M-7 -72 L-4 -80',2.24)
  })
}

export function vision(p,t,s,q){
  deskPaper(p,'vision.md')
  const {ease,line,C}=p
  const wave=sin(1.7*t), steam=t%2.46
  const u=ease(q,.21,.56)
  water(p,t,1,98)
  banks(p,1)
  pilgrim(p,-138,23,t)
  p.group(-106,-32,0,1,()=>{
    for(let i=0;i<11;i++)line([i*23,0,i*23+12,-.15*i],4,C.ink,ease(u,i*.083,.081))
    line('M223 -17 L246 -2 224 14',4.3,C.ink,ease(u,.87,.13))
  })
  const x=-5+(s.still?0:38*sin(.86*t))
  drawTug(p,x,99+wave*3.5,.87,{angle:.04*sin(t*2.7),puff:.5+.1*wave})
  if(!s.still){
    p.fade(ease(steam,0,.34)-ease(steam,1.39,.65),()=>{
      p.group(x+29+18*steam,16-20*steam,.15*steam,.54+.32*steam,()=>{
        p.shape('M0 0 Q-8 -1 -4 -6 Q-2 -12 4 -11 C9 -19 20 -17 24 -13 C32 -9 27 -3 21 -3 Q18 4 9 2 Q4 6 0 0Z',C.white,2.46)
      })
    })
  }
}

// The same boat the visitor watched being built on the home page.
export function sail(p,t,s,x,y,k,breeze=0){
  p.group(x,y,.027*sin(2.8*t),k,()=>skiff(p,t,1,{still:s.still,breeze}))
}

export function report(p,t,s,read,breeze,received){
  const {C,shape,line,group,write,layer}=p
  if(read<=0)return closed(p)
  const crease=Math.cos(PI*p.ease(read,0,.4))
  const pull=p.ease(read,.21,.76)
  if(crease>-.999){
    pocket(p,false)
    if(crease<-.01)hinge(p,-crease,()=>pocket(p,true))
  }else layer('desk.pocket',()=>pocket(p,true),[-119,-149,241,207])
  // A sketch from the boat owner. The measurement is the piece of
  // information the intake guide still needs.
  group(0,153*(1-pull),.04*(1-pull),1,()=>{
    p.clip([-105,-244,104,-244,104,-(1-pull)*153,-105,-(1-pull)*153],()=>{
      layer('desk.report',()=>{
        shape('M-93 17 L-92 -206 Q-2 -210 53 -207 L94 -170 91 5Z',C.white,3.8,1,.28)
        shade(p,'M53 -207 L92 -171 51 -169Z',C.stone,3.05,4.2)
        line('M15 -179 L25 -179 M14 -27 L31 -28 M54 -29 L68 -29',2.4)
        line('M41 -169 L40 -125 M40 -80 L40 -31 M33 -162 L41 -175 49 -163 M33 -43 L40 -29 48 -43',3.24)
      },[-99,-214,201,240],1.58)
      group(-21,-37,0,.446,()=>water(p,t,0,20))
      sail(p,t,s,-21+1.9*sin(t*1.76),-31+1.2*sin(2*t),.662,breeze)
      group(41,-104,.06*sin(t*2.1),1+.08*sin(t*3.13)+.18*breeze,()=>{
        p.fade(1-p.ease(received,0,.32),()=>{
          write('?',-10,15,34,1,C.red)
          write('?',-9.23,14.61,34,1,C.red)
        })
        const answer=p.ease(received,.24,.76)
        write('6m',-24,12,26,answer,C.red)
        write('6m',-23.4,11.76,26,answer,C.red)
      })
    })
  })
  layer('desk.flap',()=>flap(p,true),[-121,-67,244,146],1.36)
  if(crease>.01)hinge(p,crease,()=>lid(p))
}
function hinge(p,k,paint){
  p.group(0,-61,0,1,()=>{
    p.ctx.scale(1,k)
    p.ctx.translate(0,61)
    paint()
  })
}

// An issue on a red thread and a new sheet. The lens inspects the clash
// at the top of the mast. It stays registered as the paper rocks.
function glass(p,t,u,x,y,art){
  const {C,line,shape,oval}=p
  if(u<.055)return
  const k=u+.11*sin(PI*u)
  p.group(x,y,1.53+.19*(1-u)+.06*sin(t*1.9),k,()=>{
    p.layer('desk.handle',()=>{
      shade(p,'M45 77 L71 55 131 103 110 126Z','#b4c6cf',4.45,4.4)
      shape('M80 107 Q91 93 111 78 L194 144 Q213 162 178 183 Q171 187 161 181Z','#da8952',5.14)
      line('M95 103 Q102 97 108 93 L170 142',3,'#ffdcac')
      shade(p,'M82 108 L98 118 124 90 113 79Z',C.stone,3.81,4.58)
    },[37,47,175,148])
  })
  const r=93*k
  oval(x,y,r+11*k,r+11*k,'#666058',5*k)
  oval(x,y,r,r,'#fffdf7',4*k)
  const lens=new Path2D()
  lens.arc(x,y,r*.99,0,PI*2)
  p.clip(lens,()=>{
    p.group(x,y,0,1+.63*u,()=>{
      p.ctx.translate(-x,-y)
      art()
    })
    p.shape([x-r,y-r,x+r,y-r,x+r,y+r,x-r,y+r],'#8ad6ff1b',0,1,0)
  })
  p.group(x,y,0,k,()=>{
    line('M-66 -34 Q-57 -56 -28 -69 M-18 -75 L-8 -75',10,'#ffffffcd')
    line('M-90 -42 Q-75 -83 -33 -94 M93 15 L87 39',2.6,C.white)
  })
}

function pier(p,t,lift,plan,lookup){
  const {C,line,shape,group}=p
  const top=30-116*lift
  group(0,top,0,1,()=>{
    p.layer('desk.span',()=>{
      // Red, still doing the job it fell into on the front page.
      shape('M-189 -34 L-170 -44 177 -41 197 -31 190 6 36 8 33 48 -33 46 -34 9 -186 7Z',C.red,4.42)
      shade(p,'M-188 -34 L-170 -44 177 -41 196 -32Z',C.coral,3.67)
      line('M-178 -22 L-69 -22 M66 -22 L163 -24',2.51,'#ffb08c')
    },[-196,-51,404,106])
    p.eyes(0,-11,11.8,lookup,.85,p.ease(t%5.77,3.9,.05)-p.ease(t%5.77,4,.09),.55*plan)
  })
  for(const sign of [-1,1]){
    group(sign*169,0,0,1,()=>{
      shade(p,'M-37 113 L-31 '+(top+9)+' 36 '+(top+6)+' 41 114Z',C.stone,3.78,5.25,-.91,'#5b402e75')
      line([-34,72,37,71],2.65)
      if(lift>.6)line('M-34 25 L35 26 M-31 -23 L36 -23 M-11 71 L-10 111 M-1 26 L-3 72 M12 -22 L13 25',2.48,C.ink,p.ease(lift,.61,.26))
      if(plan>0&&sign<0){
        const y=-15+sin(t*3)*6
        group(-sign*74,y,0,plan,()=>{
          line('M0 26 L1 -33 M-12 -17 L1 -34 13 -17',5.4)
        })
      }
    })
  }
}

// A mast really does intersect the lower span. The raised drawing keeps
// the very same mast and waterline so the visitor can test it by eye.
export function crossing(p,t,s,progress,inspect,flew){
  const {ease,line}=p
  const trial=1-ease(progress,.62,.37)
  const lift=ease(progress,.18,.66)
  const done=ease(progress,1,.89)
  const plan=lift*(1-done)
  // The reviewer sees the vane pass the low point just as the pencil
  // comes up. Keep that beat local to the check, however late we arrive.
  const passage=done*(s.still?0:63*sin(((s.reviewAge??s.age)-2.08)*.81))
  const scan=inspect*(s.still?0:sin(t*1.84)*9)
  const art=()=>{
    water(p,t,0,102,1.04)
    const x=-43-12*lift+passage+done*52
    pier(p,t,lift,plan,x/84)
    sail(p,t,s,x,104+2.7*sin(t*2.4),.494,flew)
    const now=lift<.5?'5m':'7m'
    p.group(90,74-49*lift,0,1-done,()=>{
      const k=17+44*lift
      const mark=1-.96*sin(PI*lift)
      p.write(now,-29,12,32,mark)
      p.write(now,-28.3,12.36,32,mark)
      line([-7,-9-k,7,-9-k],3.7)
      line([-7,8+k,7,8+k],3.7)
      if(k>22){
        line([0,-19,0,-9-k],3.65)
        line([0,24,0,8+k],3.65)
      }
    })
    if(trial>0)p.group(-47,-22,-.07,trial,()=>{
      line('M-22 6 L-36 8 M-20 -6 L-33 -16 M-12 -14 L-14 -27 M-2 -18 L8 -32 M8 -13 L23 -18',4)
    })
  }
  p.group(0,-16+57*lift,0,1.005-.16*lift,()=>{
    art()
    const magnify=trial*inspect
    if(magnify>0)glass(p,t,magnify,-43+scan,1+6*sin(1.47*t),art)
  })
}

// A clean copy for the next crossing. The top and bottom routes line
// up with the same two boxes we saw on the original checklist.
export function nextReview(p,t,s){
  const {C,shape,group,line}=p
  deskPaper(p,'review.md')
  p.layer('desk.routes',()=>{
    shape('M-211 -62 L-156 -63 -154 -11 -210 -9Z',C.white,4.5)
    shape('M-210 56 L-158 55 -156 109 -210 111Z',C.white,4.5)
    for(const x of [-91,171]){
      group(x,0,0,1,()=>{
        shade(p,'M-23 4 L21 6 24 126 -26 125Z',C.stone,3.58,5.2)
        line('M-23 45 L21 43 M-24 86 L22 86 M2 47 L1 85',2.94)
      })
    }
    shape('M-124 -11 Q109 -10 207 -15 L205 11 -122 13Z',C.red,4.1)
    line('M-113 -5 L8 -5 M115 -7 L193 -9',2.6,'#ffe7c0')
    line('M0 -43 L17 -43 M37 -43 L57 -43 M78 -43 L97 -44 M120 -44 L144 -44 M134 -59 L153 -45 133 -30',4.2)
  },[-224,-74,444,212],1.28)
  group(-62,-13,0,.78,()=>pilgrim(p,0,0,t))
  water(p,t,39,119,.804)
  sail(p,t,s,12+16*sin(t*.74),123+1.6*sin(t*2.7),.39)
  const bow=3.54*sin(t*2.62)
  group(97,66,0,1,()=>{
    line([0,-41-bow,0,39],5.83,C.red)
    line([-12,-26-bow,0,-43-bow,11,-28-bow],5.57,C.red)
    line('M-12 24 L0 41 13 24',5.51,C.red)
  })
}
