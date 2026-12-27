import {ease,ramp,mix} from '../paths.js'
import {beat,take,gaze} from './review-beats.js'

const {sin,cos,abs,PI,max}=Math

function grass(p,x,y,k){
  p.group(x,y,0,k,()=>{
    p.line('M-25 1 L27 0',3.3)
    p.line('M-5 -3 Q-8 -17 -16 -22 M1 -4 Q1 -25 5 -33 M9 -5 Q14 -18 24 -19',7.4,'#afb05c')
    p.line('M-5 -1 Q-10 -19 -18 -23 M1 -1 Q1 -25 5 -34 M9 -1 Q14 -18 24 -18',2.8)
  })
}

export function trestle(p) {
  const {C,shape,line,box,dot}=p
  // Boards and rails at the end of the proposed crossing.
  const beams=['M805 69 L825 58 927 56 908 69 Z','M908 69 L927 56 927 67 908 78 Z']
  shape(beams[0],C.cream,2.4)
  shape(beams[1],C.stone,2.5)
  box(919,38,7,108,C.stone,2.6)
  line('M812 61 L900 136 M897 62 L818 139',7.6,C.ink)
  line('M812 61 L900 136 M897 62 L818 139',3.2,C.cream)
  for(const x of [809,895])box(x,39,9,119,C.stone,2.65)
  for(const y of [62,121]){
    box(797,y,116,8,C.cream,2.4)
    for(const x of [813,899])dot(x,y+4,2.4)
  }
  grass(p,867,178,.77)
}

export function roadCone(p) {
  const {C,shape,clip,line,box,hatch}=p
  const cone='M143 138 L161 64 Q169 60 175 64 L195 139 Z'
  shape('M127 144 L138 135 202 135 210 145 210 153 126 154 Z',C.red,3.8)
  shape(cone,C.coral,0)
  clip(cone,()=>{
    box(130,57,70,89,C.red,0)
    shape('M144 82 Q164 88 187 80 L192 99 Q164 105 145 100 Z',C.cream,2.5)
    shape('M138 113 Q165 120 195 113 L199 130 Q165 137 138 130 Z',C.cream,2.5)
    hatch('M151 142 L164 64 169 68 168 144 Z',5,-.65,1.3,'#9b41072c')
  })
  line(cone,3.4)
  grass(p,105,159,.6)
  grass(p,220,149,.86)
}

export function approach(p) {
  const {shape,hatch,line,C}=p
  const shade='#e6d3bc',cream='#fff6e8'
  // Stone abutments are asymmetric. Keep enough room under the span for
  // the viewer to read the vertical clearance before the line of dialogue.
  shape('M77 258 L162 202 375 213 346 320 283 349 55 345 54 277 Z',cream,3.6)
  const face='M286 277 L342 244 363 244 345 320 284 349 Z'
  shape(face,shade,3.4)
  hatch(face,5.1,-.9,1.4,'#542d2591')
  line('M54 276 L285 277 M174 277 L174 344 M311 268 L313 331',3)
  shape('M91 173 L153 132 320 134 385 179 341 218 340 276 91 276 Z',cream,3.8)
  const cheek='M288 216 L345 176 384 181 366 250 340 277 288 277 Z'
  shape(cheek,shade,3.7)
  hatch(cheek,5,-.9,1.37)
  shape('M90 173 L134 123 310 124 380 173 314 179 288 216 160 216 174 175 Z',C.cream,3.4)
  line('M159 217 L159 276 M342 209 L340 246 M93 211 L160 210',3)
  const right='M646 185 L754 142 881 144 927 218 923 256 953 271 952 340 740 345 647 311 Z'
  shape(right,cream,3.75)
  const faceR='M660 192 L734 228 739 343 648 308 647 206 Z'
  shape(faceR,shade,3.9)
  hatch(faceR,5,-.93,1.37)
  line('M654 250 L737 277 951 275 M838 276 L839 343',3)
  shape('M661 181 L763 126 892 121 932 153 932 218 894 221 892 252 718 250 686 218 Z',cream,3.75)
  const upper='M645 171 L686 181 720 207 718 251 649 221 Z'
  shape(upper,shade,3.5)
  hatch(upper,5,-.84)
  shape('M642 167 L739 126 887 119 932 153 873 157 893 207 720 207 685 181 652 181 Z',C.cream,3.75)
  line('M894 207 L894 222 M781 252 L901 251 M750 186 L772 185',2.8)
  grass(p,791,192,.65)
  trestle(p)
  roadCone(p)
}
function river(p) {
  const {C,shape,line}=p
  const water='M55 346 Q68 342 86 345 Q99 349 126 344 Q159 339 192 345 Q212 351 235 345 Q255 336 285 346 Q318 339 344 317 Q353 305 378 306 Q389 298 402 304 C437 317 441 297 466 304 C494 318 506 296 528 303 Q551 313 572 305 Q596 300 618 306 L651 306 Q664 320 685 318 Q696 335 731 342 Q750 338 778 346 Q794 339 811 346 Q829 349 861 343 C895 338 911 350 953 340 L919 352 927 356 831 359 860 364 783 366 808 370 724 379 746 382 626 397 659 399 518 413 534 417 448 420 385 404 402 402 275 389 309 385 213 373 231 371 143 363 161 361 Z'
  shape(water,'#6b9bff',0)
  line(water.slice(0,water.indexOf(' L919')),3.25)
  line('M235 369 Q246 364 260 366 Q278 373 294 365 M714 361 Q740 352 760 362',2.3,C.white)
}
const crests=[[134,352,.57],[321,353,.62],[399,383,.62],[668,371,.63],[585,332,.62],[462,398,.55],[759,352,.55],[543,374,.76],[285,372,.53],[568,353,.65],[574,392,.65]]
function ripple(p,t){
  const swell=ease(t,4,.72)
  for(const [i,[x,y,size]] of crests.entries()){
    // Break the shorter waves first. The foam trails the darker edge.
    const phase=t*(1.9-.068*i)+2.46*i
    const crest=sin(phase)*swell,drift=sin(phase-.61)*swell
    const k=size*(1+.28*crest)
    const dx=mix(sin(i+2.3*t)*6,drift*12,swell)
    p.group(x+dx,y+sin(i*4+2.06*t)*1.8-.96*crest,.085*drift,k,()=>{
      const foam=i%3===0
      p.line('M-27 1 Q-16 -5 -1 -1 Q11 5 31 0',foam?5.9:4.7,foam?p.C.white:p.C.ink)
      if(i>2&&!foam&&drift>.12)p.line('M-40 7 Q-22 12 -14 6',3.65,p.C.white,drift-.12)
    })
  }
}
export function bridge(p,t,state,lift,finished=0) {
  const {C,shape,hatch,line,group,eyes}=p
  const q=ramp(t,.19,.68)
  if(q<=0)return
  const deck=181-13*lift, tip=251-28*lift, h=lift*25
  const strokeD='M276 120 C419 121 595 117 743 120 L743 '+deck+' 551 '+deck+' 549 '+tip+' 448 '+tip+' 447 '+deck+' 276 '+deck+' Z'
  const top='M276 120 L298 97 Q498 94 720 97 L743 120 Q533 122 276 120 Z'
  for(const x of [344,656]){
    if(lift<=0)continue
    group(x,deck-h,0,1,()=>{
      const reach=(304-deck+h)*lift
      const side=[-22,0,-22,reach,-33,reach+2,-33,0,-22,0]
      shape(side,'#d7482e',3.3)
      hatch(side,4,-1,1.3,'#692115b0')
      shape([-22,0,22,0,22,reach,-22,reach,-22,0],C.red,3.8)
      shape([-29,0,26,0,20,19*lift,-19,19*lift,-29,0],C.coral,3.3)
      shape([-28,reach-8*lift,27,reach-8*lift,27,reach,-28,reach,-28,reach-8*lift],C.red,3.1)
    })
  }
  group(0,-h,0,1,()=>{
    if(finished) {
      p.ctx.translate(-4*finished,-2*finished)
      p.ctx.translate(505,149)
      p.ctx.scale(1-.0187*finished,1+.03*finished)
      p.ctx.translate(-505,-149)
    }
    shape(top,C.coral,3.7,ramp(t,.18,.33))
    line('M284 116 Q496 114 733 115',1.8,'#ffe9cc',ramp(q,.17,.5))
    shape(strokeD,C.red,4.4,q)
    p.fade(ease(q,.72,.28),()=>{
      for(let j=0;j<7;j++){
        line([283+9*j,deck-7,289+9*j,deck-17],1.28,'#984126')
        line([682+9*j,deck-6,688+9*j,deck-15],1.28,'#984126')
      }
      const look=ease(t,1.72,.23)-ease(t,2.24,.21)
      const late=ease(t,4.95,.35)-ease(t,5.95,.3)
      const blink=1-ramp(abs((t+1.15)%5.6-4.1),0,.085)
      const {idle,red}=state
      const u=take(t)
      const side=idle*(beat(u,7.88,.18,9.25,.25)+beat(u,18.3,.28,19.35,.17)+beat(u,30.12,.18,31.43,.21))
      const shy=max(red,idle*(beat(u,10.38,.26,11.43,.22)+beat(u,24.35,.14,25.18,.27)))
      const droop=idle*beat(u,14.23,.56,16.33,.33)
      const [dx,dy,lid]=gaze(state,505,149,
        mix(mix(.81*look-.62*state.caught+1.12*late,-.96,side),0,shy),
        mix(.23+.57*state.caught-.98*side,0,shy),.69*droop,1-shy)
      const huddle=state.wince*.73
      const follow=state.march*state.proud*(1-red)
      eyes(505-2.7*finished-8*side+5*shy,149-lift*6+2.9*finished+4*droop,
        18.3-2.7*finished,mix(mix(dx,1.9*state.across-.95,follow),-.39,finished),
        mix(mix(dy,-.92,follow),1,finished),max(huddle,blink),lid+.22*finished,.11*side-.095*shy)
      if(state.caught>0){
        group(-9*side+6*shy,4*droop,0,1,()=>{
          line('M462 133 Q467 125 481 126',2.9,C.ink,state.caught*(1-shy))
          line('M533 124 Q540 125 546 134',3.1,C.ink,state.caught)
        })
      }
    })
  })
}

export function step(t,{across,home}){
  // The trip back to the measuring tape fades every gesture together.
  // Preserve the fraction of span left, so someone already on the right
  // stays by the hook instead of running there and back twice.
  return ease(t,.76,1.24)*(across?home/(home+across):1)
}

export function commuter(p,t,lift,state={}){
  const {group,line,shape,oval,dot,C}=p
  if(t<.43)return
  const v=step(t,state), x=716-412*v
  const stride=PI*10*v+.38
  const turning=ease(t,2.29,.21)-.77*lift
  const {idle=0,wave=0,peer=0,hitch=0,wrist=0,march=0,reverse=0,across=0}=state
  const blink=idle*(1-ramp(abs((t+1.4)%4.38-3.1),0,.085))
  group(x,105-25*lift,0,.81-.22*lift,()=>{
    p.ctx.scale(-1,1)
    const dy=-abs(cos(stride))*(3.9+3*march)
    for(const side of [1,-1]){
      const foot=sin(stride)*side*20
      const up=-max(0,cos(stride)*side)*(10*sin(v*PI)+8*march)
      const toe=7-14*reverse
      line([-4,dy-35,foot*.63+3-10*reverse,-19+up*.35,foot,up,foot+toe,up-1],5,C.ink,ramp(t,.54,.12))
    }
    group(0,dy,0,1,()=>{
      if(peer>0){
        p.ctx.translate(-4,-35)
        p.ctx.rotate(-.255*peer)
        p.ctx.translate(4,35)
      }
      line([-4,-34,3,-61],5.4,C.ink,ramp(t,.5,.16))
      const bag=-20+sin(stride)*(7+4*march)-5*hitch
      const swing=sin(stride)*march*(1-wave)
      line([3,-56,13+17*wave+6*swing,-44-19*wave,23+14*wave+wrist+15*swing,-40+sin(stride)*7-48*wave-12*march],3.7,C.ink,ramp(t,.59,.12))
      line([1,-58,bag+1,-31-9*hitch],3.5,C.ink,ramp(t,.59,.09))
      group(bag,-38-9*hitch,.17+sin(stride)*.35+.3*peer-.71*hitch,1,()=>{
        shape('M-11 -7 L12 -8 12 11 -10 12 Z','#ffce83',3.6,ramp(t,.62,.12))
        if(t>.72)dot(1,-1,2.3)
      })
      const show=ramp(t,.44,.17)
      oval(5,-81,20,20,C.white,3.9,show)
      line('M2 -101 Q-4 -109 5 -112',3.8,C.ink,ramp(t,.59,.11))
      if(show>.73){
        // After a return trip, look back down at the stranded tug.
        const down=turning-.39*wave+.15*peer
        const face=mix(mix(down,1-down,across*idle),reverse,march)
        const glance=state.focus?gaze(state,x,37,0,0,0):[0,0]
        const dx=-14*face-2.8*glance[0],dy=9*down*(1-march)+2*glance[1]
        dot(8+dx,-82+dy,2.9*(1-blink))
        dot(18+dx,-83+dy,2.9*(1-blink))
        const smile=9-14*face,lip=-72+down*(6-6*march)
        if(march)line([smile-2*march,lip-2*march,smile+3,lip+2*march,smile+6+2*march,lip-face-2*march],2.35)
        else line([smile,lip,smile+6,lip-face],2.35)
      }
    })
  })
}
export function flag(p,x,y,theta,size,q){
  if(q<=0)return
  p.group(x,y,theta,size,()=>{
    p.line('M0 0 L-1 -27',4.2,p.C.ink,q)
    p.line('M-14 3 L-26 -13 M13 4 L25 -12',4,p.C.ink,q)
  })
}

// A little trapped steam creeps sideways under the deck. Leave the dark
// edge of the funnel and the clearance to the right of it in full view.
function breath(p,t,state){
  if(!state.idle)return
  for(const start of [9.07,18.97,19.36,25.15,32.19]){
    const u=(t-start)/.84
    if(u<=0||u>=1)continue
    const k=state.idle*beat(u,0,.24,.63,.37)*(1-max(state.effort,state.reply))
    if(k<=0)continue
    p.group(-30-26*u,-145-11*u,-.24+.47*u,k,()=>{
      p.shape('M7 6 Q-2 8 -6 5 C-17 8 -18 -3 -12 -3 Q-9 -12 -1 -6 Q6 -11 8 -4 C16 -3 13 5 7 6 Z',p.C.white,2.4)
      p.oval(-21,-4,2.5,2.2,p.C.white,1.8)
    })
  }
}

export function tugPose(t,state,lift=0){
  const {bump,wince,approach,effort,idle,knock=0}=state
  const u=take(t)
  const drift=idle*(1-effort)*(1-knock)*(beat(u,8.61,.62,9.54,.6)+beat(u,18.41,.7,19.44,.78)+.64*beat(u,24.66,.47,25.64,.71))
  const wait=sin(t*3.1)*1.3+idle*1.14*sin(t*1.72)+2*drift
  const x=mix(374,459,approach)-6*bump+ease(lift,.75,.25)*17+effort*3-17*drift
  const y=347+wait-2*approach+lift*16
  const closing=.88+.12*approach
  const a=.017*sin(t*3.4)+wince*.052-bump*.10-.039*drift
  return {x,y,a,closing,drift}
}

// In profile the striped chimney stops at the shoulder of the T.
// Once support is added to the banks the boat has a genuine through route.
export function tug(p,t,state,lift,inked=false){
  const {C,line,shape,oval,group,eyes}=p
  const q=inked?1:ramp(t,1.09,.51)
  if(q<=0)return
  const {wince,caught,effort,idle,knock=0,deadpan:stare=0}=state
  const u=take(t)
  const {x,y,a,closing,drift}=tugPose(t,state,lift)
  group(x,y,a,closing,()=>{
    const k=sin(t*5.2)*2
    const wake=ease(t,1.25,.25)*(1-ease(t,2.1,.55))+.75*effort
    if(idle>0){
      line('M-54 9 Q-11 13 33 8 L61 10',5.7,'#2548828c',idle)
      line('M-42 14 Q-34 18 -13 14 M-3 15 Q8 18 27 12',3.3,'#ffec7e98',idle*(.86+.069*k))
      breath(p,u,state)
    }
    if(wake>0){
      line([-53,0,-94,4+k,-114,13,-147,14+k],4.6,C.white,wake)
      line([-80,-3,-120,-5+k,-140,-3],3.7,C.white,wake)
    }
    const cloud=ease(t,1.13,.37)*(1-ease(t,1.62,.31))+.4*effort*(1-wince)
    if(cloud>.01){
      const k=ease(t,1.5,.51)
      group(-23-34*ease(t,1.59,.34),-139-7*ease(t,1.61,.3),-.04,cloud,()=>{
        const plume='M2 5 C-9 5 -7 -12 -18 -10 C-32 -6 -37 -13 -36 -19 C-51 -7 -66 -24 -60 -34 C-55 -48 -37 -45 -32 -36 Q-15 -41 -13 -25 Q4 -18 2 5 Z'
        shape(plume,C.white,2.9)
        if(k<.95)oval(-72,-44,5.6,4.1,C.white,2.3)
      })
    }
    shape('M-39 -46 L-39 -138 Q-27 -142 -16 -138 L-15 -43 Z',C.cream,3.7,ramp(q,.33,.31))
    for(let i=0;i<4;i++){
      const v=-138+24*i
      shape([-39,v,-16,v,-16,v+12,-39,v+12,-39,v],C.ink,1.4,ramp(q,.53+i*.06,.1),.2)
    }
    oval(-27.5,-138,11.8,3.4,C.cream,2.33,ramp(q,.67,.15))
    const cabin='M-53 -23 L-56 -61 Q-10 -66 21 -62 L33 -22 Z'
    shape(cabin,C.gold,4.1,ramp(q,.17,.35))
    p.hatch('M-56 -59 L-45 -61 -41 -25 -51 -22 Z',4,-.92,1.2,'#ac760e',ramp(q,.48,.21))
    const hull='M-83 -36 C-44 -26 39 -27 80 -46 Q72 -3 57 3 Q-6 7 -57 3 Q-70 -5 -83 -36 Z'
    shape(hull,C.gold,4.25,ramp(q,0,.42))
    line('M-69 -27 C-47 -20 -6 -20 17 -25',2.55,C.cream,ramp(q,.5,.1))
    group(idle*4*sin(t*2.7),.68*idle*k,.025*idle*cos(t*3.4),1,()=>{
      line('M-104 4 Q-80 -5 -66 3 Q-54 9 -34 3 Q-18 -3 -4 3 Q11 10 30 4 Q52 -6 63 1 Q80 8 96 -4',3.7,C.ink,ramp(q,.64,.26))
      line('M-102 -8 Q-83 -15 -73 -7 M59 -3 Q69 -13 86 -9',4,C.cream,ramp(q,.81,.19))
    })
    if(q>.65) {
      const deadpan=ease(t,4.2,.25)-ease(t,5.1,.22)
      const blink=1-ramp(abs((t+1.78)%5.95-5.3),0,.08)
      const peer=idle*(beat(u,6.52,.17,7.36,.27)+beat(u,12.16,.19,13.36,.31)+beat(u,21.88,.21,23.34,.16)+beat(u,27.7,.14,28.76,.14))
      const face=max(stare,state.tug,idle*(beat(u,9.89,.16,11.02,.36)+beat(u,15.25,.2,16.26,.16)+beat(u,25.86,.24,26.8,.29)))
      const [dx,dy,lid]=gaze(state,x,y-47,
        mix(mix(.91-caught*1.25+.32*deadpan+.76*lift,.82,peer),0,face),
        mix(-.21-.58*caught+.82*deadpan+.99*peer+.4*drift,.12,face),.55*face+.22*drift,1-max(stare,state.tug))
      eyes(-1+1.4*peer,-47,13.4,mix(dx,0,state.hush),mix(dy,1,state.hush),wince*.92+blink,lid,-.12*drift)
    }
    const marks=ramp(t,1.91,.1)*(1-ease(t,2.7,.3))+effort+knock
    flag(p,-51,-146+8*wince,-.8,.66+.24*wince,marks)
  })
}
export function riverfront(p,t,act,lift,arrival=false){
  p.layer('review:banks',()=>{
    approach(p)
    river(p)
  },[29,16,951,423])
  ripple(p,t)
  // On the trip from the plan, the survey crew has already put these
  // three things in place. The scene clock still owns their performances.
  bridge(p,arrival?Math.max(.87,t):t,act,lift)
  commuter(p,arrival?Math.max(.76,t):t,lift,act)
  tug(p,t,act,lift,arrival)
}

export {river,ripple,grass}
