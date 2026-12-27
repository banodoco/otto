// The people in the town keep moving after the camera settles. Print a
// stationary background at its exact screen coordinates once, then blit it
// under the actors. A moving, tilted or zoomed layer always uses the master.
export function impressions(ctx,surface){
  const pages=new Map()
  const budget=3050000
  let pixels=0,frame=0,printed=false
  function discard(page){
    if(!page.copy)return
    pixels-=page.copy.width*page.copy.height
    page.copy.width=page.copy.height=1
    page.copy=null
  }
  function begin(){
    frame++
    printed=false
    if(frame%16===0)for(const [key,page] of pages){
      if(frame-page.seen>12){
        discard(page)
        pages.delete(key)
      }
    }
  }
  function show(key,img,x,y,w,h){
    if(!frame||img.width*img.height<24000)return false
    const t=ctx.getTransform()
    if(t.b||t.c||t.a!==t.d||t.a<=0||t.a>1.39)return false
    const u=x*t.a+t.e,v=y*t.d+t.f
    let page=pages.get(key)
    if(!page){
      page={}
      pages.set(key,page)
    }
    if(page.u!==u||page.v!==v||page.k!==t.a||page.w!==w||page.h!==h){
      discard(page)
      page.u=u;page.v=v;page.k=t.a
      page.w=w;page.h=h
      page.stable=0
    }
    if(page.seen!==frame){
      page.seen=frame
      page.stable++
    }
    const left=Math.floor(u),top=Math.floor(v)
    if(!page.copy){
      // Stagger the work. Never allocate a whole spread on one frame.
      if(printed||page.stable<6)return false
      const width=Math.ceil(u+w*t.a)-left,height=Math.ceil(v+h*t.d)-top
      const area=width*height
      if(area+pixels>budget||area<9000)return false
      const copy=surface(width,height)
      const c=copy.getContext('2d')
      c.setTransform(t.a,0,0,t.a,t.e-left,t.f-top)
      c.drawImage(img,x,y,w,h)
      page.copy=copy
      pixels+=area
      printed=true
    }
    ctx.save()
    ctx.resetTransform()
    ctx.drawImage(page.copy,left,top)
    ctx.restore()
    return true
  }
  function clear(){
    for(const page of pages.values())discard(page)
    pages.clear()
  }
  return {begin,show,clear}
}
