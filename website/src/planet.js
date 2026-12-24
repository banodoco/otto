// The road seen at street level is the amber curve on the globe. Work in
// 12-unit coordinates throughout the flight, including the final banking turn.
import { mix, clamp, ramp } from './motion.js'
import { agent, halo, trail } from './actors.js'
import pieces from './pieces.json'

const pi = Math.PI
const { sin, cos, sqrt } = Math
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
  return i === 0 ? [x * k, -d * k, z * k] : [d * k, -x * k, z * k]
}
const curves = [0, 1, 2].map((i) => Array.from({ length: 401 }, (_, n) => corridor(i, (n * pi) / 400)))
const highways = ['#ffae46', '#50ffc0', '#ff94ce']
// These are the six tangent planes used for the capitals in art/planet.py.
const capitals = [
  [-0.418, 0.655],
  [-0.731, 0.203],
  [0.518, 0.595],
  [-0.608, -0.436],
  [0.615, -0.462],
  [-0.099, -0.74],
].map(([x, y]) => [x * 5.28, -y * 5.28, sqrt(1 - x * x - y * y) * 5.28])
const px = (n) => Math.min(11, Math.max(0, Math.round((n + 0.75) / 0.55))) * 0.55 - 0.75
const wrap = (t, n) => ((t % n) + n) % n
const seam = 265
const stateColor = ['#6ffabf', '#ffde67', '#bd95ff', '#5ccaff', '#ff6f94', '#ff964e']
function at(route, k) {
  k = Math.min(399.9999, Math.max(0, k))
  const i = Math.floor(k)
  return [mix(route[i][0], route[i + 1][0], k - i), mix(route[i][1], route[i + 1][1], k - i)]
}
function trace(c, path, color, width) {
  c.strokeStyle = color
  c.lineWidth = width
  c.stroke(path)
}
// A few nearby windows acknowledge the delivery. Keep the points in
// district coordinates, so the signal stays attached during a camera move.
const windows = capitals.map(([x, y]) =>
  Array.from({ length: 38 }, (_, k) => {
    const t = k * 2.399
    const r = 0.39 + 0.79 * Math.sqrt(k / 38)
    const u = x + cos(t) * r,
      v = y + sin(t) * r
    const d = 23.18 - u * u - v * v
    return d < 0.78 ? null : [u, v, px(sqrt(d))]
  }).filter(Boolean),
)

// Two swaths of windows form the opening character's expression. Each pair
// of panes belongs to the sphere. The raised transit lines run in front.
const lights = []
for (const side of [-1, 1]) {
  const cx = 2.59 * side
  const windows = []
  for (let i = -6; i <= 6; i++) {
    for (let j = 0; j < 12; j++) {
      const grin = Math.abs(j - (0.238 * i * i + 1.191)) < 2.1
      const straight = Math.abs(i) < 3
      if (!grin && !straight) continue
      const d = (1 + sin(i * 365.2 + 32.83 * j)) * 0.5
      const x = cx + i * 0.108 + 0.02 * d,
        y = 0.176 + j * 0.099 - 0.51 + 0.019 * d
      windows.push({ point: [x, y, px(sqrt(4.81 ** 2 - x * x - y * y))], d, j, straight, grin })
    }
  }
  lights.push({ side, windows, anchor: [cx, 0.176, px(4.05)] })
}
function recognition(c, planet, t) {
  if (t < 0 || t >= 2960) return
  const smile = ramp(t, 1120, 1260)
  for (const { side, windows, anchor } of lights) {
    const time = t - side * 32
    const present = ramp(time, 0, 480) * (1 - ramp(time, 1800, 2750))
    if (present < 0.001) continue
    c.save()
    c.globalAlpha = present
    const [x, y] = planet.project(anchor)
    halo(c, x, y, 1.34, '#02021dd9')
    c.globalCompositeOperation = 'lighter'
    halo(c, x, y, 1 + smile * 0.18, '#50ffdc63')
    for (const { point, d, j, straight, grin } of windows) {
      const on = ramp(time, 130 + j * 17 + 138 * d, 333 + j * 17 + 138 * d)
      const off = 1 - ramp(time, 1810 + 13 * j + 204 * d, 2500 + 13 * j + 204 * d)
      const level = on * off * mix(Number(straight), Number(grin), smile)
      if (!level) continue
      const [x, y] = planet.project(point)
      c.globalAlpha = level * (0.771 + 0.207 * d)
      c.fillStyle = d > 0.34 ? '#a4ffe9' : '#fcfff5'
      c.fillRect(x - 0.04, y - 0.045, 0.083, 0.045)
      c.fillRect(x - 0.04, y + 0.008, 0.083, 0.032)
      c.globalAlpha = 0.146 * level
      c.fillRect(x - 0.093, y - 0.104, 0.18, 0.21)
    }
    c.restore()
  }
}

// The light stays fixed as the planet turns. Paint it once at a scale
// that keeps the narrowest highlight sharp. Keep the two sides separate
// so the traffic passing behind the world is still occluded.
function illumination(paint) {
  let image
  return (ctx) => {
    if (!image) {
      image = document.createElement('canvas')
      image.width = image.height = 504
      const layer = image.getContext('2d')
      layer.scale(42, 42)
      paint(layer)
    }
    ctx.drawImage(image, 0, 0, 12, 12)
  }
}
const limb = illumination((c) => {
  // A cold limb and a single sun on the opposite side.
  halo(c, 2.4, 2.85, 2.73, '#96edff8b')
  const atmosphere = c.createRadialGradient(6, 6, 3.98, 6, 6, 5.64)
  for (const [p, color] of [
    [0, '#1d3768'],
    [0.32, '#315894'],
    [0.46, '#88cdff91'],
    [0.48, '#acf2ff84'],
    [0.74, '#569dff18'],
    [1, '#365dff00'],
  ])
    atmosphere.addColorStop(p, color)
  c.fillStyle = atmosphere
  c.fillRect(0.31, 0.31, 11.38, 11.38)
})
const sunlight = illumination((c) => {
  // Narrow band of light over the nearest roofs, wide scatter behind.
  c.globalCompositeOperation = 'lighter'
  const light = c.createRadialGradient(6, 6, 4.03, 6, 6, 5.61)
  for (const [f, v] of [
    [0, '#3653ff00'],
    [0.41, '#4882f236'],
    [0.455, '#86ddff50'],
    [0.51, '#9bdeff30'],
    [1, '#477aff00'],
  ])
    light.addColorStop(f, v)
  c.fillStyle = light
  c.fillRect(0.3, 0.3, 11.4, 11.4)
  halo(c, 2.6, 2.02, 1.43, '#ffca9b66')
  halo(c, 2.6, 2.02, 0.37, '#ffeada98')
})

export class Planet {
  constructor() {
    this.routes = curves.map((pts) => pts.map(() => [0, 0]))
    this.answers = capitals.map(() => -10000)
    this.hover = -1
    this.next = 0
    this.x = this.y = 0
    this.t = 0
  }
  update(t, time, pointer, paused) {
    if (this.entered === undefined || this.t < 0.641) this.entered = time
    if (this.t < 0.735) this.welcome = undefined
    if (!paused && t > 0.986 && this.welcome === undefined && this.atlas) this.welcome = time
    this.t = t
    this.time = time
    this.age = time - this.entered
    this.patrol = ramp(t, 0.787, 0.963)
    const a = 1 - ramp(t, 0.844, 0.983)
    const drift = ramp(this.age, 150, 1290) * (1 - a)
    const motionX = pointer ? clamp((pointer[0] - 1) / 10) - 0.5 : 0
    const motionY = pointer ? clamp((pointer[1] - 1) / 10) - 0.5 : 0
    if (!paused) {
      this.x += 0.109 * (motionX - this.x)
      this.y += 0.109 * (motionY - this.y)
    }
    const yaw = 0.129 * a + drift * (0.056 * sin(this.age / 5900) + 0.088 * this.x)
    const pitch = -0.075 * a + drift * (0.021 * sin(this.age / 4700) + 0.061 * this.y)
    const heading = 0.043 * a + drift * 0.014 * sin(this.age / 8100)
    // Orthographic turn about Y, pitch and bank. Every track, roof and
    // traveler uses the same camera as the twelve architectural layers.
    const A = cos(yaw),
      B = sin(yaw),
      C = cos(pitch),
      D = sin(pitch),
      E = cos(heading),
      F = sin(heading)
    const m = (this.matrix = [
      E * A + F * D * B,
      F * A - E * D * B,
      -F * C,
      E * C,
      E * B - F * D * A,
      F * B + E * D * A,
    ])
    const point = (this.project = ([x, y, z], out = []) => {
      out[0] = 6 + x * m[0] + y * m[2] + z * m[4]
      out[1] = 6 + x * m[1] + y * m[3] + z * m[5]
      return out
    })
    this.hubs = capitals.map(([x, y, z]) => point([x, y, px(z)]))
    this.center = point([0, -0.637, 5.321])
    for (let i = 0; i < curves.length; i++) {
      const route = this.routes[i]
      for (let j = 0; j < route.length; j++) point(curves[i][j], route[j])
    }
    this.join = this.routes[0][seam]
    if (paused) return
    const focus =
      pointer && t > 0.977
        ? this.hubs.findIndex(([x, y]) => Math.hypot(x - pointer[0], y - pointer[1]) < 0.95)
        : -1
    if (focus !== this.hover && focus >= 0) this.send(focus)
    this.hover = focus
  }
  // Input starts its own return trip. A second touch can't steal a messenger.
  send(i, deliberate = false) {
    if (deliberate && this.time - this.welcome > 3000) this.welcome = this.time + 195
    if (i === undefined) i = this.hover >= 0 ? this.hover : this.next
    this.next = (i + 1) % 6
    if (this.time - this.answers[i] > 570) this.answers[i] = this.time
  }
  // Position a bridge cell along the same curved road. The unit normal
  // gives the width of the deck on the way out of the street.
  rail(x, z) {
    const road = this.routes[0]
    const k = seam - 4.9 * x
    const [u, v] = at(road, k)
    const [a, b] = at(road, k - 1)
    const norm = Math.max(0.001, Math.hypot(a - u, b - v))
    return [u - (0.166 * z * (b - v)) / norm, v + (0.166 * z * (a - u)) / norm]
  }
  // Every height slice has the same 2D rotation and shear, but a different
  // offset. Factor out the common transform, then rebuild the texture only
  // when a slice has crossed a source pixel. Even on the pullback we need
  // just one filtered viewport draw. The focal plane moves continuously.
  plates(planet) {
    // The compact first view contains a single flattened hemisphere.
    if (planet.width === planet.height) {
      this.atlas = planet
      return planet
    }
    const m = this.matrix
    const det = m[0] * m[3] - m[1] * m[2]
    const dx = (m[4] * m[3] - m[5] * m[2]) / det
    const dy = (m[5] * m[0] - m[4] * m[1]) / det
    const side = planet.width / 4
    // At rest let the common transform carry the drift until one of
    // the outermost layers would shift by about a quarter of a pixel.
    // The highway, visitors and responses still follow every frame.
    if (
      this.atlas === planet &&
      this.t >= 0.98 &&
      Math.max(Math.abs(this.lastX - dx), Math.abs(this.lastY - dy)) * side < 0.82
    )
      return this.tiles.canvas
    this.lastX = dx
    this.lastY = dy
    if (this.atlas !== planet) {
      this.atlas = planet
      const surface = document.createElement('canvas')
      surface.width = surface.height = side
      this.tiles = surface.getContext('2d')
      this.tiles.imageSmoothingEnabled = false
      this.layers = [0.2, 0.145, 0.29, 0.198, 0.21, 0.69, 0.78, 1.04, 1.11, 2.1, 3.32, 4.23].map(
        (margin, i) => {
          const offset = Math.floor((margin * side) / 12)
          return {
            offset,
            sx: (i % 4) * side + offset,
            sy: Math.floor(i / 4) * side + offset,
            w: side - 2 * offset,
            z: ((0.55 * i - 0.75 - 3) * side) / 12,
          }
        },
      )
    }
    const ctx = this.tiles
    let dirty = false
    for (const layer of this.layers) {
      const x = Math.round(dx * layer.z),
        y = Math.round(dy * layer.z)
      if (layer.x !== x || layer.y !== y) dirty = true
      layer.x = x
      layer.y = y
    }
    if (dirty) {
      ctx.clearRect(0, 0, side, side)
      for (const { sx, sy, offset, w, x, y } of this.layers)
        ctx.drawImage(planet, sx, sy, w, w, offset + x, offset + y, w, w)
    }
    return ctx.canvas
  }
  base(c, planet, sheet, detail) {
    const { matrix: m, time, patrol } = this
    halo(c, 6, 6, 7.36, '#399fffbd')
    if (patrol > 0.01) {
      c.save()
      c.globalAlpha *= patrol
      orbit(c, time, sheet, false)
      c.restore()
    }
    limb(c)
    if (!planet) return
    c.save()
    c.transform(m[0], m[1], m[2], m[3], 6 + m[4] * 3, 6 + m[5] * 3)
    c.drawImage(this.plates(planet), -6, -6, 12, 12)
    c.restore()
    // This higher-resolution render of the same geometry is registered
    // to the street camera. Release it before the sphere starts to turn.
    if (detail && this.t < 0.844) {
      c.save()
      c.globalAlpha *= 1 - ramp(this.t, 0.799, 0.844)
      c.drawImage(detail, 0.43, 3.21, 6.4, 4.8)
      c.restore()
    }
    c.save()
    c.globalCompositeOperation = 'lighter'
    sunlight(c)
    c.restore()
    if (this.welcome !== undefined && this.t > 0.958) recognition(c, this, time - this.welcome)
    this.highways(c, sheet)
    const [x, y] = this.center
    halo(c, x, y, 2.12, '#010623ff')
    halo(c, x, y, 1.79, '#010623ff')
  }
  highways(c, sheet) {
    const { time, t, patrol } = this
    const size = 0.136 + 0.061 * (1 - patrol)
    for (const i of [1, 2, 0]) {
      const route = this.routes[i]
      const path = new Path2D()
      path.moveTo(...route[36])
      for (let j = 37; j <= 370; j += 2) path.lineTo(...route[j])
      const color = highways[i]
      c.save()
      c.translate(0.019, 0.046)
      trace(c, path, '#0b092cc7', size + 0.071)
      c.restore()
      trace(c, path, color + '32', size + 0.119)
      trace(c, path, '#0c1027', size + 0.031)
      trace(c, path, color, size + 0.006)
      trace(c, path, '#522b48', size - 0.016)
      trace(c, path, '#8894b5', size - 0.044)
      trace(c, path, '#293660', size - 0.056)
      trace(c, path, '#161b3d', 0.026)
      c.setLineDash([0.063, 0.044])
      trace(c, path, '#fff2dc', 0.008)
      c.setLineDash([])
      // Each track dives beneath a pair of launch gates at the horizon.
      for (const end of [36, 369]) {
        const [x, y] = route[end],
          [u, v] = route[end === 36 ? 42 : 363]
        c.save()
        c.translate(x, y)
        c.rotate(Math.atan2(v - y, u - x))
        c.fillStyle = '#192344'
        c.strokeStyle = color
        c.lineWidth = 0.014
        c.beginPath()
        c.roundRect(-0.106, -size * 0.79, 0.191, size * 1.58, 0.042)
        c.fill()
        c.stroke()
        c.fillStyle = '#0c1128'
        c.fillRect(-0.021, -size * 0.53, 0.111, size * 1.06)
        c.fillStyle = '#dbfaff'
        c.fillRect(-0.067, -size * 0.52, 0.012, size * 1.04)
        halo(c, 0.023, 0.097, 0.083, color + 'b5')
        halo(c, 0.023, -0.097, 0.083, color + 'b5')
        c.restore()
      }
      c.save()
      c.globalAlpha *= ramp(t, 0.716, 0.875)
      for (let n = 0; n < 16; n++) {
        const f = (time / (13500 + 1390 * i) + n * 0.067) % 1
        const k = 36 + (i === 0 ? 1 - f : f) * 333
        const [x, y] = at(route, k)
        const s = 0.055 + 0.044 * sin((k / 400) * pi)
        const strength = ramp(f, 0, 0.1) * (1 - ramp(f, 0.91, 1))
        if (n % 2) agent(c, sheet, (i + n) % 6, x, y - s * 0.45, s, strength)
        else {
          c.save()
          c.globalAlpha *= strength
          trail(c, x, y, 0.029, (i + n) % 3 ? color : '#7adfff')
          c.restore()
        }
      }
      c.restore()
    }
    // One amber road is visibly continuous with the last span.
    const route = this.routes[0]
    const bridge = new Path2D()
    for (let i = seam - 8; i <= seam + 8; i++) bridge.lineTo(...route[i])
    trace(c, bridge, '#74ffca58', size + 0.108)
    trace(c, bridge, '#5cf5c9', size - 0.006)
    trace(c, bridge, '#ccfff4', 0.041)
    if (t >= 0.726 && t < 0.907) {
      // A street cell measures .166 of a world unit along this road.
      // Continue exactly from the last traveler drawn in crossing.js.
      const flight = ramp(t, 0.726, 0.827)
      const n = mix(seam + 4.9 * 3.85, 316, flight),
        p = new Path2D()
      const [x, y] = this.rail((seam - n) / 4.9, 0.045)
      const s = 0.166 * 0.446 * 0.81 * (1 + 0.87 * flight)
      c.save()
      c.globalAlpha *= 1 - ramp(t, 0.869, 0.907)
      if (flight > 0) {
        const length = flight * 19
        for (let i = n - length; i <= n; i += 1) p.lineTo(...at(route, i))
        trace(c, p, '#ffd96678', 0.091)
        trace(c, p, '#fff6b8', 0.033)
        trail(c, x, y, 0.078 * flight, '#fff5b0')
      }
      agent(c, sheet, 4, x, y - s * 1.18, s, 1, {
        x: -0.86 * (1 - flight),
        y: -flight,
        smile: ramp(t, 0.835, 0.855),
      })
      c.restore()
    }
  }
  // Draw a visor in a tangent plane on the roof of a district. The same
  // amber towers that guided the traveler can look back and answer.
  salute(c, i, expression, sight) {
    const [x, y, z] = capitals[i]
    const [a, b, d, e] = this.matrix
    const u = z / Math.hypot(x, z),
      v = (-x * y) / 5.28 / Math.hypot(x, z)
    const w = Math.hypot(x, z) / 5.28
    const [xx, yy] = this.project([x * 1.00665, y * 1.00665, px(z)])
    const item = pieces[i]
    const width = Math.max(...item.cells.map(([x]) => x)) + 1
    c.save()
    c.transform(0.43 * u * a, 0.43 * u * b, 0.43 * (v * a + w * d), 0.43 * (v * b + w * e), xx, yy)
    c.translate(item.eye[0] - width * 0.5, item.eye[1] - 1)
    c.fillStyle = '#141535'
    c.fillRect(-0.563, -0.349, 1.126, 0.698)
    c.fillStyle = c.strokeStyle = i === 1 ? '#ffffa4' : '#caffff'
    c.lineWidth = 0.117
    c.lineCap = c.lineJoin = 'round'
    for (const dir of [-1, 1]) {
      const dx = 0.226 * dir
      if (expression > 0.14) {
        c.beginPath()
        c.moveTo(dx - 0.128, 0.053)
        c.lineTo(dx, -0.128 * expression)
        c.lineTo(dx + 0.128, 0.053)
        c.stroke()
      } else {
        const h = 0.403 * (1 - expression * 3)
        c.fillRect(dx - 0.086, -h / 2 + 0.102 * sight, 0.172, h)
      }
    }
    c.restore()
  }
  front(c, sheet) {
    const { age, time, patrol, t, center } = this
    // The amber wave reaches the nearest neighbor first and branches.
    const source = [center[0], center[1] + 0.3]
    const replyOrder = [1, 0, 2, 4, 5, 3]
    const beat = wrap(age - 1800, 3900) / 3900
    const auto = age < 1800 ? -1 : replyOrder[Math.floor((age - 1800) / 3900) % 6]
    for (const [i, [x, y]] of this.hubs.entries()) {
      const order = [1, 0, 2, 4, 3, 5][i]
      const ready = ramp(t, 0.784 + 0.021 * order, 0.88 + 0.021 * order)
      if (!ready) continue
      const color = stateColor[i],
        click = time - this.answers[i]
      const ping = ramp(click, 0, 96) * (1 - ramp(click, 156, 650))
      const a = i === auto ? ramp(beat, 0.323, 0.407) * (1 - ramp(beat, 0.46, 0.59)) : 0
      const enter = sin(pi * ready)
      const glow = Math.max(enter, a, ping)
      const bend = [
        [-0.36, -0.89],
        [-0.27, -1.23],
        [0.55, -0.84],
        [-0.74, 0.51],
        [0.89, 0.32],
        [0.52, 0.62],
      ][i]
      const u = (source[0] + x) * 0.5 + bend[0],
        v = (source[1] + y) * 0.5 + bend[1]
      function pathAt(f) {
        const d = 1 - f
        return [
          source[0] * d * d + 2 * u * d * f + x * f * f,
          source[1] * d * d + 2 * v * d * f + y * f * f,
        ]
      }
      c.save()
      c.globalAlpha *= ready
      const path = new Path2D()
      path.moveTo(...source)
      path.quadraticCurveTo(u, v, x, y)
      trace(c, path, color + '55', 0.028)
      const f = wrap(time / 5450 + i * 0.467, 1),
        p = pathAt(i % 2 ? f : 1 - f)
      agent(c, sheet, i, p[0], p[1] - 0.042, 0.093, sin(f * pi))
      if (i === auto && beat < 0.87) {
        const k = ramp(beat, 0.054, 0.394) - ramp(beat, 0.47, 0.87)
        trail(c, ...pathAt(k), 0.111, beat > 0.41 ? color : '#63ffd0')
      }
      if (click >= 0 && click < 1350) {
        const k = ramp(click, 0, 1350)
        trail(c, ...pathAt(1 - k), 0.103, color)
      }
      halo(c, x, y, 0.75 + glow * 0.52, color + (glow > 0.2 ? '63' : '23'))
      // Make light spread through a cluster rather than flashing the sphere.
      c.globalCompositeOperation = 'lighter'
      for (const [n, point] of windows[i].entries()) {
        const [wx, wy] = this.project(point)
        const ripple = clamp(glow * 1.72 - n * 0.03)
        const pulse = Math.max(0, sin(age / (1030 + n * 8) + n * 19.4 + i * 11)) ** 13
        const h = 0.22 + 0.78 * Math.max(ripple, pulse)
        c.fillStyle = color
        c.globalAlpha = ready * h
        c.fillRect(wx, wy, 0.044 + 0.039 * ripple, 0.022 + 0.011 * ripple)
        if (ripple > 0.38 && !(n % 3)) halo(c, wx, wy, 0.133, color + '8e')
      }
      c.restore()
    }
    const welcome = ramp(t, 0.739, 0.794) * (1 - ramp(t, 0.888, 0.946))
    if (welcome) {
      c.save()
      c.globalAlpha *= welcome
      const smile = ramp(t, 0.824, 0.846) * (1 - ramp(t, 0.886, 0.926))
      this.salute(c, 1, smile, 1 - smile)
      c.restore()
    }
    if (patrol > 0) {
      c.save()
      c.globalAlpha *= patrol
      orbit(c, time, sheet, true)
      c.restore()
    }
  }
}
