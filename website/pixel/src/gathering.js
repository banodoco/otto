// The island cast can turn right round and look up. A small, chamfered
// mesh gives every cell real sides, so the bow pivots around their feet.
import pieces from './pieces.json'
import { mix, clamp, ramp } from './motion.js'
import { halo, shadow, twinkle, aim } from './actors.js'
import { folio } from './folio.js'
const { cos, sin, PI } = Math
const TAU = 2 * PI
export const meadowSpots = [
  [9.53, 5.634, 0.745],
  [3.016, 4.087, 0.71],
  [8.979, 4.012, 0.653],
  [2.437, 5.744, 0.678],
  [4.579, 6.826, 0.737],
  [7.278, 6.812, 0.72],
]
const rgb = pieces.map((p) =>
  p.color
    .slice(1)
    .match(/../g)
    .map((h) => parseInt(h, 16)),
)
const centers = pieces.map((p) => {
  const w = Math.max(...p.cells.map((a) => a[0])) + 1
  return { cells: p.cells.map(([x, y]) => [x + 0.5 - w / 2, y - 0.5]), eye: [p.eye[0] - w / 2, p.eye[1] - 1] }
})
const faces = []
const dims = [0.499, 0.499, 0.449]
const directions = [-1, 1]
const axes = [0, 1, 2]
const ring = [
  [-1, -1],
  [1, -1],
  [1, 1],
  [-1, 1],
]
const bevel = 0.065
for (const i of axes)
  for (const d of directions) {
    const j = (i + 1) % 3,
      k = (i + 2) % 3
    const axis = (u, v, w) => {
      const a = []
      a[i] = u
      a[j] = v
      a[k] = w
      return a
    }
    faces.push([
      axis(d, 0, 0),
      ring.map(([m, n]) => axis(d * dims[i], m * (dims[j] - bevel), n * (dims[k] - bevel))),
    ])
    for (const s of directions) {
      faces.push([
        axis(0.707 * d, 0.707 * s, 0),
        ring.map(([m, n]) =>
          axis(
            d * (dims[i] - (m > 0 ? bevel : 0)),
            s * (dims[j] - (m < 0 ? bevel : 0)),
            n * (dims[k] - bevel),
          ),
        ),
      ])
      if (i === 0)
        for (const h of directions) {
          faces.push([
            [d * 0.577, s * 0.577, h * 0.577],
            axes.map((t) => [d, s, h].map((sign, a) => sign * (dims[a] - (t === a ? 0 : bevel)))),
          ])
        }
    }
  }

function inhabitant(c, i, pose) {
  const { x, y, size, yaw, pitch, illumination, face, lean, tilt } = pose
  const A = cos(yaw),
    B = sin(yaw),
    C = cos(pitch),
    D = sin(pitch)
  const proj = (x, y, z = 0) => [
    A * x + B * z,
    -D * B * x + C * y + D * A * z,
    -B * C * x - D * y + C * A * z,
  ]
  const model = centers[i]
  c.save()
  c.translate(x, y + size)
  c.rotate(lean)
  c.scale(size * (1 + tilt * 0.039), size * (1 - tilt * 0.079))
  c.translate(0, -C)
  const lit = []
  for (const [normal, verts] of faces) {
    const [nx, ny, nz] = proj(...normal)
    if (nz < 0.002) continue
    const l = nx * Math.sign(6 - x)
    const top = Math.max(0, -ny)
    const key = Math.max(0, 0.32 * nz - 0.635 * ny - 0.406 * nx)
    const rim = Math.max(0, 0.75 * l - 0.583 * ny + 0.19 * nz)
    const sun = illumination * rim
    const brightness = 0.724 + 0.341 * key + 0.119 * top + 0.081 * nz
    const channels = rgb[i].map((color, j) => {
      const light = color * brightness + [24, 26, 38][j] * (1 - key) * 0.52
      return Math.max(
        0,
        Math.min(
          255,
          Math.round(mix(light, 253, Math.min(0.3, 0.243 * top + 0.057 * key)) + sun * [81, 54, 13][j]),
        ),
      )
    })
    lit.push(['rgb(' + channels + ')', verts.map((v) => proj(...v))])
  }
  const cells = model.cells.map((v) => proj(...v)).sort((a, b) => a[2] - b[2])
  c.lineWidth = 0.014
  c.lineJoin = 'round'
  for (const [u, v] of cells)
    for (const [color, pts] of lit) {
      c.fillStyle = c.strokeStyle = color
      c.beginPath()
      for (const [a, b] of pts) c.lineTo(u + a, v + b)
      c.closePath()
      c.stroke()
      c.fill()
    }
  // Eyes move within the piece's face, including during the forward bow.
  const [u, v] = proj(...model.eye, 0.459)
  c.transform(A, -B * D, 0, C, u, v)
  c.translate(0.118 * face.x, 0.119 * face.y)
  c.fillStyle = c.strokeStyle = '#191431'
  for (const xx of [-0.213, 0.213]) {
    if (face.smile > 0.06) {
      c.lineCap = 'round'
      c.lineWidth = 0.121
      c.beginPath()
      c.moveTo(xx - 0.093, 0.025)
      c.lineTo(xx, -0.064 * face.smile)
      c.lineTo(xx + 0.093, 0.025)
      c.stroke()
    } else {
      const h = 0.403 * (1 - 0.86 * face.blink)
      c.fillRect(xx - 0.103, -h / 2, 0.206, h)
    }
  }
  c.restore()
}

const order = [2, 1, 0, 3, 5, 4]
const cycle = 6680
const timing = [332, 236, 303, 399, 3042, 487]
function pose(i, age, time, look, turn = 1) {
  const [x0, y0, size] = meadowSpots[i]
  const side = Math.sign(6 - x0)
  const t = age % cycle
  const dt = (t + cycle - timing[i]) % cycle
  const nod = ramp(dt, 410, 919) * (1 - ramp(dt, 999, 1450))
  const joy = Math.sin(PI * ramp(dt, 1381, 2021))
  // Everyone hears the first call except Rose, who was watching
  // the waterfall. Turn to the others first, then to the document.
  const alert = i === 4 ? ramp(t, 1610, 2300) * (1 - ramp(t, 5720, 6510)) : 1
  const late = i === 4 ? 1 - ramp(t, 2070, 2720) * (1 - ramp(t, 5720, 6420)) : 0
  const step = Math.abs(sin(late * PI * 2))
  const lift = 0.131 * step + 0.182 * joy + 0.222 * sin(late * PI)
  const x = x0 - 0.683 * late * turn
  const y = y0 + 0.185 * late - lift
  const attend = turn * (0.13 + 0.87 * alert)
  const close = look ? 1 - ramp(Math.hypot(x - look[0], y - look[1]), 0.32, 1.31) : 0
  const swing = side * (0.064 * sin(time * 0.002 + i) + 0.12 * joy)
  const yaw =
    mix(0.419 * side, side * [0.692, 0.63, 0.694, 0.733, 0.959, 0.942][i] + swing, attend) *
      (1 - 0.765 * close) -
    (1 - alert) * turn * 1.468
  const pitch =
    mix(0.349, 0.251 - 0.453 * attend + 0.798 * nod + 0.036 * sin(time * 0.003 + i), turn) + 0.174 * close
  const answer = ramp(t, 3620, 4050) * (1 - ramp(t, 4690, 5260))
  const toward =
    i === 4 ? [mix(2.77, 6, alert), mix(8.69, 2.38, alert)] : [6 - 1.42 * answer, 2.38 + 4.44 * answer]
  const gaze = aim(x, y, ...(look && close > 0.24 ? look : toward), 1.16)
  const blink = Math.max(ramp(nod, 0.583, 0.82), sin(PI * ramp((time + 1270 * i) % 4910, 0, 134)))
  return {
    x,
    y,
    size,
    lean: side * (0.385 * nod - 0.091 * joy + 0.036 * step - 0.127) * turn,
    tilt: nod,
    illumination: turn * (0.322 + 0.733 * nod + 0.48 * joy),
    yaw,
    pitch,
    face: { ...gaze, blink, smile: joy },
  }
}

// The hinges and the gathering share the same 3D bodies. Steer them
// toward the page during the descent instead of dissolving between two
// silhouettes at different angles and positions after landing.
export function landing(c, i, time, age, x, y, size, yaw, pitch, f) {
  const aim = pose(i, age, time, null)
  const [u, v] = meadowSpots[i]
  const t = ramp(f, 0.66, 1)
  inhabitant(c, i, {
    x: x + (aim.x - u) * t,
    y: y + (aim.y - v) * t,
    size,
    yaw: mix(yaw, aim.yaw, t),
    pitch: mix(pitch, aim.pitch, t),
    lean: t * aim.lean,
    tilt: t * aim.tilt,
    illumination: t * aim.illumination,
    face: aim.face,
  })
}

// Sunlight is cast in short facets, behind the page and the cast.
function rays(c, x, y, time, strength) {
  if (strength < 0.001) return
  c.save()
  c.globalAlpha *= clamp(strength)
  c.translate(x, y)
  halo(c, 0, 0, 3.851, '#ffa947b8')
  halo(c, 0, 0, 2.864, '#fffaaeaf')
  c.rotate(0.044 * sin(time * 0.0011))
  for (let i = 0; i < 17; i++) {
    c.rotate(TAU / 17)
    const r = 2.74 + 0.59 * sin(i * 1.97 + time * 0.00103) + 0.394 * sin(i * 13.7)
    const w = i % 2 ? 0.164 : 0.399
    const g = c.createLinearGradient(0, 0.57, 0, r)
    g.addColorStop(0, '#ffb93cee')
    g.addColorStop(0.51, '#fffab978')
    g.addColorStop(1, '#fffdab00')
    c.fillStyle = g
    c.beginPath()
    c.moveTo(0, 0.09)
    c.lineTo(w, r)
    c.lineTo(-w, r)
    c.fill()
  }
  for (let i = 0; i < 18; i++) {
    const u = (time / 2900 + i * 0.437) % 1
    const a = TAU * (0.357 * i + 0.024 * u)
    const r = 1.69 + 1.116 * u + 0.36 * cos(i * 2)
    const d = 0.016 + 0.036 * sin(PI * u)
    const dx = r * cos(a),
      dy = r * sin(a) - u * 0.42
    c.fillStyle = '#fff6c2'
    if (i % 3 === 0) twinkle(c, dx, dy, d, '#fff4c4')
    else c.fillRect(dx - d, dy - d, d * 2, d * 2)
  }
  c.restore()
}

function lightwell(c, x, y, t, time, level) {
  c.save()
  c.globalAlpha *= level
  const v = 5.54
  const pulse = ramp(t, 165, 1710)
  if (pulse > 0 && pulse < 1) {
    const w = 4.2 * pulse
    c.save()
    c.globalAlpha *= sin(pulse * PI) * 0.833
    for (const [size, col] of [
      [0.13, '#fff48d77'],
      [0.043, '#fff5b2'],
    ]) {
      c.strokeStyle = col
      c.lineWidth = size
      c.beginPath()
      c.ellipse(6, 5.93, w, w * 0.449, 0, 0, TAU)
      c.stroke()
    }
    c.restore()
  }
  c.save()
  c.translate(6, v)
  c.scale(1, 0.423)

  halo(c, 0, 0, 1.278, '#fff484ac')
  c.fillStyle = '#fffee8'
  c.beginPath()
  c.ellipse(0, -0.061, 0.61, 0.703, 0, 0, TAU)
  c.fill()
  c.restore()
  const g = c.createLinearGradient(0, y, 0, v)
  g.addColorStop(0, '#fff9ac00')
  g.addColorStop(0.75, '#fffcd894')
  g.addColorStop(1, '#fff6bcec')
  c.fillStyle = g
  c.beginPath()
  c.moveTo(5.52, v - 0.148)
  c.lineTo(x - 1.583, y)
  c.lineTo(x + 1.583, y)
  c.lineTo(6.48, v - 0.148)
  c.fill()
  halo(c, 6, v - 0.28, 1.331, '#ffce4b99')
  for (let k = 0; k < 11; k++) {
    const u = (time * 0.00069 + 0.398 * k) % 1
    const a = 3.831 * k
    const d = (0.37 + u * 0.881) * cos(a)
    c.fillStyle = '#fffee6b8'
    c.fillRect(6 + d, v - 0.223 - u * 2.35, 0.017 + (k % 3) * 0.008, 0.12 + 0.179 * u)
  }
  c.restore()
}
export function gathering(c, time, age, look = null, enter = 1, exit = 0, actors = 1) {
  const f = ramp(enter, 0.785, 0.99)
  const grasp = 1 - ramp(exit, 0.021, 0.411)
  const elevation = 1 - ramp(exit, 0.12, 0.43)
  const free = f * grasp
  const t = age % cycle
  const call = ramp(t, 279, 507) * (1 - ramp(t, 5180, 6480))
  const pulse = sin(PI * ramp(t, 295, 1402)) + 0.621 * sin(PI * ramp(t, 2808, 3848))
  const y = 2.318 + 0.086 * sin(time * 0.002) - 0.071 * pulse
  const x = 5.96
  if (f > 0) {
    const focus = look ? 1 - ramp(Math.hypot(look[0] - x, look[1] - y), 0.419, 2.423) : 0
    const w = 3.032 + 0.046 * pulse + 0.069 * focus
    lightwell(c, x, y, t - 200, time, f * elevation * (0.518 + 0.482 * call))
    rays(c, x, y, time, free * (0.203 + 0.699 * call + 0.23 * pulse))
    const yaw = 0.209 + 0.088 * sin(time * 0.00139) + (look ? 0.117 * clamp((look[0] - x) * 0.583 + 0.5) : 0)
    const unfold = ramp(enter, 0.814, 0.976)
    const mark = 1 - ramp(exit, 0.344, 0.461)
    const width = w * unfold * mark
    if (width > 0) {
      c.save()
      c.globalAlpha *= mark
      const plan = Math.max(ramp(age, 90, 865), ramp(exit, 0.009, 0.166))
      folio(
        c,
        x,
        y + 1.43 * (1 - unfold),
        width,
        yaw + 1.075 * (1 - unfold),
        'vision',
        0.021 + 0.025 * sin(time * 0.0014),
        -0.094,
        0,
        plan,
      )
      c.restore()
    }
    if (t < 930) {
      const start = ramp(t, 0, 371)
      const glow = sin(PI * ramp(t, 0, 901)) * free
      const u = 6.54 + 1.314 * (1 - start),
        v = y - 0.481 - 1.503 * (1 - start)
      halo(c, u, v, 0.862 * glow, '#ffb93ea2')
      twinkle(c, u, v, 0.136 * glow, '#ffffff')
    }
  }
  if (actors > 0) {
    c.save()
    c.globalAlpha *= actors
    for (const i of order) {
      const o = pose(i, age, time, look, 1 - ramp(exit, 0.081, 0.49))
      shadow(c, o.x, meadowSpots[i][1] + o.size + 0.071, o.size)
      inhabitant(c, i, o)
      if (i === 4) {
        // A single mote from the shared branch acknowledges the last
        // reader. The same gold corner reappears on her review request.
        const receive = ramp(t, 3050, 3720)
        const bright = ramp(t, 2730, 3070) * (1 - ramp(t, 3740, 4050)) * free
        if (bright > 0.002) {
          const a = mix(6.54, o.x, receive) + 0.858 * sin(receive * PI)
          const b = mix(y - 0.479, o.y - 0.837, receive)
          halo(c, a, b, 0.764 * bright, '#ffad3ee1')
          twinkle(c, a, b, 0.11 * bright, '#fffed9')
        }
        if (t > 3700 && t < 4530) {
          const spread = ramp(t, 3700, 4530)
          for (let j = 0; j < 5; j++) {
            const angle = j * 0.716 - 3.02
            twinkle(
              c,
              o.x + cos(angle) * spread * 1.13,
              o.y - 0.617 + sin(angle) * spread,
              0.062 * sin(PI * spread) * free,
              '#fffccd',
            )
          }
        }
      }
    }
    c.restore()
  }
}
