import { drawTug } from './vision-tug.js'
import { beat, discussion, poke, present, roomTime } from './vision-conversation.js'

const { sin, cos, min, max } = Math
export const git = 'M12 .5a11.8 11.8 0 0 0-3.73 23c.6.1.82-.26.82-.58l-.02-2.22c-3.33.72-4.04-1.42-4.04-1.42-.54-1.39-1.33-1.76-1.33-1.76-1.1-.74.08-.73.08-.73 1.21.08 1.85 1.24 1.85 1.24 1.07 1.85 2.81 1.31 3.5 1 .11-.78.42-1.31.76-1.61-2.65-.31-5.45-1.34-5.45-5.92 0-1.31.47-2.39 1.24-3.23-.13-.31-.53-1.53.12-3.19 0 0 1.01-.32 3.3 1.23a11.5 11.5 0 0 1 6 0c2.29-1.55 3.29-1.23 3.29-1.23.65 1.66.25 2.88.12 3.19a4.68 4.68 0 0 1 1.24 3.23c0 4.6-2.8 5.61-5.47 5.91.43.37.82 1.11.82 2.23l-.02 3.28c0 .32.22.69.83.58A11.8 11.8 0 0 0 12 .5Z'

export function book(p, x, y, angle, scale, color, top) {
  const { group, C, shape, line, hatch } = p
  group(x, y, angle, scale, () => {
    const cover = 'M0 0 L61 -15 L116 -5 L56 9 Z'
    const spine = 'M0 0 Q-6 10 -2 23 L57 33 Q52 24 56 9 Z'
    shape('M-2 23 L55 34 L117 18 L109 14 Z', color, 3.8)
    shape('M53 8 L114 -4 C110 3 109 11 115 18 L56 32 Z', C.cream, 3.4)
    line([60, 16, 110, 3], 1.25, '#4e3827')
    line([69, 20, 109, 10], 1.1, '#4e3827')
    line([62, 26, 91, 19], 1, '#4e3827')
    shape(spine, color, 3.6)
    hatch(spine, 4.7, -1.02, 1.3, '#4d30262e')
    line('M5 5 Q3 10 5 17', 2.4, '#ffffff89')
    shape(cover, top, 3.6)
  })
}

export function easel(p, { bare = false, legs = 1, clip = 1 } = {}) {
  const { C, line, shape, hatch } = p
  const tan = '#f6c780'
  const shadow = 'M89 455 Q254 451 381 451 L499 449 L793 452 L919 448 L941 456 L882 459 L534 461 L445 457 L361 465 Q225 464 86 465 Z'
  hatch(shadow, 5, -.43, 1.2, '#4d36299c', legs)
  hatch('M99 450 L281 451 L277 466 L91 465 Z', 4.3, -.55, 1.25, '#15121092', legs)
  for (const [x, y, angle, front, edge] of [
    [831,322,1.35,'M817 328 L833 322 L882 453 L864 454 Z', 'M833 322 L840 320 L886 448 L882 453 Z'],
    [551,395,-1.62,'M542 395 L561 395 L562 455 L544 456 Z', 'M561 395 L566 392 L566 452 L562 455 Z'],
    [350,395,-1.98,'M339 395 L360 398 L331 464 L311 462 Z', 'M360 398 L365 400 L337 463 L331 464 Z'],
    [724,401,1.94,'M712 404 L736 401 L754 465 L731 466 Z', 'M736 401 L742 398 L759 461 L754 465 Z'],
  ]) {
    p.group(x, y, angle * (1 - legs), .8 + .2 * legs, () => {
      p.ctx.translate(-x, -y)
      shape(edge, '#d89e61', 3)
      shape(front, tan, 4)
      hatch(front, 5, -.9, 1, '#79502d65')
    })
  }
  shape('M270 395 L287 407 Q531 407 828 415 L820 402 Z', '#ebd7bd', 3.9)
  const edge = 'M820 402 L875 46 Q886 52 886 62 L828 415 Z'
  shape(edge, '#ecdbc7', 4)
  hatch(edge, 5, -.92, 1.1, '#53312655')
  shape('M270 395 Q301 219 338 56 Q339 50 346 50 Q586 48 875 46 Q853 191 820 402 Q553 397 270 395 Z', C.cream, 4.6, 1, .32)
  if (clip > 0) p.group(605, 54, -.15 * (1 - clip), clip, () => {
    p.ctx.translate(-605, -54)
    clasp(p, tan)
  })
  if (!bare) {
    header(p)
    books(p)
  }
}

function clasp(p, tan) {
  const { line, shape } = p
  shape('M592 43 L596 18 Q596 14 603 14 L624 14 L629 19 L626 41 Z', '#be7c3d', 3.6)
  shape('M592 43 L596 18 Q596 14 603 14 L624 14 L619 42 Z', tan, 3.5)
  shape('M568 54 L570 41 Q571 37 576 37 L642 37 Q650 40 646 56 L639 58 L571 58 Q566 58 568 54 Z', tan, 3.8)
  line('M640 37 Q636 42 636 57', 3.2)
  line([576,42,595,42], 2.4, '#fff3d2c0')
}

export function header(p, q = 1, stamp = 1) {
  const { C, line, write, width, group } = p
  if (stamp > 0) group(808 - 29 * stamp, 95 - 29 * stamp, -.014, 2.43 * stamp, () => {
    p.ctx.fillStyle = C.ink
    p.ctx.fill(new Path2D(git))
  })
  group(365, 107, -.047, 1, () => {
    write('vision.md', 0, 0, 32, q * 1.24)
    write('vision.md', .65, .32, 32, q * 1.24)
    const underline = width('vision.md', 32) + 1
    line(`M-8 17 Q${underline * .55} 14 ${underline} 16`, 4.2, C.ink, p.ramp(q * 5, 4))
  })
}

export function books(p) {
  const { C } = p
  book(p, 124, 431, .039, 1.07, C.blue, C.sky)
  book(p, 132, 406, -.012, 1.02, C.gold, C.sun)
  book(p, 143, 381, .004, .96, C.red, C.coral)
}

export function caption(p, s, q = 1) {
  if(s.still)return
  const { C, group, write, line, ramp } = p
  p.fade(1-p.ease(s.t,2.15,.42),()=>{
    group(153, 125, -.26, 1, () => write('you.', 0, 0, 31, q * 1.9))
    line('M198 137 Q222 153 212 192', 3.4, C.ink, ramp(q, .5, .34))
    line('M202 177 L212 193 L224 178', 3.5, C.ink, ramp(q * 100, 82, 18))
  })
}

// A crayon crossing the bank from corner to corner, doubling back at the
// edges. Two passes leave little flecks of paper that show through the ink.
function graphite(x, width, slope) {
  const points = []
  for (let i = 0; i < 46; i++) {
    const u = i * 1.39 / 46
    const high = max(0, (u - 1) / .39)
    const low = min(1, u / .39)
    const y = i % 2 ? low : high
    points.push(x + width * (u - .39 * y) - slope * y + sin(i * 42) * 2.3,
      272 + y * 98 + cos(i * 17) * 2)
  }
  return points
}

const banks = [
  {
    land: 'M335 259 Q392 257 442 257 Q473 257 458 283 C446 307 438 341 450 373',
    grass: ['M354 259 Q353 248 344 245', 'M361 258 Q360 247 354 238', 'M365 257 Q369 242 375 239', 'M370 257 Q374 249 382 248'],
    marks: graphite(330, 147, 18),
    scratches: graphite(332, 146, 12),
    clip: 'M302 261 L462 261 Q468 273 458 283 C446 307 438 341 450 373 L301 382 Z',
  },
  {
    land: 'M679 373 C685 343 699 327 696 307 Q685 270 704 263 Q711 258 741 258 L806 258',
    grass: ['M752 258 Q749 247 741 245', 'M759 258 Q758 247 752 239', 'M762 257 Q765 239 781 227', 'M771 257 Q778 244 789 240'],
    marks: graphite(682, 127, 13),
    scratches: graphite(684, 127, 17),
    clip: 'M679 373 C685 343 699 327 696 307 Q685 270 704 263 L823 263 L819 381 L676 380 Z',
  },
]

// The same waterline masks the hull, fills the crayon wash and carries the
// final black stroke. Its end points are pinned to the graphite banks.
const crests = [
  [453,339,464,344], [475,349,486,344], [496,339,506,345], [517,351,528,345],
  [539,340,550,345], [562,352,573,346], [585,340,594,345], [607,352,617,346],
  [629,339,640,345], [650,351,663,345], [677,338,687,345],
]

// The baton touches the first trough at (463,345). One crest carries
// the color to the bow as the outline is drawn, then laps over the hull.
const ripple = t => 463 + (t - 1.953) * 342

function waterline(t, flow, pulse = 0, project) {
  let index = 0
  const point = project ? (x, y) => project(index++, x, y) : (x, y) => x + ' ' + y
  let d = 'M' + point(444, 345)
  const swell = x => pulse ? 13 * pulse * max(0, 1 - ((x - ripple(t)) / 25) ** 2) ** 2 : 0
  for (const [x, y, u, v] of crests) {
    const phase = t * 3.2 + (x - 562) * .102
    const height = 3.7 * flow * sin(phase)
    const drift = 3.1 * flow * cos(phase)
    d += ' Q' + point(x + drift, y + height - swell(x)) + ' '
    d += u === 687 ? point(687, 345) : point(u + drift, v + flow * 2.6 * sin(phase + 1.1) - swell(u))
  }
  return d
}
const waves = waterline(0, 0)

export function surfaceAt(t, flow = 0, project) {
  const pulse = beat(t, 1.953, .062, 2.14, .26)
  return pulse || flow || project ? waterline(t, flow, pulse, project) : waves
}

export function landscape(p, t, dry = false) {
  const { C, ramp, line } = p
  for (const [i, bank] of banks.entries()) {
    const start = i * .13 - .13
    line(bank.land, 4.8, C.ink, ramp(t, start, .24))
    for (const [j, blade] of bank.grass.entries()) {
      line(blade, 3.6, C.ink, ramp(t, start + .16 + .026 * j, .07))
    }
    p.clip(bank.clip, () => {
      const shade = ramp(t, start + .08, .35)
      line(bank.marks, 5.2, '#211e1d', shade)
      line(bank.scratches, 3.2, '#2b2724e0', shade)
      p.group(1.7, -1, 0, 1, () => line(bank.marks, 1.27, '#fff8ee53', shade))
      p.group(-1.3, 1, 0, 1, () => line(bank.scratches, .8, '#fff8ee4e', shade))
    })
  }
  if (!dry) river(p, t, surfaceAt(t), 0)
}

export function river(p, t, surface, flow) {
  const { C, ramp, line, shape, group } = p
  shape(surface + ' L679 372 L617 372 L614 373 L605 371 L564 373 L559 371 L528 372 L503 370 L478 373 L468 371 L449 372 Z',
    C.blue, 0, ramp(t, .26, .24))
  group(flow * 6 * cos(2 * t), flow * 2 * sin(2.5 * t), 0, 1, () => {
    line('M458 360 Q468 353 481 360 Q490 365 499 360 Q512 354 524 361', 3.6, C.ink, ramp(t, .36, .12))
  })
  group(flow * 5 * sin(1.7 * t), flow * 1.8 * cos(3 * t), 0, 1, () => {
    line('M536 365 Q549 370 560 364 Q571 359 580 364 Q590 370 599 364 Q610 358 621 364', 3.3, C.ink, ramp(t, .43, .14))
  })
  group(flow * 8 * sin(2.4 * t), flow * 2 * cos(1.85 * t), 0, 1, () => {
    line('M639 359 Q650 366 661 360', 2.7, C.cream, ramp(t, .5, .11))
  })
}

export function traveler(p, t, s) {
  passenger(p, t, s)
  route(p, t)
}

function passenger(p, t, s = {}, hit = Infinity) {
  const { C, line, shape, oval, ramp, dot } = p
  const sketch = (start, d) => ramp(t, .27 + start, d)
  const age = poke(s, 'traveler')
  const live = present(s)
  const wave = live * max(discussion(s.t ?? t).wave, beat(age, .11, .26, 1, .32), beat(hit, .27, .29, .85, .24))
  const hello = live * beat(age, 0, .13, 1, .22)
  const near = s.pointer && !s.still ? 1 - p.ease(Math.hypot(s.pointer.x - 420, s.pointer.y - 189), 31, 82) : 0
  const face = max(hello, near)
  const sway = wave * sin(15 * (hello ? age : s.t ?? t))
  oval(421, 184, 16, 15, C.cream, 4.1, sketch(0, .13))
  line('M416 169 Q409 164 415 159', 2.9, C.ink, sketch(.09, .04))
  dot(422 - 5 * face, 182 + wave, 2.1 * sketch(.11, .03))
  dot(430 - 5 * face, 181 + face + wave, 2.1 * sketch(.13, .03))
  line(`M${424 - 6 * face} 190 Q${426 - 6 * face} ${190 + wave * 4} ${429 - 6 * face} 190`, 2.4, C.ink, sketch(.15, .03))
  line('M420 199 L425 237 L411 237 L417 200', 3.6, C.ink, sketch(.15, .09))
  line('M417 237 L409 257 L404 257 M422 237 L425 257 L430 257', 3.7, C.ink, sketch(.21, .08))
  const x = 434 + 14 * wave + 4 * sway, y = 216 - 32 * wave
  line(`M422 202 Q${425 + 20 * wave} ${215 - 7 * wave} ${x} ${y} M417 201 Q397 199 391 216`, 3.7, C.ink, sketch(.27, .09))
  if (wave) p.group(x, y, .21 + .6 * sway, wave, () => line('M0 0 L-5 -5 M0 0 L1 -7 M0 0 L6 -3', 2.7))
  line('M418 201 L397 226', 3.2, C.ink, sketch(.3, .06))
  shape('M387 214 L407 220 L401 237 L381 231 Z', C.cream, 3.6, sketch(.33, .09))
  line('M385 222 L393 229 L404 227', 2.5, C.ink, sketch(.4, .05))
  line('M394 162 L384 150 M402 155 L399 140 M412 152 L416 141', 3.55, C.ink, sketch(.41, .15))
}

function route(p, t) {
  const { C, line, ramp } = p
  for (let i = 0; i < 11; i++) {
    const x = 457 + 25 * i, y = 219 - 3 * sin(i * .29)
    line([x, y, x + 12 + sin(i), y + cos(i) * .5], 4.9, C.ink, ramp(t, .76 + i * .033, .035))
  }
  line('M721 219 L739 219 L723 208 M739 219 L723 230', 5.1, C.ink, ramp(t, 1.11, .1))
}

// A second whistle can interrupt the first while the tug is still leaning
// forward. Keep both motions until the new one takes over.
function sailing(t, flow, blows, ago = 0) {
  t -= ago
  let distance = 0, bounce = 0, release = 0, lean = 0
  const at = roomTime(t)
  const age = at - (at < 19 ? 11.14 : 22.54)
  let puff = beat(age, 0, .29, .41, .47) * flow
  for (const blow of blows) {
    const h = blow - ago
    if (h < 0 || h >= 1.92) continue
    distance = max(distance, beat(h, 0, .72, .84, 1.08))
    bounce = max(bounce, beat(h, 0, .08, .08, .32))
    release = max(release, beat(h, 0, .11, .62, .46))
    lean = max(lean, beat(h, .13, .2, .33, .34))
    puff *= 1 - beat(h, 0, .12, 1.4, .44)
  }
  const x = 565 + 4 * sin(t * 1.37) - 42 * distance
  const y = 345 + 1.6 * sin(t * 3.2) - 5 * bounce - 2 * puff
  const angle = .023 * sin(t * 3.2) + .11 * bounce - .06 * lean
    + .028 * flow * sin(t * 2.43) - .051 * puff
  return {x, y, angle, puff, release, age}
}

function stack({x, y, angle, scale = 1}) {
  // The local (6,-81) at which drawTug joins the plume to the funnel.
  return [x + scale * (6 * cos(angle) + 81 * sin(angle)), y + scale * (6 * sin(angle) - 81 * cos(angle))]
}

function whistle(p, pose) {
  const {x, y, scale = 1, t, flow, blows, project} = pose
  if (blows[0] > 1.53) return
  const { C, line, shape, group, ease, fade, mix } = p
  const [sx, sy] = stack(pose)
  let toot = 0, spray = 0
  for (let j = blows.length - 1; j >= 0; j--) {
    const hit = blows[j]
    toot = max(toot, beat(hit, 0, .13, .52, .26))
    spray = max(spray, beat(hit, .15, .12, .8, .38))
    for (let i = 0; i < 3; i++) {
      // Wait until the funnel is drawn. A new blast replaces only the
      // steam that hasn't left yet. Airborne clouds finish their own arcs.
      const age = min(hit, t - 2.54) - i * .23
      if (age <= 0 || age >= .95 || j && age <= blows[j - 1]) continue
      const launch = sailing(t, min(flow, ease(t - age, 2.76, .52)), blows, age)
      const [ox, oy] = stack(project ? project(launch, age) : launch)
      const loose = ease(age, 0, .15), life = ease(age, 0, .95)
      const u = mix(sx, ox, loose) + life * 98
      const v = mix(sy, oy, loose) - 5 * loose - life * 15 - 2 * sin(life * Math.PI)
      const size = (.3 * ease(age, 0, .08) + .93 * ease(life, 0, .48)) * (1 - i * .11)
      fade(1 - ease(life, .73, .27), () => group(u, v, -.22, size, () => {
        shape('M-15 -3 Q-12 -13 -3 -12 C4 -24 22 -12 17 -3 Q21 6 8 9 Q0 16 -9 9 Q-20 8 -15 -3 Z', C.cream, 3.2)
      }))
    }
  }
  fade(toot, () => group(x - 19 * scale, y - 80 * scale, -.72, scale * (.6 + .4 * toot), () => {
    line('M-11 -7 L-18 -16 M-2 -10 L-3 -28 M7 -8 L14 -21', 3.8)
  }))
  fade(spray, () => group(x, y, 0, scale, () => {
    line('M-46 -1 Q-60 -15 -65 -12 M45 -1 Q56 -12 67 -8 M67 -3 Q73 -9 82 -8', 3)
  }))
}

// The sheet can leave the easel during any of these gestures. The map
// uses the same pose and clouds until the boat settles into the valley.
export function voyage(s, hit, flow) {
  const { t } = s
  const blows = hit < 3 ? [hit] : []
  for (let old = s.prev; blows.length && blows.length < 3 && old?.action === 'tug'; old = old.prev) {
    blows.push(blows.at(-1) + old.since)
  }
  const pose = sailing(t, flow, blows)
  const steam = 1 + sin(t * 2.1) * .035 + (s.hot === 'tug' ? .1 : 0) - .42 * pose.puff - .86 * pose.release
  return {...pose, steam, t, flow, blows}
}

export function afloat(p, pose, surface, air = 1) {
  const { x, y, angle, steam, t, flow, blows, age, scale = 1 } = pose
  p.clip(surface + ' L687 210 L444 210 Z', () => {
    drawTug(p, x, y, scale, { q: p.ramp(t, 1.98, .69), angle, puff: steam })
  })
  // Two small replies, first to the pointer, then to the waving traveler.
  // Save the three large clouds and the dash upriver for the whistle.
  if (flow && age > 0 && age < 1.55 && !blows.some(h => h >= age && h - age < 1.4)) {
    const drift = p.ramp(age, 0, 1.55)
    p.fade(beat(age, 0, .16, 1.04, .51) * flow, () => {
      p.group(614 + 54 * drift, 243 - 8 * drift + 2 * sin(age * 5), -.12, .53 + .49 * sin(drift * Math.PI), () => {
        p.shape('M-10 -2 Q-6 -13 1 -8 C11 -12 16 1 9 5 Q6 10 0 7 Q-11 10 -10 -2 Z', p.C.cream, 3.1)
      })
    })
  }
  if (blows.length) p.fade(air, () => whistle(p, pose))
}

export function boat(p, s, hit, surface = surfaceAt(s.t), flow = 0) {
  const { t } = s
  const { C, line, ramp } = p
  const touch = beat(t, 1.953, .05, 2.11, .076)
  if (touch) {
    p.clip(surface + ' L687 210 L444 210 Z', () => {
      p.group(ripple(t), 345 - 12 * touch, 0, touch, () =>
        p.shape('M-18 8 C-13 -2 -12 -6 -3 -7 Q11 -12 18 8 Z', C.gold, 0))
    })
  }
  if (t > 1.98) afloat(p, voyage(s, hit, flow), surface)
  line(surface, 4.4, C.ink, ramp(t, .21, .21))
}

export function board(p, s, hit) {
  const { t } = s
  p.layer('vision:easel', () => easel(p), [75, 4, 878, 471])
  if(!s.hideCaption)caption(p,s)
  const paint = time => {
    landscape(p, time, true)
    route(p, time)
  }
  if (t >= 1.21) p.layer('vision:sketch', () => paint(2), [290, 131, 540, 255])
  else paint(t)
  const flow = p.ease(t, 2.76, .52) * present(s)
  const surface = surfaceAt(t, flow)
  river(p, t, surface, flow)
  passenger(p, t, s, hit)
  boat(p, s, hit, surface, flow)
}
