import { cycle, processState } from './timing.js'
// The trip from author to reviewer becomes infrastructure. The tower
// checks a link. The character at the other end still has to read the work.
import { mix, clamp, ramp } from './motion.js'
import { agent, halo, twinkle, shadow, trail } from './actors.js'
import { folio } from './folio.js'
import { instructions } from './guide.js'
import { seal } from './review.js'
const { cos, sin, PI } = Math
const TAU = 2 * PI
const floor = 6.897
const left = 2.61,
  right = 9.39
const lit = '#7affd3',
  pending = '#ffbc63',
  cool = '#a8e8ff'
const pulse = (t, a, b) => sin(PI * ramp(t, a, b))
const toBridge = (a) => [6 + 5.23 * cos(a), 5.28 + 2.77 * sin(a)]

function surface(c, points, color) {
  c.fillStyle = color
  c.beginPath()
  for (const [x, y] of points) c.lineTo(x, y)
  c.closePath()
  c.fill()
}
function line(c, a, b, width, color) {
  c.strokeStyle = color
  c.lineWidth = width
  c.beginPath()
  c.moveTo(...a)
  c.lineTo(...b)
  c.stroke()
}
function rampColor(c, x, y, u, v, colors) {
  const g = c.createLinearGradient(x, y, u, v)
  for (const [t, col] of colors) g.addColorStop(t, col)
  return g
}
const project = (x, y, z) => [x + 0.239 * z, y - 0.495 * z]
// A shallow cabinet projection shares the city's deck and sight line.
function block(c, x, y, z, w, h, d, face, top = '#6986aa', side = '#172649') {
  if (w <= 0 || h <= 0) return
  const p = project(x, y, z),
    q = project(x + w, y, z),
    v = project(x, y, z + d),
    r = project(x + w, y, z + d)
  surface(c, [p, q, r, v], top)
  surface(c, [q, r, [r[0], r[1] + h], [q[0], q[1] + h]], side)
  c.fillStyle = face
  c.fillRect(...p, w, h)
}

function deck(c, build, time, state) {
  const { check, t } = state
  const released = check > 0.874
  const k = ramp(build, 0.24, 0.769)
  if (!k) return
  const d = 0.316
  c.save()
  if (k > 0.474 && check < 1) {
    const conceal = ramp(k, 0.474, 0.98) * (1 - check)
    c.save()
    c.globalAlpha *= conceal
    halo(c, 5.97, 7.218, 1.079, '#090d2ce9')
    halo(c, 5.97, 7.218, 0.818, '#080d27dc')
    c.restore()
  }
  const shadowColor = rampColor(c, 6, floor, 6, floor + 1.124, [
    [0, '#000022f3'],
    [1, '#0e001700'],
  ])
  c.fillStyle = shadowColor
  c.fillRect(6 - 3.617 * k, floor, 7.234 * k, 1.21)
  const span = (right - left) * 0.5
  const steel = rampColor(c, 5, 7.12, 5, 7.491, [
    [0, '#546797'],
    [0.16, '#282d52'],
    [0.41, '#151430'],
    [0.82, '#1c1b42'],
    [1, '#425186'],
  ])
  for (const side of [-1, 1]) {
    const sign = side
    const base = 6 + sign * span
    const run = k * (span - 0.483)
    const first = side < 0 ? left : right - run
    for (const a of [0.04, 0.77, 1.64, 2.77]) {
      const pillar = ramp(run, a - 0.041, a + 0.12)
      if (!pillar) continue
      const x = base - sign * a
      block(c, x - 0.097, floor + 0.022, -0.354, 0.194, 0.826 * pillar, 0.335, '#192246')
      block(c, x - 0.142, floor + 0.13, -0.409, 0.281, 0.247, 0.46, '#282849')
      line(c, [x - 0.134, floor + 0.527], [x - 0.134, floor + 0.305 + 0.592 * pillar], 0.018, '#73deee')
    }
    block(c, first, floor, -0.548, run, d, 1.039, steel, '#333d60')
    block(c, first, floor + 0.175, -0.601, run, 0.05, 0.083, '#0b102b', '#080d25')
    const edge = side < 0 ? '#ffbf74' : '#cb90ff'
    block(c, first, floor + 0.189, -0.61, run, 0.015, 0.006, edge, edge)
    for (const l of [0.376, 0.203, -0.146, -0.419]) {
      const a = project(first, floor, l),
        b = project(first + run, floor, l)
      line(c, a, b, 0.075, '#0d1533')
      line(c, a, b, 0.028, Math.abs(l) > 0.35 ? edge : '#939db5')
    }
    for (let i = 0; i < 17; i++) {
      const after = 0.113 + i * 0.199
      if (after > run) break
      const x = base - sign * after
      line(c, project(x, floor, 0.389), project(x, floor, -0.431), 0.011, '#161d3e')
      c.fillStyle = i % 2 ? '#fbd19d' : '#83d1f6'
      c.fillRect(x - 0.17, floor + 0.313, 0.102, 0.023)
      c.fillStyle = '#404567'
      c.fillRect(x - 0.17, floor + 0.366, 0.041, 0.045)
      if (i % 3 === 0) halo(c, x - 0.081, floor + 0.379, 0.164, edge + '61')
    }
    if (k < 1) {
      const x = base - sign * run
      block(c, x - 0.081, floor - 0.059, -0.575, 0.162, 0.384, 1.183, '#38445f', '#9ebddd')
      halo(c, x, floor, 0.506, '#ffb860ce')
      twinkle(c, x, floor, 0.067, '#fffabc')
    }
  }
  if (k === 1) {
    // A real notch separates the steel rails. A mint joint is
    // lowered between them only after the reference resolves.
    if (check > 0.001) {
      const y = floor + (1 - check) * 0.629
      block(c, 5.47, y, -0.55, 1.06, 0.308, 1.039, '#10434a', '#257066', '#12354b')
      block(c, 5.823, y + 0.271, -0.55, 0.354, 0.259, 0.618, '#175250', '#309178')
      line(c, [5.342, y + 0.47], [6.413, y + 0.47], 0.042, '#77ffcb')
      for (const depth of [0.376, 0.203, -0.146, -0.419]) {
        line(c, project(5.48, y, depth), project(6.52, y, depth), 0.029, '#98ffe6')
      }
      halo(c, 5.923, y + 0.374, 0.682, '#47ffcd6a')
      const flash = state.reused ? 1 : ramp(t, 2830, 3390)
      for (const d of [-1, 1]) {
        const x = 6 - 0.136 + d * flash * span
        line(c, [5.86, y + 0.492], [x, y + 0.492], 0.033, '#62f9ce')
        if (flash < 1) {
          halo(c, x, y + 0.492, 0.519, '#92ffecdb')
          twinkle(c, x, y + 0.492, 0.075, '#eaffda')
        }
      }
    }
    const glow = pulse(build, 0.759, 0.95)
    halo(c, 6, floor, 1.14 * glow, '#ffe0859c')
    for (let i = 0; i < 12; i++) {
      const x = left + ((i * 0.568 + time * 0.00103) % (right - left))
      if (x > 5.47 && !released) continue
      line(c, [x - 0.062, floor - 0.052], [x + 0.014, floor], 0.029, '#98ffe6')
      line(c, [x + 0.014, floor], [x - 0.062, floor + 0.052], 0.029, '#98ffe6')
    }
  }
  c.restore()
}

function cab(c, ready, state, color, front) {
  const { scan } = state
  if (ready < 0.001) return
  const top = floor - 1.727 * ready
  const height = floor - top
  const z = front ? -0.501 : 0.483
  const ink = '#0b1027'
  c.save()
  if (!front) {
    const haze = rampColor(c, 4.32, top, 7.59, top, [
      [0, '#100d2600'],
      [0.13, '#0d152396'],
      [0.48, '#150d22bf'],
      [0.775, '#160d247e'],
      [1, '#16092500'],
    ])
    c.fillStyle = haze
    c.fillRect(4.32, top, 0.321 + 2.694, height)
    halo(c, 6, top + 0.51, height * 1.186, color + 'a0')
    // A soft-sided light curtain touches the file in the gate.
    if (scan > 0) {
      const glow = rampColor(c, 6, top, 6, floor, [
        [0, '#bcf9ffdb'],
        [1, '#00ecf81f'],
      ])
      c.save()
      c.globalAlpha *= scan
      surface(
        c,
        [
          [5.44, top],
          [6.56, top],
          [6.915, floor],
          [5.042, floor],
        ],
        glow,
      )
      c.restore()
    }
  }
  for (const side of [-1, 1]) {
    const x = 6 + side * 0.998
    const finish = rampColor(c, x - 0.247, 5.1, x + 0.071, 5.1, [
      [0, '#8397c3'],
      [0.17, '#243055'],
      [0.6, '#101735'],
      [1, '#4c6296'],
    ])
    block(c, x - 0.079, top, z, 0.158, height, 0.112, finish)
    block(c, x - 0.142, floor - 0.23, z - 0.04, 0.284, 0.267, 0.164, '#1c2546', '#769ac7')
    const a = project(x, top + 0.071, z - 0.014),
      b = project(x, floor - 0.175, z - 0.014)
    line(c, a, b, 0.058, ink)
    line(c, a, b, 0.031, color)
    for (const p of [a, b]) halo(c, ...p, 0.229, color + '6e')
    if (front) {
      for (const h of [0.043, 0.119, 0.197])
        line(c, [b[0] - 0.093, b[1] + h], [b[0] + 0.094, b[1] + h], 0.019, '#799ad1')
    }
  }
  if (front) {
    block(c, 4.838, top - 0.187, z - 0.1, 2.31, 0.239, 1.104, '#1c2246', '#596a8c')
    for (const x of [4.886, 6.337]) {
      block(c, x, top - 0.113, z - 0.131, 0.748, 0.073, 0.043, '#070d25')
      for (let i = 0; i < 6; i++) {
        c.fillStyle = i % 3 ? color : '#d2def2'
        c.fillRect(x - 0.12 + i * 0.121, top + 0.211, 0.064, 0.03)
      }
    }
    const display = ramp(ready, 0.26, 1)
    c.translate(6, top - 0.349)
    c.scale(display * 1.342, display)
    // The sign is bolted into the main tower. Its links join only
    // after the missing reference arrives from the author.
    halo(c, 0, 0, 1.187, color + '6f')
    for (const [d, fill] of [
      [0, '#03081b'],
      [0.052, '#adb5ce'],
      [0.091, '#425479'],
      [0.144, color],
      [0.174, ink],
    ]) {
      const w = 1.023 - d,
        h = 0.718 - d
      surface(
        c,
        [
          [-w + 0.148, -h],
          [w - 0.148, -h],
          [w, -h + 0.148],
          [w, h - 0.148],
          [w - 0.148, h],
          [-w + 0.148, h],
          [-w, h - 0.148],
          [-w, -h + 0.148],
        ],
        fill,
      )
    }
    // The enamel rim catches the same high light as the tower.
    const facing = rampColor(c, 0, -0.619, 0, 0.537, [
      [0, '#2c3960'],
      [0.52, '#121831'],
      [1, '#080d26'],
    ])
    const panel = (d, fill) => {
      const w = 0.818 - d,
        h = 0.515 - d
      surface(
        c,
        [
          [-w + 0.094, -h],
          [w - 0.094, -h],
          [w, -h + 0.086],
          [w, h - 0.094],
          [w - 0.094, h],
          [-w + 0.094, h],
          [-w, h - 0.094],
          [-w, -h + 0.094],
        ],
        fill,
      )
    }
    panel(0, facing)
    const gloss = rampColor(c, -0.815, -0.517, 0.43, 0.317, [
      [0, '#bcd4ff29'],
      [0.41, '#c7e8ff06'],
      [0.453, '#e3eeff31'],
      [0.459, '#d7eaff00'],
      [1, '#7596f000'],
    ])
    panel(0.023, gloss)
    for (const dir of [-1, 1]) {
      for (const row of [-1, 1]) {
        c.fillStyle = '#748db0'
        c.fillRect(0.766 * dir - 0.017, 0.433 * row - 0.018, 0.034, 0.036)
      }
    }
    c.scale(1 / 1.342, 1)
    instructions(c, state, color)
  }
  c.restore()
}

function worker(c, sheet, id, dir, x, y, s, life, motion, pose) {
  if (life < 0.001) return
  c.save()
  c.globalAlpha *= life
  c.translate(x, y)
  c.rotate(motion)
  halo(c, 0, 0, s * 2.7, '#0c0b27f2')
  shadow(c, 0, s, s)
  agent(c, sheet, id, 0, 0, s, 1, { x: -dir * 0.952, ...pose })
  c.restore()
}
const workers = [
  [4, 3],
  [5, 2],
]
function crewPoint(time, d) {
  // Incoming pair rides up the near viaduct. The other pair clears
  // the platform by the outside ring, taking their project with them.
  const trail = d > 0 ? 136 : 0
  const exit = ramp(time, 4040 + trail, 5030 + trail)
  const enter = 1 - ramp(time, -873 + trail, 128 + trail)
  const journey = enter + exit
  const s = mix(d < 0 ? 0.476 : 0.464, 0.119, journey)
  const x = 6 + d * (3.263 + 1.79 * exit - 0.364 * enter)
  const y = 6.273 + 1.342 * enter - 0.583 * exit - 0.483 * sin(PI * journey)
  const life = 1 - ramp(journey, 0.866, 1)
  return { x, y, s, life, journey, enter, exit }
}
function changeShift(c, sheet, state, build, depart) {
  const { t, tap, read, original } = state
  const approach = ramp(depart, 0, 0.135)
  const dock = ramp(build, 0.737, 0.886)
  const checking = original ? pulse(t, 790, 1360) : 0
  const press = original ? pulse(t, 1640, 2330) : 0
  const slight = original ? pulse(t, 2650, 3050) : 0
  for (const d of [-1, 1]) {
    for (let n = -1; n <= 2; n++) {
      const local = t - (n === 2 ? cycle : n === -1 ? 4880 - cycle : n * 4880)
      if (local < -870 || local > 5170 || (n === -1 && !state.reused)) continue
      const { x, y, s, life, journey } = crewPoint(local, d)
      if (life <= 0) continue
      const id = workers[Math.abs(n % 2)][d < 0 ? 0 : 1]
      const look = d < 0 ? tap : read
      const wobble =
        (d < 0 ? 0.188 : 0.16) * look + 0.144 * d * sin(journey * PI) + (id === 4 ? 0.077 * press : 0)
      const smile = original
        ? d < 0
          ? pulse(t, 3060, 3630)
          : pulse(t, 3920, 4290)
        : pulse(local, d > 0 ? 3590 : 3930, d > 0 ? 4180 : 4400)
      const study = !original && d > 0 && local > 0 && local < 4000 ? read : 0
      const xx = x + d * 0.106 * slight + (id === 4 ? 0.606 * press - 0.224 * checking : 0) - 0.394 * study
      const yy =
        y - 0.034 * sin(t * 0.004 + d) - (d < 0 ? tap * 0.187 : read * 0.054) + (id === 4 ? 0.113 * press : 0)
      const blink = pulse(local, d < 0 ? 1930 : 1415, d < 0 ? 2060 : 1620)
      // Rose walks from her own pad to the mouth of the ring. No
      // second author appears on the far side of the scanner.
      const turn = id === 4 ? approach : 0
      const [u, v] = toBridge(2.35 - 0.156)
      worker(
        c,
        sheet,
        id,
        d,
        mix(xx, u, turn),
        mix(yy, v - 0.254, turn) - 0.28 * sin(PI * turn),
        mix(s, 0.29, turn),
        life * dock,
        wobble * (1 - turn),
        {
          x: mix(-d * (1 - 0.536 * checking), -1, turn),
          y: d > 0 ? 0.77 * read : -0.556 * tap,
          smile,
          blink,
        },
      )
    }
  }
  if (depart > 0) {
    // If she had already left the shift, bring her back by the ring.
    const pink = Math.max(crewPoint(t, -1).life, crewPoint(t - cycle, -1).life)
    for (const d of [-1, 1]) {
      const [x, y] = toBridge(2.35 - d * 0.156)
      const u = mix(d < 0 ? 0.925 : 4.751, x, approach)
      const v = mix(d < 0 ? 5.84 : 7.928, y - 0.254, approach) - 0.195 * sin(PI * approach)
      const life = ramp(approach, 0, 0.38) * (d > 0 ? 1 - pink : 1)
      worker(c, sheet, d > 0 ? 4 : 1, d, u, v, mix(0.166, d > 0 ? 0.29 : 0.247, approach), life, 0, { x: -d })
    }
  }
}
function retrofit(c, state, file) {
  const { t, repair, tap, original } = state
  if (!original) return
  const shine = pulse(t, 2690, 3300)
  if (t > 1380 && t < 2220) {
    // This is an edit to the file. The scanner stays amber all the
    // way through the repair and only changes on the second reading.
    const reveal = ramp(t, 1340, 1640)
    const u = mix(2.837 + 0.369 * reveal, file[0] - 0.001, repair)
    const v = mix(6.087 - 0.369 * reveal - 0.186 * tap, file[1] - 0.217, repair) - 0.372 * sin(PI * repair)
    const rise = ramp(t, 1380, 1550) * (1 - ramp(t, 2040, 2190))
    c.save()
    c.globalAlpha *= rise
    halo(c, u, v, 0.819, '#070d2fdd')
    halo(c, u, v, 0.566, '#7effceb3')
    c.translate(u, v)
    const k = mix(0.297, 0.182, repair) * (0.53 + 0.47 * reveal)
    c.rotate(-0.227 * (1 - repair))
    c.scale(k, k)
    const shape = [
      [-1.5, -0.5],
      [1.5, -0.5],
      [1.5, 0.5],
      [0.5, 0.5],
      [0.5, 1.42],
      [-0.5, 1.42],
      [-0.5, 0.5],
      [-1.5, 0.5],
    ]
    surface(c, shape, '#5bf9bb')
    c.lineJoin = 'round'
    c.lineWidth = 0.117
    c.strokeStyle = '#182546'
    c.stroke()
    line(c, [-1.37, -0.337], [1.37, -0.337], 0.088, '#ebffce')
    c.restore()
  }
  if (shine > 0.001) {
    halo(c, 6, 4.812, 0.868 * shine, '#62ffcb89')
    for (let i = 0; i < 8; i++) {
      const a = (i / 8) * TAU
      const r = ramp(t, 2700, 3280)
      twinkle(c, 6 + cos(a) * r * 1.832, 4.812 + sin(a) * r * 1.355, 0.067 * shine, '#affff0')
    }
  }
}
function documents(c, state, build, color) {
  const { x, scan, read, t, reject, repair } = state
  const handed = ramp(build, 0.412, 0.81)
  const flash = pulse(t, 1930, 2230)
  // When the station comes apart, the gold corner of the diff
  // survives on the page carrying its project's references.
  const receiver = crewPoint(t, 1)
  const leave = ramp(t, 4100, 4820)
  const u = mix(mix(6, x - 0.076 * read + 0.297 * reject, handed), receiver.x - 0.297, leave)
  const y =
    mix(6.343, 6.182 - 0.025 * sin(t * 0.008) - 0.061 * reject, handed) -
    0.464 * sin(PI * handed) +
    0.081 * flash -
    1.11 * leave -
    0.171 * sin(PI * leave)
  const size = mix(1.37, 1.028 - 0.148 * read + 0.204 * reject + 0.061 * flash, handed)
  const s = size * (1 - 0.69 * leave)
  if (s < 0.003) return
  c.save()
  c.globalAlpha *= ramp(build, 0.399, 0.418) * (1 - ramp(leave, 0.81, 1))
  c.save()
  c.translate(u, floor)
  c.scale(1, 0.34)
  halo(c, 0, 0, 0.882, '#151326ed')
  c.restore()
  const roll = -0.043 + 0.051 * read - 0.239 * reject + 0.29 * leave
  halo(c, u, y, 1.312 * reject, '#050813bf')
  halo(c, u, y, 0.947 * flash, '#67fadaa9')
  folio(c, u, y, s, 0.242 + 1.285 * (1 - ramp(build, 0.409, 0.591)), 'plan', roll, -0.124, read, repair === 1)
  c.restore()
  if (scan > 0.001) {
    const band = y + 0.472 * sin(t * 0.0091)
    const glow = rampColor(c, 5.29, band, 6.71, band, [
      [0, color + '00'],
      [0.27, color],
      [0.5, 'white'],
      [0.75, color],
      [1, color + '00'],
    ])
    c.save()
    c.globalAlpha *= scan
    c.fillStyle = glow
    c.fillRect(5.29, band, 1.42, 0.046)
    c.restore()
  }
  if (build > 0.985) retrofit(c, state, [u, y])
  if (flash > 0) twinkle(c, u + 0.304, y - 0.412, 0.076 * flash, '#fbfff4')
}

// On later shifts the instructions stay put. Pull the proposed change
// toward the reader, in front of the gate, so the pair can compare the
// exact same red and green lines that Violet checked on the station.
function followGuide(c, state) {
  const { stage, read, confirm, release, x } = state
  const enter = ramp(stage, 5, 346)
  const leave = ramp(stage, 3970, 4540)
  const present = enter * (1 - leave)
  if (present < 0.001) return
  const send = sin(PI * ramp(stage, 233, 2120))
  const arrive = pulse(stage, 1960, 2280)
  const u = mix(x - 0.751 * read + 0.094 * arrive, 8.903, leave)
  const y = 6.247 - 0.127 * send + 0.081 * arrive + 0.063 * read - 1.153 * leave + 0.353 * (1 - enter)
  const size = present * (1.021 + 0.332 * read + 0.073 * send)
  const gaze = pulse(stage, 2570, 2890) * 0.6 + pulse(stage, 2990, 3350)
  const answer = ramp(stage, 3690, 4250)
  c.save()
  c.globalAlpha *= ramp(present, 0, 0.27)
  shadow(c, u - 0.61 * read, floor, 0.611 + 0.395 * read)
  halo(c, u - 0.68 * read, y, 0.86 + 0.79 * read, '#020526c9')
  folio(
    c,
    u,
    y,
    size,
    0.183 - 0.117 * release,
    'code',
    0.076 - 0.12 * release + 0.089 * arrive,
    -0.109,
    read,
    gaze,
  )
  const nod = pulse(stage, 3650, 4030)
  seal(c, u + 0.319, y + 0.337, confirm * (0.831 + 0.173 * nod) * present)
  if (nod) twinkle(c, u + 0.495, y + 0.088, 0.092 * nod, '#e1fff6')
  if (answer > 0 && answer < 1) {
    const glow = sin(answer * PI)
    for (let i = 0; i < 6; i++)
      trail(c, mix(8.13, 3.187, answer) + i * 0.119, 6.918, 0.064 * glow * (1 - i / 7), lit)
  }
  c.restore()
}

export function workflow(c, sheet, progress, age, time, globe = false) {
  const depart = globe ? 0 : progress - 3
  const b = clamp(progress - 2)
  if (b < 0.231) return
  // The travelers have left. Let the next shift use the checkpoint
  // in the distance as the camera rises above the highway.
  const state = processState(age)
  const { check, reject, t, original } = state
  const on = ramp(b, 0.586, 0.956)
  const color =
    b < 0.72 ? cool : check > 0.799 ? lit : original && t >= 901 && t <= 2100 ? '#ff7b78' : pending
  if (original && b > 0.64) {
    // Let the skyline recede a little while the broken reference
    // travels back to the author. Bring it back when the gate opens.
    c.save()
    c.globalAlpha *= ramp(b, 0.64, 1) * (1 - ramp(t, 2640, 3790))
    c.translate(5.52, 5.18)
    c.scale(1.48, 1)
    const shade = c.createRadialGradient(0, 0, 0.85, 0, 0, 3.84)
    shade.addColorStop(0, '#050823c7')
    shade.addColorStop(0.52, '#0807267a')
    shade.addColorStop(1, '#08072600')
    c.fillStyle = shade
    c.fillRect(-3.85, -3.85, 7.7, 7.7)
    c.restore()
  }
  if (reject > 0) {
    c.save()
    c.globalAlpha *= reject
    halo(c, 3.779, 5.458, 2.179, '#050813ed')
    c.restore()
  }
  deck(c, b, time, state)
  cab(c, on, state, color, false)
  if (original && b > 0.385) documents(c, state, b, color)
  cab(c, on, state, color, true)
  if (!original) followGuide(c, state)
  if (b > 0.734) changeShift(c, sheet, state, b, depart)
  if (depart > 0) {
    const as = ramp(depart, 0.002, 0.135)
    const [x, y] = toBridge(2.35 - 0.156)
    c.save()
    c.globalAlpha *= ramp(depart, 0.034, 0.099)
    folio(
      c,
      mix(3.059, x, as),
      mix(5.414, y - 1.153, as) - 0.237 * sin(PI * as),
      0.638 - 0.169 * as,
      0.231,
      'blueprint',
      -0.072,
    )
    c.restore()
  }
}
