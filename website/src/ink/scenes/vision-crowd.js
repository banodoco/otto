import { ease, mix, ramp } from '../paths.js'
import { beat, discussion, poke, present, readiness, roomTime } from './vision-conversation.js'

// The six silhouettes from the chart, gathered around the front of the easel.
// The outline of each front plane is clockwise. Depth runs away from us,
// to either side, with a different vanishing direction for each seat.
const { sin, cos, hypot, max, min } = Math
const blue = ['#538aff', '#a6c5ff', '#4076e1']
const yellow = ['#ffd527', '#ffe782', '#f0b622']
export const crew = {
  builder: {
    paint: blue, depth: [-44, -17],
    front: [[150,521],[221,497],[222,650],[85,708],[84,642],[150,616]],
    head: [183,548,13.4,-.33], bounds: [29,470,205,252],
  },
  courier: {
    paint: yellow, depth: [-31, -15],
    front: [[329,506],[462,478],[463,531],[528,518],[528,575],[395,602],[394,549],[330,564]],
    head: [421,517,12.4,-.19], bounds: [286,450,255,164],
  },
  apprentice: {
    paint: ['#fff8e9', '#fffdf8', '#e8d5be'], depth: [35, -19],
    front: [[636,481],[698,496],[698,547],[760,562],[760,511],[817,525],[816,621],[636,579]],
    head: [670,517,12.2,.27], bounds: [627,448,243,188],
  },
  red: {
    paint: ['#ff4c31', '#ff9778', '#df3e26'], depth: [35, -23],
    front: [[464,625],[656,654],[651,714],[584,704],[578,782],[516,773],[521,694],[460,684]],
    head: [558,673,14.4,.16], bounds: [444,589,260,202],
  },
  note: {
    paint: blue, depth: [41, -24],
    front: [[742,655],[876,682],[877,610],[933,621],[932,766],[740,725]],
    head: [796,696,13,.22], bounds: [723,569,263,211],
  },
  reviewer: {
    paint: yellow, depth: [-49, -19],
    front: [[243,637],[352,605],[354,735],[244,767]],
    head: [308,652,14,-.27], bounds: [183,574,184,205],
  },
}

// Front row first. Keep the empty corners of the L and the T open.
export function seatAt(x, y, t, pad) {
  if (y < 449 - pad) return ''
  const inBox = (l, top, r, bottom) =>
    x >= l - pad && x <= r + pad && y >= top - pad && y <= bottom + pad
  const {cx, cy} = coffee({ease}, t)
  if (inBox(cx - 21, cy - 21, cx + 34, cy + 24)) return 'coffee'
  if (inBox(194, 620, 354, 749) || inBox(246, 594, 350, 766)) return 'reviewer'
  if (inBox(460, 622, 677, 692) || inBox(516, 650, 604, 778)) return 'red'
  if (inBox(741, 648, 967, 743) || inBox(877, 599, 970, 756) || inBox(761 - 54 * sharing(t), 717, 813, 779)) return 'note'
  if (inBox(637, 472, 714, 586) || inBox(667, 548, 837, 596) || inBox(760, 511, 848, 612)) return 'apprentice'
  if (inBox(298, 498, 456, 552) || inBox(351, 478, 461, 528) || inBox(388, 522, 528, 586)) return 'courier'
  if (inBox(106, 503, 221, 655) || inBox(46, 631, 198, 691)) return 'builder'
  return ''
}

export function rounded(points) {
  let d = ''
  for (const [i, [x, y]] of points.entries()) {
    const r = 2.4 + .9 * sin(x * y)
    const near = ([u, v]) => {
      const step = r / hypot(u - x, v - y)
      return (x + (u - x) * step) + ' ' + (y + (v - y) * step)
    }
    d += (i ? ' L' : 'M') + near(points.at(i - 1))
    d += ' Q' + x + ' ' + y + ' ' + near(points[(i + 1) % points.length])
  }
  return d + ' Z'
}

export function block(p, who) {
  const { paint, depth: [dx, dy], front, bounds } = crew[who]
  p.layer('vision:' + who, () => {
    for (const [i, [x, y]] of front.entries()) {
      const [u, v] = front[(i + 1) % front.length]
      if ((v - y) * dx <= (u - x) * dy) continue
      const upper = u - x > 20
      const facet = rounded([[x, y],[x + dx, y + dy],[u + dx, v + dy],[u, v]])
      p.shape(facet, paint[upper ? 1 : 2], 3.8, 1, .95)
      if (!upper) {
        p.hatch(facet, 4.1, -.92, 1.26, '#251917ad')
        p.hatch(facet, 9.5, 1.21, .85, '#291b172e')
      } else {
        p.hatch(facet, 3.8, -.78, 1.5, '#fffdf63e')
      }
    }
    const face = rounded(front)
    p.shape(face, paint[0], 0, 1, who === 'apprentice' ? .45 : 1)
    p.clip(face, () => {
      p.line(face, 11, '#6d341219')
      for (const [i, [x, y]] of front.entries()) {
        const [u, v] = front[(i + 1) % front.length]
        if (u - x > 30) p.line([x + 5, y + 6, u - 8, v + 3], 3, '#fff9e451')
      }
    })
    p.line(face, 4.2)
  }, bounds, 1.5)
}

export function floor(p, arrive) {
  const draw = () => {
    for (let i = -10; i <= 10; i++) {
      for (const sign of [-1, 1]) {
        const base = 576 + i * 58 + 18 * sign
        const ax = 500 - sign * (base - 456) / .37
        const bx = 500 - sign * (base - 788) / .37
        const left = max(11 + 12 * cos(i), min(ax, bx))
        const right = min(989 - 13 * sin(i), max(ax, bx))
        if (right <= left) continue
        p.line([left, base + sign * .37 * (left - 500), right, base + sign * .37 * (right - 500)],
          .9, '#906f5234', arrive ? p.ease(arrive.u, .12 + i*.005 + sign*.025, .48) : 1)
      }
    }
    for (const [i,d] of [
      'M9 685 L65 666 L220 637 L243 647 L125 700 L86 718 Z',
      'M301 565 L512 547 L553 571 L398 609 L377 600 L349 568 Z',
      'M604 573 L738 568 L883 610 L815 635 Z',
      'M141 750 L330 722 L398 731 L249 777 Z',
      'M480 776 L533 749 L656 755 L584 790 L511 784 Z',
      'M704 723 L871 705 L991 745 L927 781 L805 770 Z',
    ].entries()) {
      const shade = arrive ? arrive[['builder','courier','apprentice','gold','red','blue'][i]] : 1
      p.hatch(d, 5.2, -.44, 1.15, '#402614a3', shade)
      p.hatch(d, 8, -.62, 1, '#40261445', shade)
    }
  }
  if (arrive) draw()
  else p.layer('vision:floor', draw, [0, 446, 1000, 352])
}

export function emphasis(p, x, y, angle, amount) {
  if (amount <= 0) return
  p.group(x, y, angle, .3 + .7 * amount, () => p.fade(amount, () => {
    p.line('M-6 -5 L-15 -18 M1 -9 Q0 -11 1 -28 M9 -6 L16 -21', 3.3)
  }))
}

// Eyes lead the hand. Turn the glance back into the plane of the face so
// even the very tilted pairs track the same point on the drawing.
export function watch(p, who, targetX, targetY, blink, brow, lid = 0, tilt = 0, face = 0, frown = 0) {
  const [x, y, r, slant] = crew[who].head
  const a = slant + tilt
  const u = targetX - x, v = targetY - y
  const distance = max(25, hypot(u, v))
  const dx = (u * cos(a) + v * sin(a)) / distance * (1 - face)
  const dy = (v * cos(a) - u * sin(a)) / distance * (1 - face)
  p.group(x + 3 * dx, y + 3 * dy, a, r / 13, () => {
    if (blink > .85) p.line('M-24 0 Q-13 6 -3 0 M3 0 Q13 6 24 0', 2.8)
    else p.eyes(0, 0, 13, dx, dy, blink, lid)
    for (const sign of [-1, 1]) {
      const high = -17.8 - 3 * brow * sign + lid * 5 + blink * 2
      p.group(13 * sign, high, sign * (.13 - .61 * frown), 1, () => {
        p.line(who === 'red' ? 'M-7 0 Q1 -2 6 0' : 'M-7 0 Q1 -5 7 -1', 2.75)
      })
    }
  })
}

// Hands folded against cheeks, in three slightly different poses.
function clasp(p, x, y, angle, spread, lift, share, side, flutter) {
  p.group(x, y, angle, 1, () => {
    for (const sign of [-1, 1]) {
      const open = side === sign ? share : 0
      // Round the cheek before raising the wrist. The apprentice keeps
      // the palm up. The courier reaches right across the span.
      const point = spread === 26
      const arc = sin(open * Math.PI)
      const px = sign * (5 + open * (point ? 124 : 82) + 9 * arc)
      const py = -lift * 6 + 13 * arc - open * (point ? 2 : 43)
      const elbow = sign * (spread + 2 + open * 17)
      p.line(`M${sign * spread} 36 Q${elbow} 44 ${elbow - sign * 8} 37 Q${sign * (10 + 64 * open)} ${25 + 15 * arc} ${px} ${py + 4}`, 3.7)
      p.group(px, py, -sign * .26 + open * (point ? 1.52 : .21 * sign + flutter), 1, () => {
        p.oval(0, 0, 4.3 + open * 2, 8.3, null, 3.3)
        if (open) p.line('M-5 -3 Q-12 -7 -12 -12 M0 -7 L0 -17 M5 -4 Q11 -8 10 -14', 3.2, p.C.ink, open)
      })
    }
  })
}

export function pencil(p, x, y, angle) {
  const { C, shape, line } = p
  p.group(x, y, angle, 1, () => {
    shape('M-4 -31 Q0 -36 5 -31 L5 17 L0 27 L-4 17 Z', C.gold, 3.4)
    shape('M-4 -26 L-4 -31 Q0 -36 5 -31 L5 -26 Z', C.coral, 2.6)
    line('M-3 -23 L4 -23 M-1 -19 L-1 14', 1.6, '#77360e9c')
    shape('M-4 17 L5 17 L0 27 Z', C.stone, 2.4)
    line([1, 24, 0, 27], 3)
  })
}

export function fingers(p, x, y, angle) {
  p.group(x, y, angle, 1, () => {
    p.shape('M-5 -2 C-6 -10 12 -12 9 -3 Q14 1 9 5 Q6 11 -2 8 Q-9 5 -5 -2 Z', p.C.white, 3.3)
    p.line('M1 -3 L9 -3 M3 3 L9 3', 2)
  })
}

function coffee(p, t) {
  const { ease } = p
  const now = roomTime(t)
  const time = now < 14 ? now : now - 12.52
  const reach = ease(time, 5.16, .43) - ease(time, 7.24, .38)
  const sip = ease(time, 5.62, .53) - ease(time, 6.61, .57)
  const tilt = now < 14 ? beat(time, 6.02, .24, 6.54, .24) :
    .87 * beat(time, 5.96, .18, 6.18, .16) + beat(time, 6.32, .14, 6.56, .19)
  const glance = ease(time, 4.93, .12) - ease(time, 5.88, .21)
  const land = beat(time, 7.1, .08, 7.25, .22)
  return { reach, sip, tilt, glance, land, cx: 397 - sip * 75,
    cy: 732 - sip * 38 - tilt * 5 - 8 * sin(sip * Math.PI) }
}

function mug(p, t, cup) {
  const { C, shape, oval, line } = p
  p.fade(1 - cup.sip, () => {
    p.hatch('M357 752 L437 748 L445 759 L389 764 Z', 5.2, -.44, 1.15, '#402614a3')
  })
  const knock = cup.knock || 0
  p.group(cup.cx + 4 * knock, cup.cy - 6 * knock, .03 - cup.tilt * .29 + .19 * knock, 1, () => {
    shape('M18 -11 Q38 -14 33 4 Q30 12 17 10 L17 3 Q25 5 26 -2 Q26 -6 18 -5 Z', C.cream, 3.3)
    shape('M-20 -17 Q-20 1 -19 20 Q0 29 20 20 L21 -16 Z', C.cream, 3.7)
    oval(1, -17, 20.5, 5.8, C.white, 3.3)
    oval(1, -16, 16, 3.2, C.ink, 0, 1, 0)
    line('M-7 -1 L-13 4 L-7 9 M3 -4 L-2 12 M9 -1 L15 4 L9 9', 2.7)
    p.fade(1 - min(1, cup.sip * 2), () => {
      // Each wisp curls higher as the one beside it breaks up.
      for (const sign of [-1, 1]) {
        const u = (t * .65 + (sign + 1) * .25) % 1
        const curl = 4 * sin(t * 3.1 + sign)
        const h = 20 + 6 * u
        p.fade(beat(u, 0, .13, .73, .27), () => p.group(sign * 6, -26 - 10 * u, curl * .04, 1, () => {
          line(`M0 0 C${9 - curl} -9 ${-9 - curl} -12 ${curl} ${-h}`, 2.6)
        }))
      }
    })
    if (cup.land || knock) line('M25 19 L37 17 M23 23 L31 27', 2.5, C.ink, max(knock, cup.land))
    if (knock) line('M-20 -24 Q-24 -35 -32 -32 M-16 -23 L-17 -31', 2.9, C.ink, knock)
  })
}

export function reviewer(p, t, ask, lift, cup, keepMug=true, tap = 0) {
  const tip=beat(t,1.52,.17,1.78,.31) + tap
  const x = 278 + 4 * ask - 10 * cup.sip, y = 714 - 14 * ask - lift * 5 - 8*tip
  p.line(`M246 710 Q251 742 ${x} ${y}`, 4)
  pencil(p, x, y, -.64 - ask * .05 - .76 * tap - .49*tip + .049 * sin(2 * t))
  fingers(p, x, y, -.51)

  const { reach, tilt, cx, cy } = cup
  const arc = sin(Math.PI * reach)
  const handX = p.mix(333 + ask * 47, cx + 31, reach)
  const handY = p.mix(710 - 71 * ask - lift * 3 - 6 * sin(ask * Math.PI), cy - tilt * 8, reach) - 42 * arc
  p.line(`M344 719 Q${361 + ask * 29 + reach * 43 - 34 * arc} ${732 - 44 * ask + reach * 24 - 55 * arc} ${handX} ${handY}`, 4)
  if(keepMug)mug(p, t, cup)
  const grip = p.ease(reach, .79, .18)
  p.fade(1 - grip, () => {
    p.group(handX, handY, -.68 + ask * .8 + lift * .21 + reach * 1.52, 1, () => {
      p.shape('M-7 1 C-10 -4 -17 -12 -13 -15 Q-10 -17 -7 -12 C-10 -28 -5 -32 -2 -23 C-2 -31 5 -31 5 -23 C10 -31 13 -25 12 -16 Q14 -6 8 3 Q0 9 -7 1 Z', p.C.white, 3.2)
      p.line('M-2 -23 L-1 -13 M5 -23 L5 -13', 2.5)
    })
  })
  p.fade(grip, () => fingers(p, handX, handY, 2.88 - tilt * .24))
}

// Seconds, x, y on the little sheet. The pencil follows the crossing a
// fraction behind the speaker. Only after the answer does it add the tug.
const record = [
  { points: [[.85,-15,14], [.91,-10,14]] },
  { points: [[.96,-5,14], [1.01,0,14]] },
  { points: [[1.06,5,14], [1.14,16,14], [1.18,10,10]] },
  { points: [[1.21,16,14], [1.26,10,18]] },
  { fill: 'gold', points: [[3.46,-9,34], [3.59,22,34], [3.64,18,42], [3.75,-3,41], [3.81,-9,34]] },
  { fill: 'gold', points: [[3.85,-2,34], [3.9,-2,27], [3.98,15,27], [4.03,15,34]] },
  { points: [[4.08,4,27], [4.12,4,20], [4.17,10,20], [4.21,10,27]] },
  { ink: 'blue', points: [[4.29,-7,47], [4.34,-1,45], [4.39,7,48], [4.46,15,45], [4.51,25,47]] },
].map(mark => ({ ...mark, path: mark.points.flatMap(([, x, y]) => [x, y]) }))
const pencilPath = record.flatMap(mark => mark.points)

function nib(a, b, t) {
  const u = ramp(t, a[0], b[0] - a[0])
  return [mix(a[1], b[1], u), mix(a[2], b[2], u)]
}

function marks(p, t) {
  for (const mark of record) {
    const { points, fill, ink = 'ink' } = mark
    if (t <= points[0][0]) break
    let path = mark.path
    if (t < points.at(-1)[0]) {
      const j = points.findIndex(point => point[0] >= t)
      path = path.slice(0, j * 2)
      path.push(...nib(points[j - 1], points[j], t))
    }
    if (fill) p.shape(path, p.C[fill], 0)
    p.line(path, 2.5, p.C[ink])
  }
}

// Show the apprentice what was agreed. The second glance comes just
// before the pencil goes back over the crossing.
function sharing(t) {
  return beat(t, 4.54, .23, 5.02, .32) + beat(roomTime(t), 17.27, .32, 18, .3)
}

function padPose(writing, show) {
  return [787 - 51 * show, 727 - 22 * show, .045 + .024 * writing - .2 * show, 1 + .26 * show]
}

function notes(p, t, writing, age, show) {
  const [px, py, a, k] = padPose(writing, show)
  // If interrupted, still finish the mark. Fan the pencil away from the
  // eyes before raising it as a little warning.
  const lift = show * (1 - ease(writing, 0, .7))
  const angle = mix(.87 - .65 * lift, 1.14 + .44 * show + .09 * sin(t * 13), writing)
  let x = 831 + 18 * lift, y = 737 - 42 * lift
  if (writing) {
    // Revisit the two parts of the drawing as they come up in conversation.
    const at = roomTime(t)
    const time = at < 10 ? at : at < 17 || at >= 22 && at < 29 ?
      3.21 + age : .85 + .41 * ramp(age, .25, 1.05)
    const j = pencilPath.findIndex(point => point[0] >= time)
    const i = j < 0 ? pencilPath.length - 1 : max(1, j)
    const [u, v] = nib(pencilPath[i - 1], pencilPath[i], time)
    // The lead sits exactly 27 units below the hand in pencil space.
    x = mix(x, px + k * (u * cos(a) - v * sin(a)) + 27 * sin(angle), writing)
    y = mix(y, py + k * (v * cos(a) + u * sin(a)) - 27 * cos(angle), writing)
  }
  p.line(`M873 711 Q867 769 ${x} ${y}`, 4.1)
  pad(p, writing, t, show)
  pencil(p, x, y, angle)
  fingers(p, x, y, 2.6)
}

export function pad(p, writing, t = 0, show = 0) {
  const [x, y, a, k] = padPose(writing, show)
  if (show) {
    const u = x + k * (-22 * cos(a) - 27 * sin(a)), v = y + k * (27 * cos(a) - 22 * sin(a))
    p.line(`M767 ${733 - 12 * show} Q${773 - 114 * show} ${744 - 21 * show} ${u} ${v}`, 4)
  }
  p.group(x, y, a, k, () => {
    p.shape('M-22 0 L23 1 L40 51 L33 56 L-9 54 Z', p.C.stone, 3.2)
    p.line([21, 2, 36, 53], 1.9)
    p.shape('M-26 1 L19 1 L33 56 L-12 54 Z', p.C.cream, 3.6)
    for (let i = 0; i < 5; i++) {
      p.group(i * 8.5 - 20, 2, 0, 1, () => p.line('M1 4 C-6 3 -2 -12 1 -8 Q4 -7 4 -1', 2.9))
    }
    p.line('M-13 16 L11 16 M-10 23 L2 23 M6 23 L14 23 M-8 31 L10 31', 1.4, '#a384674f')
    marks(p, t)
    fingers(p, -22, 27, -.12)
  })
}

// Offsets from Red's two raised wrists. The roller catch uses these exact
// coordinates so a turn can interrupt the boast, the rest or the wave.
export function redWrist(s, sign, lift = 0, free = present(s)) {
  const { t } = s
  const age = poke(s, 'red')
  const hello = beat(age, .105, .17, .97, .37) * free
  const wave = sign > 0 ? hello : 0
  const wag = wave ? wave * sin(age * 16) : 0
  const boast = discussion(t).boast * free * (1 - hello)
  const low = readiness(t) * present(s) * (1 - lift)
  const listen = beat(t, 1.22, .21, 2.32, .27)
  const up = ease(t, .81, .37) * (1 - low)
  const raise = max(up * (1 - (sign < 0 ? .9 : .28) * listen), wave)
  const dx = 22 * (1 - raise) + lift * 3 + boast * (sign < 0 ? 46 : 14) + wag * 10
  const dy = 49 * (1 - raise) - 6 * lift - wave * 23 - boast * 10 + 13 * low
  return [dx, dy, raise, sign * (.41 + .51 * (1 - raise) + .42 * boast) + wag * .69]
}

function cheer(p, s, lift, free) {
  for (const sign of [-1, 1]) {
    const [dx, dy, raise, angle] = redWrist(s, sign, lift, free)
    const x = 554 + sign * (63 + dx)
    const y = 674 + sign * 8 + dy
    p.line(`M${551 + sign * 31} ${718 + sign * 4} Q${551 + sign * 57} ${721 - raise * 10} ${x} ${y}`, 4.1)
    p.group(x, y, angle, 1, () => {
      p.line('M0 0 Q-8 -3 -9 -12 M0 0 Q-1 -8 0 -17 M0 0 Q7 -3 9 -11', 3.8)
    })
  }
}

// One neighbour notices a tap a beat late. A ripple through all six would
// compete with the tug's whistle, which really does turn the whole room.
const neighbour = {
  presenter: 'builder', traveler: 'apprentice', builder: 'courier', courier: 'builder',
  apprentice: 'note', red: 'reviewer', reviewer: 'red', coffee: 'red', note: 'apprentice',
}

export function crowd(p, s, hit, stage) {
  const { t } = s
  const { ease, mix } = p
  const ask = beat(t, 1.08, .31, 2.72, .47)
  const cup = coffee(p, t)
  const { at, question, listen: hearing, span, answer, boast, doubt } = discussion(t)
  const spill = poke(s, 'coffee')
  const age = s.sincePoke ?? Infinity
  const live = present(s)
  cup.knock = beat(spill, 0, .13, .14, .28) * live * (1 - cup.sip)
  const noteAge = at - (at < 3 ? .7 : at < 10 ? 3.21 : at < 17 ? 11.06 :
    at < 22 ? 18.21 : at < 29 ? 24.12 : 30.13)
  const takingNotes = live * max(beat(t, .7, .14, 1.26, .12),
    at >= 3 ? beat(noteAge, .1, .14, 1.31, .21) : 0)
  const share = sharing(t)

  for (const [i, who] of Object.keys(crew).entries()) {
    const [x, y] = crew[who].head
    const foot = crew[who].bounds[1] + crew[who].bounds[3] - 11
    const { x: dx = 0, y: dy = 0, k = 1, a = 0, intent } = s.departure?.[who] || {}
    if (k <= 0) continue
    const delay = i * .039
    const phase = (t + 1.4 * i) % (4.71 + i * .39)
    const startled = beat(hit, delay, .12, delay + .15, .32)
    const notice = beat(t, 2.29 + delay, .16, 2.51 + delay, .46)
    const lift = max(startled, notice)
    const audience = who === 'reviewer' ? 0 : beat(t, 1.23 + delay, .13, 1.75 + delay, .14)
    const listen = who === 'red' ? max(audience, cup.tilt) : audience
    const look = beat(hit, delay, .09, .99 + delay, .31)
    const scan = beat(t, .02 + delay, .19, .29 + delay, .17)
    let targetX = mix(420 + 280 * scan, 739, ease(t, .76 + delay, .43))
    let targetY = mix(183 + 86 * scan, 219, ease(t, .76 + delay, .43))
    function see(x, y, weight) {
      targetX = mix(targetX, x, weight)
      targetY = mix(targetY, y, weight)
    }
    see(564, 312, ease(t, 1.75, .31))
    see(376, 620, listen)

    const now = who === 'reviewer' ? min(poke(s, who), spill) : poke(s, who)
    // The courier's runner is already looking at the map on its first frame.
    // Let the arm finish its gesture independently of that change of gaze.
    const free = live * (1 - look)
    const jump = beat(now, 0, .096, .11, .26) * free
    const react = beat(now, .105, .17, .97, .37) * free
    const wag = react ? sin(now * 16) : 0
    const idle = free * (1 - react)
    const write = takingNotes * (1 - look) * (1 - react)
    let blink = s.still ? 0 : beat(phase, 3.02, .059, 3.1, .1)
    let brow = who === 'reviewer' ? .9 * ask : .5 * listen
    let lid = 0, frown = 0, lean = 0, tilt = 0, face = 0, hand = 0, pen = 0
    const noticeAt = (x, y, start, end) => see(x, y, idle * beat(at, start, .16, end, .24))

    switch (who) {
      case 'builder':
        noticeAt(303, 664, 5.65, 6.29)
        noticeAt(413, 514, 12.45, 14.56)
        noticeAt(420, 183, 21.31, 23.27)
        hand = max(span * idle, react)
        lean = .052 * hand
        brow += hand
        tilt = .14 * hand
        break
      case 'courier':
        noticeAt(677, 515, 8.53, 9.82)
        noticeAt(209, 250, 9.83, 10.77)
        noticeAt(176, 550, 13.02, 14.2)
        noticeAt(553, 674, 27.1, 28.45)
        hand = max(answer * idle, react)
        lean = .063 * hand + .029 * hearing * idle
        brow -= .85 * max(hand, question * idle)
        frown = react * .75
        lid = react * .56
        break
      case 'apprentice':
        see(740, 727, share * idle)
        noticeAt(211, 255, 7.94, 10.65)
        noticeAt(803, 698, 17.92, 18.45)
        noticeAt(420, 183, 21.64, 22.92)
        noticeAt(561, 681, 27.45, 29.26)
        hand = max(question * idle, react)
        lean = -.046 * hand
        tilt = -.14 * hand
        brow -= .97 * hand
        break
      case 'red':
        // Watching the cup is harmless until the reviewer looks back.
        noticeAt(346, 690, 5.64, 7.08)
        noticeAt(202, 254, 7.13, 8.01)
        noticeAt(670, 516, 9.18, 9.95)
        noticeAt(415, 518, 13.94, 15.1)
        noticeAt(207, 253, 26.36, 27.65)
        noticeAt(306, 650, 28.31, 29.61)
        face = beat(at, 15.43, .14, 16.15, .23) * idle
        lean = idle * (-.053 * beat(at, 5.82, .33, 7.04, .3) - .064 * doubt) + .038 * react
        tilt = idle * (-.16 * doubt + .11 * boast)
        brow += idle * (boast - doubt) + react
        break
      case 'note':
        noticeAt(668, 513, 8.96, 10.29)
        see(662, 512, share * idle)
        noticeAt(559, 671, 26.92, 28.14)
        see(788, 734, at < 3 ? write : max(write, idle * beat(noteAge, 0, .12, 1.42, .17)))
        tilt = -.13 * react
        frown = react
        lid = .26 * write + .68 * react
        lean = -.038 * react
        break
      case 'reviewer':
        see(211, 257, ask * (1 - ease(t, 1.81, .27)))
        see(cup.cx, cup.cy, cup.glance)
        noticeAt(565, 674, 6.76, 7.57)
        noticeAt(560, 671, 27.47, 29.93)
        if (s.poke === 'coffee') see(cup.cx, cup.cy, max(jump, react))
        blink = max(blink, cup.tilt)
        pen = max(idle * doubt, react) * (1 - cup.sip)
        frown = max(react, .75 * pen, idle * beat(at, 6.86, .21, 7.35, .29))
        brow -= .81 * pen
        lid = .68 * frown
        tilt = .094 * pen
        break
    }

    // A close pointer catches one set of eyes. Tapping makes the actor look
    // out of the picture, with a different delayed response from a neighbour.
    if (s.pointer && !s.still) {
      const near = 1 - ease(hypot(s.pointer.x - x, s.pointer.y - y), 67, 117)
      const attention = near * ease(t, 2.95, .4) * idle
      see(s.pointer.x, s.pointer.y, attention)
      brow += .71 * attention
      face *= 1 - attention
    }
    if (neighbour[s.poke] === who) {
      const [u, v] = crew[s.poke]?.head || (s.poke === 'coffee' ? [cup.cx, cup.cy] :
        s.poke === 'presenter' ? [204, 253] : [421, 181])
      const glance = beat(age, .21, .13, .85, .27) * free
      see(u, v, glance)
      brow -= glance * .89
    }
    face = max(face, react * (s.poke === 'coffee' ? ease(now, .47, .12) : 1))
    blink = max(blink * (1 - react), jump * .93)
    see(601 + 63 * ease(hit, .13, .52), 245 - 33 * ease(hit, .13, .52), look)
    if (intent) see(intent[0], intent[1], intent[2] * (s.leave == null ? 1 : 1 - live))
    const handle = who === 'reviewer' ? cup.reach : 1
    const angle = listen * (x < 376 ? .032 : -.026) + .008 * sin(t * 2.4 + i * 3) * handle + lean
    const accent = who==='red' ? max(beat(t, 1, .13, 1.16, .21), lift, jump, idle * beat(at, 27.09, .11, 27.33, .28)) : 0
    const seated = () => p.group(x + dx, foot + dy - (5 * lift + 9 * jump) * handle * k, angle + a, k, () => {
      p.group(-x, -foot, 0, 1, () => {
        block(p, who)
        watch(p, who, targetX, targetY, blink, brow, lid, listen * .12 + tilt, face, frown)
        switch (who) {
          case 'builder':
            clasp(p, 180, 582, -.26, 22, lift, hand, 1, wag * .47)
            emphasis(p, 80, 507, -.56, max(1 - ease(t, .68, .2), lift))
            break
          case 'courier':
            clasp(p, 426, 547, -.17, 26, lift, hand, 1, 0)
            break
          case 'apprentice':
            clasp(p, 688, 546, .19, 27, lift, hand, -1, wag * .73)
            emphasis(p, 867, 514, .74, max(lift, idle * beat(at, 9.12, .13, 9.38, .31)))
            break
          case 'red':
            cheer(p, s, lift, free)
            emphasis(p, 566, 603, -.03, accent)
            break
          case 'note':
            notes(p, t, t < 4.74 ? takingNotes : write, noteAge, max(react, share * free))
            break
          case 'reviewer':
            reviewer(p, t, ask, lift, cup, !s.packed, pen)
            break
        }
      })
    })
    if (stage) stage(who, seated, { cup, ask, lift, listen, write, targetX, targetY, blink, angle,
      brow, lid, headTilt:listen*.12+tilt, jump, face, frown, free, accent })
    else seated()
  }
}

export { mug, coffee, readiness }
