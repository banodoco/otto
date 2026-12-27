import { castOff } from '../scenes/sailing.js'
import { landing, bridgeTime, unfold, returnPath } from '../scenes/world-lens.js'
import { ease, mix } from '../paths.js'
import { action } from '../scenes/improve.js'
import { camera, draw as town } from '../scenes/world.js'
import { lens, crossing, railing, face } from './port-bridge.js'
import { voyage } from './port-tug.js'
import { shores, yardBack, yardFront } from './port-yard.js'
import { porters, crowd, letter, returnFromGuide } from './port-crew.js'
import { desk, deskFloor, rewind, setOut } from './port-plan.js'

const {min}=Math

function passage(p,u,low,high,time,back) {
  const camera=lens(u,back?mix(bridgeTime(0),time,u):bridgeTime(u))
  const boat=voyage(p,camera,u,low,high,time)
  const plan=action(p,low)
  shores(p,u,camera,low,high,boat)
  yardBack(p,u,low,camera)
  deskFloor(p,u,camera)
  setOut(p,u,camera,plan)
  boat.draw()
  camera.at(p,()=>{
    crossing(p,u)
    face(p,u,low,high)
  })
  boat.bow()
  castOff(p,u,camera,plan,high,time)
  const catchAt=crowd(p,u,camera,low,high,back)
  camera.at(p,()=>railing(p,u))
  yardFront(p,u,low)
  porters(p,u,camera,low,high)
  const post=desk(p,u,low,plan,back,camera)
  returnFromGuide(p,u,camera,low,high)
  rewind(p,u,camera,plan)
  if(post)letter(p,u,catchAt,post,back)
}

// With a city already in view the return starts at its actual camera,
// including a mid-delivery close-up. Revisit the construction sequence
// without racing the train or changing the hands holding the drawing.
export function draw({show,ink,low,high,u,back}) {
  if(u<=0)return show(0)
  if(u>=1)return show(1)
  // Start the return at the same clock that ends the opening shot.
  const close=min(high.t,landing)
  const cut=back&&high.action?camera(high):null
  const zoom=cut?ease(cut[2]-camera({t:high.t})[2],0,.56):0
  const {split,wide,end}=returnPath(back?high.t:close,zoom)
  if(u>=split){
    const f=(u-split)/(1-split)
    const focus=cut?ease(f,.31,.69):0
    // Let the roofs fold as soon as the lens leaves them. The boats
    // and postman may be much further along than the finished skyline.
    const span=1-split/wide
    const r=min(1,(u-split)/(1-split-span*.75))
    const projection=mix(close,min(high.t,bridgeTime(1/wide)),r)
    const reel=ease(f,0,1-.23*zoom)
    const time=mix(close,min(high.t,4.7),reel)
    const open=unfold(mix(projection,end,r*r))
    const growth=cut?mix(open,4.64,focus*ease(high.since,0,.61)):open
    const street=camera({t:projection})
    const frame=focus?street.map((v,i)=>mix(v,cut[i],focus)):street
    // Pull back from the decision we actually saw. A delivery midway
    // through its test must never hoist a flag on the way out.
    const actor={...high,action:focus?high.action:'',hot:focus?high.hot:'',
      returning:1-f,mailStart:high.action?high:undefined}
    ink(p=>town(p,actor,{camera:frame,projection,time,growth,focus}))
    return
  }
  const phase=u/split
  const frame=back?{...high,action:'',hot:''}:high
  ink(p=>p.clip([0,0,1000,0,1000,800,0,800,0,0],()=>passage(p,phase,low,frame,close,back)))
}
