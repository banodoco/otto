// Continue the facades beneath the baked crowns. Cache rather than repaint
// hundreds of individual windows per frame. Draw in local block coordinates.
export function tower(color,sign,index) {
  const img=document.createElement('canvas')
  img.width=200
  img.height=1300
  const c=img.getContext('2d')
  let seed=index+572
  const rnd=()=> (seed=Math.imul(seed,48271)>>>0)/4294967296
  function rect(x,y,w,h,fill) {
    c.fillStyle=fill
    c.fillRect(x,y,w,h)
  }
  c.translate(100,0)
  c.scale(sign,1)
  for(const [x,w,s] of [[-65,87,.09],[22,42,-.19]]){
    c.save()
    c.translate(x,32)
    c.transform(1,s,0,1,0,0)
    rect(0,-20,w,1270,s>0?'#171a36':'#11132c')
    for(let i=0;i<101;i++){
      const y=12*i
      rect(0,y,w,1.5,'#41476777')
      for(let j=4;j<w-5;j+=7) {
        const on=rnd()
        rect(j,y+3,4,6,on<.05?color+'cb':on<.12?'#ffd69fca':on<.18?'#a1bdff89':on<.7?'#090d21':'#293050')
      }
      if(i%11===0) {
        rect(-2,y-2,w+4,7,'#0e1229')
        rect(-1,y,w+2,1.5,color+'aa')
      }
    }
    for(const n of [0,w-2]){
      rect(n,0,2,1270,color+'99')
      rect(n-3,0,8,1270,color+'1a')
    }
    c.restore()
  }
  c.globalCompositeOperation='destination-in'
  const fade=c.createLinearGradient(0,0,0,1200)
  fade.addColorStop(0,'#000')
  fade.addColorStop(.24,'#000a')
  fade.addColorStop(.65,'#0000')
  rect(-100,0,200,1300,fade)
  return img
}
