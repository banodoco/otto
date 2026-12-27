import {inkEdge} from './plan-valley.js'
import {active,age,beat,breeze,coffee,pageTime,take} from './plan-beats.js'

const { sin, cos, hypot, min, max, PI } = Math

const crew = {
  blue: {
    faces: ['#538aff', '#a6c5ff', '#4076e1'], depth: [-42,-17],
    front: [[207,148],[278,123],[277,274],[156,318],[155,245],[207,226]],
    bounds: [102,98,186,230], gaze: [243,173,13.3,-.31],
  },
  reviewer: {
    faces: ['#ffd527', '#ffe782', '#f0b622'], depth: [-41,-19],
    front: [[182,525],[274,497],[273,610],[183,635]],
    bounds: [133,472,150,175], gaze: [230,541,13.3,-.28],
  },
  red: {
    faces: ['#ff4c31', '#ff9778', '#df3e26'], depth: [31,-20],
    front: [[591,495],[755,523],[746,579],[699,570],[682,666],[614,654],[631,559],[582,551]],
    bounds: [572,465,224,210], gaze: [666,536,13.6,.19],
  },
}

// Cut the three silhouettes with the same shallow radius as at the easel.
function cut(vertices) {
  let d=''
  for (const [i,[x,y]] of vertices.entries()) {
    const corner = ([a,b]) => {
      const r = (2.7 + .7*sin(x*y)) / hypot(a-x,b-y)
      return [x+(a-x)*r, y+(b-y)*r].join(' ')
    }
    d += (i?' L':'M') + corner(vertices.at(i-1)) + ' Q' + x + ' ' + y + ' ' + corner(vertices[(i+1)%vertices.length])
  }
  return d + ' Z'
}

function piece(p,who,fold) {
  const { front, faces, depth: [dx,dy], bounds } = crew[who]
  if(fold)return paint(fold.front,fold.dx,fold.dy)
  p.layer('plan:'+who,()=>paint(front,dx,dy),bounds,1.4)
  function paint(front,dx,dy) {
    const { shape, hatch, line } = p
    for (const [i,[x,y]] of front.entries()) {
      const [u,v] = front[(i+1)%front.length]
      if ((v-y)*dx <= (u-x)*dy) continue
      const upper = u-x>10
      const facet = cut([[x,y],[x+dx,y+dy],[u+dx,v+dy],[u,v]])
      shape(facet, upper?faces[1]:faces[2], 3.9)
      if (upper) hatch(facet,4,-.79,1.4,'#fffdf648')
      else {
        hatch(facet,4.35,-.92,1.34,'#251917ba')
        hatch(facet,9.5,1.21,.84,'#291b1733')
      }
    }
    const face = cut(front)
    shape(face,faces[0],0)
    p.clip(face, () => {
      line(face,11,'#6d341219')
      for (const [i,[x,y]] of front.entries()) {
        const [u,v] = front[(i+1)%front.length]
        if (u-x > 24) line([x+6,y+5,u-9,v+3],3,'#fff9e451')
      }
    })
    line(face,4.36)
  }
}

// Use the rotated position of the eyes on the page, including the lean of
// the whole body. Interpolate directions so a distant target doesn't fight
// a near visitor. A poke without a mouse looks straight out of the picture.
function sight(p,s,who,x,y,theta,tx,ty) {
  const dist=max(14,hypot(tx-x,ty-y))
  const touch=age(s,who), k=active(s)
  const meet=k*beat(touch,0,.115,.85,.39)
  const startle=k*beat(touch,0,.046,.066,.086)
  const u=(s.pointer?.x??x)-x,v=(s.pointer?.y??y)-y
  const near=hypot(u,v)
  const tape=s.hot==='tape' && (who==='blue'||who==='walker')
  const glance=s.pointer ? k*p.ease(s.t,2.77,.5)*max(tape?.9:0,1-p.ease(near,130,133)) : 0
  let px=p.mix((tx-x)/dist,u/max(24,near),glance)
  let py=p.mix((ty-y)/dist,v/max(24,near),glance)
  if(meet) {
    const ax=(s.pokedAt?.x??x)-x,ay=(s.pokedAt?.y??y)-y
    const range=max(24,hypot(ax,ay))
    px=p.mix(px,ax/range,meet)
    py=p.mix(py,ay/range,meet)
  }
  const dx=px*cos(theta)+py*sin(theta)
  const dy=py*cos(theta)-px*sin(theta)
  return {dx,dy,meet,startle,glance}
}

function face(p,s,who,tx,ty,brow,lid=0,tilt=0,lean=0,hop=0,closed=0) {
  const [x,y,r,a]=crew[who].gaze
  const [cx,cy,ox,oy]=who==='blue'?[187,309,17,0]:who==='red'?[650,656,0,0]:[196,622,9,-6]
  const px=cx+(x+ox-cx)*cos(lean)-(y+oy-cy)*sin(lean)
  const py=cy+(y+oy-cy)*cos(lean)+(x+ox-cx)*sin(lean)-hop
  const theta=a+tilt
  const {dx,dy,meet,startle,glance}=sight(p,s,who==='reviewer'?'gold':who,px,py,theta+lean,tx,ty)
  const phase = s.t % (who==='red'?4.86:who==='blue'?4.98:5.76)
  const shut = who==='red'?3.19:who==='blue'?3.87:4.7
  const blink = max(startle,closed,who==='red'&&s.t<4?0:active(s)*beat(phase,shut,.064,shut+.09,.08))
  const vexed = who!=='blue'?meet:0
  lid=p.mix(lid,who==='red'?.48:.64,vexed)
  brow=p.mix(brow,-.27,vexed)+.41*glance
  p.group(x+3.4*dx,y+3.5*dy,theta,r/13, () => {
    p.eyes(0,0,13,dx,dy,blink,lid)
    for (const side of [-1,1]) {
      p.group(13*side,-17.9-3.1*brow*side+5.25*lid+2*blink-3.6*(meet-vexed),
        side*(.14-.08*brow-.72*vexed),1, () => {
        p.line(who==='red'?'M-7 0 Q1 -2 6 0':'M-7 0 Q1 -5 7 -1',2.7)
      })
    }
  })
}

export function accent(p,x,y,angle,q) {
  if (q<=0) return
  p.group(x,y,angle,.21+.79*q, () => {
    p.line('M-7 -4 L-17 -18 M1 -9 Q0 -11 1 -28 M10 -6 L19 -22',3.3,p.C.ink,min(1,q*2))
  })
}

function fist(p,x,y,angle,fill=p.C.cream,k=1) {
  p.group(x,y,angle,k, () => {
    p.shape('M-6 -2 C-7 -11 10 -12 9 -4 Q14 1 9 5 Q6 11 -2 8 Q-9 5 -6 -2 Z',fill,3.2)
    p.line('M1 -3 L9 -4 M3 3 L9 3',2.1)
  })
}

// The paper tabs hinged to the ledge turn upright. The feet stay put.
function stand(p,start,x,y,t,lean,hop,draw) {
  const q = p.ease(t,start,.34)
  if (q <= 0) return
  p.group(x,y-hop,lean,1, () => {
    const pop = sin(q*PI)
    const pitch = q*PI*.5+.15*pop
    p.ctx.transform(1,0,-.09*pop,.01+.99*sin(pitch),-x,0)
    p.ctx.translate(0,-y)
    p.fade(p.ease(q,.01,.16),draw)
  })
}

export function builder(p,s,a) {
  const { t } = s
  const { line,mix } = p
  const { throwOut, strain, shake, glance, reelX, reelY, tipX, tipY, wind, pay,heave,c } = a
  const check=c.k*max(beat(c.u,9.45,.16,10.48,.21),beat(c.u,23.64,.18,24.7,.32))
  const answer=c.k*max(beat(c.walker,.41,.13,.86,.27),beat(c.u,16.33,.16,16.67,.24))
  const blinkBack=c.k*beat(c.blue,0,.087,.17,.22)
  // Once the hook holds, keep the far hand on the spool. Ask for
  // a volunteer with the other, looking down before opening the palm.
  const call=c.k*beat(t,1.81,.16,3.42,.25)*(1-shake)
  const free=call*beat(t,1.96,.28,2.8,.34)*(1-pay)
  const lean=.008*sin((s.ambient??t)*2.35)-.035*wind+.054*throwOut-.028*strain+.092*pay-.061*heave-.072*blinkBack+.041*check+.064*free
  p.fade(p.ease(t,.52,.33), () => {
    p.hatch('M124 308 L190 270 L312 258 L327 273 L160 325 L121 317 Z',4.9,-.47,1.25,'#291c13a4')
    p.hatch('M126 306 L187 272 L308 269 L159 322 Z',4.8,-.52,1.4,'#35201a96')
  })
  stand(p,s.arrival?-.4:.46,187,309,t,lean,0, () => {
    p.ctx.translate(17,0)
    piece(p,'blue')
    const tx=mix(mix(tipX,342,glance),231,check),ty=mix(mix(tipY,266,glance),548,check)
    face(p,s,'blue',mix(tx,667,call),mix(ty,551,call),
      .41+strain+.4*shake+pay+.66*call,.23*wind+.38*pay+.24*answer,.09*check+.1*answer+.17*call,lean)
  })
  if (t<.62) return
  const ready = p.ease(t,.62,.23)
  const hand=spool(s.ambient??t,a,free)
  const {x,y,angle}=hand
  const wristX=reelX+ready*(x*cos(angle)-y*sin(angle))
  const wristY=reelY+ready*(y*cos(angle)+x*sin(angle))
  p.fade(ready, () => {
    line(`M${289+87*lean} ${221+102*lean} Q${reelX+15} ${211-9*pay} ${reelX+22*ready} ${reelY-3}`,3.85)
    line(`M${230+80*lean} ${228+43*lean} Q${240+strain*8+pay*21+21*free} ${reelY+23-6*heave+47*free} ${wristX} ${wristY}`,4.1)
  })
  reel(p,s,a,ready,hand)
}

function spool(t,{wind,shake,pay,heave},free=0) {
  const angle=.04*sin(t*2.34)-.18*wind+.05*shake+.13*pay-.08*heave
  const x=-25+105*free,y=11-3*heave+41*free+11*sin(PI*free)
  return {x,y,angle,free}
}

export function reel(p,s,a,ready=1,hand=spool(s.t,a)) {
  const {C,line,shape,oval,group}=p
  const {reelX,reelY,shake,launch,pull,pay,heave}=a
  const {x,y,angle,free}=hand
  group(reelX,reelY,angle,ready, () => {
    shape('M-29 17 L-30 -6 Q-29 -29 -9 -30 L9 -30 Q31 -30 29 -6 L28 15 L22 23 L-22 23 Z','#eca314',3.7)
    line('M-22 -15 Q-17 -26 -7 -25 L12 -25',2.1,C.sun)
    shape('M-25 16 L-25 -5 Q-24 -20 -10 -21 L12 -21 Q26 -21 27 -6 L27 17 Q26 23 19 23 L-18 24 Q-25 24 -25 16 Z',C.gold,3.8)
    oval(2,1,11.3,11.1,C.sun,3.3)
    group(2,1,-12*launch-.58*pull+.32*shake+.87*pay-.66*heave,1, () => {
      line('M0 -7 L0 -3 M-6 4 L-3 2 M3 2 L6 4',1.8)
      p.dot(0,0,1.8)
    })
    fist(p,24,-3-4*pay,PI-.5+.43*pay,C.gold,.89)
    if(free>.54)palm(p,x,y,1.67+.55*free,1.14,C.gold)
    else fist(p,x,y,-.39-.3*heave+.91*free,C.gold,.88)
  })
}

function socks(p,t,shake,gust=breeze(t),rise=t) {
  const { line, shape, oval, group, C } = p
  const lull=beat(take(t),14.45,.82,15.46,.38)
  stand(p,.52,852,308,rise,.004*sin(t*2.41),0, () => {
    p.hatch('M830 310 Q836 300 875 306 L879 312 L828 313 Z',4.4,-.36,1.2,'#432a17a4')
    shape('M848 308 L851 175 L857 175 L855 308 Z',C.cream,3.25)
    oval(852,308,12,3.65,C.cream,3.2)
    group(856,183,-.01+.045*sin(t*2.64)+.09*shake+.33*lull-.194*gust,1, () => {
      // Draw the two edges of the fabric and turn each painted band
      // between them. The wave travels toward the narrow, free end.
      const crest = x => (7-4*lull+3.1*gust)*sin(x/14-t*4.9-1.6*gust)*x/84 + .12*x
        + (.026*lull-.038*gust)*x*x/16
      const hem = (x,side) => crest(x)+side*(16-(.09+.049*lull-.025*gust)*x)
      const points = (a,b,side) => {
        const out=[]
        for (let i=0;i<8;i++) {
          const x = a+(b-a)*i/7
          out.push(x,hem(x,side))
        }
        return out
      }
      const top = points(0,81,-1), bottom = points(81,0,1)
      const sock = [...top,...bottom,0,hem(0,-1)]
      shape(sock,C.cream,0)
      for (let i=0;i<3;i++) {
        const x=28*i
        const stripe=[...points(x,x+14,-1),x+15,crest(x+14),...points(x+12,x,1)]
        shape(stripe,C.red,0)
        line([x+14,hem(x+14,-1),x+15,crest(x+14),x+12,hem(x+12,1)],1.9)
        if (i) line([x,hem(x,-1),x+1,crest(x),x,hem(x,1)],1.9)
      }
      line(sock,3.65)
      line(points(5,76,1).map((v,i)=>i%2?v-4:v),2.86,'#7d341439')
      group(81,crest(81),.18*sin(t*3),1-lull*.73+.22*gust, () => line('M6 4 Q10 1 10 -5 M12 9 Q19 5 18 -4',2.26))
    })
    oval(854,163,6.65,6.64,C.cream,3.4)
    line([854,169,854,179],3.2)
  })
}

// The open palm is also the measuring signal between the two banks.
function palm(p,x,y,angle,size,fill=p.C.cream) {
  p.group(x,y,angle,size,()=>{
    p.shape('M-6 7 Q-9 5 -10 -4 Q-11 -10 -7 -8 L-5 -4 L-6 -12 Q-5 -17 -2 -12 L-1 -5 L1 -15 Q5 -17 5 -12 L4 -3 L8 -9 Q13 -11 11 -5 L9 4 Q5 11 -2 9 Z',fill,3.15)
    p.line('M-5 -4 Q1 -5 1 0',2.12)
  })
}

// The hand meets the hook first. The weight then shifts to the back foot,
// and only after the tape has gone taut does the little satchel catch up.
export function traveler(p,s,a) {
  const { t } = s
  const { C, line, group, shape, oval, ease, mix } = p
  const { tipX, tipY, caught, pull, strain, shake, glance,slack,heave,c } = a
  const reach = ease(t,.87,.27)
  const feel = reach-pull
  const wave = c.signal*(1-shake)
  const nod = c.k*max(beat(c.u,8.94,.09,9.06,.23),beat(c.u,22.58,.13,22.76,.18))
  const shoulder = 741-21*feel+36*pull+6*strain-15*slack+9*heave+4*wave
  const neck = 240+2.7*sin((s.ambient??t)*2.93)-7*feel-3*strain+6*slack-5*heave+3*nod
  const belt = 732-13*feel+14*pull+6*heave-7*slack
  const first = 683-11*feel+8*pull
  const handX = mix(708-35*reach,tipX,caught)
  const handY = mix(266-38*reach,tipY,caught)
  const h = 301
  if(!a.noSocks) socks(p,s.ambient??t,shake,c.gust,t)
  p.fade(ease(t,.51,.28), () => {
    p.hatch('M662 300 L742 296 L778 301 L733 310 L673 308 Z',4.8,-.35,1.22,'#3823119a')
  })
  stand(p,s.arrival?-.4:.47,730,302,t,0,0, () => {
    line(`M${belt-7} 278 L${first+8} ${h} L${first-3} ${h}
      M${belt+5} 278 L${739+4*pull} 305 L${727+4*pull} 305`,4)
    oval(first+1,h,6.85,2.38,C.ink,0,1,0)
    oval(731+4*pull,305,6.86,2.52,C.ink,0,1,0)
    line(`M${shoulder} ${neck} Q${shoulder+21} ${neck+10} ${belt+25} 264`,3.2)
    group(belt+24,265,.25+.14*sin((s.ambient??t)*3)+.41*beat(t,1.41,.2,1.77,.25)-.18*shake
      -.21*slack+.24*heave+.27*c.gust,1, () => {
      shape('M-11 -7 L12 -9 L13 10 L-11 11 Z','#f0d7b4',3)
      line('M-10 -2 L1 4 L12 -3',2.45)
      p.dot(1,4,1.67)
    })
    shape([shoulder-3,neck-3,belt-11,277,belt+10,281,shoulder+3,neck-3,shoulder-3,neck-3],C.cream,3.7)
    line(`M${shoulder} ${neck} Q${shoulder+2} 261 ${belt+18} 261`,3.15)
    for (const side of [-1,1]) {
      const up=side<0?wave:0
      const sway=sin(12*t)*up
      const x=mix(handX,shoulder-46,up)+5*sway-15*sin(PI*up)
      const y=mix(handY+side*6,neck-45,up)
      line(`M${shoulder} ${neck+4} Q${shoulder-27-23*up} ${y+side*2+9*(1-reach)+38*up} ${x} ${y}`,3.63)
      if(up>.34)palm(p,x,y,-.15+.37*sway,.82)
      else fist(p,x+side*2,y,PI-side*.44-2*up,C.cream,.78)
    }
    const turn = .22*pull+.16*strain-.13*glance-.12*feel-.19*slack+.15*heave-.26*nod-.17*wave
    const hx=shoulder+12*pull-11*feel,hy=neck-27
    const flag=c.k*max(beat(c.flag,0,.15,.68,.32),beat(c.u,15.11,.22,15.74,.22))
    const eye=sight(p,s,'walker',hx-6,hy,turn+.09,mix(mix(315,handX,glance),926,flag),
      mix(mix(230,handY,glance),167,flag)+c.horn*326)
    group(hx,hy,turn,1, () => {
      shape('M-28 1 C-29 -15 -17 -28 -1 -28 C16 -29 29 -16 29 1 C29 17 17 28 -1 28 C-18 29 -28 18 -28 1 Z',C.cream,3.84,1,.41)
      group(3,-28,.48*c.gust+.22*wave*sin(t*9),1,()=>{
        line(`M0 0 C-8 ${-11-5*shake} 8 -17 12 -10 Q14 -6 10 -6`,3.1)
      })
      const blink = beat(t%4.56,3.22,.065,3.32,.08)*c.k
      const turnTo = max(flag,eye.meet,eye.glance)
      const lookX=-7+turnTo*(6+4*eye.dx)
      p.eyes(lookX,0,7.36,eye.dx,eye.dy,max(eye.startle,blink),.18*strain+.27*heave,.09)
      line(`M${lookX-6} 12 Q${lookX} ${12+4*pull-5*strain-5*heave+3*wave} ${lookX+4} 12`,2.5)
      accent(p,1,-48,.09,max(shake,beat(t,1.47,.14,2.77,.25))*(1-(s.pack||0)))
    })
  })
}

function cup(p,t,s={t},held=false) {
  const {lift,sip,x,y,angle}=coffee(s)
  // During a sip the mug is drawn in front of Gold's body, just behind
  // the gripping hand. Hand it back to the separate paper layer at rest.
  if(held!==!!lift)return
  const { C,line,shape,oval,group }=p
  group(x,y,angle,.94, () => {
    shape('M-16 -11 Q-33 -14 -31 2 Q-29 10 -16 11 L-15 5 Q-26 5 -24 -2 Q-23 -5 -16 -4 Z',C.cream,3.3)
    shape('M-17 -13 L-16 17 Q0 25 17 17 L18 -14 Z',C.cream,3.5)
    oval(0,-14,17.4,5.4,C.white,3.2)
    oval(1.3*sip,-13,14.4-sip,3.2,C.ink,0,1,0)
    line('M-6 0 L-11 4 L-6 9 M2 -3 L-1 11 M8 -1 L13 3 L8 8',2.52)
    for (const sign of [-1,1]) {
      group(5*sign-7*sip,-24,.23*sin(t*2.35+sign)-.87*lift,.78+.12*sign-.16*sip, () => {
        line(`M0 0 C${7+4*sin(t*3+sign)} -10 -10 -11 0 -24`,2.45)
      })
    }
  })
}

// The same little path drives both the pencil tip and the ink. Leave
// room for two lifts between words and a quick arc to the next line.
function entry(p,row,q,draw=false) {
  const {ramp,ease,mix,line}=p
  const down=ramp(q,0,.08),up=ramp(q,.08,.17)
  const next=ease(q,.25,.07),word=ramp(q,.32,.35)
  const gap=row===2?0:ease(q,.67,.06)
  const tail=row===2?0:ramp(q,.73,.12)
  const end=11+(row===2?12:14)*word
  if(draw) {
    if(down)line(up?[-2,1,1,4,1+6*up,4-7*up]:[-2,1,-2+3*down,1+3*down],2.26)
    if(word)line([11,1,end,1],2)
    if(tail)line([29,1,29+5*tail,1],2)
    return
  }
  const reset=row===2?0:ease(q,.85,.15)
  const x=mix(-2+3*down+6*up,end+4*gap+5*tail,next)
  const y=mix(1+3*down-7*up,1,next)-4*sin(PI*next)-2*sin(PI*gap)
  return [263-3.1*row+mix(x,-5.1,reset),579+15*row+mix(y,16,reset)-8*sin(PI*reset)]
}

function tally(p,lines) {
  const { line,group }=p
  for (let i=0;i<3;i++) {
    const x=263-i*3.1,y=579+15*i
    line([x-3,y+5,x+36,y+5],1.28,'#b49a7e54')
    if(lines>i)group(x,y,0,1,()=>entry(p,i,lines-i,true))
  }
}

function notepad(p,lines,inHand=true,turn=0,leaf=3) {
  if(!turn&&(lines===0||lines===3))p.layer('plan:notes'+lines,()=>page(p,lines,0),[230,546,93,91],1.8)
  else page(p,lines,turn,leaf)
  if(inHand)fist(p,310,599,PI+.4,C.cream,.93)
}

function page(p,lines,turn,leaf) {
  const { C,line,group,shape }=p
  shape('M251 566 L311 567 L301 628 L237 629 Z',C.stone,3.3)
  shape('M258 564 L315 564 L304 625 L243 625 Z',C.white,3.65,1,.46)
  tally(p,lines)
  if(turn>0 && turn<1) {
    // The full page turns over the spiral. A little curl at the free
    // corner keeps it readable, even when it passes edge-on.
    const curl=sin(PI*turn)
    const h=cos(PI*turn)*(1-p.ease(turn,.73,.27))
    const x=258-15*max(0,h)+17*curl, y=565+60*h
    const d=`M258 565 L315 565 Q${x+62+7*curl} ${(565+y)/2} ${x+61} ${y-6*curl} Q${x+34} ${y+10*curl} ${x} ${y} Z`
    shape(d,h>0?C.white:'#f4e3cd',3.1)
    if(h>.11)group(258,565,0,1,()=>{
      p.ctx.transform(1,0,17*curl/60,h,0,0)
      p.ctx.translate(-258,-565)
      tally(p,leaf)
    })
    else line([x+3,y,x+56,y-5*curl],1.6,'#85614170')
  }
  for (let i=0;i<5;i++) {
    group(265+i*10.2,565,.14,1, () => line('M-2 5 C5 4 3 -12 -1 -10 Q-5 -9 -5 -2',3.3))
  }
}

export function notePose(p,s,a) {
  const { t }=s, { mix,ramp }=p
  const {ask,gold,k}=a.c
  const mug=coffee(s)
  const {v,fresh}=pageTime(s,a)
  const turning=fresh && v>-.55 && v<-.08 ? 1-k*(1-ramp(v,-.55,.47)) : 0
  const phase=ramp(v,0,1.43)
  // Going back to the easel, turn exactly the marks already made over
  // the spiral. A half-written word travels with that sheet of paper.
  const marks=fresh && v<=-.55 ? 3 : phase*3
  const pack=s.pack||0
  const leaf=turning?3:marks
  const turn=turning?mix(turning,1,pack):marks?pack:0
  const lines=pack?0:marks
  const ready=beat(v,-.21,.21,1.43,.27)*k*(1-pack)
  const writing=ready*(1-a.shake)*(1-mug.park)*(1-ask)
  const lift=sin(PI*ready)
  const row=min(2,Math.floor(phase*3))
  const [inkX,inkY]=entry(p,row,phase*3-row)
  const rest=1.6*sin(2.04*(s.ambient??t))
  const flick=sin(PI*turn)
  const tap=k*(beat(gold,.18,.085,.29,.12)+.64*beat(gold,.52,.09,.63,.1))
  const aim=ask*(1-mug.park)
  const tipX=mix(255+rest,inkX,ready)-lift*4+10*flick-21*a.shake
  const tipY=mix(598+rest,inkY,ready)-lift*8-27*flick+7*a.shake
  const x=mix(mix(tipX,340-3*tap,aim)+13*sin(PI*aim),241,mug.park)
  const y=mix(mix(tipY,518-19*tap-4*sin(8*t),aim)+6*sin(PI*aim),610,mug.park)+14*sin(PI*mug.park)
  const angle=mix(-1.02-.44*writing+.055*sin(phase*PI*7)-.14*lift-.99*aim-.27*tap-.42*flick,.34,mug.park)
  const handX=x+23*sin(angle), handY=y-23*cos(angle)
  return {x,y,angle,handX,handY,lines,leaf,turn,writing,aim,mug}
}

function writeNotes(p,s,n,lean,hop) {
  const { C,group,line,shape,mix }=p
  const { x,y,angle,handX,handY,lines,leaf,turn,mug,aim }=n
  const flick=sin(PI*turn)
  line('M266 569 Q303 558 310 599',4.2)
  notepad(p,lines,false,turn,leaf)
  fist(p,310+3*flick,599-23*flick,PI+.4+.39*flick,C.cream,.93)

  // Register the grip against the cup on the table, independent of the
  // reviewer's lean. Wrist and steam follow the same rising arc.
  const dx=mug.x+16-196, dy=mug.y+1+hop-622
  const reach=sin(PI*mug.reach)
  const hx=mix(handX,187+dx*cos(lean)+dy*sin(lean),mug.reach)
  const hy=mix(handY,628+dy*cos(lean)-dx*sin(lean),mug.reach)+13*reach
  line(`M187 590 Q${202-60*mug.reach+16*mug.lift+18*aim} ${626-17*mug.lift-7*aim} ${hx} ${hy}`,4.1)
  group(x,y,angle,1, () => {
    shape('M-5 -10 L-4 -51 Q0 -57 5 -51 L5 -10 L0 0 Z',C.gold,3.3)
    shape('M-4 -46 L-4 -51 Q0 -57 5 -51 L5 -46 Z',C.coral,2.4)
    line('M-3 -43 L4 -43 M-1 -39 L-1 -13',1.62,'#783818bd')
    shape('M-5 -10 L5 -10 L0 0 Z',C.stone,2.5)
    line([0,-3,0,0],3.1)
  })
  if(mug.lift)group(187,628,-lean,1,()=>{
    p.ctx.translate(-196,hop-622)
    cup(p,s.t,s,true)
  })
  fist(p,hx,hy,-.4-2.41*mug.reach)
}

function yellow(p,s,a) {
  const { t }=s, { ease, mix }=p
  const n=notePose(p,s,a)
  const { mug,aim,turn }=n
  const {u,k,horn,red}=a.c
  const peek = s.still?1:k*beat(t,2.02,.18,3.16,.19)
  const writing = max(n.writing,sin(PI*turn))
  const glance = max(k*beat(u,4.79,.13,5.02,.19)*(1-writing),mug.park)*(1-a.shake)
  const follow=max(aim,peek,k*beat(red,.12,.17,.77,.38),k*beat(u,18.49,.21,19.86,.22))
  const eyeX=mix(mix(mix(mix(a.tipX,276,writing),665,follow),486,horn),mug.x,glance)
  const eyeY=mix(mix(mix(mix(245,589,writing),523,follow),453,horn),mug.y-12,glance)
  const lean=.025*writing-.022*glance-.018*a.shake+sin((s.ambient??t)*2.86)*.006+.066*aim-.132*mug.reach+.119*mug.lift
  const hop=5*a.shake+3.8*aim
  p.fade(ease(t,.73,.32), () => {
    p.hatch('M72 624 L176 588 L272 606 L307 615 L200 643 L141 629 L79 633 Z',5.2,-.43,1.13,'#402614a3')
    p.hatch('M125 616 L245 603 L278 613 L177 637 Z',4.8,-.4,1.1,'#291c13a4')
    if(mug.lift>.05)p.oval(95,629,15,4,null,1.6,mug.lift,0,'#805e3790')
  })
  if(!a.noCup)stand(p,s.arrival?-.4:.81,97,624,t,0,0,()=>cup(p,s.ambient??t,s))
  stand(p,s.arrival?-.4:.72,196,622,t,lean,hop, () => {
    p.ctx.translate(9,-6)
    piece(p,'reviewer')
    face(p,s,'reviewer',eyeX,eyeY,.64+.36*peek+.39*horn,
      .11*writing+.29*follow,.08*writing+.09*aim,lean,hop,mug.sip)
    writeNotes(p,s,n,lean,hop)
  })
}

// The foreman answers Blue with a span the width of both arms. Only
// after holding that measurement does he look back at the drawing.
export function foremanPose(p,s,a) {
  const { t }=s, { ease,mix,ramp }=p
  const {u,red,k,tug}=a.c
  const free=ease(k,.41,.59)*(1-a.shake)
  const objection = k*beat(red,0,.1,.23,.22)
  const insist=k*max(beat(u,6.42,.19,7.03,.22),beat(u,13.43,.27,14.23,.33),
    beat(u,30.77,.16,31.54,.41),beat(red,.34,.15,.96,.29),beat(tug,.67,.16,1.08,.3))
  const look = s.still?1:max(beat(t,3.38,.16,4.45,.17),insist)*free
  const point = s.still?1:max(beat(t,3.54,.24,4.44,.32),insist)*free*(1-objection)
  const proud = k*beat(u,19.71,.19,20.49,.25)
  const emphasis = s.still?1:max(beat(t,3.67,.15,4.43,.32),insist*.85)*free
  const volunteer=free*beat(t,2.69,.29,3.43,.26)*(1-objection)
  const offer=max(volunteer,free*a.c.offer)*(1-point)
  const span=max(volunteer,free*beat(u,18.55,.29,19.61,.32))*(1-point)
  const hop = 5*proud+6*k*sin(PI*ease(t,2.54,.26))+10*objection+4*span
  const flight=ramp(t,2.24,.30)
  const spring=4*flight*(1-flight)
  const scale=.53+.47*ease(t,2.24,.15)
  const x=mix(869,650,ease(flight)),y=mix(682,656,flight)
  const tilt=.046*point-.066*proud+.008*sin((s.ambient??t)*2.43)*flight-.15*spring-.086*offer-.068*span+.093*objection
  return {u,hop,spring,scale,tilt,point,proud,emphasis,look,offer,span,volunteer,x,y,flight}
}

// Follow the same eight corners from the printed T to the living block.
// The crossbar rises first. Hold the foot on the baseline at y=682
// through the first three frames, right up to the spring to the left.
const print=[[-53,-24],[55,-24],[55,-10],[10,-10],[10,29],[-10,29],[-10,-10],[-53,-10]]
const outline=[print[5],print[6],print[7],...print.slice(0,5)]

function liftCorner(p,s) {
  const {t}=s
  const {mix,ease}=p
  const height=ease(t,2.12,.24),width=ease(t,2.24,.15)
  const depth=ease(t,2.13,.185)
  const bend=13*height*(1-width)
  const front=crew.red.front.map(([x,y],i)=>{
    const foot=i===4||i===5
    const [u,v]=print[i]
    return [mix(650+u,x,width)-(foot?0:bend),mix(656+v-29,y,foot?width:height)]
  })
  piece(p,'red',{front,dx:31*depth,dy:-20*depth})
  const wake=ease(t,2.19,.069)
  if(wake>0)p.group(mix(651,666,width)-bend,mix(610,536,height),.19*(width-1),.68+.32*width,()=>{
    p.ctx.translate(-666,-536)
    face(p,s,'red',260,173,.11,0,0,0,0,1-wake)
  })
}

function shadow(p,pose) {
  const {x,y,spring,flight}=pose
  const weight=p.ease(flight,.01,.9)
  if(!weight)return
  p.group(x-10*spring,y,0,.42+.58*weight,()=>{
    p.ctx.scale(1,1+.32*spring)
    p.fade((1-.63*spring)*p.ease(flight,.01,.25),()=>{
      p.hatch('M-96 -8 L-33 -30 L81 -9 L95 4 L38 19 L-37 11 Z',5,-.46,1.17,'#402614a3')
      p.hatch('M-85 -4 L22 -13 L53 -1 L31 11 L-32 7 Z',4.8,-.49,1.13,'#291c13ab')
    })
  })
}

function proposal(p,s,a,part='both') {
  const { t }=s, { C,line,ease,ramp,group,mix }=p
  const pose=foremanPose(p,s,a)
  const {u,hop,spring,tilt,point,proud,emphasis,look,offer,span,volunteer}=pose
  if(part!=='actor') group(869,653,0,1, () => {
    const d = 'M-75 3 L-62 3 M-56 3 L-45 3 M-38 3 L-32 3 L-29 13 M-27 21 L-24 29 M-17 29 L16 29 M24 29 L27 21 M29 13 L32 3 L39 3 M46 3 L57 3 M64 3 L75 3'
    line(d,3.15,C.ink,ramp(t,1.63,.24))
    // The roller swallows Red in the meeting and prints the block on
    // this very sheet. The ink waits there until Blue calls for help.
    if(t<=2.12){
      const edge=inkEdge(p,t)-653
      const mark=()=>p.shape(outline,C.red,3.85)
      if(edge>33)mark()
      else if(edge>-28)p.clip([-66,-31,66,-31,66,edge,-66,edge],mark)
    }
    p.fade(.14*emphasis, () => p.shape(outline,C.red,0))
    if(t>2.12)line(outline,3.85,C.ink)
    line([-9,29,10,29],3.1,C.ink,ramp(t,2.07,.05))
    accent(p,1,-37,-.14,emphasis)
  })
  if(part==='sketch'||t<=2.12)return
  shadow(p,pose)
  group(pose.x,pose.y-hop-56*spring,tilt,1,()=>{
    const landing=a.c.k*beat(t,2.5,.04,2.54,.083)
    if(landing)p.ctx.scale(1+.041*landing,1-.076*landing)
    p.ctx.translate(-650,-656)
    if(t<2.39)return liftCorner(p,s)
    piece(p,'red')
    const glance = max(a.c.offer,a.c.ask,a.c.k*beat(u,24.21,.24,25.39,.26))
    const contact=a.c.k*beat(t,2.23,.13,3.31,.24)
    const tx=mix(mix(mix(475,260,contact),243,glance),849,look)
    const ty=mix(mix(mix(234,173,contact),530,glance),638,look)
    face(p,s,'red',mix(tx,483,a.c.horn),mix(ty,465,a.c.horn),.11+.87*look+.6*offer,
      .33*proud+.32*a.c.horn,-.12*look-.085*offer,tilt,hop,landing)
    const arms=ease(t,2.39,.082)
    const left=mix(629,621-62*offer-60*span,arms)
    const high=mix(563,601-44*offer+13*span+5*offer*(1-volunteer)*sin(t*11),arms)
    line(`M629 563 Q${mix(629,571-11*proud+17*offer,arms)} ${574+28*offer-22*span} ${left} ${high}`,4.1)
    if(offer>.31)palm(p,left,high,-1.3+.16*sin(t*11),.99)
    else fist(p,left,high,.6,C.cream,.86*arms)
    const x=mix(703,707+74*point+130*span,arms), y=mix(575,611-8*point+10*span,arms)
    line(`M703 575 Q${mix(703,776-12*point-28*span,arms)} ${596+12*point+17*span} ${x} ${y}`,4.2)
    if(span>.31)return palm(p,x,y,1.26,.98)
    group(x,y,-.55+.87*point,arms, () => {
      if (point>.15) {
        const d=`M-4 -5 Q-1 -11 7 -6 L${9+13*point} -8 Q${16+13*point} -3 ${9+13*point} 0 L8 1 Q10 6 6 8 Q-1 11 -5 5 Q-10 -1 -4 -5 Z`
        p.shape(d,C.cream,3.16)
        line('M3 0 L9 1 M3 5 L8 5',2.1)
      } else fist(p,0,0,PI,C.cream,.86)
    })
  })
}

export function observers(p,s,a) {
  yellow(p,s,a)
  proposal(p,s,a)
}

export {crew,fist,socks,yellow,proposal,cup,notepad}
