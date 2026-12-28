import {strict as assert} from 'node:assert'
import {advanceTurn,pull,push,release} from '../src/ink/drive.js'
import {WheelBurst} from '../src/ink/gestures.js'
import {turn} from '../src/ink/turn.js'

// Recorded shape of the trackpad regression. The compositor swallowed two
// tenths of a second of the same gesture before delivering its tail.
function play(samples){
  const wheel=new WheelBurst(),travel=[]
  for(const [t,value] of samples) {
    if(value==='pick'){wheel.claim(t);continue}
    const dir=wheel.read(value,t)
    if(dir)travel.push(dir)
  }
  return travel
}
const coast=Array.from({length:11},(_,i)=>[i*100,100-8*i])
const gap=[[1200,12],[1216,11],[1232,10]]
const tail=[[1248,7],[1264,6],[1280,5],[1296,4],[1312,2],[1328,1]]
assert.deepEqual(play([...coast,...gap,...tail]),[1])
// Equal samples, and the same amount of inertia grouped by the browser
// into a different number of wheel events, must stop on the same page.
for(const dir of [-1,1]){
  const wheel=seq=>play(seq.map(([t,d])=>[t,dir*d]))
  // A slow frame stretches the same falling series across the whole turn.
  // Its last large sample can land after the new chapter is already open.
  const fall=[129,107,97,82,69,55,47,38,31,26,21,17,14,12,9,7,5,3,2,1]
  for(const ms of [95,164,241,310,411]){
    const spread=fall.map((d,i)=>[i*ms,d])
    assert.deepEqual(wheel(spread),[dir])
    assert.deepEqual(wheel([...spread,[ms*fall.length,120]]),[dir,dir])
  }
  // Two samples can also arrive together after the hitch.
  assert.deepEqual(wheel([[0,129],[49,110],[96,91],[288,132],[305,48],[322,32]]),[dir])
  assert.deepEqual(wheel([[0,120],[210,120]]),[dir,dir])
  assert.deepEqual(wheel([[0,120],[90,78],[690,53]]),[dir,dir])
  for(const grouped of [
    [[1200,20],[1216,11],[1232,10]],
    [[1200,23],[1232,10]],
    [[1200,33]],
  ]){
    const ending=[...coast,...grouped,...tail]
    assert.deepEqual(wheel(ending),[dir])
    assert.deepEqual(wheel(ending.map(([t,d])=>[t*1.17,d])),[dir])
  }
  const again=[5,12,29,60,97,123,125,115,91,48,26,12,6,2]
  assert.deepEqual(wheel([...coast,...gap,...tail,...again.map((d,i)=>[1398+20*i,d])]),[dir,dir])
  assert.deepEqual(wheel([...coast,...gap,...tail,[1380,61],[1398,20]]),[dir])
}
assert.deepEqual(play([...coast,[1097,'pick'],...gap,...tail]),[1])
assert.deepEqual(play([[0,17],[12,16],[57,-42],[67,-18],[103,73]]),[1,-1,1])
assert.deepEqual(play([[0,120],[100,120],[620,120],[1100,-120]]),[1,1,-1])
assert.deepEqual(play([...coast,...gap,...tail,[1518,77],[1521,90]]),[1,1])
assert.deepEqual(play([[40,6],[55,-4],[80,11],[98,12]]),[])
assert.deepEqual(play([[0,15],[24,'pick'],[127,12],[141,11],[156,9]]),[])
// Browser event timestamps from a mid-turn chapter click followed by
// the tail of the same scroll. Two crumbs used to advance a second page.
const picked=[[4968.6,125],[5357.8,'pick']]
assert.deepEqual(play([...picked,[5401.9,19],[5461.2,16],[5524.2,14],[5614,10],[5707.7,7],[5765.4,4],[5849,2]]),[1])
assert.deepEqual(play([...picked,[5465,120]]),[1,1])
assert.deepEqual(play([...picked,[5388,-55]]),[1,-1])
assert.deepEqual(play([...picked,[5832,18],[5868,14],[5894,9],[6000,72]]),[1,1])
// A resting finger holds an exact drawing regardless of the screen's
// refresh rate. Rewind, release and interruption use the same timeline.
for(const fps of [24,30,60,90,120]){
  const frame=trip=>advanceTurn(trip,1/fps)
  const wait=trip=>{for(let i=0;i<fps;i++)frame(trip)}
  const drag=turn(0,1)
  pull(drag,250,'touch',800)
  frame(drag)
  assert(drag.q>0&&drag.q<.5)
  wait(drag)
  assert(Math.abs(drag.q-.5)<.00001)
  pull(drag,25,'touch',800)
  wait(drag)
  assert(Math.abs(drag.q-.05)<.00001)
  release(drag,-1,'cancel')
  wait(drag)
  assert.equal(drag.q,0)
  const light=turn(0,1)
  pull(light,6,'wheel',800)
  frame(light)
  assert(light.q>0)
  wait(light)
  assert.equal(light.q,0)
  // Match the town's ongoing pan through the last fraction of a frame.
  const harbor=turn(4,5)
  release(harbor,1,'touch')
  for(let i=0;i<fps*1.3&&harbor.q<1;i++)frame(harbor)
  assert.equal(harbor.q,1)
  assert(Math.abs(harbor.velocity*harbor.duration-1)<.12)
  assert(harbor.extra>=0&&harbor.extra<1/fps)
  // Fast swipes should respond in the first frame and leave enough time
  // to see each handoff, even on a short phone or with a strong trackpad.
  for(let i=0;i<5;i++)for(const dir of [1,-1])for(const device of ['touch','wheel']){
    const trip=dir>0?turn(i,i+1):turn(i+1,i)
    if(device==='touch')pull(trip,285,device,568)
    else {release(trip,1,device);push(trip,700,844)}
    frame(trip)
    assert(trip.q>0)
    let frames=1
    while(frames<fps*.16){frame(trip);frames++}
    if(device==='touch')release(trip,1,device)
    while(trip.q<1&&frames<fps*1.5){frame(trip);frames++}
    assert.equal(trip.q,1)
    assert(frames/fps>=.85&&frames/fps<=1.3,'Unexpected '+device+' pace on turn '+i)
  }
  const tick=turn(0,1),flick=turn(0,1)
  for(const trip of [tick,flick])release(trip,1,'wheel')
  push(tick,42,800)
  push(flick,500,800)
  for(let i=0;i<fps*.3;i++){frame(tick);frame(flick)}
  assert(tick.q<flick.q&&flick.q<1)
  release(flick,-1,'wheel')
  wait(flick)
  wait(tick)
  assert.equal(flick.q,0)
  assert.equal(tick.q,1)
}
console.log('Passed single and repeated gestures, momentum, reversal and chapter selection')
