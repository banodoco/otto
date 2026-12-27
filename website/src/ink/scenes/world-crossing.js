import { anchorage, afloat, aboard } from './sailing.js'
import {seed} from '../turns/port-growth.js'
import { awning, bollard, canopy, crate, foot, grove, lawn, mirror, nib, pier, plank, sides } from './world-pen.js'
import { agent, blink, chick, exchange, traveler, mail, rays } from './world-people.js'
import { glove } from './org-actors.js'
import { tug, wake } from './world-water.js'
import { ease } from '../paths.js'
import { beat, gaze, knock, pace as walkRate, round, stay } from './world-life.js'

const { PI, sin, cos, abs, max }=Math

// The last eight stones on each side never move. Each end of a new
// course hinges off the preceding one as the road runs out towards it.
export const landings=[
  {
    edge:[218,557,239,574,222,591,240,600,216,622,222,640,212,651,231,675,232,691,262,711,283,705,311,714,353,699,368,682,386,688,401,656,415,654,422,607],
    rim:[403,570,410,486,373,462,337,468,309,491,277,505,237,506,245,518,220,524,230,539,224,548,218,557],
    course:[61,565,100,579,92,592,149,611,136,626,180,644,163,658,210,673,205,690,262,711,283,705,311,714,353,699,368,682,386,688,401,656,415,654,422,607],
    far:[403,570,410,486,373,462,337,468,309,491,277,505,202,509,149,525,118,520,87,535,92,549,64,553],
  },{
    edge:[577,606,602,658,621,653,640,686,663,678,675,695,729,673,722,659,753,632,744,615,765,593,746,577,756,557,748,552,735,544,722,536],
    rim:[722,536,738,520,711,490,701,480,648,462,604,478],
    course:[577,606,602,658,621,653,640,686,663,678,675,695,729,673,722,659,778,639,773,622,834,600,826,581,886,560,882,544,926,531,930,509],
    far:[915,488,851,462,788,460,746,451,648,462,604,478],
  },
]
export function stoneEdges(p,side,q) {
  const {edge,rim,course,far}=landings[side]
  const move=(a,b)=>a.map((v,i)=>p.mix(v,b[i],q))
  return {edge:move(edge,course),rim:move(rim,far),course}
}

export function shore(p,side,q){
  const {edge,rim,course}=stoneEdges(p,side,q)
  pier(p,edge,rim,31,20,course)
}

// Small cutouts keep the same pencil marks as they tip into the light.
// Coordinates are fixed. Let the seed transform carry the whole drawing.
function shrub(p,x,y,h) {
  const r=h+4
  p.layer('port:bush:'+x+':'+y,()=>grove(p,[[x,y,-h]]),[x-r,y-r,2*r,r+8],1.8)
}

function grass(p,x,y,w) {
  p.layer('port:lawn:'+x+':'+y,()=>lawn(p,x,y,w),[x-w-5,y-9,w*2+10,18],1.8)
}

export function foothills(p,q=1){
  const grow=(x,y,start,duration,draw,lean=.16)=>seed(p,x,y,p.ease(q,start,duration),draw,lean)
  grow(273,529,0,.7,()=>p.layer('world:oak',()=>grove(p,[[273,529,51]]),[232,464,84,74],1.53))
  for(const [x,y,h,start,duration] of [
    [241,539,19,.22,.52],[279,582,19,.29,.45],[320,685,10,.55,.44],
    [694,503,17,.08,.56],[722,509,14,.27,.39],[710,609,12,.44,.49],
    [680,675,11,.51,.42],[708,667,17,.68,.32],
  ])grow(x,y,start,duration,()=>shrub(p,x,y,h))
  grow(732,590,.15,.69,()=>p.layer('port:poplar',()=>grove(p,[[732,590,35,'poplar']]),[717,548,30,49],1.8),-.2)
  grow(732,590,.66,.29,()=>grass(p,732,590,17))
  grow(706,659,.65,.32,()=>grass(p,706,659,13))
  grow(323,694,.49,.5,()=>grass(p,323,694,14))
}

function banks(p,q) {
  for(const side of [0,1])shore(p,side,q)
  p.layer('world:gardens',()=>foothills(p),[210,450,560,269],1.47)
  bollard(p,384,660,1.15)
  bollard(p,620,655,1.13)
  crate(p,666,615,25)
  crate(p,650,619,22)
  tape(p)
  promenade(p,q)
}

export function promenade(p,q,leaf=1){
  p.group(0,25*q,0,1,()=>seed(p,253,607,leaf,()=>shrub(p,253,607,15),.18))
  if(!q)return
  seed(p,185,586,p.ease(q,.37,.31),()=>p.layer('port:awning',()=>awning(p,185,586,1.08),[140, 510, 91, 90],1.8))
  seed(p,197,661,p.ease(q,.26,.27),()=>{
    crate(p,210,658,31)
    crate(p,191,671,28)
    crate(p,207,638,25)
  })
  seed(p,158,604,p.ease(q,.41,.32),()=>{shrub(p,158,604,14);shrub(p,181,609,11)},.18)
  seed(p,103,570,p.ease(q,.77,.23),()=>p.layer('world:ferryGrove',()=>{
    grove(p,[[83,558,63],[107,570,-17],[115,571,43,'poplar']])
    lawn(p,134,574,12)
  },[30,474,130,113],1.34),.13)
  seed(p,227,613,p.ease(q,.12,.19),()=>grass(p,227,613,18))
  seed(p,763,510,p.ease(q,.23,.47),()=>p.layer('world:parkGrove',()=>{
    grove(p,[[763,510,73],[792,512,48,'poplar'],[808,530,-22]])
  },[704,422,143,118],1.34),-.16)
  seed(p,903,505,p.ease(q,.83,.17),()=>shrub(p,903,505,18),.18)
  seed(p,756,594,p.ease(q,.18,.23),()=>shrub(p,756,594,24),-.16)
  seed(p,856,522,p.ease(q,.69,.27),()=>p.layer('port:canopy',()=>canopy(p,856,522,1.06),[796, 447, 120, 82],1.8))
  seed(p,751,548,p.ease(q,.29,.28),()=>p.layer('port:bench',()=>bench(p),[704, 508, 156, 98],1.8))
}

export function tape(p,out=1){
  foot(p,275+29*out,690,12+34*out)
  const x=286+64*out,y=686-11*out
  plank(p,[278,687,x,y,x+3,y+6,279,694],p.C.gold,1.52)
  for(let i=0;i<17*out;i++)nib(p,[285+4*i,686-.67*i,285+4*i,688-.67*i+(i%3===0?2:0)],1)
  p.line([x+2,y,x+5,y+3,x+4,y+7],2.42)
  p.oval(275,689,12,10,p.C.gold,1.77)
  p.oval(277,690,8,7,'#dfa218',1.45)
  p.dot(278,691,3.8)
}

function bench(p) {
  lawn(p,783,542,11)
  lawn(p,757,597,21)
  lawn(p,838,558,12)
  foot(p,751,548,30)
  const {line}=p
  for(const a of [721,772]) {
    line([a,524,a+3,550],2.68)
    line([a-5,536,a-7,552],2.38)
  }
  for(const y of [517,524,531])plank(p,[717,y,776,y-2,775,y+4,717,y+5],'#da8548')
  plank(p,[717,537,775,534,765,542,709,544],'#ffb969')
}

function abutment(p,dir) {
  const {C,shape,hatch,line}=p
  p.group(500,0,0,1,()=>{
    mirror(p,dir)
    const inner='M161 552 L179 534 Q199 523 208 565 L196 571 L175 569Z'
    shape(inner,'#b17f59',1.23)
    hatch(inner,2.4,-1.05,.94)
    const wall='M138 492 Q186 493 207 534 L207 572 L190 575 L190 556 C188 522 150 521 149 555 L149 594 L132 605Z'
    shape(wall,C.stone,1.64)
    hatch(wall,3.2,1.29,.89,'#7f421e77')
    shape('M136 505 Q197 498 207 557 L207 573 L221 563 L221 540 Q208 482 154 472Z',C.cream,1.67)
    line('M156 497 Q203 504 214 553',1.22)
    for(let i=0;i<3;i++){
      const a=165+i*23,b=[493,505,530][i]
      line([a,b,a,b-17],3.7)
      line([a,b,a,b-16],1.3,C.white)
      p.dot(a,b-17,2.74)
    }
    line('M157 473 Q198 481 212 515',1.7)
  })
}

export function firstBanks(p) {
  p.layer('world:landings',()=>banks(p,0),[201,442,575,336],1.47)
}

function span(p){
  const {C,hatch,shape,line}=p
  for(const dir of sides) {
    abutment(p,dir)
    p.group(500,0,0,1,()=>{
      mirror(p,dir)
      const side=[90,513,128,513,123,619,97,599,97,552,86,532,90,513]
      shape(side,'#c52f1d',1.78)
      hatch(side,2.25,-1.16,1.1,'#441d15bb')
      const leg=[106,526,138,526,136,619,105,619,106,526]
      shape(leg,C.red,2.04)
      line([109,539,109,613],1.17,C.coral)
      hatch([106,527,138,527,138,543,106,538],2.21,-.85,.78)
      for(const x of [112,130])p.dot(x,612,1.1,'#ae2915')
    })
  }
  shape('M329 491 L342 472 657 472 671 491Z',C.cream,1.85)
  line([333,488,668,488],1.04,'#ba7853ad')
  for(let i=0;i<18;i++)line([340+i*18,490,347+i*17.27,473],.74,'#b07b5166')
  const face='M329 491 L671 491 671 532 534 532 534 558 466 558 466 532 329 532Z'
  shape(face,C.red,2.58)
  line([333,494,667,494],1.64,'#ffb18e')
  line('M332 529 L469 529 469 555 531 555 531 529 668 529',1.12,'#952b18ae')
  hatch('M332 520 L339 528 382 528 332 531 Z M620 529 L669 521 669 532 621 532Z',2.2,-.92,.8,'#991609c7')
  for(const a of [336,369,402,435,565,598,631,664]){
    p.dot(a,510,1.77,'#942613')
    p.dot(a-.46,509.42,.84,'#ffb09d')
  }
}

function railing(p) {
  const {line,oval,C}=p
  for(const y of [479,485]) {
    line([336,y,663,y],2.54)
    line([336,y-.31,663,y-.31],.81,C.stone)
  }
  for(let i=0;i<11;i++) {
    const x=339+i*32.22
    oval(x,488,4.22,1.69,C.stone,1.21)
    p.box(x-1.8,471,3.6,16.3,C.white,1.36)
    oval(x,470,3.55,3.07,C.white,1.49)
    line([x-1,474,x-1,483],.75,'#ad7e51')
  }
}

function town(p) {
  p.layer('world:town',()=>banks(p,1),[30,414,916,364],1.34)
}

export function bridge(p) {
  p.layer('world:span',()=>span(p),[270,457,460,169],2)
}
export function rails(p) {
  p.layer('world:handrail',()=>railing(p),[329,464,342,29],1.82)
}

export const crossingLayers=[bridge,rails,town]

export function survey(p,t,s=null) {
  const {C,group,shape,line}=p
  const compare=sin(t*1.1)
  const live=s?.live||0
  const blue=s?knock(s,'blue'):Infinity,red=s?knock(s,'red'):Infinity
  const cycle=t%17.3
  const point=stay(cycle,6.4,8.48,.46,.39)*live
  const trace=p.ease(cycle,6.94,1.35)
  const ponder=stay(cycle,8.16,9.24)*live
  const answer=beat(cycle,9.17,.77)*live
  const bump=beat(blue,0,.53)*live, pop=beat(red,0,.56)*live
  const rise=stay(blue,.09,.93)*live, protest=stay(red,.1,1.09)*live
  const [bx,by]=s?gaze(s,249,634,.94-.79*rise,.9-1.42*rise-.94*point):[.94,.9]
  const [rx,ry]=s?gaze(s,335,620,-.94+.72*protest,.7-.99*protest):[-.94,.7]
  agent(p,t,249,670,52,'blue',1,{
    hat:true,lean:.1-.29*bump+.09*answer,up:by,look:bx,role:'map',
    blink:.91*answer,hatLift:beat(blue,.08,.51)*live,wave:rise,
    lid:max(.54*ponder,.7*protest),jump:4*bump,
  })
  agent(p,t+.52,335,658,52,'red',-1,{
    hat:true,lean:-.1+.29*pop-.09*point,up:ry,look:-rx,role:'map',tool:point>.4,
    hatLift:beat(red,.1,.54)*live,lid:max(.59*protest,.45*rise),jump:4*pop,
  })
  group(292,649-4*(bump+pop),-.05+compare*.05+.16*(bump-pop)-.081*answer,1,()=>{
    shape('M-25 -14 Q2 -10 32 -17 L23 14 Q-11 20 -35 10Z',C.white,1.72)
    const blue='#4d7cc4'
    line([-22,-8,19,-9,15,7,-27,6,-22,-8],.85,blue)
    line([-7,-8,-12,6,6,6,10,-8],.85,blue)
    line([-23,-4,18,-5],.72,blue)
    line([-25,0,17,0],.73,blue)
    line([4,10,14,10],.97,blue)
    if(point){
      // The short red arch is traced with the point of the pencil.
      const u=-14+27*trace,v=4-32*trace*(1-trace)
      p.fade(point,()=>{
        line('M-14 4 Q-.5 -12 13 4',1.72,C.red,trace)
        nib(p,[51,-13,56,-5,u+13,v-9],2.42)
        group(u,v,-.57,1,()=>{
          plank(p,[0,0,6,-2,25,-2,25,2,6,2],C.gold,1.28)
          nib(p,[0,0,3,0],1.81)
          p.oval(14,1,3.8,2.38,C.cream,1.41)
        })
      })
    }
    for(const dir of sides){
      const x=dir*27
      p.oval(x,-9,3.59,2.85,C.cream,1.52)
      line([x-1,-9,x+2,-9],.9)
    }
  })
  if(pop>.02)p.fade(pop,()=>rays(p,341,598,26,3,C.ink,-1.7,-.14))
}

function keeper(t) {
  const path=.5+.5*cos(.48*t+.7)
  return [743+72*path,628-65*path,sin(.48*t+.7)>0?-1:1]
}

export function smallStories(p,s,q) {
  const {t,live}=s
  if(!s.offShift)seed(p,185,586,p.ease(q,.4,.32),()=>{
    const tap=knock(s,'coffee'),cycle=t%15.7
    const toast=max(stay(tap,.06,.65,.27,.39),stay(cycle,12.37,13.11,.41,.42))*live
    for(const dir of sides){
      const left=dir<0
      const x=left?156:213
      const sip=stay(cycle,left?5.33:8.8,left?6.01:9.71,.33,.41)*live*(1-toast)
      const [dx,dy]=gaze(s,x,568,-dir,sip*.73,86)
      agent(p,t,x,left?588:591,26,left?'gold':'white',-dir,{
        hat:!left,
        role:'mug',toast,sip,steam:true,look:-dir*dx,up:dy,
        lean:.29*toast-.15*sip,blink:.92*sip,
      })
    }
    if(toast>.9)rays(p,184,568,9,3)
    chick(p,t+3,142+sin(t*.55)*8,601,.83,1,beat(tap,.47,.54)*live)
  })
  if(!s.offShift)seed(p,746,541,p.ease(q,.4,.26),()=>{
    const tap=knock(s,'reader')
    const blink=stay(tap,.18,1.13)*live
    const page=p.ease(tap<1.38?tap:t%8.76,tap<1.38?.09:7.45,.65)
    const turn=page<1?sin(PI*page)*live:0
    const [look,up]=gaze(s,746,518,.94-.94*blink,.97-1.41*blink,96)
    agent(p,t,746,541,35,'red',1,{
      hat:true,
      role:'read',up,look,lid:.81*blink,turn,page,
      lean:.12*turn-.17*blink,jump:beat(tap,0,.36)*4*live,
    })
  })
  seed(p,855,518,p.ease(q,.75,.22),()=>{
    const tap=knock(s,'park')
    exchange(p,t,855,518,28,2,{
      left:'white',right:'red',live,jump:beat(tap,0,.59)*live,look:stay(tap,0,.89)*live,
    })
  })
  // The park keeper pauses on each circuit. The chicks know the route.
  const [x,y,direction]=keeper(t)
  const motion=abs(sin(.48*t+.7))
  seed(p,x,y,p.ease(q,.51,.26),()=>{
    const tap=knock(s,'keeper')
    const toss=beat(tap,0,.57)*live
    agent(p,t,x,y,27,'gold',direction,{
      step:t*5.8,motion,up:.75-1.71*toss,role:'carry',toss,
    })
    chick(p,t+1,x-direction*20,y+direction*5,.67,direction,beat(tap,.25,.5)*live)
  })
}

export function schedule(t){
  const phase=(t-5.22)*walkRate
  const pace=abs(cos(phase)), u=Math.min(1,pace/.2)
  return [80+88*sin(phase),cos(phase)>=0?1:-1,pace,u*u*(3-2*u)]
}

export function voyage(t,time){
  const q=ease(time,-.69,4.92)
  return [499-44*ease(time,-.4,2.94)+sin(t*1.31)*1.78,656+q*92+1.79*sin(t*2.35),.74+.35*q]
}

function tugRoll(t,sail,live){
  const {at}=sail
  const tip=.13*stay(at,.38,.77,.21,.23)
  return .038*sin(t*1.62)+live*(tip-.061*beat(at,.15,.37)-.037*beat(at,.94,.39))
}

export function crossingActor(hit,t,growth,peep=0,scene={t,live:1}){
  const x=413+schedule(t)[0]
  if(hit(x,440,20,37))return 'traveler'
  if(hit(x+80-37*peep,453,23,26)||(!peep&&hit(...hand(t),16,11)))return 'gold'
  if(hit(x-57,461,18,18))return 'white'
  if(hit(500,512,171,20)||hit(500,541,34,16))return 'bridge'
  const sail=anchorage(scene)
  const [u,v,k]=voyage(t,t)
  const shift=sin(tugRoll(t,sail,1))*k
  // When they draw alongside, the wider touch padding of the sail
  // reaches over the near gunwale. Give the painted hull precedence.
  if(hit(u+33*shift,v-37*k,(scene.small?33:42)*k,35*k)||hit(u+93*shift,v-93*k,13*k,28*k))return 'tug'
  if(aboard(hit,sail))return 'skiff'
  if(hit(249,633,26,34))return 'blue'
  if(hit(335,625,26,34))return 'red'
  if(hit(292,649,23,15))return 'blue'
  if(hit(689+sin(t*.66)*10,637,22,10))return 'chicks'
  const q=ease(growth,1.46,2.78)
  if(q>.6&&hit(746,523,20,19))return 'reader'
  if(q>.65&&hit(185,579,41,17))return 'coffee'
  if(q>.69){
    const [a,b,d]=keeper(t)
    if(hit(a-6*d,b-11,23,14))return 'keeper'
  }
  if(q>.88&&hit(855,505,36,14))return 'park'
  return ''
}

export function hand(t){
  const [offset,dir,,profile]=schedule(t)
  return [493+offset+dir*35.4*profile,451+6.6*(1-profile)]
}

export function commuters(p,s,growth=s.t) {
  const {t,live}=s
  const [offset,dir,pace,profile]=schedule(t)
  const step=offset*PI/21
  const look=1-p.ease(t,1.6,1.4)
  const greet=knock(s,'traveler'),white=knock(s,'white'),gold=knock(s,'gold')
  const wave=stay(greet,.015,.97,.18,.38)*live
  const surprise=beat(greet,0,.39)*live
  const slip=beat(white,.08,.61)*live
  const catchUp=beat(white,.67,.42)*live
  const peer=stay(gold,.07,.96,.12,.34)*live
  const sniff=beat(gold,0,.41)*live
  const clock=t%round
  const note=s.post.traveler
  const hold=note?.reach||0,read=note?.read||0
  const glance=stay(clock,19.5,20.23,.26,.52)*(s.post.room||0)
  const nod=max(beat(clock,22.2,.65)*read,beat(greet,.96,.42)*live)
  // A parcel leads, the traveller follows, a small apprentice doggedly
  // tries to keep up. The walking path is independent of the camera.
  const x=413+offset
  const [hx,hy]=gaze(s,x,421,dir*(profile-1.83*glance)*(1-wave),look-.82*glance+.67*read,175)
  p.group(x,481,0,1,()=>{
    mirror(p,dir)
    traveler(p,t,0,0,step*dir,pace,hy,{
      hello:wave,face:dir*hx,nod,spring:surprise,hold,read,
    })
  })
  if(surprise>.01)p.fade(surprise,()=>rays(p,x,416,24,3))
  // When the returning letter arrives, the courier pockets their own
  // delivery, shortens a stride and reads over the traveller's shoulder.
  const attend=stay(clock,19.41,25.39,.6,.54)*(s.post.room||0)
  const peep=read*(1-wave)
  // The runner can take the same letter back only while still en route.
  // Once delivered the next parcel comes out of Gold's pocket, even
  // if the reader backs out during a close-up of the recipient.
  const ref=s.mailStart||s
  const reloadAt=ref.action?(ref.still?1:p.ease(ref.since,3.91,.4))
    :t<=1.36?1:p.ease(t,3.04,.26)
  const reload=t<=2.4?Number((s.relayAt??t)<=1.36)
    :p.mix(reloadAt,1,p.ease(s.returning||0,.25,.58))
  const visible=(1-attend)*reload
  const letter=visible===1?mail:(p,x,y,k,a)=>{
    if(visible>.02)mail(p,x-7*(1-visible),y+7*(1-visible),k*visible,a+.92*(1-visible))
  }
  const check=live*p.ease(t,.9,.11)*(1-p.ease(t,1.14,.17))*(1-wave)
  const [gx,gy]=gaze(s,x+80,446,dir*.94-wave*(1+dir*.94)-.46*check,look*.3-.7*wave+.68*check,151)
  const [wx,wy]=gaze(s,x-57,456,dir*.94+(.92-dir*.94)*wave,-.6,112)
  agent(p,t,x+80-37*peep,480,48,'gold',dir,{
    role:'mail',step:(offset-37*peep)*.32*dir,motion:pace,profile,up:p.mix(gy,-.68,attend),letter,
    look:p.mix(gx*dir,-dir,attend),lean:-.17*peer+.17*peep,jump:3*sniff+nod*1.6,
    lid:.78*peer,reach:peer,wave:beat(greet,.42,.86)*live,
  })
  agent(p,t,x-57,481,35,'white',dir,{
    role:'carry',step:offset*.42*dir,motion:pace,profile,up:wy-.4*slip,look:wx*dir,
    jump:5*slip,lean:.18*catchUp-.17*slip,toss:slip,blink:catchUp,
  })
}

export function crossing(p,s,time=s.t,growth=time) {
  const {t}=s
  const [x,y,k]=voyage(t,time)
  const sail=anchorage(s,time)
  const roll=tugRoll(t,sail,s.live)
  wake(p,t,x,y,k,false)
  const reveal=p.ease(growth,1.46,2.78)
  if(!reveal)firstBanks(p)
  else {
    if(reveal<1)banks(p,reveal)
    else town(p)
    smallStories(p,s,reveal)
  }

  survey(p,t,s)
  const chirp=knock(s,'chicks'),warning=knock(s,'tug')
  const hop=delay=>s.live*max(beat(chirp,delay,.48),beat(warning,.52+delay,.48),beat(t%round,27.23+delay,.53))
  chick(p,t,679+sin(t*.66)*10,646,.98,-1,hop(0))
  chick(p,t+2,698+sin(t*.66-.42)*8,644,.64,-1,hop(.23))
  // Only the part of the stack still inside the arch is behind the lintel.
  // At the front plane its lip has physically dropped below the red T.
  const under=y-122*k<559
  if(under)tug(p,t,x,y,k,roll,true,0,s)
  bridge(p)
  if(!under)tug(p,t,x,y,k,roll,true,p.ease(time,1.82,.9),s,0,sail)
  wake(p,t,x,y,k,true)
  afloat(p,sail)
  watch(p,s,time)
  commuters(p,s,growth)
  rails(p)
}

function watch(p,s,time){
  const {t,live}=s
  const look=p.ease(time,2.86,1.14)
  const peer=s.hot==='harbor'?-1:s.hot==='rail'?1:0
  const tap=knock(s,'bridge')
  const glare=stay(tap,.13,.98,.14,.27)*live
  const whistle=stay(knock(s,'tug'),.17,.85,.13,.36)*live
  const towards=stay(knock(s,'traveler'),.16,.83)*live
  const squint=beat(tap,0,.27)*live
  // This time Red waits for the stack to clear before showing the glove.
  // Keep the walker's next handoff free. A late return has no encore.
  const nod=live*p.ease(time,.72,.16)*(1-p.ease(t,1.12,.17))
  const approve=live*p.ease(time,.79,.19)*(1-p.ease(t,1.13,.19))
  const [a,b]=gaze(s,499,512,(peer||cos(t*.81)*.84)*look,1-look*(peer||s.hot?1.8:.94)-nod,316)
  const dx=p.mix(a,s.pokedAt?a:-.63,glare)
  const dy=p.mix(p.mix(b,.98,whistle),-.93,towards)
  p.eyes(499,512,11.38,dx,dy,max(blink(t+2.42),squint),max(.82*glare,.39*nod),.017*sin(t)-.083*glare)
  if(approve>.01) {
    const bend=sin(PI*approve)
    const x=534+20*approve+6*bend, y=538-21*approve+7*bend
    p.line('M532 537 Q'+(534+27*approve)+' '+(540+19*approve)+' '+x+' '+y,3.04)
    glove(p,x,y,.91-.8*approve,'thumb',.71*approve)
  }
  if(glare){
    p.fade(glare,()=>{
      nib(p,[477,502,486,503,495,507],2.81)
      nib(p,'M503 505 Q514 496 521 501',2.52)
    })
  }
}
