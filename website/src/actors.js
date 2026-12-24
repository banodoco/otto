import { mix, clamp } from './motion.js'
import pieces from './pieces.json'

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
const sprites = pieces.map(pixelSprite)
export function pixel(ctx, i, x, y, s, angle, time, gaze = [0, 0, 0]) {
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
  const [dx, dy, laugh, , squint = 0, blinkNow] = gaze
  // Reserve one pixel at the edge of a single cell, even on a side glance.
  const room = i === 4 || i === 0 ? 2 : 4
  ctx.translate(Math.round(dx * room) / unit, Math.round(dy * 3) / unit)
  const blink = blinkNow || ((time + i * 1340 + 500) % 5120 < 125 && time > 0)
  ctx.fillStyle = '#101029'
  const h = blink ? 2 : 9
  for (const dx of [-5, 5]) {
    if (squint > 0.12) {
      // The outside corner of each eyelid stays one pixel higher.
      const lid = Math.round(squint * 5)
      ctx.fillRect((dx - 2) / unit, (-5 + lid) / unit, 4 / unit, (9 - lid) / unit)
      if (squint > 0.55) {
        ctx.fillRect((dx - 3) / unit, -1 / unit, 6 / unit, 2 / unit)
        ctx.fillRect((dx < 0 ? dx - 3 : dx + 1) / unit, -2 / unit, 2 / unit, 1 / unit)
      }
    } else if (laugh > 0.008) {
      ctx.fillRect((dx - 3) / unit, -0.04, 6 / unit, 2 / unit)
      ctx.fillRect((dx - 2) / unit, -0.04 - 2 / unit, 4 / unit, 2 / unit)
    } else ctx.fillRect((dx - 2) / unit, -0.035 - h / (2 * unit), 4 / unit, h / unit)
  }
  ctx.restore()
}

export function halo(c, x, y, r, color) {
  const g = c.createRadialGradient(x, y, 0, x, y, r)
  g.addColorStop(0, color)
  g.addColorStop(1, color.slice(0, 7) + '00')
  c.fillStyle = g
  c.fillRect(x - r, y - r, 2 * r, 2 * r)
}
export function twinkle(c, x, y, r, color) {
  c.fillStyle = color
  c.fillRect(x - 2.5 * r, y - r / 2, 5 * r, r)
  c.fillRect(x - r / 2, y - 2.5 * r, r, 5 * r)
  c.fillRect(x - r, y - r, 2 * r, 2 * r)
}
// Exact orthographic registration of each visor in art/pieces.py.
// Reusing these camera axes keeps the gaze on the glass at every scale.
const matrices = [0, 1, 2].map((gen) =>
  pieces.map((piece, i) => {
    const yaw = ([-1, 1, -1, 1, 1, -1][i] * [24, 18, 22][gen] * pi) / 180
    const pitch = ([20, 16, 14][gen] * pi) / 180
    const depth = gen === 0 ? 0.479 : 0.704
    const { sin, cos } = Math
    const a = cos(yaw),
      b = -sin(pitch) * sin(yaw),
      d = cos(pitch)
    const x = piece.eye[0] - width(piece) / 2
    const y = piece.eye[1] - 1
    return [a, b, 0, d, a * x + depth * sin(yaw), b * x + d * y + depth * sin(pitch) * cos(yaw)]
  }),
)
export function aim(x, y, tx, ty, weight = 1) {
  const dist = Math.max(0.5, Math.hypot(tx - x, ty - y))
  return { x: ((tx - x) / dist) * weight, y: ((ty - y) / dist) * weight }
}
function eyes(c, gen, i, face) {
  c.transform(...matrices[gen][i])
  const dark = gen === 0
  const dx = (face?.x || 0) * (dark ? 0.112 : 0.085)
  const dy = (face?.y || 0) * (dark ? 0.099 : 0.068)
  const blink = clamp(face?.blink || 0)
  const smile = clamp(face?.smile || 0)
  const w = dark ? 0.138 : 0.119
  const h = (dark ? 0.341 : 0.273) * (1 - 0.84 * blink)
  const r = dark ? 0.186 : 0.18
  c.fillStyle = dark ? '#15132d' : '#ebfffc'
  if (smile > 0.06) {
    c.strokeStyle = c.fillStyle
    c.lineCap = 'round'
    c.lineWidth = 0.084
    for (const dir of [-1, 1]) {
      const u = dx + r * dir
      c.beginPath()
      c.moveTo(u - 0.085, dy + 0.039)
      c.lineTo(u, dy - 0.054 * smile)
      c.lineTo(u + 0.085, dy + 0.039)
      c.stroke()
    }
  } else {
    for (const dir of [-1, 1]) c.fillRect(dx + r * dir - w / 2, dy - h / 2, w, h)
  }
}
export function agent(c, img, i, x, y, size, opacity = 1, face = null) {
  if (opacity <= 0 || size < 0.001) return
  c.save()
  c.globalAlpha *= opacity
  if (img) {
    c.imageSmoothingEnabled = true
    const w = img.width / 3,
      h = img.height / 2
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
    c.translate(x, y)
    c.scale(size, size)
    eyes(c, img.stageNumber ?? 1, i, face)
  } else pixel(c, i, x, y, size, 0, 0)
  c.restore()
}
export function shadow(c, x, y, s) {
  c.save()
  c.translate(x, y)
  c.scale(1, 0.34)
  halo(c, 0, 0, s * 1.6, '#110e2ace')
  c.restore()
}

// A request is cargo. Only the agents who carry it have eyes.
export function parcel(c, x, y, size, opacity = 1, tilt = 0) {
  if (size <= 0 || opacity <= 0) return
  c.save()
  c.globalAlpha *= opacity
  c.translate(x, y)
  c.scale(size, size)
  c.rotate(tilt)
  const facet = (color, points) => {
    c.beginPath()
    for (const [x, y] of points) c.lineTo(x, y)
    c.closePath()
    c.fillStyle = color
    c.fill()
  }
  halo(c, 0, 0.22, 1.58, '#100d36f2')
  facet('#201639', [
    [-0.644, -0.328],
    [0.276, -0.701],
    [0.673, -0.425],
    [0.673, 0.436],
    [-0.293, 0.705],
    [-0.644, 0.446],
  ])
  facet('#ffbcb0', [
    [-0.573, -0.305],
    [0.254, -0.611],
    [0.592, -0.405],
    [-0.274, -0.123],
  ])
  facet('#ac385a', [
    [-0.573, -0.305],
    [-0.264, -0.119],
    [-0.264, 0.613],
    [-0.573, 0.412],
  ])
  facet('#fb5e7f', [
    [-0.268, -0.13],
    [0.59, -0.41],
    [0.59, 0.377],
    [-0.268, 0.607],
  ])
  facet('#ff8390', [
    [-0.211, -0.096],
    [0.546, -0.337],
    [0.546, 0.238],
    [-0.211, 0.447],
  ])
  facet('#fff3bc', [
    [-0.254, -0.419],
    [-0.066, -0.49],
    [0.265, -0.297],
    [0.079, -0.235],
  ])
  facet('#ffe5a7', [
    [0.074, -0.241],
    [0.269, -0.303],
    [0.269, 0.012],
    [0.074, 0.063],
  ])
  facet('#992950', [
    [-0.127, 0.277],
    [0.306, 0.147],
    [0.306, 0.238],
    [-0.127, 0.364],
  ])
  c.restore()
}

export function trail(c, x, y, w, color) {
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
