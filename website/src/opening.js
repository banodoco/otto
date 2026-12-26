// The original square and the two reporting structures it can become.
import { flatEnd } from './unfold.js'
import { packed, cell, waiting, middle } from './board.js'
import { pixel, halo, twinkle } from './actors.js'
import { clamp, smooth, mix, ramp } from './motion.js'
import pieces from './pieces.json'

const pi = Math.PI
export const poses = [
  // The missing piece, a team with two leads, and a flatter arrangement.
  waiting,
  [
    [6, 2.1, 1.16, 0],
    [1.9, 9.14, 1.05, 0],
    [5.91, 9.14, 1.05, 2],
    [9.99, 9.14, 1.05, 0],
    [3.32, 5.65, 1.07, 0],
    [8.73, 5.65, 1.07, 0],
  ],
  [
    [6, 2.1, 1.16, 0],
    [3.47, 9.23, 1.05, 0],
    [6, 5.7, 1.05, 2],
    [8.5, 9.23, 1.05, 0],
    [2, 5.7, 1.05, 0],
    [9.92, 5.7, 1.04, 0],
  ],
]
const branches = [
  [],
  [
    [0, 4],
    [0, 5],
    [4, 1],
    [4, 2],
    [5, 3],
  ],
  [
    [0, 4],
    [0, 2],
    [0, 5],
    [5, 3],
    [4, 1],
  ],
]
const blend = (a, b, t) => a.map((v, i) => mix(v, b[i], t))

function slot(c, x, y, s, time) {
  c.save()
  c.translate(x, y)
  c.scale(s, s)
  c.beginPath()
  c.moveTo(-1.5, -1)
  for (const [x, y] of [
    [1.5, -1],
    [1.5, 0],
    [0.5, 0],
    [0.5, 1],
    [-0.5, 1],
    [-0.5, 0],
    [-1.5, 0],
  ])
    c.lineTo(x, y)
  c.closePath()
  c.fillStyle = '#61f9cd12'
  c.fill()
  c.setLineDash([0.15, 0.095])
  c.lineDashOffset = -time * 0.00024
  c.lineWidth = 0.046
  c.strokeStyle = '#c1ffe9'
  c.stroke()
  c.restore()
}

// Messages share the same 90° turns as the chart. The outer
// branches run second on the way out and first on the way back.
function chart(c, points, index, time, focus, request) {
  c.save()
  const sending = request >= 0 && request < 1780
  for (const [a, b] of branches[index]) {
    const [x, y] = points[a],
      [u, v] = points[b]
    const h = (y + v) / 2
    const respond = b === focus || a === focus
    const returning = sending ? request >= 897 : b === focus
    const start = returning ? (a === 0 ? 1321 : 899) : a === 0 ? 0 : 424
    const phase = sending ? (request - start) / 425 : (time % 1360) / 1360
    const moving = (sending || respond) && phase > 0 && phase < 1
    const color = pieces[returning ? b : a].color
    c.setLineDash([0.14, 0.12])
    c.strokeStyle = moving ? color : '#beb8ef'
    c.lineWidth = moving ? 0.084 : 0.052
    c.beginPath()
    c.moveTo(x, y)
    c.lineTo(x, h)
    c.lineTo(u, h)
    c.lineTo(u, v)
    c.stroke()
    if (!moving) continue
    const t = returning ? 1 - phase : phase
    const step = mix(x, u, ramp(t, 0.253, 0.753))
    const depth = t < 0.5 ? mix(y, h, ramp(t, 0, 0.253)) : mix(h, v, ramp(t, 0.753, 1))
    halo(c, step, depth, 0.433, color + 'bc')
    c.fillStyle = color
    c.fillRect(step - 0.118, depth - 0.118, 0.236, 0.236)
    c.fillStyle = '#fffee8'
    c.fillRect(step - 0.067, depth - 0.067, 0.134, 0.134)
  }
  c.restore()
}
function answer(index, i, age) {
  const first = branches[index].some(([parent, child]) => parent === 0 && i === child)
  const wait = !i ? 1652 : first ? 347 : 757
  return Math.sin(pi * ramp(age, wait, wait + 329))
}

// Pitch an actual solid slab from face-on to the island's 32° camera.
// The same coordinates project the five rows on the moving top face.
function slab(c, tilt, edge, p) {
  c.save()
  c.globalAlpha = 1 - ramp(p, 0.652, 0.694)
  const yaw = (tilt * 32 * pi) / 180,
    pitch = (tilt * 58 * pi) / 180
  const a = Math.cos(yaw),
    b = Math.sin(yaw),
    d = Math.cos(pitch)
  const depth = tilt * 2.15 * Math.sin(pitch)
  for (let i = 0; i < 5; i++) {
    const o = (i - 2.5) * edge
    for (const [x, y, u, v] of [
      [o, edge * 2.5, edge, 0],
      [edge * 2.5, o, 0, edge],
    ]) {
      const X = x * a - y * b,
        Y = (y * a + x * b) * d
      const U = u * a - v * b,
        V = (v * a + u * b) * d
      c.beginPath()
      c.moveTo(X, Y)
      c.lineTo(X + U, Y + V)
      c.lineTo(X + U, Y + V + depth)
      c.lineTo(X, Y + depth)
      c.closePath()
      c.fillStyle = i % 2 === 0 ? '#704075' : '#523462'
      c.fill()
      c.strokeStyle = '#282347'
      c.lineWidth = 0.04
      c.stroke()
    }
  }
  c.restore()
  c.transform(a, b * d, -b, a * d, 0, 0)
}

export function assembly(c, points, index, p, time, shuffle, gazes, beat, ready, ceiling, request = -1) {
  const close = ramp(p, 0, 0.235)
  const drop = clamp((p - 0.235) / 0.195)
  const lock = clamp((p - 0.43) / 0.125)
  const tilt = ramp(p, 0.51, flatEnd)
  const edge = mix(cell, 1.6, tilt)
  const impact = 0.1 * Math.sin(lock * pi)
  const centerY = mix(middle, 5.96, tilt) + impact
  c.save()
  c.translate(6, centerY + (beat?.impact || 0) * (1 - close))
  if (lock > 0 && lock < 1) {
    // All five neighbors absorb the last piece together.
    c.translate(0, edge * 2.5)
    c.scale(1 + 0.009 * Math.sin(lock * pi), 1 - 0.022 * Math.sin(lock * pi))
    c.translate(0, -edge * 2.5)
  }
  if (tilt > 0) slab(c, tilt, edge, p)
  const pos = points.map((src, i) => {
    const [x, y, r] = packed[i]
    const tx = edge * x,
      ty = edge * y
    const a = blend([src[0] - 6, src[1] - centerY, src[2], src[3]], [tx, ty, edge, r], close)
    if (i === 0) {
      const lifted = mix(src[1], waiting[0][1], close) - 0.64 * Math.sin(pi * close) * src[3]
      a[1] = mix(lifted - centerY, ty, drop * drop)
      // The outside corner of the T swings highest halfway through a
      // quarter turn. Round off that peak on screens with little headroom.
      const turn = (Math.abs(a[3]) * pi) / 2
      const reach = a[2] * (Math.cos(turn) + 1.5 * Math.sin(turn))
      const over = ceiling + reach - centerY - a[1]
      if (over > -0.2) a[1] += over > 0.2 ? over : (over + 0.2) ** 2 / 0.8
    }
    // Let neighbors tuck into adjacent rows before they expand to lock.
    const tuck = Math.sin(close * pi)
    if (i && index) {
      a[2] *= 1 - 0.12 * tuck
      if (i === 2) a[1] -= 0.62 * tuck
      if (i === 3) a[1] += 0.46 * tuck
      if (i === 5) a[0] += 0.32 * tuck
    }
    if (index) a[1] += Math.sin(time / 880 + i * 1.1) * (i ? 0.045 : 0.125) * (1 - close)
    return a
  })
  if (p < 0.43) {
    c.save()
    c.globalAlpha = (1 - Math.sin(shuffle * pi)) * (1 - smooth(drop))
    if (index) {
      c.save()
      c.globalAlpha *= 1 - close
      chart(
        c,
        pos,
        index,
        time,
        gazes.findIndex((g) => g[3] > 0.035),
        request,
      )
      c.restore()
    }
    if (!index || close > 0.3) {
      if (index) c.globalAlpha *= smooth((close - 0.3) / 0.7)
      c.globalAlpha *=
        (index ? 1 : smooth(shuffle)) * (ready ? 1 : 0.79 - 0.58 * (beat?.spin || 0) * (1 - close))
      if (ready) halo(c, edge, -1.5 * edge, 2.7, '#69ffcf80')
      slot(c, edge, -1.5 * edge, edge * 0.932, time)
    }
    c.restore()
  }
  if (p < 0.43) {
    const [x, y, s] = pos[0]
    c.save()
    c.globalAlpha = (0.23 + 0.67 * drop) * (1 - (beat?.spin || 0) * (1 - close))
    const g = c.createLinearGradient(0, y - s * 2.9, 0, y - s * 0.72)
    g.addColorStop(0, '#52ffbb00')
    g.addColorStop(1, '#52ffbb88')
    c.fillStyle = g
    for (let i = 0; i < 11; i++) {
      const len = (((i * 17) % 11) * 0.17 + 0.38) * (0.43 + 0.57 * drop)
      c.fillRect(x + (i - 5) * s * 0.26, y - len - s * 0.9, 0.05 + (i % 3) * 0.034, len)
    }
    c.restore()
  }
  for (const i of [1, 3, 2, 4, 5, 0]) {
    const [x, y, s, r] = pos[i]
    if (close < 0.97) halo(c, x, y, 2.25 * s, pieces[i].color + (i ? '2b' : '48'))
    const gaze = [...gazes[i]]
    if (index && request >= 0 && request < 2000) {
      const reply = answer(index, i, request)
      gaze[2] = Math.max(gaze[2], 0.113 * reply)
      if (reply > 0.01) halo(c, x, y, 1.81 * s, pieces[i].color + '66')
    }
    const follow = ramp(p, 0, 0.14)
    if (i && ready && !gaze[4]) {
      gaze[0] = (7.5 - x) * 0.24
      gaze[1] = -1
    }
    gaze[0] *= 1 - follow
    gaze[1] = mix(gaze[1], (i ? -0.75 : 0.8) * (1 - drop), follow)
    gaze[2] *= 1 - follow
    gaze[4] *= 1 - follow
    gaze[5] = i === 0 && beat?.t > 2720 && beat.t < 2860 && !close
    if (lock > 0.18 && p < 0.599 && [0, 4, 5].includes(i)) gaze[2] = 0.1
    const lift = index ? (gaze[2] + gaze[3]) * (1 - close) : 0
    if (i === 5 && beat?.spring && close < 1) {
      // Tangerine compresses a little, then flicks Mint back into line.
      c.save()
      c.translate(0, y + 1.5 * s)
      c.scale(1, 1 - (beat.spring * (1 - close)) / (s * 3))
      pixel(c, i, x, -1.5 * s, s, r, time, gaze)
      c.restore()
    } else pixel(c, i, x, y - lift, s, r, time, gaze)
  }
  c.restore()
  if (p < 0.51) {
    const sparks = [
      [1.27, 1.6, 0.083],
      [10.49, 1.89, 0.074],
      [3.37, 2.21, 0.069],
      [11.68, 6.54, 0.068],
      [0.14, 5.82, 0.052],
      [10.68, 9.97, 0.073],
      [0.36, 2.52, 0.046],
      [3.6, 0.43, 0.045],
      [1.68, 8.59, 0.048],
    ]
    c.save()
    for (const [i, [x, y, r]] of sparks.entries()) {
      c.globalAlpha = (1 - close) * (0.75 + 0.25 * Math.sin(i + time * 0.003))
      twinkle(c, x, y, r, i % 2 ? '#fce398' : '#fff')
    }
    c.restore()
  }
  if (lock > 0 && lock < 1) {
    c.save()
    c.globalAlpha = 1 - lock
    for (const dir of [-1, 1]) {
      twinkle(c, 6 + cell + dir * (2.27 + lock * 0.68), middle - 2.6 * cell - lock * 0.7, 0.086, '#baffe9')
    }
    c.restore()
  }
}

// Each pair has a slightly delayed reaction. The partner looks back before
// they both smile. Pointer attention takes precedence over the shared beat.
export function expressions(points, time, pointer, prior, beat) {
  const phase = time % 4100
  const partners = [
    [1, 4],
    [0, 2],
    [3, 5],
    [0, 4],
    [1, 2],
    [3, 4],
  ][Math.floor(time / 4100) % 6]
  return points.map(([x, y, s], i) => {
    const player = partners.indexOf(i)
    const t = phase - 320 * player
    let [tx, ty] = points[partners[player === 0 ? 1 : 0]]
    let laugh = 0,
      lift = 0,
      attention = 0,
      squint = 0
    // Notice the incoming lead, wait for the landing, then a short
    // staggered double take. The rest of the loop belongs to the viewer.
    if (beat && beat.t < 3750) {
      const { t } = beat
      const delay = [0, 192, 137, 171, 82, 0][i]
      const look = t - delay
      if (i === 0) {
        tx = x - 1.8 * ramp(t, 1810, 2110) + 1.7 * ramp(t, 2450, 2650)
        ty = y + 1
        attention = ramp(t, 100, 360) * (1 - ramp(t, 3170, 3550))
      } else {
        const [u, v] = points[0]
        const sideEye = ramp(t, i === 5 ? 2350 : 2155, i === 5 ? 2480 : 2293)
        tx = mix(u, points[[0, 3, 5, 1, 5, 4][i]][0], sideEye)
        ty = mix(v, y, sideEye)
        attention = ramp(look, 440 + 71 * i, 680 + 71 * i) * (1 - ramp(look, 2530, 2790))
        squint = ramp(look, 1780, 1870) * (1 - ramp(t, 2510, 2640))
      }
    }
    if (pointer && !squint && Math.hypot(pointer[0] - x, pointer[1] - y) < 4.4) {
      ;[tx, ty] = pointer
      const d = Math.hypot(tx - x, ty - y)
      attention = 1
      lift = beat ? 0 : 0.14 * (1 - ramp(d, 0.65 * s, 1.67 * s))
    } else if (player >= 0 && (!beat || beat.t >= 3750)) {
      attention = ramp(t, 450, 700) * (1 - ramp(t, 2540, 2850)) * 0.78
      if (t > 1750 && t < 2230) laugh = 0.086 * Math.abs(Math.sin(((t - 1750) / 240) * pi))
    }
    const length = Math.max(0.56, Math.hypot(tx - x, ty - y))
    return blend(
      prior[i],
      [(attention * (tx - x)) / length, (attention * (ty - y)) / length, laugh, lift, squint],
      0.39,
    )
  })
}
