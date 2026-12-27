import { ease } from '../paths.js'
import { crew, frame, diagram, post, gestures, expression } from '../scenes/org.js'
import { scamper } from '../scenes/org-step.js'
import { floor, crowd } from '../scenes/vision.js'
import { body, animate } from './hall-actors.js'
import { scurry, footsteps, glance } from './hall-steps.js'
import { letterAt, message } from './hall-post.js'

const order = ['apprentice','blue','builder','gold','courier','red']
const departing = ['apprentice','blue','builder','gold','red','courier']
const toss = ['blue','builder','gold','courier','apprentice','red']

export function draw({show,ink,low,high,u,back}) {
  if (u<=0) return show(0)
  if (u>=.949) return show(1)
  ink(p=>{
    const f = frame(low)
    const origin = post(f)
    const letter = letterAt(u,origin,f.blocks.apprentice)
    const hit = high.action==='tug' ? high.since : Infinity
    if(u>.84) {
      floor(p)
      message(p,letter,origin,u,high,hit,back)
      crowd(p,high,hit)
      return
    }
    f.thrower = letter.thrower
    const travel = {}, shadow = {u}
    for(const who of crew) {
      const d = travel[who] = scurry(who,f,u)
      shadow[who] = ease(u,d.end-.112,.124)
    }
    const seats = {}
    crowd(p,high,hit,(name,seated,goal)=>{seats[name]={seated,goal}})
    const beat = gestures(low,f.pose)
    // A turn can interrupt a shuffle. Plant the foot that's already in
    // the air before the first full stride towards the seats.
    const shoes = d=>{
      const {who,x,y,k,a,turn} = d
      const step = f.blocks[who].steps
      if(step && u<.095) {
        const pose = [x,y,k,a-turn]
        pose.steps = {...step,body:step.body*(1-ease(u,0,.095))}
        scamper(p,who,pose)
      }
      footsteps(p,d)
    }
    const drawActor = (who,solid=true)=>{
      const d = travel[who]
      const {seated,goal} = seats[d.name]
      if(u>d.end+(who==='gold'?.256:.139))return seated()
      const mood = expression(low,who,f,crew.indexOf(who),origin)
      d.look = glance(d,travel,letter)
      if(solid)shoes(d)
      p.group(d.x,d.y,0,1,()=>{
        p.ctx.scale(1+d.press,1-d.press)
        p.ctx.translate(-d.x,-d.y)
        if(solid)body(p,d)
        animate(p,d,low,high,mood,letter,beat,goal)
      })
    }
    diagram(p,f,1-ease(u,0,.266))
    if(u>.04)floor(p,u<.77?shadow:null)
    if(u<.11 && f.pose.u<.04) {
      // Match the opening stack where all five lower fronts interlock.
      const base = crew.slice(0,-1)
      for(const who of base){
        shoes(travel[who])
        body(p,travel[who],'sides')
      }
      for(const who of base)body(p,travel[who],'front')
      for(const who of base)drawActor(who,false)
      drawActor('red')
    } else {
      const cast = !origin && u>.108 && u<.34 ? toss : u<.13 ? departing : order
      for(const who of cast)drawActor(who)
    }
    message(p,letter,origin,u,high,hit,back)
  })
}
