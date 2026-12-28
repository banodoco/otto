// Small physical contracts used by more than one drawing. These checks do
// not replace reviewing the motion on the page.
import {strict as assert} from 'node:assert'
import * as p from '../src/ink/paths.js'
import {movement,interrupt,annotation} from '../src/ink/scenes/plan.js'
import {caption} from '../src/ink/scenes/vision-board.js'
import {foremanPose,notePose} from '../src/ink/scenes/plan-crew.js'
import {frame,envelopeAt,hitsLetter,gestures} from '../src/ink/scenes/org.js'
import {arms} from '../src/ink/scenes/org-actors.js'
import {dialogue} from '../src/ink/scenes/review-beats.js'
import {still as reviewTime} from '../src/ink/scenes/review.js'
import {roundAt,districts} from '../src/ink/scenes/world-round.js'
import {lesson} from '../src/ink/scenes/world-life.js'
import {camera,pick} from '../src/ink/scenes/world.js'
import {action as measure,actor as yardActor,pick as yardPick,still as completed} from '../src/ink/scenes/improve.js'
import {anchorage,passagePose} from '../src/ink/scenes/sailing.js'
import {bridgeTime,landing,returnPath,track,unfold} from '../src/ink/scenes/world-lens.js'
import {lens} from '../src/ink/turns/port-bridge.js'
import {voyage} from '../src/ink/scenes/world-crossing.js'
import {air} from '../src/ink/scenes/world-weather.js'

const state=t=>({t,still:false,action:'',actions:{},count:0,since:Infinity,poke:'',sincePoke:Infinity,hot:'',live:1})
const near=(x,y)=>assert(Math.abs(x-y)<1e-5,`${x} ≠ ${y}`)

assert.equal(frame(state(.6)).pose.turn,0)
assert.equal(frame(state(1.48)).pose.turn,1)
const miss=frame(state(1.7)).blocks.red
// Even turned the wrong way, Red shares both edges with the stack.
for(const t of [1.405,1.63,2.95]){
  const {red:[x,y,k,a],gold,apprentice}=frame(state(t)).blocks
  near(a,-Math.PI/2)
  near(x+50*k,gold[0]-100*gold[2])
  near(y+50*k,gold[1]-100*gold[2])
  near(y+150*k,apprentice[1]-150*apprentice[2])
}
for(const t of [1.73,2.2,2.49,2.63]){
  assert.deepEqual(frame(state(t)).blocks.red,miss,'The T is still wedged sideways')
  assert.equal(frame(state(t)).pose.annoyed,0,'Leave a beat before the reaction')
}
assert.equal(frame(state(1.91)).pose.glance,0)
assert.equal(frame(state(2.18)).pose.glance,1)
assert.equal(frame(state(2.31)).pose.blink,1)
assert.deepEqual(frame(state(2.95)).blocks.red,miss)
assert.equal(frame(state(2.95)).pose.annoyed,1)
assert(frame(state(3.21)).blocks.red[1]<miss[1])
assert.equal(frame(state(3.78)).pose.annoyed,0)

// Only the two inward hands play. Blue learns White's opening move.
function throwsAt(s){
  const {blocks,pose}=frame(s),beat=gestures(s,pose),mail=envelopeAt(s)
  const hands={}
  for(const name of ['apprentice','blue']){
    const wrist=(side,arm,kind)=>{
      if(kind?.move)hands[name+'.'+side]=kind.show<.35?'rock':kind.move
    }
    arms({C:{},line(){}},name,blocks[name],{...beat,wrist},mail)
  }
  return hands
}
assert.deepEqual(throwsAt(state(5.8)),{'apprentice.send':'rock','blue.take':'rock'})
assert.deepEqual(throwsAt(state(6.8)),{'apprentice.send':'scissors','blue.take':'paper'})
assert.deepEqual(throwsAt(state(12)),{'apprentice.send':'scissors','blue.take':'rock'})
assert.equal(frame(state(6.8)).pose.life.game.whiteWon,true)
assert.equal(frame(state(12)).pose.life.game.whiteWon,false)
assert(frame(state(13.4)).pose.life.meet>.9)
for(const t of [2.4,9.4,13.4,19,32])assert.deepEqual(throwsAt(state(t)),{})
assert.deepEqual(throwsAt({...state(6.8),leave:1}),{})
assert.deepEqual(throwsAt({...state(6.8),still:true}),{})
assert.deepEqual(throwsAt(state(6.8+39.97)),throwsAt(state(6.8)))

for(const start of [14.95,26.95,38.95]){
  let last
  for(let i=0;i<96;i++){
    const s=state(start+i/96)
    const letter=envelopeAt(s)
    assert(letter, 'The same letter goes with them')
    if(last)assert(Math.hypot(letter.x-last.x,letter.y-last.y)<48,'Envelope changed hands across the room')
    if(letter.q>.3)assert(hitsLetter(letter.x,letter.y,s))
    last=letter
  }
}
// The two margin notes leave with their arrows. Plans stay signed even
// after the note fades. Folding the paper cannot bring the note back.
function writing(draw,s){
  const marks=[]
  draw({...p,C:{},fade:(a,paint)=>{if(a>0)paint()},group:(x,y,r,k,paint)=>paint(),
    line:()=>marks.push('line'),write:word=>marks.push(word)},s)
  return marks
}
assert.deepEqual(writing(caption,state(1.7)),['you.','line','line'])
assert.deepEqual(writing(caption,state(2.6)),[])
assert.deepEqual(writing(caption,{...state(1),still:true}),[])
assert(writing(annotation,state(2.4)).includes('gap.'))
const signed=['plan.md','plan.md','line']
assert.deepEqual(writing(annotation,state(4)),signed)
assert.deepEqual(writing(annotation,{...state(2.7),still:true}),signed)
assert.deepEqual(writing(annotation,{...state(1.9),labelTime:5}),signed)

const marks=(t,pauses,pack=0)=>{
  const s={...state(t),pauses,pack,leave:pack}
  return notePose(p,s,movement(p,s))
}
let pauses
for(const [t,key] of [[3.77,'cup'],[3.91,'gold'],[4.13,'tape'],[4.74,'cup'],[4.75,'gold']]){
  pauses=interrupt(pauses,t,key)
  near(marks(t+.28,pauses).lines,marks(3.77).lines)
}
assert.equal(pauses.length,1)
near(marks(6.54,pauses).lines,marks(3.77).lines)
assert(marks(6.8,pauses).lines>marks(3.77).lines)
for(let i=1;i<200;i++)pauses=interrupt(pauses,10+i*2,'cup')
assert(pauses.length<=17)
for(const t of [3.48,4.2,5.1,10.43,21.98,24.75,31.89]){
  const n=marks(t)
  for(const pack of [.1,.32,.49,.79,1]){
    const going=marks(t,null,pack)
    assert.equal(going.lines,0)
    near(going.leaf,n.lines)
  }
}
for(const [t,x,y]of [[2.21,869,682],[2.54,650,656]]){
  const s=state(t)
  const pose=foremanPose(p,s,movement(p,s))
  near(pose.x,x)
  near(pose.y,y)
}
// Give the collision a beat of silence. The idle business can repeat,
// but the two lines only come back when the reader invites another try.
const quiet={boast:0,question:0},fits={boast:1,question:0},boats={boast:0,question:1}
assert.deepEqual(dialogue(state(1.7)),fits)
assert.deepEqual(dialogue(state(2.42)),quiet)
assert.deepEqual(dialogue(state(3.2)),boats)
const retry=(action,since)=>dialogue({...state(reviewTime+since),action,since})
assert.deepEqual(retry('test',.98),fits)
assert.deepEqual(retry('test',2.52),boats)
for(const t of [4.3,25,33.2,65.3]){
  assert.deepEqual(dialogue(state(t)),quiet)
  for(const action of ['fits','boats','test'])assert.deepEqual(retry(action,t),quiet)
}
for(const [key,d]of Object.entries(districts)){
  const [x,y]=d.desk
  assert.equal(pick(x,y,state(6)),key)
  for(const small of [true,false]){
    const age=2.31
    const s={...state(11.45),small,since:age,action:key,actions:{[key]:age}}
    const [a,b,k]=camera(s)
    assert(k>1.5)
    assert.equal(pick(500+(x-a)*k,400+(y-b)*k,s),key)
    const step=lesson(s,key)
    assert(step.chosen&&step.k===1)
    assert(lesson({...s,still:true},key).settled)
    const next={...s,prev:s,action:key==='works'?'rail':'works',since:0}
    assert.deepEqual(camera(next),camera(s),'Changing districts should not reset the view')
  }
}
for(const [key,t]of [['works',10.42],['rail',15.8],['harbor',27.41]]){
  const s=state(t)
  s.post=roundAt(s,t)
  const step=lesson(s,key)
  assert(step.t>1&&step.k>.75&&!step.chosen&&!step.settled,'Regular deliveries never change the flag')
}

// The boat grows from graphite to sailcloth, then stays on the water even
// if the reader spends a minute with the crew. A new measurement is opt-in.
assert.equal(measure(p,state(5.8)).build,0)
const raising=measure(p,state(7.05)).build
assert(raising>.4&&raising<.6)
for(const t of [completed,13.89,29.52,60]){
  const s=state(t), {build,launch}=measure(p,s)
  assert.equal(build,1)
  assert.equal(yardPick(launch.x,launch.y-16,s),'')
  assert.equal(yardActor(launch.x,launch.y-16,s),'skiff')
  assert.equal(yardPick(304,622,s),'measure')
}
assert.equal(measure(p,{...state(13),action:'measure',count:1,since:4}).build,0)
assert.equal(measure(p,{...state(27),action:'measure',count:2,since:8}).build,1)
for(const t of [.3,3.8,5.75,7.36,8.85,45.21]){
  const drawing=measure(p,state(t))
  const scene={...state(landing),now:t+1.28}
  const from=passagePose(0,lens(0),drawing,scene,0)
  if(from)for(const k of ['x','y','k','roll','t','build'])near(from[k],drawing.launch[k])
  const frame=lens(1)
  const to=passagePose(1,frame,drawing,scene,landing)
  const water=anchorage(scene)
  near(to.x,frame.X(water.x))
  near(to.y,frame.Y(water.y))
  near(to.k,water.k*frame.k)
  for(const k of ['roll','t','build'])near(to[k],water[k])
}
for(let i=0;i<2400;i++){
  const t=landing+i/60
  const sail=anchorage(state(t)), [x,,k]=voyage(t,t)
  assert(sail.x-57*sail.k>x+42*k+9,'Sail and tug need room for their wakes')
}
// The buildings must rise while the camera is still moving. No separate
// wide shot can appear between the close-up and the town.
let last=track(bridgeTime(0))
for(let i=1;i<=200;i++){
  const current=track(bridgeTime(i/200))
  assert(current.y>last.y&&current.k<last.k)
  last=current
}
assert(unfold(0)>2.6&&unfold(landing)>4&&unfold(landing)<4.64)
near(unfold(1.7),4.64)
near(track(1.2).y,512)
near(returnPath(60,0).split,returnPath(2,0).split)
near(returnPath(landing,0).split,1)
near(air({...state(4),now:53.3}),53.3)
near(air({...state(4),now:53.3,still:true}),4)
console.log('Opening beat, rock paper scissors, letter, paper lift, exchange, boat launch, passage, weather and district checks passed.')
