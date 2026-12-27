// The pivot and scale on the easel side are in the vanishing plane of
// each seat. The Z has the same eight corners once it turns on its side.
import { mix, clamp, ease } from '../paths.js'
import { arms, blocks, face, front, glove, head, sides } from '../scenes/org-actors.js'
import { crew as seats, block, rounded, watch, pencil, fingers, pad, reviewer } from '../scenes/vision-crowd.js'

const { PI, sin, cos, max, min, atan2 } = Math
const meet = {
  builder:    [185, 559, .631, .095, .57, -74,  66, -.22, .09],
  courier:    [428, 539, .59,  .082, .53,  17, -86,  .12, .15],
  apprentice: [726, 576, .57,  .063, .68,  49, -54, -.13, .17],
  blue:       [838, 707, .645, .115, .49,   1,  -3,  .08, .11],
  gold:       [298, 686, .615, .029, .60,  -5, -12, -.065, .08],
  red:        [558, 670, .66,  .008, .71,   0,   0,  .62, .18],
}

export function approach(who, f, u) {
  const name = who==='gold' ? 'reviewer' : who==='blue' ? 'note' : who
  const [tx,ty,unit,first,end,across,up,tilt,shrink] = meet[who]
  const throwing = who===f.thrower
  const start = throwing ? .151 : first
  const [bx,by,bk,ba] = f.blocks[who]
  const turn = who==='courier' ? PI/2 : 0
  const q = ease(u,start,end-start), arc = sin(PI*q)
  const land = sin(PI*ease(u,end,.116))
  let x = mix(bx,tx,q)+across*arc
  let y = mix(by,ty,q)-up*arc - land*(who==='red'?16:7)
  let a = (ba+turn)*(1-q)
  if(who!=='red')a += tilt*arc + .048*land*Math.sign(tilt)
  let k = mix(bk,unit,q)-shrink*arc
  const early = clamp((420-f.blocks.courier[0])/280)
  const relay = clamp((352-f.blocks.gold[1])/178)
  let push = 0
  if(throwing) {
    // Put the weight on the heels. The toes leave the ground only once
    // the glove is clear of the seam.
    const dip = ease(u,0,.065)-ease(u,.065,.064)
    const spring = sin(PI*ease(u,.078,.152))
    y += (who==='apprentice' ? 3 : 12)*dip - 16*spring
    a += (who==='courier' && bx>500 || who==='red' ? -1 : 1)*(.055*dip-.066*spring)
  }
  if (who==='red') {
    // Let go of the top rung. Bank hard to clear the rising letter, dart
    // back between two rows and catch against the floor on one corner.
    const dive = clamp((560-by)/200)
    const flank = (throwing?ease(u,.136,.186):ease(u,.012,.31))-ease(u,.306,.202)
    const tuck = sin(ease(u,.306,.31)*PI)
    const catchUp = sin(ease(u,.418,.213)*PI)
    const stacked = clamp((by-452)/100)
    push = clamp((325-by)/160)
    x += ((806-mix(bx,tx,.41))*flank+tuck*(53-94*relay)-26*catchUp)*dive
    x -= 101*stacked*sin(ease(u,.184,.365)*PI)
    // When the chart is in pairs the T has to hurdle the apprentice.
    // In a missed catch it springs clear of the departing coffee cup.
    y -= 92*stacked*sin(ease(u,.169,.213)*PI)
    y -= 82*early*clamp((by-180)/142)*sin(ease(u,.018,.295)*PI)
    y -= (92*arc*(1-q)+35*tuck)*dive
    a += dive*(.51*flank-.35*tuck) + .07*land - stacked*.15*arc
    k -= dive*(.068*flank+.082*tuck)
    const top = (150*Math.abs(sin(a))+50*cos(a)+16)*k+13
    y += max(0,top-y)*ease(u,0,.068)
  } else if (who==='gold' && bx>380) {
    // In a shuffled org the square can start at the far side of the room.
    const high = clamp((390-by)/210)
    const hop = early*(1-high)*sin(PI*ease(u,.151,.239))
    y -= arc*(-61+259*high) + 146*hop
    x -= arc*(102+75*high) - 114*early*(1-high)*(ease(u,.036,.16)-ease(u,.195,.121))
    k -= arc*.185+.099*hop
  } else if (who==='courier' && bx<430) {
    const dodge = (1-relay)*sin(PI*ease(u,.158,.241))
    x += arc*(121-80*relay)-61*dodge
    y -= arc*(147-88*relay)+18*dodge
    k -= arc*.066
  } else if (who==='courier') {
    const pods = clamp((356-by)/110)
    x += arc*68*pods
    y += arc*51*pods
    k -= arc*.105*pods
  } else if (who==='apprentice') {
    // Duck under the red cap and spring back up after its trailing edge.
    const duck = sin(ease(u,.314,.367)*PI)
    x += (61+18*relay)*duck
    y += 38*duck
  } else if (who==='builder') {
    x -= early*(1-relay)*14*arc
    y -= early*(1-relay)*193*arc
  }
  if(who==='courier') {
    // Let the throwing hand hang in clear paper for an extra beat.
    if(throwing && bx>500)x += 37*sin(PI*ease(u,.1,.237))
    if(f.thrower==='apprentice') {
      const dodge = clamp((225-Math.abs(bx-495))/142)
      x -= 166*dodge*sin(PI*ease(u,.02,.372))
    }
  }
  const yaw = ease(u,start+.102,end-start-.15)
  const sourceAngle = (ba+turn)*(1-q)
  return { who,name,tx,ty,unit,turn,q,arc,land,yaw,x,y,k,a,end,u,sourceAngle,push,throwing }
}

function polygon(p,d,draw) {
  const {tx,ty,x,y,a,k,unit} = d
  p.group(x,y,a,k/unit,()=>{
    p.ctx.translate(-tx,-ty)
    draw()
  })
}

export function corner(d,i) {
  const {who,name,tx,ty,unit,yaw:q} = d
  const {rim} = blocks[who]
  const [x,y] = seats[name].front[i]
  const [u,v] = rim[who==='courier' ? (i+1)%rim.length : i]
  return who==='courier' ? [mix(tx+v*unit,x,q),mix(ty-u*unit,y,q)] :
    [mix(tx+u*unit,x,q),mix(ty+v*unit,y,q)]
}

function solid(p,d) {
  const {who,name,a,tx,ty,unit,yaw:q} = d
  const {paint} = blocks[who]
  const seat = seats[name]
  const vertices = seat.front.map((_,i)=>corner(d,i))
  const dx = mix(unit*(22*cos(a)-16*sin(a)),seat.depth[0],q)
  const dy = mix(unit*(-16*cos(a)-22*sin(a)),seat.depth[1],q)
  const palette = q<.5 ? paint : seat.paint
  const w = mix(5.6*unit,4.2,q)
  for(const [i,[x,y]] of vertices.entries()) {
    const [r,s] = vertices[(i+1)%vertices.length]
    if ((s-y)*dx<=(r-x)*dy+.01) continue
    const top = r-x>20
    const edge = [[x,y],[x+dx,y+dy],[r+dx,s+dy],[r,s]]
    const path = rounded(edge)
    p.shape(path,palette[top?1:2],w*.89)
    if(!top) p.hatch(path,mix(4*unit,4.1,q),-.92-a,1.19,'#251917ad',1,4)
    else p.hatch(path,3.8,-.78-a,1.4,'#fffdf63e',q)
  }
  const path = rounded(vertices)
  p.shape(path,palette[0],0,1,who==='apprentice'?.6:1)
  p.clip(path,()=>{
    p.line(path,11,'#6d341219')
    for(const [i,[x,y]] of vertices.entries()){
      const [r,s] = vertices[(i+1)%vertices.length]
      if(r-x>30)p.line([x+5,y+5,r-8,s+4],3,'#fff9e451')
    }
    const seams = 1-ease(q,0,.37)
    if(seams>0) p.group(tx,ty,-d.turn,unit,()=>p.line(blocks[who].joints,1.75,'#25160fc4',seams))
  })
  p.line(path,w)
}

export function body(p,d,pass='all') {
  if (d.yaw<=0) {
    p.group(d.x,d.y,d.a-d.turn,d.k,()=>{
      if(pass!=='front') sides(p,d.who,d.a-d.turn)
      if(pass!=='sides') front(p,d.who)
    })
  } else polygon(p,d,()=>d.yaw<1 ? solid(p,d) : block(p,d.name))
}

// The apprentice has to look around a re-entrant corner. Slide the pair
// left before lifting them, so even the whites never escape the silhouette.
function gaze(p,d,s,mood,letter,goal) {
  const {who,name,a,turn,tx,ty,unit,x,y,k,u,end} = d
  const [ox,oy,r,tilt] = head(who,a-turn)
  const [hx,hy,hr,ha] = seats[name].head
  const attention = d.throwing ? ease(u,0,.072) : ease(u,.015,.122)
  const swap = {blue:.371,courier:.462,builder:.562,red:.651,apprentice:.61,gold:.498}[who]
  const blink = who==='gold'||who==='apprentice' ? 0 :
    ease(u,swap-.043,.039)-ease(u,swap+.006,.062)
  const scan = ease(u,end-.132,.232)
  const lx = mix(letter[0],goal.targetX,scan)
  const ly = mix(letter[1],goal.targetY,scan)
  const q = ease(u,.135,swap-.143)
  const side = who==='apprentice'
  const px = mix(ox,(hx-tx)/unit,side?ease(q,0,.43):q)
  const py = mix(oy,(hy-ty)/unit,side?ease(q,.51,.49):q)
  const spin = a-d.sourceAngle
  const ax = px*cos(spin)-py*sin(spin), ay = py*cos(spin)+px*sin(spin)
  if (u<swap) {
    const look = {
      ...mood, head:[ax,ay,mix(r,hr/unit,q),mix(tilt,ha,q)+spin],
      target:[mix(mood.target[0],lx,attention),mix(mood.target[1],ly,attention)],
      attention:(mood.attention??1)*(1-attention), shut:max(blink,(mood.shut||0)*(1-attention)),
      surprise:mix(mood.surprise,d.arc*.91,attention),
      tiltBy:mood.tiltBy*(1-attention), frown:mood.frown*(1-attention),
      worry:mood.worry*(1-attention), lid:mood.lid*(1-q),
    }
    p.group(x,y,0,k,()=>face(p,{...s,t:s.t+min(u,.28)},who,[x,y,k,a-turn],look))
  } else {
    polygon(p,d,()=>watch(p,name,lx,ly,max(blink,goal.blink*scan),
      (name==='reviewer'?.9*goal.ask:.5*goal.listen)*scan,
      name==='note'?.26*goal.write*scan:0, goal.listen*.12*scan))
  }
}

const clasp = {
  builder:[180,582,-.26,22],
  courier:[426,547,-.17,26],
  apprentice:[688,546,.19,27],
}
function poseFor(d,side,goal,high) {
  const sign = side==='send'?1:-1
  const {who,u,end} = d
  if (clasp[who]) {
    const [x,y,a,r] = clasp[who]
    const arm = []
    const w = 4-6*goal.lift
    for(const [dx,dy] of [[r,36],[r,52],[8,29],[5,w]]) {
      arm.push(x+sign*dx*cos(a)-dy*sin(a),y+sign*dx*sin(a)+dy*cos(a))
    }
    return [...arm,a-sign*.26-PI/2]
  }
  if(who==='red') {
    const listen = ease(high.t,1.22,.21)-ease(high.t,2.32,.27)
    const up = ease(high.t,.81,.37)*(1-(sign<0?.90:.28)*listen)
    const lift = sin(PI*ease(u,.085,end-.025))
    const reach = 85 - 22*up + 13*lift + 3*goal.lift
    const x = 554+sign*reach
    const y = 723+sign*8-49*up-63*lift-6*goal.lift
    return [551+sign*31,718+sign*4,551+sign*52,722-14*lift,x-sign*16,y+18*lift,
      x,y,sign*(.92-.51*up)-PI/2]
  }
  if (who==='blue') {
    const x = 831 + goal.write * (4*sin(high.t*34)-6)
    const y = 737 + goal.write * (1.9*sin(high.t*47)-6)
    return sign<0 ? [766,715,748,739,751,753,764,752,-.12] :
      [873,711,869,750,855,754,x,y,2.6]
  }
  return sign<0 ? [246,710,249,731,260,731,278,714,-.51] :
    [344,719,385,743,408,750,428,732,2.88]
}

function gesture(p,d,beat,letter,goal,high) {
  const {mail} = letter
  const {who,tx,ty,unit,a,turn,x,y,k,u,end} = d
  const q = ease(u,.099,end-.104)
  const close = ease(q,.56,.41)
  const seated = who==='gold' ? ease(u,end-.01,.259) : 1
  if (who==='gold' && q===1) {
    const {cup} = goal
    polygon(p,d,()=>reviewer(p,high.t,goal.ask*seated,goal.lift*seated,{
      ...cup, reach:mix(1,cup.reach,seated), tilt:cup.tilt*seated, sip:cup.sip*seated,
      cx:mix(397,cup.cx,seated), cy:mix(732,cup.cy,seated),
    }))
    return
  }
  function wrist(side,pose,kind,prop) {
    const target = poseFor(d,side,goal,high)
    const low = []
    const open = side==='send'
    const hand = (open && mail?.spare?.who===who ? mail.spare : mail?.[side])
    const own = hand?.who===who
    const acting = own && hand.press || 0
    const spin = mix(d.sourceAngle,a,own?hand.reach:0)
    for(let i=0;i<8;i+=2){
      low.push(tx+unit*(pose[i]*cos(spin)+pose[i+1]*sin(spin)),ty+unit*(pose[i+1]*cos(spin)-pose[i]*sin(spin)))
    }
    const path = low.map((v,i)=>mix(v,target[i],q))
    const pump = d.rock*(open?1:-1)*(1-close)
    if(clasp[who]) {
      // Pump the arms in opposition. The give in the upper arms stops
      // as the hands come together, a moment after the heels settle.
      path[3] += 9*pump
      path[4] += 12*pump
      path[6] += 15*pump
      path[7] -= 16*pump
    } else if (who==='gold') {
      path[7] += open ? 6*pump : -11*pump
      path[4] += 6*pump
    }
    if(who==='courier' && !open) {
      // Round the inside corner of the Z before dropping the shoulder.
      path[0] = mix(low[0],target[0],ease(q,0,.52))
      path[1] = mix(low[1],target[1],ease(q,.34,.66))
    }
    if(who==='apprentice' && !open){
      path[6] -= sin(PI*q)*30
      if(d.throwing)path[6] -= 18*sin(PI*ease(u,.273,.158))
      path[7] += sin(PI*q)*30
      path[4] -= sin(PI*q)*36
    }
    if(who==='apprentice' && open) {
      const greet = ease(u,.063,.095)-ease(u,.192,.128)
      path[6] += greet*13
      path[7] -= greet*21
    }
    if(who==='blue' && !open) {
      path[3] += sin(PI*q)*37
      path[5] += sin(PI*q)*12
    }
    // Work back from the seam through the moving shoulder. Keep the
    // wrist fixed in space while its owner starts the first stride.
    function pin(px,py) {
      const dx = (px-x)/(1+d.press), dy = (py-y)/(1-d.press)
      return [tx+unit*(dx*cos(a)+dy*sin(a))/k,ty+unit*(dy*cos(a)-dx*sin(a))/k]
    }
    let touch = 0
    if(who==='red') {
      const fling = (open?1:-1)*sin(PI*q)
      const tuck = ease(u,.338,.145)-ease(u,.52,.109)
      path[2] += fling*(7-10*tuck)
      path[4] += fling*(23-34*tuck)
      path[6] += fling*(31-57*tuck)
      path[7] -= sin(PI*q)*25+9*tuck
      if(!open && d.push>0) {
        // Bat the empty envelope towards the books. Keep the fingers
        // open in the space it leaves as the cap banks underneath.
        touch = d.push*(ease(u,.241,.077)-ease(u,.445,.11))
        const c = cos(letter.a), h = sin(letter.a)
        const swing = ease(u,.404,.068)
        const [px,py] = pin(mix(letter.x+letter.k*(44*c-14*h)+25,x-136,swing),
          mix(letter.y+letter.k*(44*h+14*c),y-71,swing))
        path[2] = mix(path[2],tx-94,touch)
        path[3] = mix(path[3],ty+98,touch)
        path[4] = mix(path[4],px+13,touch)
        path[5] = mix(path[5],py+33,touch)
        path[6] = mix(path[6],px,touch)
        path[7] = mix(path[7],py,touch)
      }
    }
    if(acting>0) {
      const [px,py] = pin(hand.x,hand.y)
      const sign = hand.sign
      const scoop = who==='apprentice'
      path[2] = mix(path[2],path[0]+sign*(scoop?28:7),acting)
      path[3] = mix(path[3],path[1]+(scoop?6:34),acting)
      path[4] = mix(path[4],px+sign*(scoop?32:36),acting)
      path[5] = mix(path[5],py+33,acting)
      path[6] = mix(path[6],px,acting)
      path[7] = mix(path[7],py,acting)
      const lower = sin(PI*ease(u,.189,scoop ? .136 : .113))
      if(scoop) {
        path[6] += sign*8*lower
        path[7] += 53*lower
      } else if(who==='courier' && !open) {
        path[6] -= 16*lower
        path[7] += 45*lower
      }
    }
    const wx = path[6], wy = path[7]
    const start = pose[8]-a
    const delta = target[8]-start
    const wave = who==='apprentice' && open ? sin(45*u)*.39*d.run*(1-close):0
    let angle = start+atan2(sin(delta),cos(delta))*q+wave
    if(touch||acting) {
      const aimed = touch ? -PI+.71*ease(u,.403,.061) :
        -PI/2-hand.sign*(who==='apprentice'?.32:.93)-.08*hand.unfurl
      const turn = aimed-angle-a
      angle += atan2(sin(turn),cos(turn))*max(acting,touch)
    }
    const held = own && hand.grip && hand.reach>0
    const w = mix(5.25*unit,4,q)
    polygon(p,d,()=>{
      // The nib varies with distance along a stroke. Draw in the
      // original actor's units so its arm stays registered at the cut.
      if(who!=='blue'||open||close<1) {
        const arm = []
        for(let i=0;i<8;i+=2) {
          const dx = (path[i]-tx)/unit, dy = (path[i+1]-ty)/unit
          arm.push(dx*cos(spin)-dy*sin(spin),dy*cos(spin)+dx*sin(spin))
        }
        p.group(tx,ty,-spin,unit,()=>p.line('M'+arm[0]+' '+arm[1]+' C'+arm.slice(2).join(' '),w/unit))
      }
      if(prop) {
        if(who==='gold' && !open && q>.44) {
          pencil(p,wx,wy,.54-1.18*q)
        } else {
          const scale = mix(unit,open?1:.69,q)
          p.group(wx,wy,open?-a:-1.18*q-a*(1-q),scale,prop)
        }
      }
      if(held)return
      if(who==='blue' && q>.5) {
        const take = ease(q,.5,.5)
        if(open) p.group(wx,wy,1.8*(1-take),take,()=>pencil(p,0,0,.87+.13*goal.write*sin(high.t*13)))
        else p.group(wx,wy,-.65*(1-take),take,()=>{
          p.ctx.translate(-764,-752)
          pad(p,goal.write,high.t)
        })
        if(!open && take>.55) return
      }
      if(acting>.1 || touch>.16) {
        const size = mix(mix(unit,.49,q),unit*1.14/k,max(touch,acting))
        glove(p,wx,wy,angle,'open',size)
      } else if(clasp[who] && close>.74) {
        p.group(wx,wy-4,angle+PI/2,1,()=>p.oval(0,0,4.3,8.3,null,3.3))
      } else if (who==='red' && q>.258) {
        p.group(wx,wy,angle+PI/2,1,()=>p.line('M0 0 Q-8 -3 -9 -12 M0 0 Q-1 -8 0 -17 M0 0 Q7 -3 9 -11',3.8))
      } else if (q>.78) fingers(p,wx,wy,angle)
      else glove(p,wx,wy,angle,kind,mix(unit,.49,q))
    })
  }
  arms(p,who,[x,y,k,a-turn],{...beat,wrist},mail)
}

export function animate(p,d,low,high,mood,letter,beat,goal) {
  gesture(p,d,beat,letter,goal,high)
  gaze(p,d,low,mood,d.look,goal)
  const {who,push,x,y,a,k,u,land} = d
  if(who==='red') {
    const run = push*sin(PI*ease(u,.102,.218))
    if(run>0) p.group(x,y,a,k,()=>p.line('M-216 -24 Q-194 -27 -167 -20 M-195 -4 L-169 -2',4.4,p.C.ink,run))
    const snap = push*sin(PI*ease(u,.373,.11))
    if(snap>0) p.group(letter.x,letter.y,letter.a,letter.k,()=>{
      p.line('M50 4 L58 -7 M55 11 L68 6',1.8,p.C.ink,snap)
    })
    if(land>0) p.line('M495 762 L479 750 M491 776 L466 777 M620 776 L635 767',3.3,p.C.ink,land)
  } else if(who==='builder') {
    const look = max(1-ease(high.t,.68,.2),goal.lift)*ease(u,.602,.107)
    if(look>0) p.group(80,507,-.56,.3+.7*look,()=>p.line('M-6 -5 L-15 -18 M1 -9 Q0 -11 1 -28 M9 -6 L16 -21',3.3,p.C.ink,look))
  } else if(who==='gold' && !goal.cup.sip) {
    const down = sin(PI*ease(u,.633,.122))
    if(down>0)p.line('M437 741 L449 733 M441 750 L458 749',3.3,p.C.ink,down)
  }
}
