import {strict as assert} from 'node:assert'
import {WheelBurst} from '../src/ink/gestures.js'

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
console.log('Passed single and repeated gestures, momentum, reversal and chapter selection')
