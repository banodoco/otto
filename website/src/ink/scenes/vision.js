import { board } from './vision-board.js'
import { crowd, floor, seatAt } from './vision-crowd.js'
import { beat, discussion, poke, present } from './vision-conversation.js'
export { crowd, floor }

const { sin, cos, max, hypot } = Math
export const still = 2.68
export const cursor = { tug: 'Toot the tug’s whistle' }
export const favorite = 'red'

export function actor(x, y, s) {
  if (s.still) return ''
  const pad = s.small ? 14 : 5
  if (hypot(x - 204, y - 255) < 46 + pad ||
      x > 168 - pad && x < 232 + pad && y > 282 && y < 381 + pad) return 'presenter'
  if (s.t > .57 && x > 386 - pad && x < 438 + pad && y > 164 - pad && y < 257 + pad) return 'traveler'
  return seatAt(x, y, s.t, pad)
}

export function pick(x, y, s) {
  const left = s.action === 'tug' && s.since < 1.92 ? 458 : 498
  return s.t >= 2.42 && x > left && x < 638 && y > 224 && y < 360 ? 'tug' : ''
}

export function presenter(p, t, hit, reach = 1, s = {}) {
  const { C, line, shape, oval, group, ease } = p
  const { at, listen, explain, river, back, wave, boast } = discussion(t)
  const age = poke(s, 'presenter')
  const hello = beat(age, .07, .27, .88, .37) * present(s)
  const near = s.pointer && !s.still ? 1 - ease(hypot(s.pointer.x - 203, s.pointer.y - 257), 56, 122) : 0
  const face = max(hello, back, near * ease(t, 2.84, .37))
  // Blue has held up the drawing. Look down at the copy, then nod.
  const approve = beat(t, 4.65, .21, 5.13, .26) * present(s) * (1 - face) * (1 - beat(hit, 0, .1, 1.15, .31))
  const nod = beat(t, 1.44, .19, 1.72, .24) + beat(at, 9.56, .19, 9.82, .26) +
    beat(at, 15.36, .12, 15.52, .23) - beat(age, 0, .1, .12, .23) * present(s) +
    approve * beat(t, 4.88, .14, 5.05, .2)
  const glance = max(beat(t, 1.23, .15, 1.75, .19), listen, .8 * boast) * (1 - face) + .82 * approve
  const toRiver = max(beat(t, 1.68, .32, 2.49, .43), explain, river)
  const startle = ease(hit, .04, .1) - ease(hit, .17, .35)
  const point = ease(hit, .18, .38) - ease(hit, 1.35, .48)
  const consider = beat(at, 6, .32, 7.3, .46) + beat(at, 17.93, .26, 19.42, .53)
  const breathe = sin(2.42 * t)

  // The toe and heel stay planted. A slight shift at the hips makes room for
  // the pointer to swing down from the traveler to the river.
  const x = 207 + toRiver * 6 + consider * 4 + breathe
  const y = 290 + nod * 4 - startle * 4 + sin(t * 3.2) * 1.4
  line(`M${x} ${y} L204 327 L184 379 L178 380 M204 327 L212 377 L219 378`, 4)
  const flick = hello ? hello * sin(age * 17) : 0
  const palm = 194 - 57 * hello + 5 * flick, wrist = 324 - 55 * hello
  line(`M${x} ${y} Q185 296 ${173 - 18 * hello} 314 Q${172 - 34 * hello} 318 ${palm} ${wrist}`, 3.7)
  group(palm, wrist, 2.88 * hello + flick * .4, 1, () => {
    line('M0 -2 Q1 10 -7 11 L-3 -1', 3)
    if (hello) line('M-3 3 Q-8 9 -12 8 M0 3 L4 9', 2.8, C.ink, hello)
  })

  const sweep = -.14 - .55 * ease(t, .08, .27) + .34 * ease(t, .36, .34)
    - .21 * ease(t, .73, .41) + max(toRiver, point) + .19 * consider + .16 * glance * ease(t, 3) - .1 * wave
  const tilt = sweep + .035 * sin(1.7 * t) + startle * .12 - .87 * (1 - reach)
  const handX = x + 61 * cos(.58 * tilt) + 10 * toRiver, handY = y + 63 * sin(.58 * tilt)
  line(`M${x} ${y} Q${x + 29} ${y + 7} ${handX} ${handY}`, 3.9)
  group(handX, handY, tilt - .17, 1, () => {
    const tip = 22 + reach * (102 + 65 * Math.max(toRiver,point))
    line([7, 0, tip, 0], 9.3, C.cream)
    oval(0, 0, 9.2, 6.4, C.cream, 3.1)
    line([-12, 0, tip, 0], 4.1)
    shape('M-3 -5 Q-11 -7 -12 0 Q-12 6 -4 5 L-3 1 Q1 1 1 -2 Q0 -5 -3 -5 Z', C.cream, 2.9)
  })

  // One unruly hair, a glance over the shoulder, then a small nod.
  const nodAtBoat = max(toRiver, point)
  group(x - 4, y - 34, -.28 + .63 * glance + .19 * nodAtBoat + .22 * consider + .23 * face, 1, () => {
    shape('M-37 -2 C-35 -22 -21 -34 0 -34 C19 -34 38 -21 38 -1 C39 16 24 33 2 34 C-19 35 -39 21 -37 -2 Z', C.cream, 4.2, 1, .41)
    line(`M-8 -33 C-15 -46 -2 ${-55 - startle * 4} ${6 - 4 * glance} -49`, 3.3)
    const blink = beat(t % 4.15, 3.43, .074, 3.52, .087)
    const wink = beat(age, .26, .08, .55, .096) * present(s)
    const eyeX = -2 * glance + 4 * approve - 8 * face + (s.pointer ? 5 * near * Math.tanh((s.pointer.x - x) / 32) : 0)
    const eyeY = 6 * glance + (s.pointer ? 6 * near * Math.tanh((s.pointer.y - y + 34) / 28) : 0)
    for (const eye of [-3, 19]) {
      const shut = eye < 0 ? max(wink, blink) : blink
      oval(eye + eyeX, -3 + eyeY, 3.8 + 2 * shut, 4.3 - 3.3 * shut, C.ink, 0, 1, 0)
    }
    const smile = max(beat(t, 2.05, .32, 3.53, .32), hello * 1.65, face, wave, explain, approve * 1.25) + startle
    const word = beat(at, 10.02, .08, 10.29, .11) + beat(at, 10.45, .11, 10.61, .14) +
      beat(at, 22.85, .13, 23.12, .16)
    group(-8 * face, 0, 0, 1, () => {
      line(`M3 13 Q9 ${13 + smile * 5 + word * 7} 15 13`, 3.5)
      if (word) line('M3 13 Q8 10 15 13', 2.8, C.ink, word)
    })
  })
}

export function draw(p, s) {
  if (s.still) {
    // Let the reader sound the whistle without starting a moving scene.
    const toot = s.action === 'tug'
    s = { ...s, t: toot ? 3.17 : still, hot: '', pointer: null, prev: null,
      since: toot ? (s.count % 2 ? .5 : .24) : Infinity }
  }
  const hit = s.action === 'tug' ? s.since : Infinity
  floor(p)
  board(p, s, hit)
  presenter(p, s.t, hit, 1, s)
  crowd(p, s, hit)
}
