import {createBrush} from './brush.js'

export function drawingSpace(canvas,main,sections) {
  const stage=canvas.parentElement
  const ctx=canvas.getContext('2d',{alpha:true})
  let mm,frame,phone,coordinates,dpr,pen,full
  function measure() {
    mm=main.getBoundingClientRect()
    frame=stage.getBoundingClientRect()
    phone=getComputedStyle(document.documentElement).getPropertyValue('--device').trim()==='phone'
    full=dpr=Math.min(2.4,devicePixelRatio||1,Math.sqrt(1170000/(frame.width*frame.height)))
    const width=Math.round(frame.width*dpr),height=Math.round(frame.height*dpr)
    if(!pen||width!==canvas.width||height!==canvas.height){
      canvas.width=width;canvas.height=height
      // A stable resolution keeps the full illustrated book resident across
      // address-bar resizes. Alternate pixel sizes are for large high-DPI displays.
      const quality=width>1100?1.22:1.03
      if(!pen||pen.scale!==quality) {
        pen?.reset()
        pen=createBrush(ctx,quality)
      }
    }
    coordinates=sections.map((section,i)=>{
      const css=getComputedStyle(section)
      const w=parseFloat(css.getPropertyValue('--fit'))*.01
      const x=parseFloat(css.getPropertyValue('--centre'))*.01*mm.width+mm.left-frame.left
      const scale=Math.min(frame.width*(phone? .973:1)/1000,(phone?.98:1)*frame.height/800,phone?Infinity:w*mm.width/1000)
      const left=phone? (frame.width-scale*1000)/2:Math.min(frame.width-scale*1000,Math.max(0,x-scale*500))
      return {k:scale,x:left,y:(frame.height-scale*800)/2}
    })
    return phone
  }
  // Only the moving sheet is resampled. Keep the master illustrations,
  // lettering, hit regions and resting frame at their original resolution.
  function quality(quick,port){
    let ratio=full
    // The harbor pullback resizes the whole town on every frame.
    // Sample its paper and pencil together to avoid shimmer in the water.
    if(quick&&frame.width*full>810) {
      ratio=port
        ?Math.max(600/frame.width,Math.min(full*.63,764/frame.width))
        :Math.max(728/frame.width,Math.min(full*.8,944/frame.width))
    }
    if(dpr===ratio)return
    dpr=ratio
    canvas.width=Math.round(frame.width*dpr)
    canvas.height=Math.round(frame.height*dpr)
  }
  function clear(){
    ctx.setTransform(1,0,0,1,0,0)
    ctx.clearRect(0,0,canvas.width,canvas.height)
  }
  let lightbox
  function at(i,paint,opacity=1){
    if(opacity<=0)return
    const l=coordinates[Math.floor(i)],r=coordinates[Math.ceil(i)],u=i-Math.floor(i)
    const k=(l.k+(r.k-l.k)*u)*dpr
    const x=(l.x+(r.x-l.x)*u)*dpr,y=(l.y+(r.y-l.y)*u)*dpr
    const draw=c=>{
      c.save()
      c.setTransform(k,0,0,k,x,y)
      pen.on(c,()=>paint(pen))
      c.restore()
    }
    if(opacity>=1)return draw(ctx)
    // Compose an entire drawing before fading it so hidden elbows and
    // rear faces do not show through the ink during a page turn.
    if(!lightbox)lightbox=document.createElement('canvas')
    if(lightbox.width!==canvas.width||lightbox.height!==canvas.height){
      lightbox.width=canvas.width;lightbox.height=canvas.height
    }
    const c=lightbox.getContext('2d')
    c.clearRect(0,0,lightbox.width,lightbox.height)
    draw(c)
    ctx.globalAlpha=opacity
    ctx.drawImage(lightbox,0,0)
    ctx.globalAlpha=1
  }
  function hit(i,page){
    const c=coordinates[i]
    return {x:(page.x-frame.left-c.x)/c.k,y:(page.y-frame.top-c.y)/c.k}
  }
  function place(button,i,cx,cy,w,h){
    const a=coordinates[i]
    button.style.left=a.x+cx*a.k+'px';button.style.top=a.y+cy*a.k+'px'
    button.style.width=w*a.k+'px';button.style.height=h*a.k+'px'
  }
  return {
    measure,quality,clear,at,hit,place,
    get phone(){return phone},get pen(){return pen},
  }
}
