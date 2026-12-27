// One breeze reaches the harbor, then the Works and the distant turbines.
// It follows the time spent reading, including during a page turn. The
// two ends of a crossing can share a wind even with different local clocks.
export const air=s=>s.still?s.t:s.now??s.t
const frequency=.66
const phase=(t,x)=>frequency*(t-5.29-x/330)

export function front(t){
  return (phase(t,0)%(2*Math.PI))*330/frequency
}

export function gust(t,x){
  return (.5+.5*Math.cos(phase(t,x)))**3
}

// Integrate the same pulse over a steady light wind. The clouds and rotors
// can ease back down to cruising speed without retracing their steps.
export function drift(t,x){
  const a=phase(t,x)
  return t+(15*Math.sin(a)+3*Math.sin(2*a)+Math.sin(3*a)/3)/(32*frequency)
}
