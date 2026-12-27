import { drift, gust } from './world-weather.js'

// The islands share a stone yard, a nursery and (judging by the number of
// lunch tables) a remarkably successful supplier of striped parasols.
const { abs, sin, cos, PI, hypot, max, min, round } = Math
export const tau = 2 * PI
export const sides = [-1, 1]

export function random(seed) {
  let n = 1 + (seed * 23471 | 0)
  return () => (n = (Math.imul(n, 1664525) + 1013904223) >>> 0) / 4294967296
}

// For the little engraved marks, too fine for a full pencil stroke.
export function nib(p, d, w = 1, col = p.C.ink, closed = '') {
  const c = p.ctx
  c.lineCap = c.lineJoin = 'round'
  if (typeof d === 'string') {
    const path = new Path2D(d)
    if (closed) { c.fillStyle = closed; c.fill(path) }
    if (w) { c.lineWidth = w; c.strokeStyle = col; c.stroke(path) }
  } else {
    c.beginPath()
    c.moveTo(d[0], d[1])
    for (let i=2; i<d.length; i+=2) c.lineTo(d[i],d[i+1])
    if (closed) { c.closePath(); c.fillStyle = closed; c.fill() }
    if (w) { c.lineWidth = w; c.strokeStyle = col; c.stroke() }
  }
}

export function plank(p,d,c,w=1.5) {
  p.shape([...d,d[0],d[1]],c,w)
}

export function mirror(p,dir) {
  if (dir < 0) p.ctx.scale(-1,1)
}

export function foot(p,x,y,w,h=w*.25) {
  const {oval}=p
  oval(x+2,y,w,h,'#603a1a39',0,1,0)
  const n=round(w*.32)
  if(!n)return
  const c=p.ctx
  c.beginPath()
  for(let i=0;i<n;i++) {
    const u=i/n, a=x-w*.9+w*2*u
    c.moveTo(a,y+h*.89*sin(PI*u))
    c.lineTo(a+h*1.63,y-h*.81*sin(PI*u+.26))
  }
  c.lineCap='round'
  c.lineWidth=.67
  c.strokeStyle='#4b2f24c0'
  c.stroke()
}

function tiles(p,d,rand) {
  const top = [...d,d[0],d[1]]
  p.shape(top,p.C.cream,1.52)
  let left=1e3, right=0, low=0, high=800
  for(let i=0;i<d.length;i+=2){
    left=min(left,d[i]); right=max(right,d[i])
    high=min(high,d[i+1]); low=max(low,d[i+1])
  }
  p.clip(top,()=>{
    const c=p.ctx
    const width=right-left,height=low-high
    // Gaps in the warm sepia grid keep the paving out of the way of faces.
    for(const dir of sides) {
      c.beginPath()
      for(let x=left-2.5*height;x<right+height*2.5;x+=22+rand()*8) {
        for(let y=0;y<height;y+=21) {
          if(rand()<.31)continue
          const a=x+y*dir*2.5, len=8+rand()*11
          c.moveTo(a,high+y)
          c.lineTo(a+len*dir*2.5,high+y+len)
        }
      }
      c.lineWidth=.6
      c.strokeStyle='#c7805366'
      c.stroke()
    }
    const sand=new Path2D(), clay=new Path2D()
    for(let i=0;i<width*height*.008;i++) {
      const x=left+width*rand(), y=high+height*rand()
      const pigment=rand()<.7?sand:clay
      pigment.rect(x,y,.4+rand()*1.7,.35+rand()*.63)
    }
    c.fillStyle='#d18b565e'
    c.fill(sand)
    c.fillStyle='#fbbc8063'
    c.fill(clay)
  })
}

// The two extending quays reuse their engraved surfaces. Paint the
// pigment in local coordinates so the origin stays pinned to its stone.
function cladding(p,d,col,down,tint) {
  const c=p.ctx
  const x=Math.min(d[0],d[2]),y=Math.min(d[1],d[3])
  c.save()
  c.translate(x,y)
  c.beginPath()
  c.moveTo(d[0]-x,d[1]-y)
  for(let i=2;i<8;i+=2)c.lineTo(d[i]-x,d[i+1]-y)
  c.closePath()
  const soft=down&&tint<1
  if(soft){c.fillStyle=col;c.fill()}
  c.fillStyle=p.texture('world:stone:'+(soft?'start':col),()=>{
    if(!soft){
      p.ctx.fillStyle=col
      p.ctx.fillRect(0,0,85,130)
    }
    const rand=random(down?290:185)
    const rect=[0,0,85,0,85,130,0,130,0,0]
    p.hatch(rect,down?2.36:2.9,down?1.77:1.39,.66,down?'#28120ca2':'#863a1880')
    for(const ink of ['#5c240b6b','#fff8e6d9']){
      const dust=new Path2D()
      for(let i=0;i<376;i++)dust.rect(rand()*85,rand()*130,.6+rand()*.7,.5+rand()*.85)
      p.ctx.fillStyle=ink
      p.ctx.fill(dust)
    }
  },85,130,1.6)
  c.fill()
  c.lineWidth=1.15
  c.strokeStyle=p.C.ink
  c.stroke()
  c.restore()
}

// Build a broken coastline from a surveyed front edge. Each quay block
// projects down to its own footing. Slabs near the camera expose two courses.
export function pier(p,front,back,depth=21,base=0,course=front,tint=1) {
  // Keep the number of blocks and the colour of each stone fixed while
  // the two landings unfold. Dust stays on its own block throughout.
  const rand=random(course[0]+course[1])
  const travel=course!==front
  const blocks=[]
  for(let n=2;n<front.length;n+=2) {
    const x=front[n-2], y=front[n-1], dx=front[n]-x, dy=front[n+1]-y
    const span=course[n]-course[n-2]
    const count=max(1,round(hypot(span,course[n+1]-course[n-1])/(base?35:23)))
    for(let i=0;i<count;i++) {
      const x0=x+dx*i/count, x1=x+dx*(i+1)/count
      const y0=y+dy*i/count, y1=y+dy*(i+1)/count
      blocks.push([x0,y0,x1,y1,abs(span)/count])
    }
  }
  const facing=(x,y,u,v,h,col,seed,w)=>{
    const d=[x,y,u,v,u,v+h,x,y+h,x,y]
    if(travel){
      cladding(p,d,col,seed,tint)
      if(!seed)nib(p,[x+1,y+1.4,u-1,v+1.4],1,'#fffae5')
      return
    }
    p.shape(d,col,1.15)
    p.hatch(d,seed?2.36:2.9,seed?1.77:1.39,.66,seed?'#28120ca2':'#863a1880')
    p.clip(d,()=>{
      const count=w*h*.068
      const light=new Path2D(), dark=new Path2D()
      for(let i=0;i<count;i++) {
        const a=rand(), b=rand()
        const left=x+a*(u-x), up=y+(v-y)*a+h*b
        const pigment=rand()<.5?dark:light
        pigment.rect(left,up,.6+rand()*.7,.5+rand()*.85)
      }
      p.ctx.fillStyle='#5c240b6b'
      p.ctx.fill(dark)
      p.ctx.fillStyle='#fff8e6d9'
      p.ctx.fill(light)
    })
    nib(p,[x+1,y+1.4,u-1,v+1.4],1,'#fffae5')
  }
  if(base) {
    for(const [x,y,u,v,w] of blocks) {
      const h=base+depth-2+rand()*6
      let color=rand()<.35?(rand()>.42?'#f55432':'#f8bd0f'):'#aa9580'
      if(tint<1){
        const v=parseInt(color.slice(1),16)
        const ch=(start,b)=>round(start+tint*(((v>>b)&255)-start))
        color='rgb('+ch(206,16)+','+ch(178,8)+','+ch(156,0)+')'
      }
      facing(x,y,u,v,h,color,true,w)
      nib(p,[x,y+depth+1,u,v+depth+1],2,'#24130099')
    }
  }
  for(const [x,y,u,v,w] of blocks) {
    const dark=abs(u-x)<abs(v-y) || v<y-8
    facing(x,y,u,v,depth+(base?4*rand():0),dark?'#ead3c1':'#f9e3ce',false,w)
    if (dark&&!travel) p.hatch([x,y,u,v,u,v+depth,x,y+depth],3.7,-.54,.6,'#341d1566')
  }
  if(travel){
    const floor=[...front,...back,front[0],front[1]]
    const x=front[0]-15,y=front[1]-184
    p.clip(floor,()=>p.group(x,y,0,1,()=>{
      p.layer('world:paving',()=>tiles(p,[-2,-2,440,-2,440,387,-2,387],random(318)),[0,0,437,385],1.36)
    }))
    p.line(floor,1.52)
  }else tiles(p,[...front,...back],rand)
}

// Branches and leaf clusters have a distinct, repeatable silhouette per tree.
function crown(p,x,y,w,h,rand,bush) {
  const lobes=round(w*.21)+7, part=tau/lobes
  const xy=(a,r)=>[x+w*cos(a)*r,y+h*sin(a)*r]
  const point=xy(-.4,.87)
  let d='M'+point.join(' ')
  for(let i=0;i<lobes;i++) {
    const a=part*(i+1)-.4
    const e=i===lobes-1?point:xy(a,.78+.18*rand())
    d+=' C'+xy(a-part*.89,1.03+rand()*.16).join(' ')+' '+xy(a-part*.16,1.04+rand()*.16).join(' ')+' '+e.join(' ')
  }
  d+='Z'
  const color=bush?['#c9cb52','#acbb42','#c3cb6a']:['#e3df75','#b9ce65','#e6de5e']
  p.shape(d,color[Math.floor(rand()*3)],1.46)
  p.clip(d,()=>{
    const dark='#60612279'
    for(let i=0;i<7;i++){
      const a=i/6*2.9-.38
      const [u,v]=xy(a,.98)
      p.oval(u,v,w*(.22+.24*rand()),h*(.27+.23*rand()),dark,0,1,0)
    }
    const n=w*h*.38
    const dots=[new Path2D(),new Path2D(),new Path2D()]
    const marks=[new Path2D(),new Path2D(),new Path2D()]
    for(let i=0;i<n;i++){
      const a=rand()*tau, r=Math.sqrt(rand())
      const [u,v]=xy(a,r), sun=((x-u)/w+(y-v)/h)*.48
      const col=rand()+sun*.67>.82?0:rand()>.55?1:2
      if(rand()<.38) {
        const stroke=marks[col]
        stroke.moveTo(u-.6,v+.88)
        stroke.lineTo(u,v-.31)
        stroke.lineTo(u+.72,v+.38)
      } else {
        const dot=dots[col],size=.28+.59*rand()
        dot.moveTo(u+size,v)
        dot.arc(u,v,size,0,tau)
      }
    }
    const c=p.ctx, colors=['#fff5b7','#313012','#6b6813']
    c.lineWidth=.76
    for(let i=0;i<3;i++){
      c.fillStyle=c.strokeStyle=colors[i]
      c.fill(dots[i])
      c.stroke(marks[i])
    }
  })
}

export function lawn(p,x,y,w=20){
  const rand=random(x+y)
  p.oval(x,y,w,w*.24,'#adab447d',0)
  for(let i=0;i<w*.68;i++){
    const u=x+w*(rand()*2-1),v=y+3*rand()-1.5,h=1+rand()*3.8
    const col=i%3?'#424318':'#7a801a'
    nib(p,[u-2.2,v-h,u,v,u+2,v-h*.83],.88,col)
    if(i%4===0){
      p.dot(u+2,v-h*.83,1.34,p.C.white)
      p.dot(u+2,v-h*.83,.68,p.C.gold)
    }
  }
}

function poplar(p,x,y,h,rand){
  const w=h*.17
  const leaf='M'+x+' '+(y-h)+' q'+w+' 0 '+(w*1.17)+' '+(h*.59)+' q0 '+(h*.22)+' '+(-w)+' '+(h*.24)+' q'+(-1.3*w)+' 0 '+(-1.17*w)+' '+(-h*.27)+' Q'+(x-w)+' '+(y-h)+' '+x+' '+(y-h)+'Z'
  p.shape(leaf,'#afc148',1.37)
  p.clip(leaf,()=>{
    p.shape([x+2,y-h,x+w*2,y-h,x+w*2,y,x-5,y], '#68742a84',0)
    for(let i=0;i<h*1.26;i++)p.dot(x-w+rand()*w*2,y-h*rand(),rand()*.6+.32,rand()<.4?'#f7efb1':'#4c511d')
  })
  p.line([x,y,x,y-h*.51],2.96)
  p.line([x,y,x,y-h*.45],1,'#a67a42')
  for(const a of sides)nib(p,[x,y-h*.28,x+w*.69*a,y-h*.48],1.22)
}

export function tree(p,x,y,h,bush=false,kind='oak') {
  const rand=random(x*3+y*5+h), w=h*(bush?.86:.455+rand()*.104)
  const top=y-h+(bush?h*.53:h*.399)
  foot(p,x,y,w*.76)
  if(bush) return crown(p,x,top,w,h*.57,rand,true)
  if(kind==='poplar')return poplar(p,x,y,h,rand)
  const lean=w*(rand()-.5)*.49
  const bark='#a46a33'
  crown(p,x+lean,top,w,h*.397,rand,false)
  if(h>44) {
    for(const dir of sides){
      const u=x+lean+dir*w*.56, v=top+h*.047
      crown(p,u,v,w*.52,h*.219,rand,dir===1)
    }
    crown(p,x+lean-w*.04,top-h*.171,w*.566,h*.24,rand,false)
    lawn(p,x,y,w*.66)
  }
  const trunk=[x-3,y,x-1.6,y-h*.4,x+lean+1,top,x+2,y-h*.31,x+3.1,y]
  nib(p,trunk,1.16,p.C.ink,bark)
  for(const k of sides) {
    const y0=y-h*(k>0?.23:.29), u=x+k*w*.4+lean, v=top+h*(k>0?.13:.06)
    const b=[x,y0,u,v,u+w*k*.09,v-4]
    nib(p,b,3.8)
    nib(p,b,1.66,bark)
    nib(p,[u,v,u+2,v-5],1.09)
  }
  nib(p,[x-1,y-2,x-1.3,y-h*.26],.8,'#ffcca0')
  for(let i=0;i<6;i++) {
    const a=rand()*w-w*.5
    nib(p,[x+a,y,x+a+rand()*4-2,y-rand()*3],.86)
  }
}

export function grove(p,list){
  for(const [x,y,h,kind] of list)tree(p,x,y,abs(h),h<0,kind)
}

export function crate(p,x,y,h) {
  p.group(x,y,0,h/24,()=>p.layer('port:crate',()=>{
    foot(p,0,-1,15)
    plank(p,[-13,-20,4,-17,4,0,-13,-3],'#f4c888')
    const side=[4,-17,14,-22,14,-5,4,0,4,-17]
    p.shape(side,'#d4914d',1.35)
    p.hatch(side,2,-.91,.73)
    plank(p,[-13,-20,-4,-25,14,-22,4,-17],'#fff0c4')
    p.line([-6,-18,5,-23],.84)
    p.line([-11,-5,-11,-17,2,-15,2,-3,-11,-5,0,-15],1,'#8e4a22')
    p.box(-8,-14,6,5,p.C.cream,.8)
    p.line([-6,-10,-6,-13],.84)
  },[-20, -30, 42, 37],2.4))
}

export function bollard(p,x,y,size=1) {
  p.group(x,y,0,size,()=>p.layer('port:bollard',()=>{
    foot(p,0,0,13)
    p.oval(0,-2,10,3,p.C.stone,1.3)
    p.box(-5,-19,10,16,'#c7b9af',1.3)
    p.hatch([-5,-17,1,-17,1,-4,-5,-4],1.9,-1,.87)
    p.oval(0,-18,9,3.7,p.C.paper,1.8)
    p.line([3,-12,3,-6],1.12,p.C.white)
  },[-16, -26, 34, 32],2.4))
}

export function awning(p,x,y,k=1) {
  const {C,oval,line,shape}=p
  p.group(x,y,0,k,()=>{
    foot(p,0,-1,28,5)
    for(const a of [-9,9]){
      line([a*.56,-14,a,-2],2)
      line([a*.8,-2,a*1.35,-1],1.7)
    }
    oval(0,-14,16,5,'#eaad5c',1.42)
    line([0,-14,0,-53],3.6)
    line([.44,-14,.45,-52],1.34,C.cream)
    const canopy='M-32 -42 Q-25 -56 0 -60 Q24 -58 32 -42 Q31 -30 0 -30 Q-31 -31 -32 -42 Z'
    shape(canopy,C.white,1.4)
    for(const i of [-3,-1,1,3]) {
      const x=8*i
      shape('M0 -60 Q'+x+' -51 '+(x-4)+' '+(-30-i*i*.54)+' Q'+x+' '+(-29-i*i*.56)+' '+(x+3)+' '+(-30-i*i*.55)+' Q'+(x+12)+' -46 0 -60 Z',C.red,.88)
    }
    oval(0,-60,2.1,1.66,C.cream,1.11)
    line('M-29 -40 Q-8 -27 29 -40',.68,'#952b19')
    line('M-12 -17 L-12 -21 L-7 -21 L-7 -17 Z',1.03)
  })
}

// A ripple travels out from the fixed hoist. The fly lifts, straightens
// and flicks a little faster as the wind fills the cloth.
function cloth(t,x) {
  const wind=gust(t,x)
  const wave=drift(t,x)*5.32-x*.011+.51*sin(t*2.7+x)
  const fold=sin(wave-1.97)
  const a=1.94*sin(wave)
  const b=(2.18+wind)*fold
  const slope=-1.85*cos(wave-1.97)
  const c=(3.67+2.61*wind)*sin(wave-3.54)
  const d=2.21-5.4*wind+(4.43+2.9*wind)*sin(wave-4.81)+.98*sin(wave*2.23)
  return {a,b,slope,c,d,pull:3.72*wind-1.68*fold*fold}
}

export function pennant(p,t,x,y,h,dir=1) {
  p.group(x,y,0,h/34,()=>{
    mirror(p,dir)
    p.oval(0,0,5,1.68,p.C.stone,1.35)
    p.line([0,-34,0,0],3.1)
    p.line([.24,-34,.1,-2],1,p.C.cream)
    p.dot(0,-35,2.1)
    const {a,b,slope,c,d,pull}=cloth(t,x)
    const end=26+pull
    const pen=p.ctx
    pen.beginPath()
    pen.moveTo(1,-33.5)
    pen.bezierCurveTo(5,-34+a,9,-32+b-slope,12,-31+b)
    pen.bezierCurveTo(15,-30+b+slope,20,-28+c,end,-26+d)
    pen.bezierCurveTo(20,-23+c,15,-23+b+slope,12,-22+b)
    pen.bezierCurveTo(9,-21+b-slope,5,-20+a,1,-19)
    pen.closePath()
    pen.fillStyle=p.C.red
    pen.fill()
    pen.strokeStyle=p.C.ink
    pen.lineWidth=1.53
    pen.stroke()
    nib(p,[3,-31,7,-31+a*.57,11,-29+b],1.27,p.C.coral)
    nib(p,[3,-21,9,-23+b-slope*.63,13,-23+b],1.04,'#b5341c')
  })
}

// The sewn badge follows the middle fold while the outer hem flies free.
export function bannerCloth(p,t,x,check){
  const {a,b,slope,c,d,pull}=cloth(t,x)
  const end=48+pull
  const path='M1 0 C8 '+a+' 16 '+(b-slope)+' 24 '+b+' C32 '+(b+slope)+' 41 '+c+' '+end+' '+d+
    ' L'+(end-1)+' '+(d+30)+' C39 '+(29+c)+' 32 '+(30+b+slope)+' 24 '+(30+b)+' C16 '+(30+b-slope)+' 8 '+(30+a)+' 1 29 Z'
  p.shape(path,p.C.red,1.88)
  nib(p,[3,2,9,2+a*.52,17,2+b-slope*.44],1.37,p.C.coral)
  p.group(24,15+b,slope*.086,1,()=>{
    p.oval(0,0,12.15,12,p.C.white,1.12)
    p.line([-7,0,-1.5,5,7,-5.7],3.86,p.C.ink,check)
  })
}

export function solar(p,x,y,k=1) {
  p.group(x,y,0,k,()=>{
    for(const a of [-24,21]) {
      p.line([a+4,-13,a+7,0],2.22)
      p.line([a,-1,a+8,-2],1.32)
    }
    p.oval(1,0,31,2.8,'#3f2a2433',0)
    plank(p,[-34,-4,-20,-24,36,-24,24,-4],'#3056a2')
    for(let i=0;i<6;i++) {
      const a=-32+9.49*i
      nib(p,[a,-5,a+13,-23,a+21,-23,a+8,-5],.98,p.C.cream,'#4b82db')
    }
    for(const a of [1,2]) nib(p,[-33+a*4.4,-5-a*6,22+a*4.4,-5-a*6],1.08,p.C.cream)
    p.line([-27,-10,-20,-20],1.13,p.C.sky)
  })
}

export function canopy(p,x,y,k=1) {
  // Enamelled roofs on the loop line. The bell hangs on its own wire.
  const {shape,C,line,oval}=p
  p.group(x,y,0,k,()=>{
    for(const dir of sides) {
      const a=dir*43
      oval(a,0,4.2,1.61,C.stone,1.38)
      line([a,-1,a,-39],4.6)
      line([a,-2,a,-39],1.94,C.gold)
      line([a,-18,dir*31,-43],1.2)
    }
    line([0,-44,0,-34],1.21)
    shape('M-5 -32 L-2 -36 L2 -36 L5 -32 Q0 -29 -5 -32Z',C.gold,1.11)
    shape('M-50 -29 Q-38 -61 4 -61 Q43 -60 51 -28 L45 -26 Q30 -52 -3 -52 Q-31 -52 -45 -26Z',C.gold,1.67)
    shape('M-45 -26 Q-33 -54 0 -54 Q33 -54 45 -26 Q0 -36 -45 -26Z',C.cream,1.47)
    for(let i=-2;i<=2;i++) {
      const a=i*13
      line([a,-32+i*i*.49,a-i*1.7,-49+i*i*1.36],5.24,C.gold)
    }
    line('M-43 -27 Q0 -38 44 -27',2.92,C.gold)
    line('M-42 -26 Q0 -36 43 -26',1.08)
    line('M-38 -43 Q-18 -62 12 -56',1.89,C.white)
  })
}
