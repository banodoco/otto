import { clamp,ease,ramp,mix,makePaths,trace,pressure,hatching,fillEdge } from './paths.js'
import { lettering } from './lettering.js'
import { impressions } from './impressions.js'

export const C=Object.freeze({
  ink:'#151210',paper:'#fcf5eb',red:'#ff492b',gold:'#ffd21c',blue:'#4988ff',
  cream:'#fff9ed',white:'#fffdf8',sky:'#91baff',coral:'#ff9579',sun:'#ffe979',stone:'#ecdcca',
})

function surface(w,h){
  if(typeof document==='undefined')return new OffscreenCanvas(w,h)
  const c=document.createElement('canvas')
  c.width=w
  c.height=h
  return c
}

let grainPage
function pencilGrain() {
  if(grainPage)return grainPage
  const n=384
  const canvas=surface(n,n), ctx=canvas.getContext('2d')
  let seed=873371
  const roll=() => ((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)
  // Seed the tooth of the paper. Kept in the same coordinate system as the
  // actors, so the colored-pencil flecks travel with them when they turn.
  const pixels=ctx.createImageData(n,n),arr=pixels.data
  for(let i=0;i<arr.length;i+=4){
    const value=roll()
    if(value<.51)continue
    if(value>.64) {
      arr[i]=255;arr[i+1]=253;arr[i+2]=239;arr[i+3]=9+Math.pow(roll(),3)*125
    }else{
      arr[i]=65;arr[i+1]=22;arr[i+2]=9;arr[i+3]=roll()*44
    }
  }
  ctx.putImageData(pixels,0,0)
  // Six tiny strokes share one width. Batch strokes of similar color
  // together so a cold opening doesn't spend a frame on the texture.
  for(let j=0;j<12;j++){
    ctx.lineWidth=.26+(j%6)*.235
    ctx.strokeStyle=j<6?'#fff9e833':'#61242917'
    ctx.beginPath()
    for(let i=0;i<(j<6?1115:585);i++){
      const x=roll()*(n+16)-13,y=roll()*(n+8)
      ctx.moveTo(x,y)
      ctx.lineTo(x+2+roll()*9,y-2-roll()*6)
    }
    ctx.stroke()
  }
  grainPage=canvas
  return canvas
}

export function createBrush(context, resolution=1) {
  let ctx=context,scale=resolution, pattern
  // Fast movement uses a longer step along the same curves. Keep this
  // cache separate so the next resting pose and printed layers stay sharp.
  const fine=makePaths(),moving=makePaths(1.72)
  let quick=false
  const paths=d=>quick&&ctx===context?moving(d):fine(d)
  const layers=new Map()
  const screen=impressions(context,surface)
  const swatches=new WeakMap()
  let usedArea=0
  const layerBudget=scale>1.1?23500000:16700000
  function group(x,y,angle,size,paint) {
    ctx.save()
    ctx.translate(x,y)
    if(angle)ctx.rotate(angle)
    if(size!==1)ctx.scale(size,size)
    paint()
    ctx.restore()
  }
  function fade(alpha,paint) {
    if(alpha<=0)return
    if(alpha>=1)return paint()
    const old=ctx.globalAlpha
    ctx.globalAlpha=old*alpha
    paint()
    ctx.globalAlpha=old
  }
  function clip(d,paint) {
    ctx.save()
    // The drawing board, a lifted edge, a paper fold. These are geometric
    // windows, not ink outlines. Let the browser use a scissor for them.
    if(Array.isArray(d)&&(d.length===8||(d.length===10&&d[0]===d[8]&&d[1]===d[9]))&&
       d[0]===d[6]&&d[1]===d[3]&&d[2]===d[4]&&d[5]===d[7]) {
      ctx.beginPath()
      ctx.rect(d[0],d[1],d[2]-d[0],d[5]-d[1])
      ctx.clip()
    }else ctx.clip(d instanceof Path2D ? d : paths(d).path)
    paint()
    ctx.restore()
  }
  function stroke(g,w,col,q) {
    if(w<=0||q<=0||!col)return
    if(g.len>25 && w>=2.15 && q>=1 && col.length===7) {
      if(g.width!==w){g.width=w;g.body=null}
      ctx.fillStyle=col
      ctx.fill(pressure(g))
    }else{
      ctx.lineJoin=w<2.15?'bevel':'round'
      ctx.lineCap='round'
      ctx.strokeStyle=col
      ctx.lineWidth=w
      ctx.stroke(trace(g,q))
    }
  }
  function line(d,w=3.5,col=C.ink,q=1) {
    if(q>0)stroke(paths(d),w,col,q)
  }
  function fill(g,col,grain,q){
    if(q<=0||!col)return
    if(q<1){
      ctx.save()
      ctx.clip(fillEdge(g,q))
    }
    ctx.fillStyle=col
    ctx.fill(g.path)
    if(grain>0 && g.r-g.l>4 && g.b-g.u>4 && (!quick||ctx!==context||g.len>130)) {
      if(!pattern)pattern=ctx.createPattern(pencilGrain(),'repeat')
      const a=ctx.globalAlpha
      ctx.globalAlpha=a*clamp(grain)
      ctx.fillStyle=pattern
      ctx.fill(g.path)
      ctx.globalAlpha=a
    }
    if(q<1)ctx.restore()
  }
  function shape(d,col=C.cream,w=3.5,q=1,grain=1,edge=C.ink){
    if(q<=0)return
    const g=paths(d)
    if(col)fill(g,col,grain,w>0?(q-.43)/.57:q)
    if(w>0)stroke(g,w,edge,col?q/.79:q)
  }
  function box(x,y,w,h,...style){
    shape([x,y,x+w,y,x+w,y+h,x,y+h,x,y],...style)
  }
  function oval(x,y,rx,ry,col=C.cream,w=3.5,q=1,grain=1,edge=C.ink){
    if(q<=0||!rx||!ry)return
    if(q>=1&&(!grain||!col||rx<4||ry<4)){
      ctx.beginPath()
      ctx.ellipse(x,y,Math.abs(rx),Math.abs(ry),0,0,Math.PI*2)
      if(col){ctx.fillStyle=col;ctx.fill()}
      if(w>0&&edge){ctx.strokeStyle=edge;ctx.lineWidth=w;ctx.stroke()}
      return
    }
    const a=rx*.553,b=ry*.553
    const d='M'+(x-rx)+' '+y+' C'+[x-rx,y-b,x-a,y-ry,x,y-ry,
      x+a,y-ry,x+rx,y-b,x+rx,y,x+rx,y+b,x+a,y+ry,x,y+ry,x-a,y+ry,x-rx,y+b,x-rx,y].join(' ')
    shape(d,col,w,q,grain,edge)
  }
  function dot(x,y,r,col=C.ink){
    if(r<=0)return
    ctx.fillStyle=col
    ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill()
  }
  // A stone face may change size sixty times before it comes to rest.
  // Prepare a short strip of the artist's hatch marks and reuse it at the
  // face's own angle. The strip stays with the stone as the ground rises.
  const screens=new Map()
  function shading(g,spacing,angle,w,col,reference){
    // A rotating side and a stretching wall can change pitch every
    // frame. Scale one reference swatch, varying the weight in tiny
    // steps, instead of allocating a new canvas for every fraction.
    const ratio=reference?spacing/reference:1
    if(reference){
      spacing=reference
      w=Math.max(.0625,Math.round(w/ratio*16)/16)
    }
    const key=spacing+'_'+w+'_'+col
    let style=screens.get(key)
    if(!style){
      const width=126,height=spacing*14
      const sheet=surface(252,Math.ceil(height*2))
      const c=sheet.getContext('2d')
      const mx=width/sheet.width,my=height/sheet.height
      c.scale(1/mx,1/my)
      c.beginPath()
      for(let i=0;i<14;i++){
        const y=spacing*(i+.48)+Math.sin(i*3.7)*spacing*.09
        c.moveTo(-2,y)
        c.quadraticCurveTo(width*.42,y+Math.sin(i*7.7)*1.1,width+2,y)
      }
      c.lineWidth=w
      c.strokeStyle=col
      c.stroke()
      const pattern=ctx.createPattern(sheet,'repeat')
      screens.set(key,style={pattern,mx,my})
      if(screens.size>32)screens.delete(screens.keys().next().value)
    }
    const pose=new DOMMatrix()
    pose.translateSelf((g.l+g.r)/2,(g.u+g.b)/2).rotateSelf(angle*180/Math.PI).scaleSelf(style.mx,style.my*ratio)
    style.pattern.setTransform(pose)
    return style.pattern
  }
  function hatch(d,spacing=6,angle=-.8,w=1.2,col='#15121088',q=1,reference=0) {
    if(q<=0)return
    const g=paths(d)
    if(q>=1 && ctx===context && spacing>=2 && spacing<=11 && context.canvas.width>1) {
      ctx.fillStyle=shading(g,spacing,angle,w,col,reference)
      ctx.fill(g.path)
      return
    }
    ctx.save()
    ctx.clip(g.path)
    if(q<1)ctx.clip(fillEdge(g,q))
    ctx.strokeStyle=col
    ctx.lineWidth=w
    ctx.lineCap='round'
    ctx.stroke(hatching(g,spacing,angle))
    ctx.restore()
  }
  function eyes(x,y,r,dx=0,dy=0,blink=0,lid=0,tilt=0) {
    if(r<=0)return
    const open=1-clamp(blink),w=Math.max(.85,r*.203)
    ctx.save()
    ctx.translate(x,y)
    if(tilt)ctx.rotate(tilt)
    ctx.lineCap='round'
    ctx.lineWidth=w
    ctx.strokeStyle=C.ink
    for(let i=-1;i<=1;i+=2){
      const x=r*i*.97, y=-.034*r*i
      if(open<.14){
        ctx.beginPath();ctx.moveTo(x-r,y);ctx.quadraticCurveTo(x,y+r*.24,x+r,y);ctx.stroke()
        continue
      }
      const theta=Math.acos(1-clamp(lid)*1.12)
      const low=-Math.PI*.5+theta
      const high=1.5*Math.PI-theta
      ctx.beginPath()
      ctx.ellipse(x,y,r,r*open*1.04,0,low,high)
      ctx.closePath()
      ctx.fillStyle=C.white;ctx.fill()
      const px=x+r*(dx*.57-i*.09),py=y+(dy*.56+lid*.2)*r*open
      // Only clip when a pupil can touch a lid. In the distance the dark
      // rim covers a small overlap, even for an agent glancing sideways.
      const needsClip=lid>0||open<.96||Math.hypot(px-x,py-y)>r*(r<5?.638:.537)
      if(needsClip){ctx.save();ctx.clip()}
      dot(px,py,r*.46)
      if(r>9)dot(px+r*.13,py-r*.17,r*.072,C.white)
      if(needsClip)ctx.restore()
      ctx.strokeStyle=C.ink
      ctx.beginPath();ctx.ellipse(x,y,r,r*open*1.04,0,low,high);ctx.closePath();ctx.stroke()
    }
    ctx.restore()
  }
  function trim(limit){
    while(usedArea>limit&&layers.size) {
      const oldest=layers.keys().next().value
      const surface=layers.get(oldest)
      usedArea-=surface.width*surface.height
      if(surface.close)surface.close()
      else {surface.width=1;surface.height=1}
      layers.delete(oldest)
    }
  }
  // Rasterize fully drawn groups once. Just the travelling marks and the
  // actors need fresh strokes after that. Keys include the scene's slug.
  function surfaceFor(key,paint,rect,detail) {
    const [x,y,w,h]=rect
    let img=layers.get(key)
    if(!img) {
      const ratio=Math.min(3.5,scale*detail)
      img=surface(Math.ceil(w*ratio),Math.ceil(h*ratio))
      const owner=ctx
      ctx=img.getContext('2d')
      ctx.scale(img.width/w,img.height/h);ctx.translate(-x,-y)
      try {paint()} finally {ctx=owner}
      usedArea+=img.width*img.height
      trim(layerBudget)
    }else{
      layers.delete(key)
    }
    layers.set(key,img)
    return img
  }
  function layer(key,paint,rect=[0,0,1000,800],detail=1) {
    const [x,y,w,h]=rect
    const img=surfaceFor(key,paint,rect,detail)
    if(ctx===context&&screen.show(key,img,x,y,w,h))return
    ctx.drawImage(img,x,y,w,h)
  }
  // Keep the pivot of a tiled texture local to the moving face. A pattern
  // can be filled directly without making a clipping mask around every tile.
  function texture(key,paint,w,h,detail=1){
    const img=surfaceFor(key,paint,[0,0,w,h],detail)
    let pattern=swatches.get(img)
    if(!pattern) {
      pattern=ctx.createPattern(img,'repeat')
      pattern.setTransform(new DOMMatrix().scale(w/img.width,h/img.height))
      swatches.set(img,pattern)
    }
    return pattern
  }
  function on(surface,paint,fast=false){
    const owner=ctx,previous=quick
    ctx=surface
    quick=fast
    if(ctx===context)screen.begin()
    try {paint()} finally {ctx=owner;quick=previous}
  }
  function accept(pictures){
    for(const [key,img] of pictures){
      if(layers.has(key)){img.close();continue}
      usedArea+=img.width*img.height
      trim(layerBudget)
      layers.set(key,img)
    }
  }
  function release(){
    const pictures=[]
    for(const [key,c] of layers)pictures.push([key,c.transferToImageBitmap()])
    layers.clear()
    usedArea=0
    return pictures
  }
  const {write,width}=lettering(line,group)
  return {
    C, mix,ease,ramp,group,fade,clip,line,shape,box,oval,dot,hatch,eyes,write,width,layer,texture,
    get ctx(){return ctx},
    get pixels(){return usedArea},accept,release,scale,on,
    cached(){return Array.from(layers.keys())},
    reset(){screen.clear();trim(0)},
  }
}
