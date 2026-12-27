// The same file changes hands. All actions, including each character's
// gaze, derive from the moment on a single, reversible stage clock.
import { aim, halo, trail, twinkle } from './actors.js'
import { folio } from './folio.js'
import { mix, ramp } from './motion.js'
const { sin, PI } = Math
const TAU = 2 * PI
export const stationSpots = [
  [7.634, 3.825, 0.54],
  [4.364, 3.801, 0.57],
  [9.566, 5.044, 0.933],
  [4.225, 6.873, 0.502],
  [2.431, 5.084, 0.904],
  [7.756, 6.851, 0.494],
]
import { exchange } from './timing.js'
const pulse = (t, a, b) => sin(PI * ramp(t, a, b))
export function attend(i, x, y, clock, face) {
  const { t, send, stamp, open, catchIt } = exchange(clock)
  if (i === 2) {
    const read = ramp(t, 2100, 2520) * (1 - ramp(t, 4310, 4960))
    const trace = ramp(t, 3020, 3400) - ramp(t, 3590, 3760) + ramp(t, 3940, 4120)
    Object.assign(face, {
      x: -0.837 * read - 0.138,
      y: 0.94 * read * (-0.88 + 1.767 * trace),
      smile: ramp(t, 4780, 4880) * (1 - ramp(t, 5420, 5630)),
    })
    face.blink = Math.max(face.blink, catchIt * 0.547, pulse(t, 3670, 3820) * 0.62)
  } else if (i === 4) {
    face.x = 0.961
    face.y = -0.791 * sin(send * PI) + 0.37 * pulse(t, 3380, 3940)
    face.blink = Math.max(face.blink, 0.7 * pulse(t, 1230, 1470))
    face.smile = ramp(t, 5070, 5190) * (1 - ramp(t, 5600, 5770))
  } else {
    Object.assign(face, aim(x, y, mix(2.4, 9.58, send), 5.018, 0.899 - 0.478 * open))
    if (i === 5 || i === 0) face.smile = stamp * pulse(t, 5120, 5760)
  }
}
export function stationMove(i, clock) {
  const { t, catchIt, open } = exchange(clock)
  if (i === 4) {
    const wind = pulse(t, 838, 1365),
      toss = pulse(t, 1240, 1880)
    return [
      -0.093 * wind + 0.282 * toss,
      0.111 * wind - 0.263 * toss - 0.242 * pulse(t, 5040, 5510),
      -0.063 * wind + 0.093 * toss,
    ]
  }
  if (i === 2) {
    const tilt = 0.126 * open + 0.076 * pulse(t, 3460, 3830)
    const lean = pulse(t, 1640, 2210)
    const nod = pulse(t, 4480, 4780)
    const trace = pulse(t, 3210, 3760) + 0.7 * pulse(t, 3980, 4360)
    return [
      0.32 * catchIt - tilt - 0.213 * lean,
      -0.112 * lean +
        0.231 * catchIt -
        0.091 * open +
        0.164 * trace -
        0.189 * pulse(t, 4260, 4540) +
        0.194 * nod,
      0.886 * tilt - 0.127 * catchIt + 0.092 * lean + 0.057 * nod,
    ]
  }
  if (i === 1 || i === 0)
    return [(i === 0 ? 0.025 : -0.06) * open, -0.231 * open, 0.017 * sin(clock / 599 + i)]
  return [0, 0.064 * open, 0.013 * sin(clock / 599 + i)]
}
function voice(c, x, y, body, strength, direction, color) {
  if (strength < 0.02) return
  c.save()
  c.globalAlpha *= strength
  c.translate(x, y + 0.159 * (1 - strength))
  c.scale(0.83 + 0.17 * strength, 0.83 + 0.17 * strength)
  const factor = 0.00549
  c.font = '640 100px "Space Grotesk",sans-serif'
  const w = (c.measureText(body).width * factor) / 2 + 0.427
  const h = 0.579
  const tip = 0.263 * direction
  halo(c, 0, 0.04, w * 1.17, color + '33')
  c.lineJoin = 'round'
  c.lineCap = 'round'
  const path = () => {
    c.beginPath()
    c.moveTo(-w + 0.18, -h)
    c.lineTo(w - 0.18, -h)
    c.lineTo(w, -h + 0.18)
    c.lineTo(w, h - 0.18)
    c.lineTo(w - 0.18, h)
    c.lineTo(tip + 0.323, h)
    c.lineTo(tip - 0.123 * direction, h + 0.392)
    c.lineTo(tip - 0.279, h)
    c.lineTo(-w + 0.18, h)
    c.lineTo(-w, h - 0.18)
    c.lineTo(-w, -h + 0.18)
    c.closePath()
  }
  c.translate(0, 0.084)
  path()
  c.fillStyle = '#040623'
  c.fill()
  c.strokeStyle = '#060922'
  c.lineWidth = 0.134
  c.stroke()
  c.translate(0, -0.084)
  path()
  const g = c.createLinearGradient(0, -h, 0, h)
  g.addColorStop(0, '#26243d')
  g.addColorStop(1, '#0c1027')
  c.fillStyle = g
  c.fill()
  c.strokeStyle = color
  c.lineWidth = 0.058
  c.stroke()
  c.scale(factor, factor)
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.fillStyle = '#ffffff'
  c.fillText(body, 0, 4)
  c.restore()
}
export function seal(c, x, y, scale) {
  if (scale <= 0.01) return
  c.save()
  c.translate(x, y)
  c.scale(scale, scale)
  halo(c, 0, 0, 0.871, '#70ffcfb3')
  c.lineJoin = c.lineCap = 'round'
  c.lineWidth = 0.042
  c.fillStyle = '#191c37'
  c.strokeStyle = '#7dffcd'
  c.beginPath()
  c.arc(0, 0, 0.363, 0, TAU)
  c.fill()
  c.stroke()
  c.strokeStyle = '#85ffda'
  c.lineWidth = 0.082
  c.beginPath()
  c.moveTo(-0.176, 0)
  c.lineTo(-0.042, 0.125)
  c.lineTo(0.18, -0.134)
  c.stroke()
  c.restore()
}
export function station(c, clock, transfer = 0, still = false) {
  const { x, y, w, t, send, open, stamp, launch, catchIt, appear, dock } = exchange(clock)
  const hand = ramp(transfer, 0.022, 0.394)
  c.save()
  c.globalAlpha *= 1 - hand
  // Only the two live pads exchange a signal. A reply is authored by
  // Violet after the second look at the change.
  const flash = pulse(t, 4620, 5460)
  const side = mix(2.743, 9.236, send)
  c.save()
  c.translate(side, 5.98)
  c.scale(1, 0.402)
  halo(c, 0, 0, 1.486, send < 0.5 ? '#ff8b986c' : '#ac9bff99')
  c.restore()
  if (flash > 0) {
    for (let i = 0; i < 8; i++) {
      const s = ramp(t - i * 17, 4600, 5370)
      trail(c, mix(9.25, 2.699, s), 5.967, 0.084 * (1 - i / 9) * flash, '#65ffbe')
    }
  }
  const ask = still ? 1 : ramp(t, 268, 523) * (1 - ramp(t, 1940, 2290))
  const answer = still ? 1 : ramp(t, 1460, 1730) * (1 - ramp(t, 2810, 3120))
  const done = ramp(t, 4580, 4760) * (1 - ramp(t, 5960, 6280))
  const small = 0.027 * sin(t * 0.004)
  voice(c, 2.594, 2.364 + small, 'Review this?', ask, 1, '#ff99ad')
  voice(c, 9.435, 2.348 - small, 'On it.', answer, -1, '#ccacff')
  voice(c, 9.259, 2.348 - small, 'Both can cross.', done, -1, '#87ffd4')
  c.restore()
  if (open > 0) {
    c.save()
    c.globalAlpha *= open * (1 - hand)
    c.translate(6, 5.971)
    c.scale(1, 0.497)
    halo(c, 0, 0, 2.067, '#0e0a26e9')
    c.restore()
  }
  const X = mix(x, 6, hand),
    Y = mix(y, 6.343, hand)
  const size = mix(w, 1.37, hand)
  if (size < 0.007) return
  c.save()
  c.globalAlpha *= 1 - ramp(transfer, 0.399, 0.418)
  c.save()
  c.translate(X - 0.62 * open, 5.895)
  c.scale(1, 0.35)
  halo(c, 0, 0, size * 1.209, '#080622d1')
  c.restore()
  halo(c, X, Y, size * 0.857, '#ffcd4c65')
  const roll = (0.108 - 0.222 * send + 0.166 * launch - 0.142 * catchIt + 0.119 * open) * (1 - hand)
  // A faint line tracks the reader's second look at the proposed span.
  const emphasis = pulse(t, 3110, 3670) * 0.737 + pulse(t, 3880, 4410)
  folio(
    c,
    X,
    Y,
    size,
    mix(0.182 + 0.289 * launch - 0.083 * send, -1.509, ramp(transfer, 0.306, 0.41)),
    'code',
    roll,
    -0.109,
    open * (1 - hand),
    emphasis,
  )
  const tap = pulse(t, 4542, 4798)
  const sign = stamp * appear * (1 - dock)
  seal(c, X + 0.561, Y + 0.512, 0.994 * sign * (1 + 0.27 * tap) * (1 - hand))
  if (tap) twinkle(c, X + 0.648, Y + 0.13, 0.116 * tap, '#e0ffdc')
  c.restore()
}
