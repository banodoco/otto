import { packed } from './board.js'
import pieces from './pieces.json'

export const clamp = (n) => Math.max(0, Math.min(1, n))
export const smooth = (n) => clamp(n) ** 2 * (3 - 2 * clamp(n))
const mix = (a, b, t) => a + (b - a) * t
const unit = 24
const width = (p) => Math.max(...p.cells.map((c) => c[0])) + 1
const rgb = (color, k) =>
  '#' +
  color
    .slice(1)
    .match(/../g)
    .map((c) =>
      Math.round(mix(parseInt(c, 16), k < 0 ? 0 : 255, Math.abs(k)))
        .toString(16)
        .padStart(2, '0'),
    )
    .join('')

// Draw each sprite once on its own pixel grid. The eyes animate separately.
function pixelSprite(piece) {
  const sprite = document.createElement('canvas')
  sprite.width = width(piece) * unit + 4
  sprite.height = 2 * unit + 4
  const ctx = sprite.getContext('2d')
  const rect = (x, y, w, h, c) => {
    ctx.fillStyle = c
    ctx.fillRect(x + 2, y + 2, w, h)
  }
  const base = piece.color
  for (const [x, y] of piece.cells) rect(x * unit - 1, y * unit - 1, unit + 2, unit + 3, '#05061c')
  for (const [x, y] of piece.cells) {
    ctx.save()
    ctx.translate(x * unit, y * unit)
    rect(0, 0, 24, 24, rgb(base, -0.41))
    rect(0, 0, 24, 22, rgb(base, -0.18))
    rect(0, 0, 22, 22, rgb(base, 0.28))
    rect(2, 2, 20, 19, base)
    rect(1, 1, 21, 1, rgb(base, 0.52))
    rect(1, 1, 1, 19, rgb(base, 0.42))
    rect(2, 20, 20, 1, rgb(base, -0.05))
    rect(3, 3, 4, 1, rgb(base, 0.46))
    rect(3, 4, 1, 2, rgb(base, 0.42))
    ctx.restore()
  }
  const [x, y] = piece.eye.map((t) => Math.round(t * unit))
  if (x % unit === 0 || y % unit === 0) {
    rect(x - 10, y - 8, 20, 16, base)
  }
  return sprite
}

const pi = Math.PI,
  turn = pi / 2
const ramp = (n, a, b) => smooth((n - a) / (b - a))
const sprites = pieces.map(pixelSprite)
const poses = [
  // The missing piece, a team with two leads, and a flatter arrangement.
  [
    [6, 1.66, 1.27, 0],
    [3.32, 9.37, 1.15, 0],
    [2.18, 6.69, 1.12, 2],
    [8.46, 9.36, 1.16, 0],
    [2.06, 3.98, 1.1, 0],
    [9.83, 5.51, 1.17, 1],
  ],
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

function pixel(ctx, i, x, y, s, angle, time, gaze = [0, 0, 0]) {
  const shape = pieces[i],
    p = sprites[i]
  ctx.save()
  ctx.translate(x, y)
  ctx.scale(s, s)
  ctx.rotate(angle * turn)
  ctx.imageSmoothingEnabled = false
  ctx.drawImage(p, -width(shape) / 2 - 2 / unit, -1 - 2 / unit, p.width / unit, p.height / unit)
  ctx.translate(shape.eye[0] - width(shape) / 2, shape.eye[1] - 1)
  ctx.rotate(-angle * turn)
  const [dx, dy, laugh] = gaze
  ctx.translate(Math.round(dx * 3) / unit, Math.round(dy * 2) / unit)
  const blink = (time + i * 1340) % 5120 < 140 && time > 0
  ctx.fillStyle = '#101029'
  const h = blink ? 2 : 9
  for (const dx of [-5, 5]) {
    if (laugh > 0.008) {
      ctx.fillRect((dx - 3) / unit, -0.04, 6 / unit, 2 / unit)
      ctx.fillRect((dx - 2) / unit, -0.04 - 2 / unit, 4 / unit, 2 / unit)
    } else ctx.fillRect((dx - 2) / unit, -0.035 - h / (2 * unit), 4 / unit, h / unit)
  }
  ctx.restore()
}

function halo(c, x, y, r, color) {
  const g = c.createRadialGradient(x, y, 0, x, y, r)
  g.addColorStop(0, color)
  g.addColorStop(1, color.slice(0, 7) + '00')
  c.fillStyle = g
  c.fillRect(x - r, y - r, 2 * r, 2 * r)
}
function twinkle(c, x, y, r, color) {
  c.fillStyle = color
  c.fillRect(x - 2.5 * r, y - r / 2, 5 * r, r)
  c.fillRect(x - r / 2, y - 2.5 * r, r, 5 * r)
  c.fillRect(x - r, y - r, 2 * r, 2 * r)
}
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

function chart(c, points, index) {
  c.save()
  c.strokeStyle = '#beb8ef'
  c.lineWidth = 0.052
  c.setLineDash([0.14, 0.12])
  c.beginPath()
  for (const [a, b] of branches[index]) {
    const [x, y] = points[a],
      [u, v] = points[b]
    c.moveTo(x, y)
    c.lineTo(x, (y + v) / 2)
    c.lineTo(u, (y + v) / 2)
    c.lineTo(u, v)
  }
  c.stroke()
  c.restore()
}

// Pitch an actual solid slab from face-on to the island's 32° camera.
// The same coordinates project the five rows on the moving top face.
function slab(c, tilt, edge) {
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
  c.transform(a, b * d, -b, a * d, 0, 0)
}

function assembly(c, points, index, p, time, shuffle, gazes) {
  const close = ramp(p, 0, 0.235)
  const drop = clamp((p - 0.235) / 0.195)
  const lock = clamp((p - 0.43) / 0.125)
  const tilt = ramp(p, 0.51, 0.765)
  const edge = mix(1.34, 1.6, tilt)
  const impact = 0.18 * Math.sin(lock * pi)
  const centerY = 6.9 - 0.94 * tilt + impact
  c.save()
  c.globalAlpha = 1 - ramp(p, 0.65, 0.82)
  c.translate(6, centerY)
  if (tilt > 0) slab(c, tilt, edge)
  const pos = points.map((src, i) => {
    const [x, y, r] = packed[i]
    const tx = edge * x,
      ty = edge * y
    const a = blend([src[0] - 6, src[1] - centerY, src[2], src[3]], [tx, ty, edge, r], close)
    if (i === 0) a[1] = mix(src[1] - centerY, ty, drop * drop)
    // Let neighbors tuck into adjacent rows before they expand to lock.
    const tuck = Math.sin(close * pi)
    if (i) {
      a[2] *= 1 - 0.12 * tuck
      if (i === 2 && index) a[1] -= 0.62 * tuck
      if (i === 3) a[1] += 0.46 * tuck
      if (i === 5) a[0] += 0.32 * tuck
    }
    a[1] += Math.sin(time / 880 + i * 1.1) * (i ? 0.045 : 0.125) * (1 - close)
    return a
  })
  if (p < 0.43) {
    c.save()
    c.globalAlpha = (1 - Math.sin(shuffle * pi)) * (1 - smooth(drop))
    if (index) {
      c.save()
      c.globalAlpha *= 1 - close
      chart(c, pos, index)
      c.restore()
    }
    if (!index || close > 0.3) {
      if (index) c.globalAlpha *= smooth((close - 0.3) / 0.7)
      slot(c, mix(0, edge, close), mix(5.96 - centerY, -1.5 * edge, close), mix(1.27, edge, close), time)
    }
    c.restore()
  }
  if (p < 0.43) {
    const [x, y, s] = pos[0]
    c.save()
    c.globalAlpha = 0.5 + 0.4 * drop
    const g = c.createLinearGradient(0, y - s * 2.9, 0, y - s * 0.72)
    g.addColorStop(0, '#52ffbb00')
    g.addColorStop(1, '#52ffbb88')
    c.fillStyle = g
    for (let i = 0; i < 11; i++) {
      const len = ((i * 17) % 11) * 0.17 + 0.38
      c.fillRect(x + (i - 5) * s * 0.26, y - len - s * 0.9, 0.05 + (i % 3) * 0.034, len)
    }
    c.restore()
  }
  for (const i of [1, 3, 2, 4, 5, 0]) {
    const [x, y, s, r] = pos[i]
    if (close < 0.97) halo(c, x, y, 2.25 * s, pieces[i].color + (i ? '2b' : '48'))
    pixel(c, i, x, y - (gazes[i][2] + gazes[i][3]) * (1 - close), s, r, time, gazes[i])
  }
  c.restore()
  if (p < 0.51) {
    const sparks = [
      [1.27, 1.6, 0.083],
      [10.49, 1.89, 0.074],
      [5.98, 7.85, 0.069],
      [11.68, 6.54, 0.068],
      [0.14, 5.82, 0.052],
      [10.68, 9.97, 0.073],
      [0.36, 2.52, 0.046],
      [3.6, 0.43, 0.045],
      [8.88, 2.57, 0.048],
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
    for (let i = 0; i < 30; i++) {
      const a = (i / 30) * pi * 2
      twinkle(
        c,
        7.34 + Math.cos(a) * (2 + lock * 1.8),
        4.8 + Math.sin(a) * (1 + lock * 2.2),
        0.086,
        '#baffe9',
      )
    }
    c.restore()
  }
}

// Each pair has a slightly delayed reaction. The partner looks back before
// they both smile. Pointer attention takes precedence over the shared beat.
function expressions(points, time, pointer, prior) {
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
      attention = 0
    if (pointer && Math.hypot(pointer[0] - x, pointer[1] - y) < 4.4) {
      ;[tx, ty] = pointer
      const d = Math.hypot(tx - x, ty - y)
      attention = 1
      lift = 0.14 * (1 - ramp(d, 0.65 * s, 1.67 * s))
    } else if (player >= 0) {
      attention = ramp(t, 450, 700) * (1 - ramp(t, 2540, 2850)) * 0.78
      if (t > 1750 && t < 2230) laugh = 0.086 * Math.abs(Math.sin(((t - 1750) / 240) * pi))
    }
    const length = Math.max(0.56, Math.hypot(tx - x, ty - y))
    return blend(
      prior[i],
      [(attention * (tx - x)) / length, (attention * (ty - y)) / length, laugh, lift],
      0.39,
    )
  })
}
const stages = [
  [
    [5.87, 3.35, 0.86],
    [3.58, 4.35, 0.79],
    [8.7, 4.05, 0.72],
    [2.5, 5.73, 0.64],
    [5.21, 6.94, 0.64],
    [9.03, 5.98, 0.6],
  ],
  [
    [4.35, 3.67, 0.76],
    [2.75, 5.33, 0.68],
    [7.65, 3.72, 0.69],
    [4.35, 6.71, 0.56],
    [7.65, 6.68, 0.56],
    [9.25, 5.41, 0.63],
  ],
  [
    [6, 1.78, 0.85],
    [2.65, 4.41, 0.7],
    [9.19, 4.42, 0.71],
    [3.59, 7.23, 0.38],
    [8.63, 7.12, 0.37],
    [6, 6.5, 0.36],
  ],
]
function agent(c, img, i, x, y, size, opacity = 1) {
  if (opacity <= 0) return
  c.save()
  c.globalAlpha *= opacity
  if (img) {
    c.imageSmoothingEnabled = true
    const w = img.naturalWidth / 3,
      h = img.naturalHeight / 2
    c.drawImage(
      img,
      (i % 3) * w,
      i < 3 ? 0 : h,
      w,
      h,
      x - 2 * size,
      y - 1.597 * size,
      4 * size,
      3.194 * size,
    )
  } else pixel(c, i, x, y, size, 0, 0)
  c.restore()
}
function shadow(c, x, y, s) {
  c.save()
  c.translate(x, y)
  c.scale(1, 0.34)
  halo(c, 0, 0, s * 1.6, '#110e2ace')
  c.restore()
}

function trail(c, x, y, w, color) {
  halo(c, x, y, w * 4.4, color + 'b5')
  c.fillStyle = color
  c.beginPath()
  c.arc(x, y, w, 0, pi * 2)
  c.fill()
  c.fillStyle = 'white'
  c.beginPath()
  c.arc(x, y, w * 0.55, 0, pi * 2)
  c.fill()
}
function meadow(c, time, sheet) {
  // Falling water, catches on the stream, and a messenger crossing the bridge.
  c.save()
  for (let i = 0; i < 24; i++) {
    const t = (time / 950 + i * 0.413) % 1
    const x = 2.92 + Math.sin(i * 18) * 0.37 - t * 0.22
    c.fillStyle = 'rgba(236,255,255,' + 0.8 * (1 - t) + ')'
    c.fillRect(x, 7.68 + 3.46 * t * t, 0.023, 0.02 + 0.24 * t)
  }
  for (let i = 0; i < 3; i++) {
    const t = (time / 3400 + i * 1.3) % 1
    const r = 0.05 * Math.max(0, Math.sin(t * pi))
    twinkle(c, 5.81 + i * 0.57, 1.96 + 0.04 * i, r, 'white')
  }
  const trip = (time % 7600) / 7600
  const f = smooth((trip - 0.075) / 0.6)
  const x = mix(3.21, 7.61, f),
    y = mix(5.41, 6.39, f)
  shadow(c, x, y, 0.23)
  agent(c, sheet, 3, x, y - 0.24 - 0.17 * Math.abs(Math.sin(8 * pi * f)), 0.238, 1 - ramp(trip, 0.87, 0.96))
  // Carry the shared goal across the stream. Tangerine answers on arrival.
  const share = ramp(trip, 0.62, 0.75)
  const lift = 0.82 * Math.sin(share * pi)
  const gleam = ramp(trip, 0.05, 0.13) * (1 - ramp(trip, 0.81, 0.9))
  const a = mix(x, 9.1, share),
    b = mix(y - 0.77, 5.08, share) - lift
  halo(c, a, b, 0.37 * gleam, '#feae25ad')
  twinkle(c, a, b, 0.09 * gleam, '#fff6b0')
  c.restore()
}
function station(c, time, sheet) {
  // The issue leaves the author, reaches the central hub and queues for review.
  const tick = time / 1000
  for (let i = 0; i < 6; i++) {
    const [x, y, s] = stages[1][i]
    const fraction = (tick * 0.48 + i * 0.153) % 1
    const t = i % 2 ? 1 - fraction : fraction
    const u = mix(x, 6, t),
      v = mix(y + s, 5.92, t)
    if (i === 2 && t < 0.45) continue
    trail(c, u, v, 0.056, pieces[i].color)
  }
  c.save()
  c.strokeStyle = '#92fff9'
  c.globalAlpha *= 0.5
  c.lineWidth = 0.025
  const radius = (tick * 0.85) % 1
  c.beginPath()
  c.ellipse(6, 5.88, 1.37 * radius, 0.67 * radius, 0, 0, pi * 2)
  c.stroke()
  c.restore()
  // Three waiting requests head to the violet reviewer. A small hourglass
  // turns over as one clears. Its two triangles share a single fill level.
  c.save()
  const cycle = (tick / 3.6) % 1
  c.translate(7.7, 2.1 + 0.045 * Math.sin(tick * 4))
  halo(c, 0, 0, 0.79, '#ffb03db0')
  c.rotate(pi * ramp(cycle, 0.84, 1))
  c.fillStyle = '#2a1c36'
  c.strokeStyle = '#ffcb5c'
  c.lineWidth = 0.057
  c.beginPath()
  c.moveTo(-0.23, -0.29)
  c.lineTo(0.23, -0.29)
  c.lineTo(0.23, -0.18)
  c.lineTo(0.07, 0)
  c.lineTo(0.23, 0.18)
  c.lineTo(0.23, 0.29)
  c.lineTo(-0.23, 0.29)
  c.lineTo(-0.23, 0.18)
  c.lineTo(-0.07, 0)
  c.lineTo(-0.23, -0.18)
  c.closePath()
  c.fill()
  c.stroke()
  c.clip()
  c.fillStyle = '#fff5a9'
  const f = ramp(cycle, 0, 0.8)
  c.fillRect(-0.2, -0.25 * (1 - f), 0.4, 0.25 * (1 - f))
  c.fillRect(-0.2, 0.25 * (1 - f), 0.4, 0.25 * f)
  c.fillRect(-0.017, 0, 0.034, 0.25)
  c.restore()
  for (let i = 0; i < 3; i++) {
    const arrive = i === 2 ? ramp(cycle, 0.05, 0.39) : 1
    const p = 0.84 - i * 0.31 - (1 - arrive) * 0.34
    const opacity = i === 2 ? arrive * (1 - ramp(cycle, 0.83, 1)) : 1
    agent(c, sheet, 4, 5.92 + 1.84 * p, 5.74 - 1.22 * p, 0.185, opacity)
  }
}
function commute(c, time, sheet) {
  // The outer express line and both paths to the same review plaza.
  for (let i = 0; i < 9; i++) {
    const progress = (time / (i % 2 ? 4400 : 5700) + i * 0.387) % 1
    const dir = i % 2 ? 1 : -1
    const a = pi * (dir === 1 ? progress : 1 - progress)
    const x = 6 + (5.23 + 0.065 * dir) * Math.cos(a),
      y = 5.28 + (2.77 + 0.04 * dir) * Math.sin(a)
    c.save()
    c.globalAlpha *= Math.min(1, Math.sin(a) * 8)
    for (let j = 0; j < 6; j++) {
      const b = a - dir * j * 0.017
      halo(c, 6 + 5.23 * Math.cos(b), 5.28 + 2.771 * Math.sin(b), 0.105, pieces[i % 6].color + '66')
    }
    agent(c, sheet, i % 6, x, y - 0.1, 0.104 + 0.061 * Math.sin(a))
    c.restore()
  }
  const phase = (time + 250) % 5400
  for (const dir of [-1, 1]) {
    const f = ramp(phase, 100 + (dir > 0 ? 130 : 460), 2170)
    const x = 6 + dir * mix(3.32, 0.42, f),
      y = mix(dir < 0 ? 5.89 : 5.7, 6.61, f)
    const opacity = (dir > 0 ? 1 : ramp(phase, 0, 350)) * (1 - ramp(phase, 3550, 4010))
    c.save()
    c.globalAlpha *= opacity
    c.lineWidth = 0.06
    c.strokeStyle = dir < 0 ? '#ffde6e' : '#ff739e'
    c.beginPath()
    c.moveTo(6 + dir * 3.32, dir < 0 ? 5.89 : 5.7)
    c.lineTo(x, y)
    c.stroke()
    halo(c, x, y - 0.19, 0.76, dir > 0 ? '#ff3857a5' : '#ffd43785')
    agent(c, sheet, dir > 0 ? 4 : 1, x, y - 0.24, 0.283)
    c.restore()
  }
  if (phase > 1970 && phase < 4400) {
    // The queued request meets the backup. The sign-off returns to the mint lead.
    const arrival = ramp(phase, 1970, 2280)
    const leave = ramp(phase, 3790, 4400)
    c.save()
    c.globalAlpha *= arrival * (1 - leave)
    c.translate(6, 5.7 - 0.33 * arrival - 0.22 * leave)
    c.scale(1 + 0.26 * arrival, 1 + 0.26 * arrival)
    halo(c, 0, 0, 0.92, '#45ffcbbb')
    c.fillStyle = '#061d34'
    c.strokeStyle = '#6bffcc'
    c.lineWidth = 0.043
    c.beginPath()
    c.arc(0, 0, 0.356, 0, pi * 2)
    c.fill()
    c.stroke()
    c.lineWidth = 0.089
    c.beginPath()
    c.moveTo(-0.175, 0.006)
    c.lineTo(-0.044, 0.127)
    c.lineTo(0.196, -0.125)
    c.stroke()
    c.restore()
  }
  if (phase > 3790) {
    const f = ramp(phase, 3790, 5250)
    trail(c, 6, mix(6.6, 4.4, f), 0.089, '#71ffbc')
  }
}
function highway(c, t, sheet) {
  // Bridge sections extending beyond the local island into the wider world.
  for (const dir of [-1, 1]) {
    const startX = dir > 0 ? 10.6 : 1.4
    const road = (t) => [startX + dir * (8.1 * t * t + 0.36 * t), 6.57 + 3.8 * t - 0.82 * Math.sin(t * 5)]
    const path = new Path2D()
    path.moveTo(startX, 6.57)
    for (let i = 1; i <= 60; i++) path.lineTo(...road(i / 60))
    for (const [color, w] of [
      ['#101839', 0.27],
      ['#76edff', 0.18],
      ['#293965', 0.138],
      ['#ffd192', 0.025],
    ]) {
      const fade = c.createLinearGradient(startX, 0, startX + dir * 2.85, 0)
      fade.addColorStop(0, color)
      fade.addColorStop(0.58, color)
      fade.addColorStop(1, color + '00')
      c.strokeStyle = fade
      c.lineWidth = w
      c.stroke(path)
    }
    for (let i = 0; i < 5; i++) {
      const phase = (t / 3200 + 0.2 * i) % 1
      const [x, y] = road(dir > 0 ? phase : 1 - phase)
      agent(c, sheet, i, x, y - 0.105, 0.14, 1 - ramp(Math.abs(x - startX), 1.6, 2.85))
    }
  }
}

// Keep the review city in the same projection during the whole pullback.
// Far traffic passes behind the planet. The near lane passes over the city.
function orbit(c, time, sheet, front) {
  c.save()
  c.translate(6, 6)
  c.rotate(-0.3)
  const level = c.globalAlpha
  const start = front ? 0 : pi
  const tau = pi * 2
  for (const [radius, height, color, w] of [
    [6.32, 2.38, '#67faff', 0.026],
    [6.4, 2.45, '#a4a8fe', 0.012],
    [6.08, 2.16, '#ffe398', 0.012],
  ]) {
    c.beginPath()
    c.ellipse(0, 0, radius, height, 0, start, start + pi)
    c.strokeStyle = color
    c.globalAlpha = 0.75 * level
    c.lineWidth = w
    c.stroke()
    c.globalAlpha = 0.08 * level
    c.lineWidth = w * 7
    c.stroke()
  }
  for (let i = 0; i < 46; i++) {
    const dir = i % 3 === 0 ? -1 : 1
    const a = dir * (time / (13000 + 1000 * (i % 4))) * tau + i * 2.399
    const b = Math.sin(a)
    if (b >= 0 !== front) continue
    const radius = dir > 0 ? 6.32 : 6.08
    const height = dir > 0 ? 2.38 : 2.16
    const x = radius * Math.cos(a),
      y = b * height
    c.globalAlpha = (0.62 + 0.19 * b) * level
    c.beginPath()
    c.ellipse(0, 0, radius, height, 0, a - dir * 0.043, a, dir < 0)
    c.lineWidth = 0.04
    c.strokeStyle = pieces[i % 6].color
    c.stroke()
    c.save()
    c.translate(x, y)
    c.rotate(0.3)
    const size = 0.087 + 0.044 * b
    if (i % 3 === 1 || i % 4 === 0) agent(c, sheet, i % 6, 0, -0.06, size)
    else trail(c, 0, 0, size * 0.38, pieces[i % 6].color)
    c.restore()
  }
  c.restore()
}
// The same spherical curves used to lay the surface roads in art/planet.py.
function corridor(i, t) {
  const { cos, sin, sqrt } = Math
  let x = cos(t),
    z = sin(t),
    d
  for (let j = 0; j < 5; j++) {
    d =
      i === 0
        ? -0.19 * x - 0.21 * cos(3.65 * x - 1.6 * z) - 0.18
        : i === 1
          ? 0.19 * x + 0.15 * sin(4.92 * x + 2.7 * z) - 0.4
          : -0.21 * x - 0.14 * cos(5.2 * x + z) + 0.44
    if (j < 4) {
      const r = sqrt(Math.max(0.002, 1 - d * d))
      x = cos(t) * r
      z = sin(t) * r
    }
  }
  const k = 4.81 / Math.hypot(x, d, z)
  return i === 0 ? [6 + x * k, 6 - d * k] : [6 + d * k, 6 - x * k]
}
const routes = [0, 1, 2].map((i) => Array.from({ length: 401 }, (_, n) => corridor(i, (n * pi) / 400)))
function transit(c, time, sheet) {
  for (const [i, route] of routes.entries()) {
    for (let n = 0; n < 16; n++) {
      const progress = (time / (10020 + 1540 * i) + n * 0.067) % 1
      const t = 40 + (i === 0 ? 1 - progress : progress) * 320
      const j = Math.floor(t)
      const [x, y] = blend(route[j], route[j + 1], t - j)
      const s = 0.072 + 0.043 * Math.sin((t / 400) * pi)
      const strength = ramp(progress, 0, 0.13) * (1 - ramp(progress, 0.92, 1))
      agent(c, sheet, (i + n) % 6, x, y - 0.07, s, strength)
    }
  }
}

function world(c, time, plinths, sheets, front, distance, pointer) {
  const planet = plinths[3]
  if (!front) {
    halo(c, 6, 6, 7.04, '#38aef3b0')
    orbit(c, time, sheets[1], false)
    if (planet) {
      c.drawImage(planet, 0, 0, 12, 12)
      c.globalAlpha *= 0.78 * ramp(distance, 0.45, 0.89)
      transit(c, time, sheets[1])
    }
    return
  }
  // Other districts inherit the cast's colors. Each route is a quadratic
  // Bézier. Travelers arrive in little groups, then disperse to the next hub.
  const hubs = [
    [2.38, 4.91, 1],
    [9.46, 4.14, 2],
    [8.2, 8.43, 5],
    [5.26, 9.82, 4],
    [3.57, 7.17, 3],
  ]
  const focus = pointer ? hubs.findIndex(([x, y]) => Math.hypot(pointer[0] - x, pointer[1] - y) < 0.91) : -1
  const destination = focus < 0 ? Math.floor(time / 5600) % 5 : focus
  const control = [
    [3.69, 3.54],
    [8.4, 2.54],
    [9.84, 6.81],
    [5.1, 7.35],
    [4.71, 7.49],
  ]
  for (const [i, [x, y, k]] of hubs.entries()) {
    const [u, v] = control[i]
    const X = 6 + (x < 6 ? -0.78 : 0.78),
      Y = 5.1
    c.save()
    c.globalAlpha *= ramp(distance, 0.59 + 0.067 * i, 0.73 + 0.067 * i)
    c.beginPath()
    c.moveTo(X, Y)
    c.quadraticCurveTo(u, v, x, y)
    c.lineWidth = 0.06
    c.strokeStyle = '#06132bcc'
    c.stroke()
    c.lineWidth = 0.022
    c.strokeStyle = pieces[k].color
    c.stroke()
    for (let n = 0; n < 4; n++) {
      const t = (time / (4300 + i * 310) + n * 0.25) % 1
      const a = i % 2 ? t : 1 - t
      const x0 = X * (1 - a) ** 2 + 2 * u * (1 - a) * a + x * a * a
      const y0 = Y * (1 - a) ** 2 + 2 * v * (1 - a) * a + y * a * a
      if (n === 0) agent(c, sheets[1], k, x0, y0 - 0.09, 0.105)
      else trail(c, x0, y0, 0.036, pieces[k].color)
    }
    const signal = (time % 5600) / 5600
    const reply = destination === i ? ramp(signal, 0.32, 0.4) * (1 - ramp(signal, 0.49, 0.59)) : 0
    if (destination === i && signal < 0.87) {
      const t = ramp(signal, 0.05, 0.38) - ramp(signal, 0.49, 0.87)
      const x0 = X * (1 - t) ** 2 + 2 * u * (1 - t) * t + x * t * t
      const y0 = Y * (1 - t) ** 2 + 2 * v * (1 - t) * t + y * t * t
      trail(c, x0, y0, 0.12, t > 0.97 || signal > 0.45 ? pieces[k].color : '#63ffd0')
    }
    const glow = 0.42 + 0.17 * Math.sin(time * 0.002 + i * 13) + reply
    halo(c, x, y, 0.86 + glow * 0.23, pieces[k].color + 'a1')
    c.beginPath()
    c.ellipse(x, y, 0.49, 0.21, 0, 0, pi * 2)
    c.fillStyle = '#0a163f'
    c.fill()
    c.stroke()
    agent(c, sheets[2], k, x, y - 0.34 - 0.16 * reply - (focus === i ? 0.18 : 0), 0.34 * (1 + 0.07 * reply))
    c.restore()
  }
  c.globalAlpha *= ramp(distance, 0.45, 0.87)
  orbit(c, time, sheets[1], true)
}

function grow(c, p, time, plinths, sheets, pointer, cityTime) {
  const distance = ramp(p, 3.035, 3.985)
  // Pull the camera out along the same axis. The disk shrinks continuously
  // while the far districts and orbit emerge from just outside the frame.
  const reveal = ramp(p, 3.21, 3.73)
  const planetScale = 1 + 0.31 * (1 - distance)
  const bob = Math.sin(time / 1670) * 0.05
  function planet(front) {
    c.save()
    c.translate(6, 6 + bob)
    c.scale(planetScale, planetScale)
    c.translate(-6, -6)
    c.globalAlpha = reveal
    world(c, time, plinths, sheets, front, distance, pointer)
    c.restore()
  }
  if (reveal > 0) planet(false)
  const n = Math.max(0, Math.min(2, Math.floor(p) - 1)),
    next = Math.min(2, n + 1)
  const amount = n === 2 ? 0 : clamp(p - n - 1)
  const fadeIn = ramp(p, 0.645, 0.81)
  const rise = ramp(amount, 0.13, 0.86)
  const scale = 1 + 0.088 * Math.sin(rise * pi) + 0.075 * ramp(p, 2, 3) - 0.687 * distance
  const shift = bob - 1.08 * distance
  c.save()
  c.translate(6, 6 + shift - 0.07 + 0.36 * rise * (1 - rise))
  c.scale(scale, scale)
  c.translate(-6, -6)
  c.globalAlpha = fadeIn
  if (p > 2.58) {
    c.save()
    c.globalAlpha *= ramp(p, 2.58, 3) * (1 - distance)
    highway(c, time, sheets[1])
    c.restore()
  }
  // Individual columns of the new world grow up from the base. Both
  // silhouettes share the same stepped edge, like a row of assembling blocks.
  const seam = 13.2 - 15 * rise
  const strength = Math.sin(pi * rise)
  const front = (x) =>
    seam + strength * (0.046 * (x - 6) ** 2 + 0.27 * Math.sin(13 * Math.floor(x * 4) + rise * 6))
  const revealLayer = (ground, upper) => {
    if (!ground) return
    c.save()
    if (rise > 0) {
      const end = upper ? 0 : 12
      c.beginPath()
      c.moveTo(0, end)
      for (let j = 0; j < 48; j++) {
        const x = j * 0.25,
          y = front(x) + (upper ? 0.025 : 0)
        c.lineTo(x, y)
        c.lineTo(x + 0.25, y)
      }
      c.lineTo(12, end)
      c.closePath()
      c.clip()
    }
    c.drawImage(ground, 0, 0, 12, 12)
    c.restore()
  }
  revealLayer(plinths[n], true)
  if (rise > 0 && plinths[next]) {
    revealLayer(plinths[next], false)
    for (let i = 0; i < 32; i++) {
      const x = 6 + (i - 15.5) * 0.352 * strength
      const y = front(x)
      halo(c, x, y, 0.72 * strength, '#affdfc4b')
      twinkle(c, x, y + 0.31 * Math.sin(i * 710 + rise * 18), 0.036 * strength, '#fff')
    }
  }
  for (const i of [0, 2, 1, 5, 4, 3]) {
    const lag = [0.15, 0.22, 0.11, 0.08, 0.04, 0][i]
    const u = ramp(amount, lag, 0.82 + lag * 0.78)
    const arc = Math.sin(pi * u)
    let [x, y, s] = blend(stages[n][i], stages[next][i], u)
    const generation = n === 2 ? 2 : u < 0.51 ? n : next
    const emerge = ramp(p, 0.66 + i * 0.022, 0.86 + i * 0.022)
    const proximity = pointer ? 1 - ramp(Math.hypot(pointer[0] - x, pointer[1] - y), 0.38, 1.7) : 0
    if (generation !== 2) shadow(c, x, y + s, s * emerge)
    const jump = clamp(((time % 7600) / 7600 - 0.73) * 11)
    const hop = i === 5 ? Math.sin(jump * pi) * 1.95 : Math.max(0, Math.sin(time / 900 + i * 3.47)) ** 23
    const flight = 1.6 * arc + 1.1 * Math.sin(emerge * pi)
    const idle =
      generation === 0
        ? hop * (i === 0 ? 0.34 : 0.17)
        : generation === 1
          ? 0.06 * Math.sin(time / 600 + i * 1.76)
          : 0
    y -= idle + flight + proximity * 0.16
    if (generation === 2) halo(c, x, y, s * 2.35, pieces[i].color + '55')
    if (n === 1 && i === 5) {
      // The orange dispatcher dives to the plaza to join the express line.
      agent(c, sheets[1], i, x, y, s * (1 - 0.5 * u), 1 - ramp(u, 0.73, 1))
      continue
    }
    if (n === 2 && i === 5) continue
    agent(c, sheets[generation], i, x, y, s * emerge * (1 + 0.07 * proximity), 1)
  }
  if (n === 1 && rise > 0) {
    // One waiting request leaves the violet queue and takes the new path.
    const f = ramp(amount, 0.25, 0.92)
    agent(
      c,
      sheets[1],
      4,
      mix(7.46, 9.32, f),
      mix(4.72, 5.46, f) - 0.97 * Math.sin(f * pi),
      0.185 + 0.098 * f,
      ramp(rise, 0, 0.33) * (1 - ramp(amount, 0.91, 1)),
    )
  }
  const effects = [meadow, station, commute]
  c.globalAlpha *= 1 - Math.sin(pi * rise)
  const stage = rise < 0.5 ? n : next
  effects[stage](c, stage === 2 ? cityTime : time, sheets[Math.min(1, stage)])
  c.restore()
  if (reveal > 0) planet(true)
}

export class Cast {
  constructor(canvas) {
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')
    this.layout = 0
    this.current = poses[0]
    this.sheets = []
    this.plinths = []
    this.gazes = pieces.map(() => [0, 0, 0, 0])
    this.start = -10000
    this.pointer = null
  }
  resize() {
    const { width: w, height: h } = this.canvas.getBoundingClientRect()
    const q = Math.min(2, window.devicePixelRatio || 1, 1600 / w)
    if (this.canvas.width === Math.round(w * q) && this.canvas.height === Math.round(h * q)) return
    this.canvas.width = Math.round(w * q)
    this.canvas.height = Math.round(h * q)
    const scale = this.canvas.width / 16.8
    this.ctx.setTransform(scale, 0, 0, scale, scale * 2.4, this.canvas.height / 2 - 6 * scale)
  }
  look(x, y) {
    if (x === null) {
      this.pointer = null
      return
    }
    const rect = this.canvas.getBoundingClientRect()
    this.pointer = [
      ((x - rect.left) * 16.8) / rect.width - 2.4,
      6 + ((y - rect.top - rect.height / 2) * 16.8) / rect.width,
    ]
  }
  shuffle(time, instant) {
    this.layout = (this.layout + 1) % poses.length
    this.prev = this.current
    this.start = instant ? -10000 : time
  }
  draw(progress, time, paused) {
    const c = this.ctx
    const shuffle = clamp((time - this.start) / 830)
    this.current =
      shuffle < 1
        ? this.prev.map((item, i) => {
            const pos = blend(item, poses[this.layout][i], smooth(shuffle))
            pos[1] -= Math.sin(pi * shuffle) * [0.19, -0.4, 0.15, -0.37, 0.55, 0.3][i]
            pos[2] *= 1 - 0.22 * Math.sin(pi * shuffle)
            return pos
          })
        : poses[this.layout]
    c.clearRect(-3, -4, 18, 20)
    const pointer = paused ? null : this.pointer
    if (progress < 0.82) {
      if (!paused) this.gazes = expressions(this.current, time, pointer, this.gazes)
      assembly(c, this.current, this.layout, progress, time, shuffle, this.gazes)
    }
    if (progress < 2.8 || this.arrival === undefined) this.arrival = time
    if (progress > 0.645) {
      const trialTime =
        paused && (time === 0 || this.previousLevel !== Math.round(progress)) ? 2550 : time - this.arrival
      if (paused) this.arrival = time - trialTime
      grow(c, progress, time, this.plinths, this.sheets, pointer, trialTime)
    }
    this.previousLevel = Math.round(progress)
  }
}
