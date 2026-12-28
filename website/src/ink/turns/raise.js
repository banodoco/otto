import {clamp,ease,mix} from '../paths.js'
import {movement,annotation} from '../scenes/plan.js'
import {acting,talk} from '../scenes/review.js'
import {banksAndWater,boat} from './raise-valley.js'
import {flyingSheet,table,folds,markedCorner} from './raise-paper.js'
import {survey,foreman,lineUp,grip,climber,impact} from './raise-span.js'
import {mug,inspector,surveyor,blueMotion,yellowMotion,hold} from './raise-crew.js'

// The foreman is the bridge. The other T, still on the corner of the
// graph paper, goes downstairs with the two agents to be checked.
export function draw({show,ink,low,high,u,back}){
  if(u<=0)return show(0)
  if(u>=1)return show(1)
  // Someone leaving while the measure is still in flight should see
  // the catch and the proposal before the block takes off.
  const measure=.129*clamp((2.12-low.t)/1.29)
  const lift=.125*clamp((2.54-low.t)/.42)
  const wind=measure+lift
  // Keep the paper-to-actor jump at a constant speed, even when we
  // leave halfway through it. The elbow, lift and landing ease themselves.
  if(u<wind) {
    const t=u<measure ? mix(low.t,2.12,u/measure)
      : mix(Math.max(low.t,2.12),2.54,(u-measure)/lift)
    return show(0,null,1,{t})
  }
  const t=Math.max(2.54,low.t)
  // A direct link to review can still be in the middle of drawing
  // the tug. Finish those pen strokes before leaving it in reverse.
  const settleInk=back&&!high.arrival ? .18*(1-ease(high.t,.43,1.17)) : 0
  if(settleInk>0){
    const time=mix(1.6,high.t,ease(u,1-settleInk,settleInk))
    if(u>1-settleInk)return show(1,null,1,{t:time})
    high={...high,t:time}
  }
  const v=(u-wind)/(1-wind-settleInk)
  const s={...low,t}
  if(v>=.982)return show(1,null,1,{t:high.t})
  ink(p=>{
    const a=movement(p,s), m=survey(v,a)
    const f=flyingSheet(v,high),B=blueMotion(v,m),Y=yellowMotion(v)
    const state=acting(high)
    const settle=ease(v,.681,.249)
    if(back)for(const key of Object.keys(state))state[key]*=settle
    table(p,v)
    if(v>.411&&v<.82)mug(p,s,v,high,state)
    folds(p,s,a,v,f)
    banksAndWater(p,s,a,v,high)
    if(v<.276)annotation(p,{t:mix(1.9,1.18,ease(v,.031,.245)),labelTime:t},'gap')
    boat(p,s,v,high,state)
    foreman(p,s,a,v,m,high,state)
    lineUp(p,s,v,m)
    grip(p,s,a,v,m)
    climber(p,s,a,v,m,high,state)
    impact(p,v)
    surveyor(p,s,a,v,m,high,state,B)
    if(v<=.411)mug(p,s,v,high,state)
    const pen=inspector(p,s,a,v,high,state,f,Y)
    hold(p,s,a,v,high,state,f,B,Y,()=>markedCorner(p,s,a,v,f))
    pen?.()
    if(v>=.82)mug(p,s,v,high,state)
    if(back&&v>.755)talk(p,Math.min(3.21,high.t)*ease(v,.755,.219),state)
  })
}
