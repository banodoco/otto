// The same six blocks, on a 100-unit pitch. The origin of each drawing is
// the pivot it turns about, usually just behind its eyes.
import { clamp, ease, mix } from '../paths.js'
import {gameGlove,playHand} from './org-game.js'

const { PI, sin, cos, abs, hypot, min, max } = Math
export const blocks = {
  red: {
    paint: ['#ff4a2d', '#ff9778', '#e23823'],
    rim: [[-150,-50],[150,-50],[150,50],[50,50],[50,150],[-50,150],[-50,50],[-150,50]],
    joints: 'M-50 -49 Q-49 -7 -50 49 M51 -49 L50 49 M-50 50 Q14 51 50 50',
    gaze: [0,5,21,-.16],
  },
  builder: {
    paint: ['#5288ff','#a3c2ff','#366ee6'],
    rim: [[-50,-100],[50,-100],[50,200],[-150,200],[-150,100],[-50,100]],
    joints: 'M-50 0 L50 0 M-50 100 C-20 99 0 101 49 100 M-50 100 L-49 199',
    gaze: [1,-41,20,-.16],
  },
  gold: {
    paint: ['#ffd528','#ffe987','#e8a713'],
    rim: [[-100,-100],[100,-100],[100,100],[-100,100]],
    joints: 'M-99 0 L99 0 M0 -100 Q-1 35 0 100',
    gaze: [2,-41,23,.09],
  },
  courier: {
    paint: ['#ffd127','#ffe87c','#efab12'],
    rim: [[0,-150],[100,-150],[100,50],[0,50],[0,150],[-100,150],[-100,-50],[0,-50]],
    joints: 'M0 -50 Q-1 -5 0 49 M0 -50 L99 -50 M-99 49 Q-40 51 0 50',
    gaze: [-1,0,23,-.19],
  },
  apprentice: {
    paint: ['#fff8e9','#fffef9','#e8d5be'],
    rim: [[-150,-150],[-50,-150],[-50,-50],[50,-50],[50,-150],[150,-150],[150,50],[-150,50]],
    joints: 'M-149 -50 L-50 -50 -50 49 M50 50 Q49 -3 50 -50 L149 -50',
    gaze: [0,1,22,-.13],
  },
  blue: {
    paint: ['#548bff','#a7c7ff','#356cdb'],
    rim: [[-150,-50],[50,-50],[50,-150],[150,-150],[150,50],[-150,50]],
    joints: 'M-50 -49 Q-48 -16 -50 49 M50 49 L50 -50 Q102 -49 149 -50',
    gaze: [1,-1,22,.15],
  },
}

// Cut the corners of the silhouette with the side of the pencil. The joints
// stop inside the heavier, continuous outline around the whole piece.
for (const part of Object.values(blocks)) {
  const rim = part.rim
  const path = []
  for (const [i,[x,y]] of rim.entries()) {
    const radius = 5.2 + sin(i*4.3 + x)*1.6
    const near = ([u,v]) => [x+Math.sign(u-x)*radius,y+Math.sign(v-y)*radius]
    const prev = rim[(i+rim.length-1)%rim.length]
    const next = rim[(i+1)%rim.length]
    path.push(i ? 'L' : 'M', ...near(prev), 'Q', x,y, ...near(next))
  }
  part.path = path.join(' ')+'Z'
  const xs=rim.map(pt=>pt[0]), ys=rim.map(pt=>pt[1])
  part.bounds = [min(...xs)-5,min(...ys)-5,max(...xs)-min(...xs)+10,max(...ys)-min(...ys)+10]
}

export function sides(p, who, angle) {
  // Project the edges towards a fixed light source, even mid-turn.
  const { rim, paint } = blocks[who]
  const dx = 22*cos(angle) - 16*sin(angle), dy = -16*cos(angle) - 22*sin(angle)
  for(const [i,[x,y]] of rim.entries()){
    const [u,v] = rim[(i+1)%rim.length]
    if((v-y)*dx - (u-x)*dy < 50) continue
    const d = [x,y,x+dx,y+dy,u+dx,v+dy,u,v,x,y]
    const east = ((u-x)*cos(angle)-(v-y)*sin(angle))/hypot(u-x,v-y)
    const sun = ease(east,.22,.59)
    p.shape(d,paint[sun===1?1:2],4.6)
    if(sun>0 && sun<1) p.fade(sun,()=>p.shape(d,paint[1],0))
    p.fade(1-sun,()=>p.hatch(d,4,-.92-angle,1.35,'#171113ac'))
  }
}

export function front(p, who) {
  const part = blocks[who]
  p.layer('org:'+who,()=>{
    p.shape(part.path,part.paint[0],0)
    // A little extra pigment collects against the rule on the downstroke.
    p.clip(part.path,()=>{
      p.line(part.path,12,'#71331316')
      const rim=part.rim
      for(const [i,[x,y]] of rim.entries()){
        const [u,v]=rim[(i+1)%rim.length]
        if(u>x) p.line([x+7,y+5,u-7,v+5],3,'#fff8dc65')
        if(u<x) p.line([x-9,y-6,x-34,y-5,x-58,y-5],2,'#73311633')
      }
    })
    p.line(part.joints,1.75,'#25160fc4')
    p.line(part.path,5.6)
  },part.bounds,1.25)
}

function blink(time,i){
  const phase = (time + i*2.568 + .14*i + 1.13) % (4.72 + i*.27)
  const shut = t=>ease(t,0,.067)-ease(t,.091,.105)
  return shut(phase-2.15) + (i===4 ? shut(phase-2.4) : 0)
}

function eye(p, half, lid, closed, lookX, lookY) {
  // Two uneven ovals, trimmed from the top. Keep the pupils in contact
  // with the lid on a sidelong glance, even under a very heavy frown.
  if(closed>.76) {
    p.line('M-18 2 Q-1 9 18 2',4.8)
    return
  }
  const h = 1-closed
  const high = -1-25*h*(1-lid)
  const low = 2+24*h
  const d = 'M-20 0 C-20 '+high+' 19 '+(high-1)+' 20 0 C20 '+low+' -19 '+(low+half)+' -20 0Z'
  p.shape(d,p.C.white,0,1,0)
  p.clip(d,()=>{
    const x=lookX*11.7-half*1.1, y=1+h*max(-11+15*lid,lookY*11)
    p.dot(x,y,8.5)
    p.dot(x+2.7,y-3.1,1.35,p.C.cream)
  })
  p.line(d,4.7)
}

export function head(who,angle) {
  const {gaze:[baseX,baseY,r,tilt]}=blocks[who]
  const side=who==='courier'?clamp(-angle*2/PI):0
  const x=baseX-side*24+sin(side*PI)*18, y=baseY-side*40+sin(side*PI)*18
  return [x,y,r,tilt]
}

export function face(p,s,who,block,mood) {
  const [bx,by,k,a] = block
  const [x,baseY,r,tilt]=mood.head||head(who,a)
  const y=baseY+(mood.nod||0)
  const {target,lid,frown,worry,surprise,tiltBy,brow} = mood
  const i=Object.keys(blocks).indexOf(who)
  const shut=s.still ? 0 : max(mood.focused ? 0 : blink(s.t,i),mood.shut||0)
  let dx=target[0]-(bx+k*x),dy=target[1]-(by+k*y)
  const n=max(48,hypot(dx,dy))
  dx/=n
  dy/=n
  if(s.pointer && !s.still){
    const u=s.pointer.x-(bx+k*x),v=s.pointer.y-(by+k*y), dist=hypot(u,v)
    const w=clamp(1.08-dist*.00096)*(1-.82*frown)*(mood.attention??1)
    dx=mix(dx,u/max(35,dist),w)
    dy=mix(dy,v/max(35,dist),w)
  }
  const angle=tilt+tiltBy
  const px=dx*cos(angle)+dy*sin(angle), py=dy*cos(angle)-dx*sin(angle)
  p.group(x+dx*2,y+dy*3,angle,r/20,()=>{
    for(const half of [-1,1]){
      const squint=clamp(lid+(half===1?.06:0)-surprise*.55)
      p.group(half*20.8,-half*.8,half*.034,1,()=>{
        eye(p,half,squint,half<0?max(shut,mood.wink||0):shut,px,py)
        const height=-27+8*squint-7*surprise+3*shut+half*brow
        const rise=half*(worry*6.7-frown*4.3)
        const arch=12*(1-frown)*(1-worry) + 2 - 5*worry
        p.line('M-13 '+(height-rise)+' Q-1 '+(height-arch)+' 14 '+(height+rise),4.6)
      })
    }
  })
}

export function glove(p,x,y,angle,kind,scale=1) {
  p.group(x,y,angle,scale,()=>{
    if(kind?.move)gameGlove(p,kind)
    else if(kind==='thumb'){
      p.shape('M-3 -5 C0 -10 3 -12 4 -24 C6 -33 17 -31 14 -11 L22 -11 Q30 -10 26 -3 Q30 2 24 6 Q25 16 11 14 Q-5 14 -3 -5 Z',p.C.white,4.2)
      p.line('M26 -3 Q10 -6 15 0 Q16 3 24 5',3)
    }else if(kind==='point'){
      p.shape('M-3 -3 Q-4 -9 6 -12 C5 -21 17 -21 15 -11 L34 -11 C43 -11 43 -2 32 -2 L21 -1 Q29 4 22 8 Q22 14 12 14 Q-5 13 -3 -3 Z',p.C.white,4.1)
      p.line('M21 -1 Q11 -2 15 4 Q16 6 22 7',2.8)
    }else if(kind==='open'){
      p.shape('M-5 0 C-11 -7 -9 -19 -3 -18 Q1 -17 -1 -11 Q9 -13 21 -20 C29 -22 31 -15 21 -9 C34 -16 39 -5 24 -1 C35 -4 35 6 22 9 Q3 15 -5 0 Z',p.C.white,4)
      p.line('M21 -9 L11 -5 M24 -1 L13 3',3)
    }else{
      p.shape('M-4 -1 C-5 -12 11 -16 23 -11 Q32 -8 25 -3 Q36 2 24 6 Q29 13 13 12 Q-2 12 -4 -1 Z',p.C.white,4.2)
      p.line('M25 -3 L14 -3 M24 6 L13 5',3.3)
    }
  })
}

function coffee(p,t,sip,splash,guard) {
  const {C,shape,oval,line} = p
  p.group(0,0,-.055*(1-guard)-.23*ease(sip,.59,.41),1,()=>{
    shape('M18 -9 Q42 -12 34 8 Q30 17 20 14',C.white,4)
    line('M20 -2 Q34 -4 22 7',3.2)
    shape('M-20 -17 Q-20 1 -18 21 Q0 29 20 21 L21 -16 Z',C.cream,4.2)
    oval(1,-17,21,6.6,C.white,3.8)
    oval(1,-16,16,3.2,C.ink,1)
    if(splash>0){
      p.group(-6,-16,0,splash,()=>{
        shape('M-8 0 Q-1 -1 -3 -12 Q-2 -17 1 -12 Q2 -2 14 0 Z',C.ink,0,1,0)
      })
      p.dot(-6-2*splash,-16-23*splash,3.25*splash)
    }
    line('M-8 0 L-14 5 -9 10 M3 -2 L-2 11 M9 0 L15 5 10 10',2.45)
    p.fade(.64*clamp(1-2*sip)*(1-splash),()=>{
      const drift=sin(2.2*t)
      p.group(-6,-29+2*sin(3.2*t),.21*drift,1,()=>line('M0 0 C8 -10 -10 -11 1 -24',2.55))
      p.group(6,-31+2*cos(3.7*t),.13*drift+.11*cos(3*t),.88,()=>line('M0 0 C10 -9 -5 -11 4 -21',2.6))
    })
  })
}

function pencil(p,angle) {
  const {C,shape,line}=p
  p.group(0,0,angle,1,()=>{
    shape('M-5 -46 L6 -46 L6 24 L0 38 L-5 24 Z',C.gold,3.6)
    shape('M-5 -44 L-5 -52 Q1 -57 6 -52 L6 -44 Z',C.coral,3.3)
    line('M-4 -39 L5 -39 M-4 -35 L6 -35',2.4)
    line([1,-31,1,22],1.45,'#9b6823')
    shape('M-5 24 Q1 21 6 24 L0 38 Z',C.stone,2.4)
    shape('M-2 33 L2 33 L0 38 Z',C.ink,2)
  })
}

// A hand is described by shoulder, two tangent handles, wrist and palm
// angle. The wrist follows its prop, so it can also take a letter mid-arc.
function interpolate(a,b,q) {
  return a.map((v,i)=>mix(v,b[i],q))
}

// Fold the elbow behind the cup on its way into the clear space above Blue.
function cupHand(guard) {
  const rest=[100,14,131,33,102,92,73,71,-2.67]
  if(!guard)return rest
  const cup=interpolate(rest,[100,-44,131,-29,212,-12,194,-57,-2.67],guard)
  const arc=guard*(1-guard)
  cup[2]-=100*arc
  cup[4]-=145*arc
  cup[7]+=18*arc
  return cup
}

export function onCup(x,y,{blocks,pose},small) {
  const [bx,by,k]=blocks.gold
  const hand=cupHand(pose.guard)
  const dx=(x-bx)/k-hand[6]+28,dy=(y-by)/k-hand[7]+10
  const pad=small?18:7
  return abs(dx)<36+pad&&abs(dy)<27+pad
}

// Keep the shoulder on its own piece. Move the elbow first, then the
// palm. A hand already on mail is constrained to its edge in arms().
function signal(pose,kind,who,side,life) {
  const {who:poked,tap,call,reply,meet,five,approve,surprise,t,page}=life
  const touch=who===poked?tap:0
  const right=side==='send'
  const reach=(amount,hand,elbow,gesture)=>{
    if(!amount)return
    for(let i=0;i<4;i++)pose[i+2]=mix(pose[i+2],elbow[i],ease(amount,0,.92))
    for(let i=0;i<3;i++)pose[i+6]=mix(pose[i+6],hand[i],amount)
    if(amount>.44)kind=gesture
  }
  if(who==='red'&&right){
    reach(approve,[153,98,.05],[138,156,167,139],'thumb')
    reach(touch,[167,85,-.95+.19*sin(17*t)],[142,166,160,119],'point')
  }else if(who==='builder'&&!right){
    reach(max(touch,.84*surprise),[-116,-11,-1.34],[-102,55,-130,36],'open')
  }else if(who==='courier'){
    if(right)reach(touch,[174,21,1.66],[191,92,203,60],'point')
    else if(page===1)reach(touch,[-146,13,-1.86],[-155,35,-170,86],'open')
  }else if(who==='apprentice'&&right){
    const wag=sin(14*t)*call+sin(16*t)*touch
    reach(max(call,touch),[139+7*wag,-82,-1.09+.39*wag],[135,47,159,-14],'open')
    reach(five,[144+29*meet,-65-12*meet,-1.48+.65*meet],[131,34,168,-9],'open')
  }else if(who==='blue'&&!right){
    reach(max(reply,touch),[-168,-67,4.53],[-144,-17,-182,-37],touch>.3?'point':'open')
    reach(five,[-147-8*meet,-65-11*meet,4.67-.77*meet],[-145,-17,-168,-18],'open')
  }
  if(life.game&&((who==='apprentice'&&right)||(who==='blue'&&!right))){
    playHand(life.game,who==='apprentice',reach)
  }
  return kind
}

export function arms(p,who,block,beat,mail) {
  const {u,catching,turn,brace,annoyed,shake,splash,sip,steam:t,wave} = beat
  const [bx,by,k,a]=block
  const wrist = (side,pose,kind='hold',prop=null) => {
    if(who==='courier'){
      // In a quarter-turn each shoulder slides around a re-entrant corner.
      // Route it through the middle tile, not through empty space.
      const turn=clamp(-a*2/PI)
      const left=side==='take'
      const x=left?mix(-94,17,ease(turn,0,.65)):mix(96,-42,ease(turn,0,.62))
      const y=left?mix(42,-91,ease(turn,.38,.62)):mix(-13,99,ease(turn,.38,.62))
      pose[0]=x*cos(a)-y*sin(a)
      pose[1]=x*sin(a)+y*cos(a)
    }
    if(beat.life&&u>.99)kind=signal(pose,kind,who,side,beat.life)
    const post=side==='send'&&mail?.spare?.who===who?mail.spare:mail?.[side]
    const q=post && post.who===who ? post.reach : 0
    if(q>0){
      const x=(post.x-bx)/k,y=(post.y-by)/k
      const [x0,y0]=pose
      const sign=side==='send'?1:-1
      const bend=(post.flex||0)*(1-ease(abs(x-x0),30,77))
      pose=interpolate(pose,[x0,y0,x0+sign*(50-31*bend),y0+42+9*bend,
        x-sign*(37-23*bend),y+16+23*bend,x,y,sign===1?-.06:PI-.06],q)
      if(post.grip){pose[6]=x;pose[7]=y}
    }
    if(who==='apprentice'&&side==='take'&&beat.pluck)kind=beat.pluck(pose,kind)
    if(beat.wrist) return beat.wrist(side,pose,q>.12?'open':kind,prop)
    const [x0,y0,x1,y1,x2,y2,x,y,ang]=pose
    p.line('M'+x0+' '+y0+' C'+[x1,y1,x2,y2,x,y].join(' '),5.25)
    if(prop)p.group(x,y,0,1,prop)
    if(q>0 && post.grip && !beat.release) return // its glove is drawn in front of the envelope
    glove(p,x,y,ang,q>.12?'open':kind)
  }
  switch(who){
    case 'red': {
      const wrong=clamp(-a*2/PI)
      const hips=[-48,73,-145,104,-103,115,-60,125,.52]
      const steady=[47,79,141,96,109,117,61,125,2.7]
      const left=interpolate(hips,[-48,-6,-93,-52,-103,-12,-113,23,1.9],wrong)
      const right=interpolate([48,85,145,145,195,113,193,35-.2*shake,-.26],
        [146,-9,195,-27,206,-3,212,29,1.5],wrong)
      wrist('take',left,wrong>.3?'open':'hold')
      wrist('send',interpolate(right,steady,u),turn<.45&&u<.55?'thumb':wrong>.3?'open':'hold')
      break
    }
    case 'apprentice': {
      for(const sign of [-1,1]){
        const raise=catching*96 + wave*10 + (sign<0?79*beat.cue:0)
        const reach=brace*14
        const held=[sign*53,20,sign*97,17,sign*(118+reach),-18-raise*.4,
          sign*(96+brace*14),-3-raise+sign*6+shake*.45,-1.35-sign*.64+annoyed*.4]
        const ready=sign<0 ? [-94,-19,-125,-38,-140,23,-98,21,-.19] :
          [72,15,110,28,112,-25,92,-52+wave*4,-.95]
        wrist(sign<0?'take':'send',interpolate(held,ready,u),sign<0&&u>.65?'hold':'open')
      }
      if(beat.life?.meet>.8)p.line('M184 -128 L177 -144 M199 -130 L202 -152 M213 -126 L222 -138',
        3.9,p.C.ink,ease(beat.life.meet,.8,.2))
      break
    }
    case 'builder':
      wrist('take',interpolate([-50,-71,-82,-170,-126,-139,-127,-100,1.56],
        [-48,15,-109,3,-126,62,-62,68,.09],u))
      wrist('send',interpolate([49,25,86,39,42,71,22,69,2.87],
        [49,41,98,57,98,90,94,105,1.41],u))
      break
    case 'courier':
      wrist('take',interpolate([-95,42,-134,101,-113,144,-83,150,.22],
        [-91,-16,-161,15,-111,82,-77,73,-.22],u))
      wrist('send',interpolate([99,-13,110,16,76,45,65,41,3.54],
        [121,45,166,45,195,94,155,96,2.47],u))
      break
    case 'blue':
      wrist('take',interpolate([-129,31,-162,-17,-117,-53,-105,-47,1.4],
        [-91,-40,-156,-106,-162,-53,-158,-26,1.7],u))
      wrist('send',interpolate([127,-6,170,54,112,45,91,46,3],
        [130,20,151,88,71,62,81,21,-1.98],u),u>.48?'open':'hold')
      break
    case 'gold': {
      const pen=interpolate([-97,19,-130,76,-75,92,-52,60,-.6],
        [-93,31,-133,75,-81,91,-63,68,-.56],u)
      const note=beat.life?.note||0
      pen[6]-=35*note
      pen[7]-=27*note
      wrist('take',pen,'hold',() => pencil(p,.54+.24*brace-.07*sin(2.4*t)-.58*note))
      const guard=beat.guard||0
      const hand=cupHand(guard)
      const cup=interpolate(hand,[96,22,157,52,86,36,44,12,-2.83],sip)
      cup[6]+=9*sin(PI*sip)
      cup[7]+=shake*(1-guard)-2.6*sin(t*1.86)*(1-sip)*u
      wrist('send',cup,'hold',()=>p.group(-41,-10+8*ease(sip,.59,.41),0,1,()=>coffee(p,t,sip,splash,guard)))
      break
    }
  }
}

// Both chapters use these folds. The tab hinges about the top seam,
// disappears edge-on, and then shows its lighter reverse behind the note.
export function jacket(p,w,open,front) {
  const {C,shape,line}=p
  const h=-29+35*cos(PI*open)
  if(!front) {
    shape('M-44 -29 Q-2 -31 43 -29 L45 27 Q-22 30 -44 28 Z',C.red,w)
    if(open>.42) {
      shape([-44,-28,-4,h,2,h,43,-29,41,20,-42,20,-44,-28],C.coral,w*.82)
      line('M-42 -26 Q1 -29 41 -27',1.8,'#932b24')
      shape([-40,-25,40,-26,38,10,-39,9,-40,-25],'#d33723',0)
    }
    return
  }
  shape('M-44 -29 L-6 2 Q-1 6 6 3 L43 -29 L45 27 Q-22 30 -44 28 Z',C.red,w)
  line('M-42 26 L-8 1 M9 0 L42 25',w*.529,'#7c241d')
  if(open<.5) {
    shape('M-43 -28 Q-1 -30 43 -29 L6 '+(h-3)+' Q0 '+(h+3)+' -6 '+(h-2)+' Z','#ff7859',w*.784)
    line('M-35 -24 L6 -24',w*.39,'#fff5ceaa')
  }
}

// Each half is a flap 36 units across, from the top outside corner
// to the centre of the sheet. The ink turns over with the paper.
export function memorandum(p,left,checked) {
  if(left)p.line('M7 10 L28 10 M8 18 L23 18 M8 26 L27 26',2.45,'#4c352b')
  else p.line('M28 17 L20 25 Q16 17 7 8',4.3,p.C.ink,checked)
}

// On the first offer the note appears between the fingers. The wrist
// turns from its hanging pose while the glove keeps its natural size.
export function hold(p,hand,sending,a,q) {
  const turn=hand.who==='builder'?1.41:2.47
  const angle=sending?mix(turn,a,ease(q,0,.76)):PI+a
  glove(p,hand.x,hand.y,angle,'hold',max(.8,q))
}

export function envelope(p,mail){
  const {x,y,a,q,send,take,accent}=mail
  if(q<=0)return
  p.group(x,y,a,q,()=>{
    jacket(p,5.1,mail.open||0,false)
    if(mail.paper>0)p.clip([-41,-83,41,-83,41,19,-41,19,-41,-83],()=>{
      p.group(0,6-57*mail.paper,0,1,()=>{
        p.shape([-36,0,36,0,36,46,-36,46,-36,0],'#fff2dc',4.15)
        p.line([0,0,0,46],2.65,'#442d24')
        for(const sign of [-1,1])p.group(sign*36,0,0,1,()=>{
          p.ctx.scale(-sign,1)
          memorandum(p,sign<0,mail.checked)
        })
      })
    })
    jacket(p,5.1,mail.open||0,true)
    if(accent>0)p.fade(accent,()=>{
      p.line('M-20 -44 L-33 -62 M-2 -49 L-4 -73 M16 -47 L26 -63',4.6)
    })
  })
  for(const hand of [send,take]){
    if(hand.grip)hold(p,hand,hand===send,a,q)
  }
}
