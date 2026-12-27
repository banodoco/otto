import {ease,clamp} from './paths.js'
const {abs,PI,sin,cos}=Math

// Short steps with a grounded half and a tucked-up half. Both heels fold
// under the character when it stops. A moment of weight before take-off and
// the last little settling step matter more than running at a constant rate.
export function footfall(u,steps,dir=1,beat=0) {
  const phase=u*steps*PI+beat
  const body=ease(u,0,.108)-ease(u,.893,.107)
  const stride=cos(phase)
  const up=body*(1-stride*stride)
  const tilt=body*(.051*stride+.047*dir)
  const brake=sin(PI*clamp((u-.83)/.17))
  return {body,dir,stride,phase,up,tilt,brake,dy:-body*10-8*up+4*brake}
}

export function shoes(p,f,x,y,size=1,slope=0) {
  if(f.body<=.04)return
  const {body,dir,phase}=f
  const travel=sin(phase)
  p.group(x,y,slope,size,()=>{
    for(const side of [-1,1]){
      const push=dir*side*travel
      const lift=Math.max(0,side*cos(phase))
      const toe=side*16+push*22
      const h=(24-20*lift+f.up*6)*body-2
      const mid=side*17+push*12+10*dir*lift
      // The knee leads, the heel trails. The little pin of reflected light
      // on each shoe is the same as the one that steps into the gathering.
      p.line('M'+(side*16)+' -17 Q'+mid+' '+h*.37+' '+toe+' '+(h-5*body),4.53)
      p.group(toe,h,dir*(-.96*lift-.15*push),body,()=>{
        if(dir<0)p.ctx.scale(-1,1)
        p.shape('M-4 -1 Q-6 -11 0 -11 L5 -8 C14 -14 24 -7 17 -3 Q9 1 -4 -1 Z',p.C.ink,1.4)
        p.line('M6 -7 Q10 -9 14 -7',1.45,p.C.cream)
      })
      if(body>.05&&lift<.2) {
        const d=dir*(24+5*abs(push))
        const fade=body*(1-lift*5)*abs(push)
        p.line([toe-d,h-1,toe-d*.62,h-4],2.7,'#523728a6',fade)
      }
    }
  })
}
