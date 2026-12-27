import { ease, mix, ramp } from '../paths.js'
import { envelope, hold, jacket as pocket, memorandum } from '../scenes/org-actors.js'
import { board, easel, book, header, caption, landscape, traveler, boat, river, surfaceAt } from '../scenes/vision-board.js'
import { present } from '../scenes/vision-conversation.js'
import { presenter } from '../scenes/vision.js'

const { PI, sin, cos, min, max } = Math

// Take the weight on the glove already under the seam. A scroll can
// interrupt a toss too, in which case the closer palm catches it first.
function holder({send,take}) {
  if(take.grip)return take
  if(send.grip)return send
  return send.reach>=take.reach ? send : take
}

export function letterAt(u, origin, [bx,by,bk]=[490,691,1.02]) {
  const arm = origin && holder(origin)
  const thrower = arm ? arm.who : 'apprentice'
  const side = !arm ? 0 : arm===origin.take ? 1 : -1
  const release = arm ? .134 : .157
  const sill = by-58*bk
  // In the opening stack the apprentice fishes the note out of the
  // notch in its head. One short dip, then both fists punch straight up.
  const lift = t=>{
    const dip = ease(t,0,.065)
    const move = arm ? ease(t,.061,.239) : ease(t,.073,.249)
    const arc = sin(PI*move)
    const dx = arm ? origin.x+side*18*dip : bx+7*bk
    const dy = arm ? origin.y+32*dip : by-bk*(16+95*ease(t,.005,.046)-21*ease(t,.05,.031))
    const tilt = arm ? origin.a+.23*side*dip : .125*dip
    const size = arm ? mix(origin.q,1,dip) : .93
    return {
      x:mix(dx,512,move)-(side>0?47:14)*arc,
      y:mix(dy,345,move)-(arm?50:34)*arc,
      a:mix(tilt,-.095,move)-(side>0?.29:.16)*arc,
      k:mix(size,2.38,ease(t,.104,.217)),
    }
  }
  const note = lift(u)
  const slip = ease(u,.369,.319)
  const k = note.k-1.1*slip
  const x = note.x-314*slip
  const y = note.y+35*slip-22*sin(slip*PI)
  const a = note.a+.095*slip-.24*sin(slip*PI)
  const open = mix(origin?.open||0,1,ease(u,.115,.173))-ease(u,.382,.143)
  const paper=origin?.paper||0
  const gather = ease(u,.246,.243)
  const focus = [mix(x,553,gather),mix(y,202,gather)]
  let mail
  if (u<.325) {
    const palm = u<=release?note:lift(release)
    const hand = (h,sign)=>{
      if(h && h!==arm){
        const follow = 1-ease(u,.022,.092)
        const reach = h.reach*(1-ease(u,.021,.141))
        return {...h, reach, grip:h.grip && u<.026,
          x:h.x+follow*(x-origin.x+sign*53*(k*cos(a)-origin.q*cos(origin.a))),
          y:h.y+follow*(y-origin.y+sign*53*(k*sin(a)-origin.q*sin(origin.a))),
        }
      }
      const grab = ease(u,0,arm ? .052 : .047)
      const unfurl = ease(u,release,.066)
      const hold = 1-ease(u,release+.066,.102)
      const edge = 53*palm.k
      const px = palm.x+sign*(edge*cos(palm.a)+unfurl*(arm?40:29))
      const py = palm.y+sign*edge*sin(palm.a)-unfurl*(arm?4:20)
      return {
        who:thrower, sign, grip:(h?.grip || grab===1) && u<release,
        reach:mix(h?.reach||0,1,grab)*hold, flex:h?.flex,
        x:h ? px+(1-grab)*(h.x-origin.x-sign*53*origin.q*cos(origin.a)) : px,
        y:h ? py+(1-grab)*(h.y-origin.y-sign*53*origin.q*sin(origin.a)) : py,
        press:grab*hold, unfurl,
      }
    }
    mail = {send:hand(origin?.send,arm?-1:1),take:hand(origin?.take,arm?1:-1)}
    if(origin?.spare)mail.spare=hand(origin.spare,-1)
  }
  const checked=origin?.checked?mix(origin.checked,1,ease(u,0,.136)):origin?.checked
  return {x,y,a,k,open,paper,checked,gather,focus,mail,thrower,sill}
}

function picture(p,s,hit) {
  const flow = ease(s.t,2.76,.52)*present(s)
  const surface = surfaceAt(s.t,flow)
  landscape(p,s.t,true)
  river(p,s.t,surface,flow)
  traveler(p,s.t,s)
  boat(p,s,hit,surface,flow)
}

// The backs of the folded wings lie against one another as the note
// comes out. Each passes edge-on before exposing the face of the sheet.
function flaps(p,u,v,checked) {
  for (const [i,start,span] of [[1,.332,.077],[2,.291,.082]]) {
    const shut = 1-ease(u,start,span)
    if(shut<=0)continue
    const hinge = v[0][i], foot = v[1][i], edge = 3-i
    const over = sin(PI*shut)
    const top = [mix(hinge[0],v[0][edge][0],shut*.5),mix(hinge[1],v[0][edge][1],shut*.5)-25*over]
    const bottom = [mix(foot[0],v[1][edge][0],shut*.5),mix(foot[1],v[1][edge][1],shut*.5)-14*over]
    const pane = [hinge,top,bottom,foot,hinge]
    p.shape(pane,'#fff2dc',2.2,1,.46,'#825336')
    p.hatch(pane,5,-.87,1.05,'#72563755',over)
    p.line([top,bottom],2.7,'#442d24')
    if(checked!==undefined)p.group(...hinge,0,1,()=>{
      p.ctx.transform((top[0]-hinge[0])/36,(top[1]-hinge[1])/36,
        (foot[0]-hinge[0])/46,(foot[1]-hinge[1])/46,0,0)
      memorandum(p,i===1,checked)
    })
  }
}

// Two wings fold out from the center panel. The horizontal fold has its
// own lag. A moving crease leans towards us, then straightens under the clip.
function page(p,u,letter,s,hit,back) {
  const {C,shape,line} = p
  const {x,y,k,a,gather} = letter
  const out = ease(u,.156,.257)
  const turn = ease(u,.359,.326)
  const hinge = (start,span)=>sin(PI*.5*ease(u,start,span))
  const left = hinge(.409,.216), right = hinge(.373,.203)
  const down = hinge(.462,.217)
  const lead = mix(29-57*letter.paper,-37,out)
  const cx = mix(x-lead*k*sin(a),542,gather)
  const cy = mix(y+lead*k*cos(a),191,gather)
  const spin = a*(1-gather) + .053*sin(gather*PI)
  const w = mix(36*k,90,gather), h = mix(23*k,69,gather)
  const bend = sin(turn*PI)
  function corner(col,row) {
    const wing = col===0?left:col===3?right:0
    const fold = sin(wing*PI), bottom = row===2
    const ax = col===0?1:col===3?2:col
    const ay = bottom?1:row
    const localX = (2*ax-3)*w, localY = (2*ay-1)*h
    const px = cx+localX*cos(spin)-localY*sin(spin)
    const py = cy+localX*sin(spin)+localY*cos(spin)
    const across = (ax+(col-ax)*wing)/3
    const dn = (ay+(bottom?down:0))/2
    const endX = mix(338+537*across,270+550*across,dn)
    const endY = mix(50-4*across,395+7*across,dn)
    const xx = mix(px,endX,turn)+((col-ax)*wing*178)*(1-turn)
    const yy = mix(py,endY,turn)+(bottom?down*155:0)*(1-turn)
    return [xx+fold*(1-dn*2)*9 + (bottom?sin(PI*down)*9:0),
      yy - 42*fold + (ax===1? -15:7)*bend + (ay===1 ? 18*bend*(bottom?1-down:1) : 0)]
  }
  const v = Array.from({length:3},(_,j)=>Array.from({length:4},(_,i)=>corner(i,j)))
  const outline = [...v[0],v[1][3],...v[2].slice().reverse(),v[1][0],v[0][0]]
  const depth = ease(u,.582,.105)
  if(depth>0) {
    const [xa,ya] = v[0][3], [xb,yb] = v[2][3], [xc,yc] = v[2][0]
    shape([xc,yc,xc+17*depth,yc+12*depth,xb+8*depth,yb+13*depth,xb,yb,xc,yc],'#ebd7bd',3.9)
    const edge = [xb,yb,xa,ya,xa+11*depth,ya+16*depth,xb+8*depth,yb+13*depth,xb,yb]
    shape(edge,'#ecdbc7',4)
    p.hatch(edge,5,-.92,1.1,'#53312655')
  }
  shape(outline,C.cream,4.35,1,.4)
  flaps(p,u,v,letter.checked)
  for(const [i,t] of [[0,left],[2,right]]) {
    if(t<=0||t>=1)continue
    const area = [v[0][i],v[0][i+1],v[1][i+1],v[2][i+1],v[2][i],v[1][i],v[0][i]]
    p.fade(.64*sin(PI*t),()=>{
      shape(area,'#edd3ae',0)
      p.hatch(area,5,-.88,1.08,'#80613e70')
    })
  }
  if(down>0 && down<1) {
    const hem = [...v[1],...v[2].slice().reverse(),v[1][0]]
    p.fade(sin(PI*down),()=>shape(hem,'#eedabc',0))
  }
  if(back) {
    // On the return trip the drawing stays on the letter all the way
    // into the pocket. Both banks have to clear the last horizontal fold.
    const zoom = min(1,(v[0][3][0]-v[0][0][0])/543,(v[2][1][1]-v[0][1][1])/345)
    const x = (v[0][0][0]+v[0][3][0]+v[2][0][0]+v[2][3][0])/4
    const y = (v[0][1][1]+v[2][1][1])/2
    p.clip(outline,()=>p.group(mix(x,570,down),mix(y,225,down),spin,zoom,()=>{
      p.ctx.translate(-570,-225)
      picture(p,s,hit)
    }))
  }
  for(const [i,t] of [[1,left],[2,right]]) {
    if(t>0) line([v[0][i],v[1][i],v[2][i]],2.25,'#966f43c0',1-ease(turn,.82,.18))
  }
  if(down>0) line(v[1],2,'#966f43bf',1-ease(down,.72,.28))
  if(gather>0 && left<1) {
    const ridge = v[0][1]
    p.group(...ridge,spin,1,()=>{
      const folded = 1-ease(u,.397,.05)
      for(let j=0;j<3;j++)
        line([16,16+13*j,75-j*11,16+13*j],2.65,'#8361469b',gather*(1-left)*(1-folded))
    })
  }
  if(u>.536) {
    const [ax,ay] = v[0][0]
    p.group(ax,ay,.035*bend,1,()=>{
      p.ctx.translate(-338,-50)
      header(p,ramp(u,.536,.242),0)
    })
  }
}

function jacket(p,u,letter,origin,front) {
  const {C,group,shape,line} = p
  const {x,y,a,k,open,mail} = letter
  if(k<=0 || u>=.696)return
  const seat = ease(u,.527,.169)
  if(seat>0 && front) {
    // The four corners flatten to the red cover under the presenter's feet.
    const corners = [[-44,-29],[43,-29],[45,27],[-44,28]]
    const target = [[143,381],[201.62,366.83],[254.38,376.65],[196.72,389.86]]
    const cover = corners.map(([dx,dy],i)=>[
      mix(x+k*(dx*cos(a)-dy*sin(a)),target[i][0],seat),
      mix(y+k*(dx*sin(a)+dy*cos(a)),target[i][1],seat),
    ])
    const [l,r,b,c] = cover
    const thick = ease(seat,.15,.85)
    if(thick>0) {
      // The seam stretches into a spine. Keep both page edges attached
      // to the very corners that just came down from the fold.
      const ll = [l[0]-2*thick,l[1]+22*thick]
      const cc = [c[0]+thick,c[1]+23*thick]
      const bb = [b[0]-thick,b[1]+22*thick]
      const spine = 'M'+l.join(' ')+' q'+(-6*thick)+' '+(10*thick)+' '+(-2*thick)+' '+(22*thick)+' L'+cc.join(' ')+' q'+(-5*thick)+' '+(-10*thick)+' '+(-thick)+' '+(-23*thick)+' Z'
      shape([l,ll,cc,bb,b,c,l],C.red,3.8)
      shape([c,b,bb,cc,c],C.cream,3.5)
      for (let j=1;j<=3;j++) {
        const dx = (b[0]-c[0])*(j===3?.6:.91)
        const dy = (b[1]-c[1])*(j===3?.6:.91)
        line([c[0]+4,c[1]+j*5*thick,c[0]+dx,c[1]+dy+j*5*thick],1.2,'#4e3827')
      }
      shape(spine,C.red,3.6)
      p.hatch(spine,4.7,-1.02,1.3,'#4d30262e')
    }
    shape([...cover,l],C.red,3.8)
    p.fade(thick,()=>shape([...cover,l],C.coral,0))
    const mid = [mix(l[0],b[0],.57),mix(l[1],b[1],.57)]
    p.fade(1-seat,()=>{
      shape([l,mid,r,l],C.coral,3.5)
      line([b,mid,c],2.5,'#7c241d')
    })
    return
  }
  if(seat>0)return
  group(x,y,a,k,()=>{
    const w=5.1/max(1,k)**.76
    pocket(p,w,open,front)
    if(!front)return
    const accent = (origin?.accent||0)*(1-ease(u,.005,.117))
    if(accent>0)p.fade(accent,()=>line('M-20 -44 L-33 -62 M-2 -49 L-4 -73 M16 -47 L26 -63',4.6))
  })
  if(front && mail)for(const h of [mail.send,mail.take]) {
    if(h.grip)hold(p,h,h.sign ? h.sign<0 : h===mail.send,a,min(1.05,k))
  }
}

function library(p,u,letter) {
  const {C,group} = p
  for (const [j,[x,y,a,k,col,top]] of [
    [124,431,.039,1.07,C.blue,C.sky],[132,406,-.012,1.02,C.gold,C.sun],
  ].entries()) {
    const q = ease(u,.514+j*.039,.188-.024*j)
    if(q<=0)continue
    const jump = sin(PI*q)
    const px = x+k*58
    group(mix(letter.x,px,q),mix(letter.y-6,y,q)+7*jump,-.22*(1-q),.46+.54*q,()=>{
      p.ctx.translate(-px,-y)
      book(p,x,y,a,k,col,top)
    })
  }
  if(u>=.696)book(p,143,381,.004,.96,C.red,C.coral)
}

const locked = .851
function open(p,letter,u,s,hit,back) {
  if (u<.685)return page(p,u,letter,s,hit,back)
  // The landing is quiet until the pointer meets the first bank.
  // Backward, the boat and its current stay on the page throughout.
  const sweep = ramp(u,.834,.115)+.1*sin(PI*ease(u,.826,.059))
  const drawing = back ? s : {...s,t:mix(-.13,s.t,sweep)}
  if (u>=locked) {
    // Reuse the seated scene's easel as soon as the legs settle. Keep
    // its upper-left corner out so we can finish writing “you.” by hand.
    p.clip([0,202,256,202,256,0,1000,0,1000,800,0,800,0,202],()=>board(p,drawing,hit))
    return
  }
  const legs = ease(u,.685,.11) + .088*sin(PI*ease(u,.775,.076))
  const clip = ease(u,.685,.096)
  easel(p,{bare:true,legs,clip})
  const mark = ease(u,.701,.094)
  header(p,ramp(u,.536,.242),mark+.1*sin(PI*mark))
  if(back || u>.834)picture(p,drawing,hit)
}

// The whole silhouette lies flat across the red cover. The crease runs
// from heel to heel, so the width stays constant as the strut snaps up.
function pop(p,u,s,hit) {
  if(u<=.674)return
  const rise = ease(u,.752,.149)
  const over = sin(PI*ease(u,.869,.06))
  const tap = sin(PI*ease(u,.802,.089))
  const height = sin(rise*PI*.5)+.095*ease(u,.674,.036)*(1-rise)+.057*over-.076*tap
  const lean = .28*(1-rise)**2-.032*over
  const lift = sin(PI*rise)
  if(lift>.001) {
    const hinge = [201-65*lean,379-65*height]
    const foot = [150+32*ease(rise,.64,.36),378]
    const crease = [176+4*rise,384-4*rise]
    const tab = [foot,hinge,[194+9*lift,379],foot]
    const wing = [foot,hinge,crease,foot]
    p.fade(min(1,2.4*lift),()=>{
      p.shape(tab,p.C.stone,2.9)
      p.hatch(tab,5,.82,1.5,'#9b79518e')
      p.shape(wing,p.C.cream,2.45)
    })
  }
  const extend = ease(u,.768,.105)+.11*sin(PI*ease(u,.853,.076))
  p.group(198,379,0,1,()=>{
    p.ctx.transform(1,0,lean,height,0,0)
    p.ctx.translate(-198,-379)
    presenter(p,s.t,hit,extend,s)
  })
  caption(p,ramp(u,.821,.128))
}

export function message(p,letter,origin,u,s,hit,back) {
  if (origin && u<.104) {
    // Keep a half-open flap and its pencil marks in their original
    // coordinates during the wind-up, including on an interrupted pass.
    const accent = (origin.accent||0)*(1-ease(u,.005,.117))
    envelope(p,{...letter,...letter.mail,accent,q:letter.k})
    return
  }
  if (!origin && u<.053) {
    const {sill} = letter
    p.clip([0,0,1000,0,1000,sill,0,sill],()=>{
      jacket(p,u,letter,origin,false)
      jacket(p,u,letter,origin,true)
    })
    return
  }
  if (u<.685) jacket(p,u,letter,origin,false)
  if(u>.156 || letter.paper>0) {
    // Load the fold, then let the full width of the sheet spring upright.
    // The leg pivots are in the same frame so the feet brace against it.
    const lean = sin(PI*ease(u,.381,.324))
    const spring = sin(PI*ease(u,.688,.114))-.37*sin(PI*ease(u,.802,.065))
    p.group(555,408,-.047*lean+.011*spring,1,()=>{
      p.ctx.transform(1,0,.053*lean-.021*spring,1-.112*lean+.022*spring,0,0)
      p.ctx.translate(-555,-408)
      if(u<.28) {
        // Hide the trailing edge inside the pocket until it clears the fold.
        const {x,y,k,a} = letter
        const edge = [[-41,-83],[41,-83],[41,19],[-41,19],[-41,-83]]
        const pocket = edge.map(([dx,dy])=>[
          x+k*(dx*cos(a)-dy*sin(a)),y+k*(dx*sin(a)+dy*cos(a)),
        ])
        p.clip(pocket,()=>open(p,letter,u,s,hit,back))
      } else open(p,letter,u,s,hit,back)
    })
  }
  if (u>.514 && u<locked)library(p,u,letter)
  jacket(p,u,letter,origin,true)
  pop(p,u,s,hit)
}
