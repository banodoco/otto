import { awning, crate, foot, grove, lawn, mirror, nib, pennant, pier, plank, sides, solar, tree } from './world-pen.js'
import { agent, blink, exchange } from './world-people.js'
import { seed, reach, hinge } from '../turns/port-growth.js'

import { branches, run } from '../turns/port-post.js'
import { beat, cheer, gaze, knock, lesson, stay } from './world-life.js'
import { air, gust } from './world-weather.js'

const { PI, sin, cos, abs }=Math

function tower(p) {
  const {C,shape,box,line,hatch,oval}=p
  // The head office can see both assembly sheds from its lookout.
  foot(p,499,184,80,11)
  const base='M393 66 L607 66 607 107 532 107 532 182 464 182 464 107 393 107 Z'
  shape('M607 66 L616 52 616 98 607 107Z','#c14123',1.8)
  hatch('M607 66 L616 52 616 98 607 107Z',2.21,-.74,.94)
  shape('M532 106 L546 104 546 173 532 182Z','#cc301d',1.8)
  hatch('M532 106 L546 104 546 173 532 182Z',2.1,-.77,1.02)
  shape(base,C.red,2.25)
  shape('M393 66 L408 51 616 51 607 66Z',C.cream,1.8)
  line([395,68,604,68],1.22,C.coral)
  line([397,105,466,105,466,179],1.11,'#912512')
  for(let i=0;i<8;i++){
    const x=409+i*17+(i>3?55:0)
    box(x,81,8,11,C.gold,1.12)
    line([x+2,83,x+2,86],1.18,C.white)
  }
  for(let i=0;i<3;i++)for(let j=0;j<3;j++){
    const x=474+i*20,y=113+j*20
    box(x,y,9,12,C.gold,1.15)
    line([x+2,y+2,x+2,y+5],1.11,C.white)
    if(i===2 && j===1)line([x,y+6,x+9,y+6],.84)
  }
  line([409,45,612,45],1.33)
  line([409,50,612,50],1.05)
  for(let i=0;i<10;i++){
    const x=410+i*22.2
    box(x-1.11,43,2.61,12,C.cream,1.1)
    oval(x,42,1.91,1.83,C.cream,1.22)
  }
  foot(p,565,59,12)
  oval(565,57,9,3,C.stone,1.4)
  box(562,40,6,16,'#c5986c',1.52)
  line([559,54,565,45,571,54],1.73)
}

function scope(p,t) {
  p.group(565,40,-.41+.36*sin(t*.71),1,()=>{
    const {C,line,oval,hatch}=p
    const base=[-15,-4,12,-10,12,10,-15,4]
    plank(p,base,C.cream)
    hatch([-15,1,13,-1,12,9,-15,4],2,-.68,.74)
    oval(12,0,4.7,10.22,C.stone,1.35)
    oval(13,0,2.67,7.18,C.sky,1.05)
    line([13,-4,14,-1],1.34,C.cream)
    oval(-15,0,2.66,4.48,C.stone,1.27)
    line([-16,-3,-16,3],.93)
  })
}

function crane(p,dir) {
  const {C,line,shape,box,oval}=p
  // Trussed booms carry the day's raw materials over the workshops.
  p.group(0,0,0,1,()=>{
    mirror(p,dir)
    foot(p,0,0,20)
    box(-11,-9,24,10,C.gold,1.63)
    for(let i=0;i<6;i++) {
      const y=-9-i*11
      line([-7,y,6,y-11],2.65)
      line([-7,y,6,y-11],.88,C.gold)
      line([-7,y-11,6,y],1.19)
    }
    for(const a of [-8,6])box(a,-77,3.8,69,C.gold,1.34)
    line([-9,-74,1,-93,64,-73],1.66)
    line([0,-78,2,-91,64,-73],1.32)
    shape('M-16 -84 L63 -76 66 -68 -16 -74Z',C.gold,1.58)
    for(let i=0;i<6;i++){
      const x=9+i*9,y=-80+i*.83
      line([x,y,x+4,y+6,x+8,y+1],1.24)
    }
    box(-11,-82,20,16,C.gold,1.67)
    oval(-1,-74,4,4,C.cream,1.29)
    p.dot(-1,-74,1.82)
    box(46,-70,11,6,C.gold,1.27)
    line([-16,-84,63,-76],.55,C.cream)
    line([-7,-7,8,-7],1,C.sun)
  })
}

function load(p,t,x,y,dir) {
  p.group(x,y,0,1,()=>{
    mirror(p,dir)
    const {C,line,oval}=p
    const l=dir>0?sin(t*.72):sin(t*1.12+1.6)
    const u=51+sin(t*.74)*2.12,v=-51+7*l
    line([50,-65,u-1,v],1.21)
    line([53,-65,u+1,v],1.21)
    oval(u,v,2.72,2.75,C.gold,1.33)
    const h=v+11
    line([u-12,h+3,u,v+2,u+12,h+2],1.39)
    if(dir>0)crate(p,u,h+15,17)
    else pipes(p,u,h+7,.76)
  })
}

function pipes(p,x,y,k=1) {
  p.group(x,y,0,k,()=>{
    const {C,box,line,oval}=p
    for(const [a,b] of [[-13,1],[-8,-5],[-16,-9]]) {
      box(a,b-6,32,7,C.stone,1.34)
      line([a+3,b-4,a+24,b-4],1.27,C.white)
      oval(a,b-2,3.4,4.1,C.paper,1.13)
      oval(a,b-2,1.83,2.55,C.ink,1)
    }
  })
}

function shed(p,x,y,dir) {
  const {C,shape,line,hatch,oval}=p
  p.group(x,y,0,1,()=>{
    mirror(p,dir)
    // An open front, with a second inked edge just in shadow.
    shape('M-59 0 L-59 -38 Q-59 -52 -43 -55 L63 -55 63 -7 52 0 Q11 -8 -59 0Z','#f0c797',1.69)
    hatch('M-58 -15 L-58 -49 48 -46 41 -36 Q-15 -47 -58 -15Z',2.35,-.67,.88)
    shape('M-59 -39 L-45 -63 Q-39 -68 -24 -68 L57 -68 70 -58 70 -9 56 1 56 -36Z',C.cream,1.47)
    hatch('M56 -38 L70 -57 70 -10 56 0Z',2.35,-.84,.77)
    line([56,-38,70,-58],1.29)
    shape('M-59 0 L-59 -37 Q-59 -51 -43 -51 L40 -51 Q56 -51 56 -37 L56 0 49 0 49 -34 Q49 -44 38 -44 L-42 -44 Q-52 -44 -52 -33 L-52 0Z',C.cream,1.64)
    if(dir>0){
      line([-49,-38,46,-38],4.64,C.ink)
      line([-49,-38,46,-38],3.16,C.red)
      for(let i=0;i<9;i++)line([-45+11*i,-37,-43+11*i,-39],1.76,C.sun)
      for(const a of [-24,21]) {
        line([a,-36,a,-30],1.22)
        oval(a,-29,5,1.65,C.sun,1.03)
      }
    }else{
      // Behind the roller door the two wheel tracks vanish into shade.
      shape('M-51 -5 L-51 -33 Q-51 -43 -41 -43 L38 -43 Q48 -43 48 -34 L48 -2 29 -12 -36 -12Z','#b37d55',1.17)
      hatch('M-50 -26 L-50 -37 -43 -42 36 -42 47 -36 47 -20 Q6 -36 -50 -26Z',2.45,-.66,.86)
      for(const x of [15,30])line([x,-11,x-21,0],1.19,'#9b6946')
      oval(47,-45,4,4,C.gold,1.34)
      p.dot(47,-45,1.56)
    }
    solar(p,-10,-52,.98)
    p.box(34,-74,6,19,'#b3a091',1.3)
    line([38,-72,38,-58],1,C.cream)
    oval(37,-75,4,1.66,C.stone,1.08)
  })
}

// Only the leading bar is painted. The slats above run up behind the arch.
function shutter(p,lift) {
  const {C,box,line}=p
  p.clip('M578 189 L578 154 Q578 144 589 144 L669 144 Q679 144 679 155 L679 189Z',()=>{
    p.group(578,186-38.5*lift,0,1,()=>p.layer('world:shop:shutter',()=>{
      box(-1,-45,103,42,C.stone,1.47)
      for(let y=-36;y<-6;y+=7){
        line([1,y,100,y],1.04,'#996842')
        line([1,y+1,100,y+1],1.32,C.cream)
      }
      box(-1,-6,103,6,C.gold,1.52)
      for(let i=0;i<9;i++)line([1+i*12,-1,5+i*12,-5],3.35)
      box(44,-10,13,3.8,C.cream,1.45)
    },[-3,-47,107,50],2.16))
  })
}

// A new funnel, complete with its yellow boiler flange. Kept upright
// on a low truck, it cannot duck under the door.
function trolley(p,t,x,y,k,travel,push,look,tip=0,salute=0) {
  p.group(x,y,0,k,()=>{
    const {C,box,line,oval,shape}=p
    agent(p,t,32,0,26,'blue',-1,{role:'offer',hat:true,hatLift:.42*salute,wave:salute,step:travel*.29+5*(1-k),
      lean:.11*push-.16*tip,up:-look,motion:push})
    p.layer('world:shop:truck',()=>{
      foot(p,0,-1,18,3)
      line([12,-6,16,-14,21,-14],2.58)
      box(-16,-11,32,5,C.blue,1.72)
      line([-14,-10,12,-10],1.04,C.sky)
      for(const a of sides)oval(a*10,-4,4.2,4.2,C.ink,1)
    },[-20,-18,45,22],2.16)
    const angle=-travel/4
    for(const a of sides){
      p.dot(a*10,-4,2.38,C.stone)
      nib(p,[a*10,-4,a*10+2*cos(angle),-4+2*sin(angle)],1.27)
    }
    p.group(0,-11,-.086*tip,1,()=>p.layer('world:shop:funnel',()=>{
      shape('M-12 0 L-12 -7 Q0 -10 12 -7 L12 0 Q0 2 -12 0Z',C.gold,1.61)
      oval(0,-7,12.12,2.05,C.sun,1.31)
      for(const x of [-9,-3,3,9])p.dot(x,-2.36,.98)
      shape('M-7 -7 L-7 -32 7 -32 7 -7 Q0 -4 -7 -7Z',C.ink,1.5)
      for(const y of [-27,-16])shape('M-6.8 '+y+' q6 2 13.6 0 l0 5 q-7 2 -13.6 0Z',C.white,0)
      oval(0,-32,7.61,2.32,C.stone,1.55)
      line([-5,-29,-5,-9],.92,'#fff8df75')
    },[-15,-37,30,41],2.38))
  })
}

function loadingBay(p,s,q,staff,right,{t,k,chosen}){
  const {ease,group,line,C}=p
  const enter=chosen?ease(t,3.13,.97):ease(t,2.78,.74)
  const shut=chosen?ease(t,4.39,.67):ease(t,3.54,.37)
  const lift=k*(ease(t,2.07,.55)+.032*beat(t,2.5,.26))*(1-shut)
  const glance=k*stay(t,1.22,3.05,.17,.41)
  // Once beyond the sill, the load stays inside as the shutter drops.
  // Another driver brings a truck from the crane as the camera draws back.
  if(enter===1&&lift>.04){
    seed(p,612,181,right,()=>trolley(p,s.t,612,181,.66,85,0,.17,0,k*beat(t,4.06,.39)))
  }
  building(p,q,'shop',()=>shutter(p,lift))
  seed(p,697,191,right,()=>{
    if(enter===1){
      const next=1-k*(1-(chosen?ease(t,4.66,.94):ease(t,3.55,.37)))
      if(next)p.fade(ease(next,0,.37),()=>trolley(p,s.t,697+30*(1-next),
        191-11*(1-next),.78+.22*next,30*(next-1),sin(PI*next),.17))
      return
    }
    const approach=k*ease(t,1.22,.55)
    const brake=k*(beat(t,1.65,.3)-.37*beat(t,1.94,.26))
    const walk=sin(PI*approach)+k*sin(PI*enter)
    const travel=54*approach+31*k*enter
    trolley(p,s.t,697-travel,191+8*approach-18*k*enter,1-.34*k*enter,
      travel,walk,.17+.83*glance,brake)
  })
  seed(p,562,195,staff,()=>{
    // Gold has to jump for the ring. Their weight draws the cord down.
    const grasp=k*stay(t,1.8,2.59,.23,.18)
    const jump=k*stay(t,1.8,2.1,.24,.42)
    const pull=k*stay(t,2.1,2.73,.42,.3)
    const ring=161+16*pull
    line([580,143,580,ring-3],1.83)
    p.oval(580,ring,4.12,3.62,C.gold,1.67)
    agent(p,s.t,562,195,27,'gold',1,{role:'offer',reach:2.22*grasp-1,
      lean:.027*grasp-.039*pull,jump:15.5*jump-1.6*beat(t,1.67,.24)*k,
      up:-.17-.78*glance,look:1-.63*grasp,wave:cheer(s,'works',.31)})
  })
  const mark=k*stay(t,1.51,chosen?3.07:2.79,.21,.33)
  if(mark)p.fade(mark,()=>group(609,187,0,1,()=>{
    const arrow='M0 -1 L0 -38 M-6 -30 L0 -38 6 -30 M-6 -9 L0 -1 6 -9'
    const draw=ease(t,1.52,.38)
    line(arrow,5.64,C.white,draw)
    line(arrow,3.06,'#ee391f',draw)
  }))
}

function digger(p,t,x,y) {
  const {C,shape,line,box,oval}=p
  p.group(x,y,0,.91,()=>{
    const lift=sin(t*.88)*.29
    foot(p,-13,0,28)
    oval(-19,-5,18,6,'#4e433d',1.32)
    for(const a of [-30,-19,-8])oval(a,-5,3.4,3.47,C.stone,1.1)
    box(-35,-15,30,7,C.gold,1.33)
    box(-31,-28,16,13,C.gold,1.54)
    box(-27,-26,11,8,C.sky,1.18)
    p.dot(-20,-21,1.56)
    p.dot(-24,-21,1.33)
    p.group(-9,-12,lift,1,()=>{
      shape('M-2 0 Q0 -11 11 -23 L20 -23 20 -17 13 -17 3 2Z',C.gold,1.51)
      line([3,-4,14,-20],.74)
      p.group(18,-20,-lift*.8,1,()=>{
        shape('M-1 -3 L14 18 10 20 -4 0Z',C.gold,1.38)
        oval(0,0,2.73,2.72,C.sun,1.06)
        p.group(10,18,.38*sin(t*.88+.32),1,()=>{
          shape('M-1 0 L7 -2 8 6 Q4 10 -8 6Z',C.gold,1.52)
          line([-5,5,5,6],1.08)
        })
      })
      p.dot(0,0,2.3)
    })
  })
}

const base={
  tower:[499,184,.52,.48,1,71,150],
  left:[265,159,.45,.36,1,24,94],
  right:[733,157,.56,.37,-1,24,94],
  mill:[371,188,.14,.45,-1,91,67],
  shop:[627,188,.21,.46,1,91,67],
}
export function building(p,q,id,draw,face=false) {
  const [x,y,start,duration,side,w,h]=base[id]
  hinge(p,x,y,p.ease(q,start,duration),w,h,draw,side,face)
}

// Start folded behind the red span with the full row of trees tucked
// out of sight. The steps follow the same edge as the bank rises.
function terrace(p,q,draw){
  if(q>=1)return draw()
  p.group(500,211+352*(1-q)**2,0,1,()=>{
    p.ctx.scale(.77+.23*q,1+.21*sin(PI*q)-.34*(1-q)**4)
    p.ctx.translate(-500,-211)
    draw()
  })
}

export function works(p,q=1,ground=1) {
  if(!ground)return
  terrace(p,ground,()=>p.layer('world:works',()=>{
    pier(p,[202,159,230,173,225,182,258,197,274,193,300,211,328,206,348,218,376,216,410,222,442,207,496,217,538,206,556,217,603,222,634,214,660,219,688,200,718,205,743,191,771,190,782,171,797,166],
      [779,133,721,107,667,97,633,76,595,81,558,74,501,82,431,67,349,92,286,95,249,119,222,126],17)
    grove(p,[[285,124,80],[367,113,60],[400,132,46],[642,130,54],[681,113,75],[705,142,38,'poplar'],[221,158,49,'poplar'],[241,180,-14],[768,158,55],[739,187,-15],[255,128,39]])
  },[185,22,621,234],1.19))
  building(p,q,'tower',()=>p.layer('world:tower',()=>{
    tower(p)
    grove(p,[[445,158,44],[559,158,42,'poplar'],[412,141,-16],[592,142,-16]])
  },[381,24,244,184],1.19),true)
  for(const [x,y,dir,id] of [[265,159,1,'left'],[733,157,-1,'right']]){
    building(p,q,id,()=>p.group(x,y,0,1,()=>{
      mirror(p,dir)
      p.layer('world:crane',()=>crane(p,1),[-29,-101,106,120],1.19)
    }),true)
  }
  building(p,q,'mill',()=>p.layer('world:mill',()=>shed(p,371,188,1),[304,97,145,98],1.19),true)
  building(p,q,'shop',()=>p.layer('world:shop',()=>shed(p,627,188,-1),[544,97,158,101],1.19),true)
  terrace(p,ground,()=>p.layer('world:steps',()=>{
    grove(p,[[314,209,-14],[435,196,-18],[752,175,-10]])
    for(const side of sides) {
      p.group(500,180,0,1,()=>{
        mirror(p,side)
        plank(p,[3,0,39,0,58,27,3,28],p.C.cream)
        for(let i=0;i<5;i++){
          const y=i*5.2
          p.line([3,y+4,39+i*3.47,y+4],.94)
          p.line([3,y+3,39+i*3.47,y+3],1.21,'#ba775671')
        }
        p.shape('M36 -3 L44 -5 Q64 8 65 30 L57 32 Q55 13 36 -3Z',p.C.stone,1.31)
      })
    }
  },[293,153,487,75],1.19))
}

export function shifts(p,s,q=1){
  if(!q)return
  const {t}=s
  const job=lesson(s,'works')
  building(p,q,'left',()=>load(p,t,265,159,1))
  building(p,q,'right',()=>load(p,t,733,157,-1))
  building(p,q,'tower',()=>{
    pennant(p,air(s),600,56,32)
    scope(p,t)
    const tap=knock(s,'tower')
    const signal=cheer(s,'works',.24)
    agent(p,t,433+6*sin(t),59,20,'gold',1,{step:t*4,motion:.52,role:'wave',jump:signal*10})
    const [dx,dy]=gaze(s,500,83,sin(t*.83),s.hot==='works'?-1:.49,216)
    const watch=job.k*stay(job.t,1.29,4.05,.27,.39)
    p.eyes(500,83,7.42,p.mix(dx,.87,watch),p.mix(p.mix(dy,.62,watch),1,signal),Math.max(blink(t+3.1),beat(tap,0,.24)*s.live),
      stay(tap,.14,.68)*s.live*.75,-.013)
  })
  building(p,q,'mill',()=>digger(p,t,366,184))
  // Both sheds have unfolded by now. A delivery stokes the workshop.
  p.fade(p.ease(q,.81,.19),()=>vents(p,air(s),job.k*beat(job.t,3.09,1.76)))
  const staff=p.ease(q,.51,.31)
  const left=p.ease(q,.47,.37),right=p.ease(q,.53,.42)
  if(left===1)agent(p,t,270+sin(t*.69)*12,188,22,'red',1,{motion:.67,step:t*5.41,role:'carry'})
  else if(left)run(p,t,p.mix(363,270+sin(t*.69)*12,left),188,22*p.ease(left,0,.14),'red',-1,left,{role:'carry',steps:5})
  loadingBay(p,s,q,staff,right,job)
  seed(p,407,195,staff,()=>agent(p,t,407,195,22,'white',-1,{role:'read'}))
  seed(p,372,212,staff,()=>exchange(p,t,372,212,21,.11,{live:s.live,left:'red',right:'gold',mailInHand:false,jump:cheer(s,'works',.13)}))
}

function viaduct(p,x,y,k) {
  const {C,shape,hatch,line}=p
  p.group(x,y,0,k,()=>{
    const wall='M-81 16 C-62 -54 54 -63 82 16 L77 33 65 37 Q65 -2 48 -6 Q25 -6 21 29 L5 32 Q4 -7 -19 -7 Q-39 -8 -40 32 L-57 35 Q-58 6 -78 32Z'
    const vault='M-68 25 Q-56 4 -46 29 L-40 32 Q-39 -6 -15 -3 Q-4 -1 -4 23 L5 32 Q12 -24 43 -5 Q53 0 56 26 L65 37 Q65 -8 34 -15 Q-25 -37 -68 6Z'
    shape(vault,'#c7a687',1.33)
    hatch(vault,2.52,1.33,.89)
    shape(wall,C.stone,1.59)
    hatch(wall,2.6,-1.47,.65,'#8e462287')
    shape('M-87 11 C-49 -52 47 -53 84 7 L79 18 Q2 -60 -77 23Z',C.cream,1.6)
    line('M-81 14 C-41 -41 43 -40 80 10',1.11)
    for(let i=-5;i<=5;i++){
      const x=12*i,y=-34+1.05*i*i
      line([x,y,x-5,y+7],.73,'#c97f4f91')
    }
    line('M-77 24 Q-4 -57 79 19',1.35)
  })
}

function plaza(p) {
  pier(p,[364,274,388,288,385,296,420,310,439,304,475,321,508,318,525,323,552,310,570,313,602,296,599,286,632,277],
    [617,247,591,245,575,227,562,220,543,204,465,202,427,217,414,237,392,239],16)
  const {C,oval,line}=p
  // A low circular stone bench wraps the roots.
  oval(500,242,48,18,C.stone,1.45)
  for(let i=0;i<11;i++){
    const a=PI*i/10,x=500+45*cos(a), y=239+19*sin(a)
    line([x,y,x,y-6],.81,'#764c35')
  }
  oval(500,234,48,18,C.cream,1.42)
  oval(500,234,32,12,C.cream,1.2)
  tree(p,436,242,45,false,'poplar')
  tree(p,565,242,42)
  grove(p,[[446,245,-18],[434,251,-14],[411,270,-16],[577,255,-18],[558,250,-13],[589,271,-12]])
  awning(p,469,292,.81)
  for(const a of [-1,1]) {
    const x=500+44*a
    line([x,304,x-8*a,314],1)
  }
}

export function roads(p,d) {
  const step=d?d.north:1
  for(const dir of sides){
    const q=d?(dir<0?d.west:d.east):1
    const upper=[500+dir*(152+36*(1-step)),256+106*(1-step),.99,step,d&&dir<0?d.slope:0]
    const lower=[500+dir*132,378,1,q,0]
    for(const [x,y,k,a,slope] of [upper,lower]) {
      reach(p,x+dir*81,y,a,()=>p.group(x,y,0,k,()=>{
        if(slope)p.ctx.transform(1,-slope,0,1,0,81*slope)
        p.layer('world:viaduct',()=>viaduct(p,0,0,1),[-95,-50,190,96],1.36)
      }),true)
    }
  }
  reach(p,500,483,d?d.street:1,()=>p.layer('world:roads',()=>{
    pier(p,[369,475,415,497,470,488,539,497,625,468],
      [605,422,578,412,580,382,540,374,552,348,525,341,527,307,486,299,470,319,475,348,448,364,458,378,424,392,425,416,390,430],21)
    plank(p,[467,363,462,324,533,318,548,349,530,360],p.C.cream)
    p.line([467,363,462,324],1.27)
    lawn(p,553,392,17)
    for(let i=0;i<8;i++){
      const y=315+5.25*i
      p.line([470-i*.88,y,524+i*.63,y-1],1.2,'#693c1fc4')
      p.line([470-i*.88,y+1.22,524+i*.63,y+.11],1.13,p.C.stone)
    }
    grove(p,[[397,451,56],[429,453,-15],[620,444,-18]])
  },[356,289,283,242],1.36))
  reach(p,500,313,d?d.square:1,()=>p.layer('world:square',()=>plaza(p),[352,177,294,173],1.36))
}

export function post(p,s,d){
  const {t}=s
  branches(p,s,d)
  seed(p,500,295,d?p.ease(d.square,.51,.49):1,()=>{
    agent(p,t,490,297,25,'gold',-1,{role:'mug'})
    agent(p,t,529+14*sin(.97*t),302,26,'blue',1,{step:t*5.34,motion:abs(cos(t)),role:'read'})
  })
  seed(p,500,390,d?p.ease(d.t,2.25,.25):1,()=>freight(p,t))
}

// A pallet arrives at the landing, a cycle of the lift goes down and
// back up, and the next crate is collected from the assembly line.
function freight(p,t){
  const cycle=(t+9)%16
  const outbound=p.ease(cycle,.85,5.9)
  const returning=p.ease(cycle,9.12,5.4)
  const u=outbound-returning
  const lift=1-p.ease(cycle,6.47,1.08)+p.ease(cycle,8.11,.94)
  const x=526-45*u,y=365+27*u
  const {C,oval,line,box}=p
  crate(p,526,345,17)
  p.group(x,y,-.021+.019*sin(t*4.89),.81,()=>{
    foot(p,0,-1,24)
    box(-12,-19,32,12,C.gold,1.42)
    box(6,-26,13,9,C.gold,1.21)
    box(6,-24,14,2,'#b8731f',.94)
    box(-12,-34,19,16,C.cream,1.2)
    box(-8,-30,10,11,C.blue,1)
    p.eyes(-4,-26,1.86,-1,.12)
    box(-13,-36,23,4,C.gold,1.41)
    box(-17,-34,4,29,C.stone,1.19)
    line([-16,-3-10*lift,-31,-3-10*lift],2.65)
    crate(p,-26,-4-10*lift,14)
    for(const dir of sides){
      const x=3+dir*11
      oval(x,-6,5.84,5.84,C.ink,1)
      oval(x,-6,3.54,3.54,C.stone,.82)
      line([x,-6,x+2*cos(11*u),-6+2*sin(11*u)],1.27)
    }
  })
}

// Steam leaves each lip nearly upright. The next curl opens up, catches
// the crosswind and breaks into scallops against the painted tower.
const wisps=[
  'M-6 3 Q-10 0 -6 -3 Q-6 -7 -1 -6 C3 -12 9 -7 8 -3 Q12 1 7 3 Q6 7 1 6 Q-5 8 -6 3Z',
  'M-7 2 Q-9 -3 -5 -4 Q-4 -9 1 -7 Q7 -9 7 -4 C13 -4 10 5 6 4 Q3 9 -1 6 Q-6 7 -7 2Z',
]
function vents(p,t,fire){
  for(const x of [408,590]){
    const shop=x===590
    const wind=gust(t,x)
    const heat=shop?fire:0
    const pulse=t*(shop?.431:.383)+(shop?.19:.05)
    const curl=1.65*sin(t*4.06+x)
    p.group(x,112,-.21*wind+.1*curl,.83+.14*sin(pulse*6*PI)+.14*heat,()=>{
      nib(p,'M-2 0 Q-3 -4 -1 -5 C-5 -12 7 -14 5 -8 Q6 -5 3 -4 Q1 -3 2 0',1.14,'#5e3d31',p.C.white)
    })
    for(let i=0;i<3;i++){
      const f=(pulse+i/3)%1
      const u=x+2.6*f+(16+21*wind)*f*f+sin(t*3.81+x-7*f)*2.11
      const v=109-33*f-4*heat*f
      const k=(.38+.94*f+.12*heat)*(1+.08*cos(9*f+x))
      const opacity=.94*p.ease(f,0,.12)*(1-p.ease(f,.4,.58))
      p.fade(opacity,()=>p.group(u,v,.52*sin(5*f+x),k,()=>{
        p.shape(wisps[i%2],p.C.white,1.18,1,0,'#49362d')
        nib(p,'M-4 2 Q-2 5 2 3 M2 -4 Q4 -5 6 -3',1.09,'#db9472b6')
      }))
    }
  }
}
