import { ease, mix } from '../paths.js'
import { blink, pulse } from '../scenes/improve-pen.js'
import { steamer, steamerLook, steamerPose } from '../scenes/improve-crossing.js'
import { voyage as course } from '../scenes/world-crossing.js'
import { tug, wake } from '../scenes/world-water.js'
import { blink as wink } from '../scenes/world-people.js'
import { sides } from '../scenes/world-pen.js'

const {sin,PI,max}=Math

// Swing out of the bend. The same three stripes turn towards us on the
// round stack, and the forward seam comes round to the centre of the hull.
export function voyage(p,lens,u,low,high,time) {
  const from=steamerPose(p,low)
  const {t}=high
  const [tx,ty,depth]=course(t,time)
  const steer=ease(u,.01,.88), bend=sin(PI*steer)
  const x=mix(from.x,lens.X(tx),steer)+7*bend
  // Track the waterline from Red's eyes as the deck swings overhead.
  // A screen-space tween lets the deck overtake the funnel halfway.
  const y=lens.y+mix(from.y-119,(ty-512)*lens.k,steer)+15*bend
  const k=mix(from.k,lens.k*depth,steer)+.049*bend
  const roll=mix(from.roll,.038*sin(t*1.62),steer)-.071*sin(2*PI*steer)
  const q=ease(u,.09,.66)
  const swell=ease(u,.14,.56)
  const clock=t-.67*(1-swell)
  const aft=()=>p.fade(swell,()=>wake(p,clock,x,y,k,false))
  const bow=()=>p.fade(swell,()=>wake(p,clock,x,y,k,true))
  function draw(){
    if(!q)return p.group(x,y,roll-from.roll,k/from.k,()=>{
      p.ctx.translate(-from.x,-from.y)
      steamer(p,low)
    })
    if(q===1)return p.group(x,y,0,k/depth,()=>{
      p.ctx.translate(-tx,-ty)
      tug(p,t,tx,ty,depth,roll,true,0)
    })
    const {C,shape,oval,line,hatch}=p
    const m=(a,b)=>mix(a,b,q)
    const bt=low.t+.89*u
    p.group(x,y,0,k,()=>{
      p.fade(1-swell,()=>{
        oval(0,-4,52,10,'#08347555',0)
        for(const dir of sides)for(let i=0;i<3;i++){
          const a=(bt*.71+i/3)%1
          const v=-14-a*24, r=41+a*16
          p.fade((1-a)*.89,()=>p.group(0,0,0,1,()=>{
            p.ctx.scale(dir,1)
            line([r,v,r+7,v-2,r+10,v-6,r+14,v-5,r+19,v-10],3.12,C.white)
            p.dot(r+8,v-10,1.31,C.white)
          }))
        }
      })
      p.group(0,0,roll,1,()=>{
        const steam=ease(low.t,.4,1.14)*(1-ease(u,.12,.27))
        if(steam)for(let i=3;i>=0;i--){
          const a=((low.t+2)*.63+u+i*.25)%1
          const v=-125-24*a, r=-2+26*a*a
          p.fade(steam*(1-a*a),()=>oval(r,v,4+a*7,4+a*6,C.white,1.5))
        }
        const w=m(49,44),left=m(-36,-39),right=m(-46,-39)
        const deck='M'+(-w)+' '+left+' Q'+m(-20,-1)+' -53 '+w+' '+right+' Q28 -19 0 -19 Q-36 -19 '+(-w)+' '+left+'Z'
        shape(deck,'#e49b15',2.34)
        hatch(deck,2.54,-.74,1)
        const cab=m(-70,-65),lip=m(-121,-118),cx=m(-2,0)
        shape([-24,cab+1,24,cab-2*(1-q),25,-21,-25,-21,-24,cab+1],C.gold,m(2.62,2.38))
        oval(0,cab,24,m(5,4.35),C.sun,2.1)
        shape('M-10 '+(cab-1)+' L'+(cx-10)+' '+lip+' q10 -4 20 0 L10 '+(cab-1)+' q-10 4 -20 0 Z',C.ink,1.95)
        for(let i=0;i<3;i++)shape('M'+(-9+cx/2)+' '+(lip+8+q+19*i)+' q9 2 18 0 l0 8 q-9 2 -18 0Z',C.white,1)
        oval(cx,lip,10.48,3.21,C.stone,2)
        line([cx-6,lip+3,-7,cab-10],1.02,'#fff8df75')
        hatch('M-24 -62 L-18 -62 -18 -27 -24 -27 Z',2,-.92,.74,'#8149118f',q)
        const [start,up]=steamerLook(low,from)
        const look=m(start,.14)
        const blinkNow=max(blink(p,low,.32)*(1-q),wink(t+1.48+tx*.002)*q,pulse(p,u,.292,.321,.035,.041))
        p.eyes(m(4+3*start,.6),m(-54,-52.1),m(7.53,7.23),look,m(up,-1),blinkNow,0,-.055*q)
        line('M'+m(1,-4)+' '+m(-43,-41)+' Q'+m(5,0)+' -42 '+m(10,5)+' '+m(-44,-41),m(1.81,1.24))
        const stem=m(10,0)
        shape('M'+(-w)+' '+left+' Q'+m(6,-7)+' '+m(-28,-26)+' '+w+' '+right+' Q'+(w-2)+' -18 '+m(33,27)+' '+m(-13,-10)+' L'+stem+' '+(2*q)+' '+m(-28,-30)+' '+m(-5,-10)+' Q-42 -15 '+(-w)+' '+left+'Z',C.gold,m(2.47,2.27))
        hatch('M'+(-w+3)+' '+(left+3)+' Q-21 -31 '+stem+' '+m(-34,-30)+' L'+stem+' -1 Q-31 -9 -35 -16Z',3.3,-.87,1.16,'#a13d1072')
        line('M'+(-w+3)+' '+(left+3)+' Q-5 -24 '+(w-2)+' '+(right+3),1.68,C.sun)
        line('M'+stem+' '+m(-34,-29)+' q-2 14 0 27',1.51)
        line('M'+(stem+8)+' -24 Q26 -26 36 -29',1.51,C.white)
        for(const a of sides)oval(a*m(a<0?30:33,29),m(a<0?-19:-26,-20),2.6,2.97,C.ink,.78)
        p.dot(-19,-19,3*(1-q))
      })
      p.fade(1-swell,()=>p.group(0,1+sin(bt*3)*1.41,0,1,()=>{
        const wave='M-48 -11 Q-45 -16 -37 -11 Q-34 -6 -27 -7 Q-22 -13 -17 -7 Q-11 -3 -5 -5 Q0 -11 4 -4 Q11 3 18 -4 Q22 -11 29 -9 Q37 -8 42 -14 Q46 -18 52 -17'
        line(wave,6.72,'#214484')
        line(wave,4.64,C.white)
      }))
    })
  }
  return {x,y,k,aft,draw,bow}
}
