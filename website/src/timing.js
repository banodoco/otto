// Independent animation clocks. Landing at a chapter always starts a
// complete demonstration. The stills give the reader a useful state.
import { mix, ramp } from './motion.js'
const { sin, PI } = Math
export const readingTime = 3550
// A quick swipe can leave the station before the receiver has caught
// the request. Spend the first part of the lift completing the pass.
// The clock only moves forward if the thumb changes direction.
export function departingReview(start, elapsed, distance) {
  const inspection = ramp(distance, 0, 0.235)
  const clock = Math.max(elapsed, mix(start, Math.max(start, readingTime), inspection))
  const early = 1 - ramp(start, 1760, readingTime)
  const lift = distance * (1 - 0.924 * early * (1 - ramp(distance, 0.231, 0.735)))
  return { clock, lift }
}
const pulse = (t, a, b) => sin(PI * ramp(t, a, b))
export function exchange(clock) {
  const t = clock % 6410
  const send = ramp(t, 1330, 2240)
  const open = ramp(t, 2510, 3030) * (1 - ramp(t, 4320, 4710))
  const catchIt = pulse(t, 2150, 2480)
  const stamp = ramp(t, 4470, 4750)
  const dock = ramp(t, 5450, 6180)
  const appear = ramp(t, 10, 590)
  const launch = pulse(t, 1270, 2200)
  const x = mix(mix(3.622, 7.806, send) + catchIt * 0.187 - 0.874 * open, 6, dock)
  const y =
    mix(5.169 - 0.994 * launch + 0.169 * catchIt - 0.091 * open + 0.066 * sin(t / 357), 5.867, dock) +
    0.657 * (1 - appear)
  const w = (1.376 + 0.339 * launch + 0.608 * open) * appear * (1 - dock)
  return { x, y, w, t, launch, send, stamp, open, catchIt, dock, appear }
}
// A failed reference travels back to the author. Subsequent pairs
// inherit the open lane. The original break never recurs on idle.
// Hold the repaired file between the two posts, just as the gate opens.
export const linkedTime = 3160
export const cycle = 9560
export function processState(age) {
  const t = age % cycle
  const reused = age >= cycle
  const run = t > 4880
  const stage = run ? t - 4880 : t
  const original = !reused && !run
  const first = original ? ramp(t, 147, 936) : ramp(stage, 284, 1710)
  const reject = original ? ramp(t, 1030, 1450) * (1 - ramp(t, 2110, 2720)) : 0
  const arrive = first - reject
  const release = original ? ramp(t, 3070, 3810) : ramp(stage, 1010, 2310)
  const tap = original ? pulse(t, 1510, 2000) : 0
  const repair = original ? ramp(t, 1650, 2050) : 1
  const check = reused ? 1 : ramp(t, 2640, 2910)
  // The guide stays behind. The next pair sends code through that
  // route and performs the same inspection as the pair at the station.
  const guide = original ? ramp(t, 2900, 3090) : 1
  const read = original ? pulse(t, 3670, 4600) : ramp(stage, 2070, 2420) * (1 - ramp(stage, 3460, 3830))
  const confirm = original ? 0 : ramp(stage, 3650, 3860)
  const scan = original
    ? ramp(t, 621, 900) * (1 - ramp(t, 1030, 1230)) + ramp(t, 2340, 2580) * (1 - ramp(t, 2880, 3280))
    : ramp(stage, 1100, 1390) * (1 - ramp(stage, 1640, 1940))
  const x = 3.948 + 2.057 * arrive + 2.079 * release
  return {
    t,
    stage,
    guide,
    confirm,
    x,
    arrive,
    release,
    tap,
    repair,
    reject,
    read,
    check,
    scan,
    run,
    reused,
    original,
  }
}
