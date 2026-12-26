// The bridge is built in world space. A cell of the opening puzzle now
// measures one whole span. The camera tracks the delivery across the joint.
import { clamp, mix, ramp } from './motion.js'
import { folio } from './folio.js'
const { cos, sin, PI, abs } = Math

function gradient(c, a, b, colors) {
  const g = c.createLinearGradient(a[0], a[1], b[0], b[1])
  for (let i = 0; i < colors.length; i++) g.addColorStop(i / (colors.length - 1), colors[i])
  return g
}
function fill(c, points, color) {
  c.fillStyle = color
  c.beginPath()
  c.moveTo(...points[0])
  for (let i = 1; i < points.length; i++) c.lineTo(...points[i])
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
function light(c, [x, y], size, color) {
  if (size <= 0.01) return
  const g = c.createRadialGradient(x, y, 0, x, y, size)
  g.addColorStop(0, color)
  g.addColorStop(0.21, color.slice(0, 7) + '73')
  g.addColorStop(1, color.slice(0, 7) + '00')
  c.fillStyle = g
  c.fillRect(x - size, y - size, size * 2, size * 2)
}
function lens(w, h, t, rail) {
  const advance = ramp(t, 0.235, 0.65)
  const departure = ramp(t, 0.56, 0.759)
  const over = rail ? ramp(t, 0.617, 0.718) : 0
  const enter = 1 - ramp(t, 0.12, 0.32)
  const horizon =
    h * (0.579 + 0.12 * enter - 0.102 * departure) + Math.min(h, w) * 0.016 * sin(PI * ramp(t, 0.444, 0.502))
  const size = Math.min(w * 0.168, h * 0.142) * (1 - 0.52 * enter - 0.68 * departure)
  const tilt = 0.197 + 0.35 * enter + 0.91 * departure - 0.094 * sin(PI * ramp(t, 0.44, 0.667))
  const yaw = 0.68 * enter + 0.15 - 0.34 * advance + 0.418 * departure
  const ax = cos(yaw),
    az = sin(yaw),
    ay = cos(tilt),
    by = sin(tilt)
  const track = mix(0.24, -0.56, advance) + enter * 0.92 - 0.87 * departure
  const focal = 14 / Math.min(1, (size / h) * 7.9)
  function project(x, y, z) {
    const original = x
    x -= track
    const depth = x * az + z * ax
    const k = (size * focal) / Math.max(0.15 * focal, focal - depth * ay - y * by)
    const u = w / 2 + (x * ax - z * az) * k,
      v = horizon + (depth * by - y * ay) * k
    if (!over) return [u, v]
    const [a, b] = rail(original, z)
    return [mix(u, a, over), mix(v, b - 0.085 * y * size, over)]
  }
  return {
    project,
    size,
    advance,
    departure,
    enter,
    track,
    over,
    eyeX: track + focal * az * ay,
    eyeY: focal * by,
  }
}

// A skin of lit windows for the sky piers. Build it once and let the
// moving camera project each tower at a different distance.
const facades = []
const tones = ['#7dfcd4', '#ffa763', '#9a84ff', '#51c2ff', '#ff7a91']
function facade(i) {
  const hue = tones[i]
  let seed = 873 + i * 23569
  const rand = () => (seed = Math.imul(seed, 48271) >>> 0) / 4294967296

  const canvas = document.createElement('canvas')
  canvas.width = 240
  canvas.height = 960
  const c = canvas.getContext('2d')
  const glow = (x, y, w, h, tint, blur = 5) => {
    c.shadowColor = tint
    c.shadowBlur = blur
    c.fillStyle = tint
    c.fillRect(x, y, w, h)
    c.shadowBlur = 0
  }
  const body = (x, y, w, h) => {
    c.fillStyle = gradient(
      c,
      [x, 0],
      [x + w, 0],
      ['#86618f', '#49426e', '#30234f', '#172049', '#1a1b3c', '#292246'],
    )
    c.fillRect(x, y, w, h)
    c.fillStyle = '#070f29b0'
    c.fillRect(x + w * 0.68, y, w * 0.32, h)
    for (let j = 0; j < w * 0.93; j += 9) {
      c.fillStyle = j % 3 ? '#1b1638' : '#0b1336'
      c.fillRect(x + j + 3, y + 4, 3, h - 6)
    }
    for (let k = 0; k < h / 12 - 1; k++) {
      for (let j = 0; j < w / 9 - 1; j++) {
        if (rand() > 0.36) continue
        const color =
          rand() < 0.44 ? hue : ['#fed6ac', '#f69672', '#ffc778', '#87b9f1'][Math.floor(rand() * 4)]
        c.globalAlpha = rand() * 0.63 + 0.27
        c.fillStyle = color
        c.fillRect(x + j * 9 + 4, y + k * 12 + 6, 3 + rand() * 2, 4)
      }
    }
    c.globalAlpha = 1
    for (let j = 0; j < h - 10; j += 49) {
      c.fillStyle = '#060b2980'
      c.fillRect(x, y + j, w, 4)
      if (rand() < 0.6) glow(x, y + j + 2, w, 1, hue)
    }
    glow(x + 4, y, 2, h, hue, 11)
    glow(x + w * 0.68, y, 2, h, hue, 8)
    for (let j = 0; j < 3; j++) glow(x - 2, y + j * 6, w + 4, j === 0 ? 4 : 1, j === 0 ? '#ffe9c9' : hue, 11)
  }
  glow(110, 24, 2, 195, '#ffb890')
  glow(107, 19, 7, 9, '#ff878c', 18)
  body(68, 77, 85, 200)
  if (i % 2) body(40, 128, 165, 200)
  body(28, 186, 182, 780)
  body(10, 398 + i * 34, 228, 500)
  c.globalCompositeOperation = 'destination-in'
  c.fillStyle = gradient(c, [0, 0], [0, 960], ['#fff', '#fff', '#fff', '#ffffff98', '#ffffff00'])
  c.fillRect(0, 0, 240, 960)
  return canvas
}
export function prepareCity() {
  // Decode and prepare the environment before bringing it on stage.
  const next = () => {
    if (facades.length === tones.length) return
    facades.push(facade(facades.length))
    if (window.requestIdleCallback) requestIdleCallback(next, { timeout: 350 })
    else setTimeout(next, 38)
  }
  next()
}
function district(c, w, h, cam, t, time) {
  if (!facades.length) prepareCity()
  const { advance, departure } = cam
  c.save()
  const base = h * (0.51 + 0.7 * departure)
  const power = ramp(t, 0.49, 0.59)
  for (const side of [-1, 1]) {
    for (let i = 0; i < 5; i++) {
      const factor = Math.min(1, w / h)
      const width = (0.047 + 0.017 * i) * h * Math.sqrt(factor)
      const x =
        w *
        (0.5 +
          side * (0.307 + 0.05 * i + 0.02 * sin(i * 125 + side)) -
          (0.098 * (advance - 0.5) * (i + 1)) / 6)
      const y = base - (0.17 + i * 0.056 + 0.071 * sin(i * 42 + side)) * Math.sqrt(factor) * h
      c.globalAlpha = (0.42 + 0.139 * i) * (1 - 0.9 * departure)
      c.drawImage(
        facades[(i + (side + 1)) % facades.length],
        x - width / 2,
        y,
        width,
        Math.max(h * 0.602, width * 5.5),
      )
      if (power)
        light(
          c,
          [x, y + width * 0.11],
          width * 0.38,
          '#ffecbb' +
            Math.floor(power * 250)
              .toString(16)
              .padStart(2, '0'),
        )
    }
  }
  c.restore()
  // Two further roads recede through the canyon. Different speeds on the
  // near and far lanes keep the two scales separate at a standstill.
  for (let j = 0; j < 2; j++) {
    c.save()
    c.globalAlpha = 0.19 + 0.26 * power
    const at = (f) => [
      f * w,
      base + (0.208 + j * 0.164 + 0.083 * sin(f * PI * 1.5 + advance * 0.63 + j * 3)) * h,
    ]
    const path = new Path2D()
    for (let i = 0; i <= 64; i++) path.lineTo(...at(i / 64))
    for (const [color, d] of [
      ['#152052', 0.02],
      ['#676391', 0.011],
      [j ? '#ffcd81' : '#b7fdff', 0.004],
    ]) {
      c.strokeStyle = color
      c.lineWidth = h * d
      c.stroke(path)
    }
    c.globalAlpha = 0.43 + 0.53 * power
    for (let i = 0; i < 22; i++) {
      const phase = i * 0.419 + ((j ? -1 : 1) * time) / 27000 - advance * 0.081
      const f = phase - Math.floor(phase)
      const [x, y] = at(f)
      line(c, [x, y - 2], [x + w * 0.008, y - 2], h * 0.004, i % 3 ? '#ecf6ff' : '#ffdba2')
    }
    c.restore()
  }
}

function span(c, cam, t, up) {
  const { project: P, size, eyeX, eyeY } = cam
  const fall = clamp((t - 0.302) / 0.142)
  const bounce = sin(PI * ramp(t, 0.444, 0.472)) * 0.07
  const height = (2.65 + 0.65 * clamp(c.canvas.height / c.canvas.width - 1)) * (1 - fall * fall) + bounce
  const power = ramp(t, 0.444, 0.545)
  const active = power > 0.1
  const decks = ['#543c63', '#161632', '#283366', '#191939', '#292146', '#191833']
  const jade = ['#b4ffe1', '#5ce1c3', '#34b2af', '#168697', '#0f677d']
  const indigo = ['#455c8a', '#202947', '#293154', '#101332']
  const front = (x, y, z, dx, dy, color, k = 0) => {
    const pts = k
      ? [
          [x + k, y],
          [x + dx - k, y],
          [x + dx, y - k],
          [x + dx, y - dy + k],
          [x + dx - k, y - dy],
          [x + k, y - dy],
          [x, y - dy + k],
          [x, y - k],
        ]
      : [
          [x, y],
          [x + dx, y],
          [x + dx, y - dy],
          [x, y - dy],
        ]
    fill(
      c,
      pts.map(([a, b]) => P(a, b, z)),
      Array.isArray(color) ? gradient(c, P(x, y, z), P(x + dx * 0.17, y - dy, z), color) : color,
    )
  }
  const beam = (a, b, width, color) => line(c, P(...a), P(...b), Math.max(size * width, 0.5), color)
  const lamp = (x, y, z, d, tint) => {
    c.save()
    c.globalCompositeOperation = 'lighter'
    light(c, P(x, y, z), size * d, tint)
    c.restore()
  }
  function block(x, y, z, w, h, d, mint = false, sideVisible = true) {
    const l = x - w / 2,
      r = x + w / 2,
      f = z + d / 2,
      b = z - d / 2
    const side = eyeX < x ? l : r
    const top = eyeY > y ? y : y - h
    if (sideVisible && (eyeX < l || eyeX > r)) {
      fill(
        c,
        [P(side, y, b), P(side, y, f), P(side, y - h, f), P(side, y - h, b)],
        gradient(
          c,
          P(side, y, f),
          P(side, y - h, b),
          mint ? ['#37dbc0', '#1b7295', '#113476'] : ['#7c5582', '#342e5a', '#10122e'],
        ),
      )
      for (let j = 1; j < 5; j++)
        beam([side, y - h * 0.09, b + (j * d) / 5], [side, y - h * 0.93, b + (j * d) / 5], 0.018, '#0e13397d')
      beam([side, y - h * 0.09, b], [side, y - h * 0.09, f], 0.034, mint ? '#9cfbe1' : '#a097d8')
      beam([side, y - h * 0.89, b], [side, y - h * 0.89, f], 0.015, mint ? '#69fdf0' : '#ed8561')
    }
    if (eyeY > y || eyeY < y - h)
      fill(
        c,
        [P(l, top, b), P(r, top, b), P(r, top, f), P(l, top, f)],
        gradient(
          c,
          P(x, top, b),
          P(x, top, f),
          mint ? ['#b8ffdc', '#5fceb9', '#7affdb'] : ['#f5aa9a', '#7f6a96', '#524d75'],
        ),
      )
    front(l, y, f, w, h, mint ? jade : decks, 0.03)
    return f
  }
  function cell(x, y, mint, face) {
    const mouth = !mint && ((abs(x) === 2 && y === 0) || (abs(x) === 1 && y === -1))
    const z = block(x, y, 0, 0.998, 0.998, 1.35, mint, mouth || (mint && (abs(x) === 1 || y < height)))
    const left = x - 0.5
    front(left + 0.014, y - 0.02, z, 0.972, 0.959, mint ? '#10737d' : '#060d29', 0.044)
    front(left + 0.042, y - 0.045, z, 0.916, 0.9, mint ? jade : indigo, 0.044)
    front(
      left + 0.074,
      y - 0.19,
      z,
      0.852,
      0.666,
      mint ? ['#299b96', '#41c8b3', '#21879c'] : ['#141c3b', '#362b56', '#1c193e'],
      0.032,
    )
    // Inset the lamps behind the display. They wake outwards from the join.
    const awake = ramp(t, 0.44 + abs(x) * 0.016, 0.512 + abs(x) * 0.016)
    if (face) {
      front(left + 0.11, y - 0.163, z, 0.78, 0.62, ['#e7ffe6', '#55ffd3', '#074b63', '#89ffcf'], 0.087)
      front(left + 0.13, y - 0.19, z, 0.74, 0.57, ['#184d59', '#051931', '#0a263f'], 0.064)
      const blink = sin(PI * ramp(t, 0.424, 0.469))
      // Mint notices the glances in time to correct the turn.
      const notice = ramp(t, 0.283, 0.312) * (1 - ramp(t, 0.336, 0.383))
      const gaze = 0.063 - 0.128 * notice - 0.133 * ramp(t, 0.474, 0.588)
      const smile = (1 - ramp(t, 0.596, 0.63)) * ramp(t, 0.528, 0.546)
      for (const dir of [-1, 1]) {
        const u = x + 0.134 * dir + gaze,
          v = y - 0.408 - 0.039 * (1 - power)
        const h = 0.242 - 0.185 * blink
        lamp(u, v, z, 0.179, '#2efcbb46')
        if (smile > 0.17) {
          const a = [u - 0.072, v - 0.015, z],
            b = [u, v + 0.061 * smile, z],
            d = [u + 0.072, v - 0.015, z]
          beam(a, b, 0.054, '#eefffc')
          beam(b, d, 0.054, '#eefffc')
        } else front(u - 0.05, v + h / 2, z, 0.1, h, '#eafff8', 0.012)
      }
    } else {
      for (let j = 0; j < 4; j++) {
        const a = left + 0.13 + j * 0.2
        front(a, y - 0.27, z, 0.115, 0.39, mint ? '#196f7f' : '#0a1030', 0.016)
        for (let k = 0; k < 4; k++) {
          front(
            a + 0.015,
            y - 0.29 - 0.092 * k,
            z,
            0.085,
            0.043,
            mint
              ? k + (j % 2) === 1
                ? '#afffe6'
                : '#2897a4'
              : (k + j + Math.floor(x * 27) + 20) % 3
                ? awake > 0.55 && k % 2
                  ? '#6fd9da'
                  : '#34365c'
                : '#eea077',
          )
        }
      }
    }
    for (const dir of [-1, 1]) {
      const x0 = x + dir * 0.432
      beam([x0, y - 0.12, z], [x0, y - 0.84, z], 0.013, mint ? '#b8fdec' : '#75619b')
      front(x0 - 0.025, y - 0.233, z, 0.05, 0.102, mint ? '#aafcf1' : '#fea575')
    }
    const hue = mint ? '#86ffe9' : '#5ac7fb'
    beam([left + 0.11, y - 0.88, z], [left + 0.89, y - 0.88, z], 0.02, hue)
    for (let j = 0; j < 5; j++) front(x - 0.12 + j * 0.056, y - 0.91, z, 0.026, 0.025, '#020a31')
  }
  // The viaduct descends into the same depth haze as the lower
  // streets. Keep the deck sharp when we can see the roofs beneath it.
  if (up < 1) {
    for (const d of [-1, 1]) {
      for (let n = 1; n < 4; n++) {
        const x = d * n * 3
        block(x, -0.97, 0, 0.77, 11, 1.14)
        front(x - 0.265, -1, 0.572, 0.53, 10, indigo)
        for (const i of [-1, 1]) beam([x + i * 0.299, -1, 0.58], [x + i * 0.299, -11, 0.58], 0.037, '#60dfff')
        for (let j = 0; j < 4; j++) {
          const y = -1.24 - j * 1.11
          front(x - 0.32, y, 0.578, 0.64, 0.082, '#080d2c')
          front(x - 0.21, y - 0.03, 0.58, 0.42, 0.023, '#4e8dbe')
        }
        block(x, -0.94, 0, 1.08, 0.22, 1.19)
        front(x - 0.54, -1.093, 0.611, 1.08, 0.02, '#ffa754')
      }
    }
    if (up > 0) {
      const { width: w, height: h } = c.canvas
      const top = Math.floor(h * (1 - 1.53 * up))
      const bottom = Math.ceil(h * (1 - 1.064 * up))
      c.save()
      c.globalCompositeOperation = 'destination-out'
      c.fillStyle = gradient(c, [0, top], [0, bottom], ['#ffffff00', '#ffffff67', '#fff'])
      c.fillRect(0, top, w, h - top)
      c.restore()
    }
  }
  // Take smaller steps where the straight avenue bends to follow the
  // highway on the planet. Never draw a chord through the curve.
  for (const d of [-1, 1]) {
    const end = 39 - (d < 0 ? 18 : 10) * cam.over
    const step = cam.over ? 1.5 : 39
    for (let n = 6.5; n < end; n += step) {
      const last = n * d
      const next = Math.min(end, n + step) * d
      fill(c, [P(last, 0, -0.675), P(next, 0, -0.675), P(next, 0, 0.675), P(last, 0, 0.675)], '#74698e')
      fill(c, [P(last, 0, 0.675), P(next, 0, 0.675), P(next, -1, 0.675), P(last, -1, 0.675)], '#192646')
      beam([last, -0.89, 0.68], [next, -0.89, 0.68], 0.031, '#81cefb')
    }
  }
  for (const d of [-1, 1]) {
    for (let n = 2; n >= 1; n--) cell(n * d, -1, false)
    for (let n = 6; n >= 2; n--) cell(n * d, 0, false)
  }
  c.save()
  c.globalAlpha *= 1 - ramp(t, 0.654, 0.71)
  for (const d of [-1, 1]) {
    const end = 39 * d
    beam([1.51 * d, 0.02, -0.64], [end, 0.02, -0.64], 0.045, '#ffebc1')
    for (let i = 0; i < 4; i++)
      beam(
        [1.51 * d, 0.01, -0.44 + 0.29 * i],
        [end, 0.01, -0.44 + 0.29 * i],
        0.018,
        i % 2 ? '#ffcb94' : '#271d48',
      )
    for (let i = 1; i < 7; i++) {
      const x = d * (1.22 + i * 0.79)
      block(x, 0.35, -0.544, 0.073, 0.35, 0.085)
      const color = power > 0.45 ? '#ffe19f' : '#ff9677'
      beam([x, 0.32, -0.54], [x, 0.44, -0.54], 0.053, color)
      lamp(x, 0.41, -0.54, 0.18, color + 'b0')
    }
  }
  c.restore()
  lamp(0, height - 1, 0, 2.25, '#30febe66')
  c.save()
  if (t < 0.39) {
    const pivot = P(0, height - 0.92, 0)
    c.translate(...pivot)
    c.rotate(0.067 * sin(PI * ramp(t, 0.265, 0.359)))
    c.translate(-pivot[0], -pivot[1])
  }
  cell(0, height - 1, true, false)
  for (const x of [-1, 1, 0]) cell(x, height, true, x === 0)
  for (const z of [0.48, -0.48]) beam([-1.49, height + 0.005, z], [1.49, height + 0.005, z], 0.032, '#fff6bb')
  const road = (a, b, y, z, on) => {
    if (a === b) return
    beam([a, y, z], [b, y, z], 0.104, '#0c112d')
    beam([a, y, z], [b, y, z], 0.047, on ? '#ff973c' : '#725a79')
    if (on) {
      beam([a, y, z], [b, y, z], 0.16, '#ffab412e')
      beam([a, y, z], [b, y, z], 0.021, '#fffad4')
    }
  }
  road(-1.5, 1.5, height - 0.116, 0.681, false)
  c.restore()
  for (const d of [-1, 1]) road(1.505 * d, (16 - 10 * cam.over) * d, -0.116, 0.681, d > 0 || active)
  if (power) {
    const end = mix(1.5, 8, power)
    road(-1.51, 1.51, -0.116, 0.681, true)
    for (const dir of [-1, 1]) {
      const px = dir * end
      const x = dir * (end - 1.6)
      beam([x, -0.116, 0.685], [px, -0.116, 0.685], 0.094, '#72ffcc85')
      beam([x, -0.116, 0.685], [px, -0.116, 0.685], 0.039, '#edffff')
      lamp(px, -0.116, 0.686, 0.65, '#71ffd994')
    }
  }
  // Match the markings of the overhead road as the view rotates.
  if (cam.over > 0) {
    c.save()
    c.globalAlpha *= ramp(cam.over, 0.21, 0.86)
    for (const dir of [-1, 1]) {
      for (const offset of [-0.604, 0.604, 0]) {
        const path = new Path2D()
        const end = dir < 0 ? 21 : 29
        path.moveTo(...P(dir * 1.5, 0, offset))
        for (let n = 2; n <= end; n++) path.lineTo(...P(dir * n, 0, offset))
        c.setLineDash(offset ? [] : [size * 0.28, size * 0.19])
        c.lineWidth = Math.max(0.95, size * (offset ? 0.034 : 0.021))
        c.strokeStyle = offset ? '#ffb063' : '#ffebc1'
        c.stroke(path)
      }
    }
    c.restore()
  }
  for (const d of [-1, 1]) {
    lamp(d * 1.52, -0.1, 0.68, 0.26, '#ff921984')
    if (t > 0.438 && t < 0.528) {
      const k = ramp(t, 0.438, 0.528)
      for (let i = 0; i < 9; i++) {
        const x = d * (1.5 + k * (0.09 + i * 0.099)),
          y = -0.91 + k * (i % 4) * 0.5 - k * k * 0.72
        front(x, y, 0.703, 0.039 * (1 - k), 0.061 * (1 - k), '#fff6be')
      }
    }
  }
  return { power, height }
}

// An occupied tower on the foreground rim passes inches from the lens.
// Use its edge to reveal street level with no double-exposed characters.
function support(c, h, pos, wide) {
  c.save()
  c.transform(1, 0, -0.132, 1, pos + 0.066 * h, 0)
  c.scale(wide, wide)
  const height = h / wide
  c.fillStyle = gradient(
    c,
    [-0.5, 0],
    [0.5, 0],
    ['#976a89', '#211c40', '#232142', '#101329', '#070b20', '#393057', '#6475a3'],
  )
  c.fillRect(-0.51, -0.011, 1.02, height + 0.022)
  for (let i = 0; i < 15; i++) {
    const x = -0.49 + i * 0.066
    c.fillStyle = i % 4 ? '#0c102955' : '#586487'
    c.fillRect(x, 0, 0.016, height)
    if (i > 10) continue
    for (let j = 0; j < height * 8; j++) {
      if ((j * 137 + i * 79) % 5 < 3) continue
      c.fillStyle = (j + i) % 7 ? '#ffc79376' : '#64fff2c4'
      c.fillRect(x + 0.019, j * 0.125, 0.039, 0.037)
    }
  }
  for (const i of [-1, 1]) {
    const x = i * 0.462
    c.fillStyle = gradient(c, [x - 0.09, 0], [x + 0.09, 0], ['#7ffbff00', '#4effff81', '#9efbff00'])
    c.fillRect(x - 0.09, 0, 0.18, height)
    c.fillStyle = '#93f1ff'
    c.fillRect(x, 0, 0.009, height)
  }
  for (let j = 0; j < height * 1.72; j++) {
    const y = 0.12 + j * 0.588
    c.fillStyle = '#13132c'
    c.fillRect(-0.526, y, 1.049, 0.087)
    c.fillStyle = '#8ba3da'
    c.fillRect(-0.526, y, 1.049, 0.014)
    c.fillStyle = '#df9d61'
    c.fillRect(-0.526, y + 0.079, 1.049, 0.013)
  }
  c.restore()
}

// Two views of the city meet behind a single moving support. Each
// camera can skip the region already hidden by the other one.
function pillar(w, h, t) {
  const wide = Math.min(w * 0.331, h * 0.264)
  const dx = 0.62 * wide + 0.081 * h
  return { wide, pos: mix(-dx, w + dx, clamp((t - 0.106) / 0.119)) }
}
export function clipApproach(c, t) {
  const { width: w, height: h } = c.canvas
  const { wide, pos } = pillar(w, h, t)
  const left = Math.max(0, Math.floor(pos - 0.066 * h + 0.5 * wide - 2))
  const m = c.getTransform()
  c.resetTransform()
  c.beginPath()
  c.rect(left, 0, w, h)
  c.clip()
  c.setTransform(m)
}

// Only three percent of extra width is needed for the sky's parallax.
// Cache that crop at viewport resolution. Streets still move continuously.
let sunset
export function prepareSky(sky, w, h) {
  if (sunset?.source === sky && sunset.w === w && sunset.h === h) return sunset
  const edge = Math.ceil(w * 0.015)
  const scale = Math.max(w / sky.width, h / sky.height) * 1.045
  const sw = sky.width * scale,
    sh = sky.height * scale
  const crop = document.createElement('canvas')
  crop.width = w + 2 * edge
  crop.height = h
  crop.getContext('2d').drawImage(sky, (w - sw) / 2 - w * 0.015 + 2 * edge, (h - sh) / 2, sw, sh)
  sunset = { w, h, source: sky, crop, edge }
  return sunset
}

export function crossing(c, t, time, sky, sheet, agent, rail = null) {
  const { width: w, height: h } = c.canvas
  const cam = lens(w, h, t, rail)
  const { advance } = cam
  c.clearRect(0, 0, w, h)
  const { wide, pos } = pillar(w, h, t)
  c.save()
  if (t < 0.225) {
    c.beginPath()
    // Hide the seam inside the opaque support. Keep the clip axis
    // aligned for the fast compositing path where the support permits.
    if (0.5 * wide > 0.066 * h + 2) {
      c.rect(0, 0, Math.max(0, Math.floor(pos + 0.066 * h - 0.5 * wide + 2)), h)
    } else {
      c.moveTo(0, 0)
      c.lineTo(pos + 0.066 * h, 0)
      c.lineTo(pos - 0.066 * h, h)
      c.lineTo(0, h)
      c.closePath()
    }
    c.clip()
  }
  const up = ramp(t, 0.609, 0.699)
  if (up < 1) {
    c.save()
    const bottom = Math.max(0, Math.ceil(h * (1 - 1.064 * up)))
    if (up) {
      c.beginPath()
      c.rect(0, 0, w, bottom)
      c.clip()
    }
    if (sky) {
      const { crop, edge } = prepareSky(sky, w, h)
      c.drawImage(crop, Math.round(w * 0.03 * advance) - 2 * edge, Math.round(-up * h * 1.01))
    } else {
      c.fillStyle = gradient(c, [0, 0], [0, h], ['#0b1236', '#64509b', '#ef9396', '#4a3469', '#0d1638'])
      c.fillRect(0, 0, w, h)
    }
    c.translate(0, -up * h * 1.01)
    district(c, w, h, cam, t, time)
    c.restore()
  }
  traffic(c, w, h, cam, t, time, sheet, agent, up)
  const shade = gradient(c, [0, 0], [0, h], ['#02051b97', '#110f3300', '#0b091b00', '#0a062400', '#06061cdc'])
  c.fillStyle = shade
  c.globalAlpha *= 1 - up
  c.fillRect(0, 0, w, Math.ceil(h * 0.25))
  c.fillRect(0, Math.floor(h * 0.75), w, Math.ceil(h * 0.25))
  c.restore()
  if (t < 0.225) support(c, h, pos, wide)
}

function traffic(c, w, h, cam, t, time, sheet, agent, up) {
  const { project: P, size } = cam
  c.globalAlpha = 1 - ramp(t, 0.708, 0.767)
  const { power } = span(c, cam, t, up)
  // Keep the new span clear while the two friends compare the
  // drawing with the crossing. Set both pairs of feet on the deck.
  const from = mix(2.12, 3, clamp((w / h - 0.55) * 1.8))
  const meet = ramp(t, 0.466, 0.552)
  const onward = ramp(t, 0.607, 0.708)
  const receive = ramp(t, 0.525, 0.585)
  const study = ramp(t, 0.515, 0.549) * (1 - ramp(t, 0.56, 0.58))
  const jump = sin(PI * ramp(t, 0.476, 0.548))
  const x = mix(mix(from, -0.244, meet), -3.85, onward)
  // They exchange the plan before leaving for opposite banks. Sunny
  // takes the high path, Rose passes under him on the way to his side.
  const sunnyX = mix(mix(-from, -1.647, ramp(t, 0.47, 0.534)), 3.85, onward)
  const vault = clamp((t - 0.594) / 0.084)
  const leap = 4 * vault * (1 - vault)
  function traveler(i, u, v, s, alpha = 1, face = null) {
    const [x, y] = P(u, v, 0.045)
    const k = P(u, v + s, 0.045)
    const [ex, ey] = P(u, v, 1.045)
    const deckUnit = Math.hypot(ex - x, ey - y)
    const a = mix(Math.max(s * size * 0.68, abs(k[1] - y)), s * deckUnit * 0.81, ramp(t, 0.627, 0.714))
    c.save()
    c.globalAlpha *= alpha
    const foot = P(u, 0, 0.045)
    c.save()
    c.translate(...foot)
    c.scale(1, 0.17)
    light(c, [0, 0], a * 1.65, '#080a2ca1')
    c.restore()
    light(c, [x, y], a * 1.4, i === 4 ? '#ff8b79a0' : '#ffce87ac')
    c.translate(x, y)
    c.rotate(face?.lean || 0)
    agent(c, sheet, i, 0, -a * 1.18, a, 1, face)
    c.restore()
  }
  if (power > 0.01) {
    // Each group joins at its own speed from outside the frame.
    for (let i = 0; i < 12; i++) {
      const lane = i % 2 ? 1 : -1
      const phase = ramp(t, 0.586, 0.692)
      const u = 7.6 + Math.floor(i * 0.5) * 0.81 - 6.73 * phase + 0.33 * phase * sin(i * 1.8 + time * 0.0035)
      if (u < 7) traveler((i + 2) % 6, u * lane, 0.04, 0.131)
    }
  }
  // Two quick, staggered looks across the gap echo the first landing.
  const doubt = (u) => ramp(u, 0.253, 0.294) * (1 - ramp(u, 0.322, 0.376))
  const wary = doubt(t - 0.015)
  if (t < 0.726)
    traveler(
      1,
      sunnyX,
      0.01 + 0.13 * sin(PI * ramp(t, 0.481, 0.535)) + 0.067 * sin(PI * ramp(t, 0.567, 0.59)) + 1.039 * leap,
      0.336,
      1,
      {
        x: 0.44 + 0.56 * wary,
        y: 0.95 * (1 - wary) * (1 - ramp(t, 0.36, 0.46)) - 0.906 * study,
        lean: 0.177 * study + 0.21 * leap * (1 - 2 * vault),
        blink: 0.62 * wary + sin(PI * ramp(t, 0.42, 0.465)),
        smile: ramp(t, 0.554, 0.578) * (1 - ramp(t, 0.626, 0.657)),
      },
    )
  // Once the deck has taken on the curve of the highway, planet.js
  // continues this one journey at the very same location and scale.
  if (t < 0.726) {
    c.globalAlpha = 1
    traveler(4, x, 0.027 + 0.022 * sin(time * 0.005) + 0.282 * jump, 0.446, 1, {
      x: -0.44 - 0.56 * doubt(t),
      y: (1 - doubt(t)) * (1 - ramp(t, 0.388, 0.493)) - 0.917 * study - 0.975 * leap,
      lean: -0.128 * study,
      blink: 0.62 * doubt(t) + sin(PI * ramp(t, 0.437, 0.461)),
      smile: ramp(t, 0.557, 0.581) * (1 - ramp(t, 0.636, 0.656)),
    })
  }
  if (t < 0.612) {
    // The drawing from the island is the plan for this crossing.
    const u = mix(x, sunnyX, receive)
    const [pageX, base] = P(u, 0.033, 0.045)
    const a = abs(P(u, 0.48, 0.045)[1] - base)
    const pageY =
      base - a * (3.28 + 0.09 * sin(time / 290) - 0.49 * receive) - 0.282 * size * jump - 0.91 * size * leap
    const scale = a * (1 + 0.099 * study)
    c.save()
    c.globalAlpha *= ramp(t, 0.159, 0.229) * (1 - ramp(t, 0.587, 0.612))
    c.translate(pageX, pageY)
    c.scale(scale, scale)
    folio(c, 0, 0, 1.365, 0.218, 'blueprint', -0.065 + 0.149 * receive, -0.127)
    c.restore()
  }
}

// Give the last illustration a foreground when the viewer has opted
// out of camera moves. Use the actual crossing, just after the catch.
export function crossingStill(ctx, sheet, agent) {
  const art = document.createElement('canvas')
  const w = (art.width = 1024),
    h = (art.height = 546)
  const c = art.getContext('2d')
  const t = 0.567
  light(c, [0.466 * w, 0.461 * h], 0.198 * w, '#060626df')
  light(c, [0.523 * w, 0.484 * h], 0.157 * w, '#090927cf')
  traffic(c, w, h, lens(w, h, t, null), t, 475, sheet, agent, 1)
  c.globalCompositeOperation = 'destination-in'
  const fade = c.createLinearGradient(0, 0, w, 0)
  for (const [x, a] of [
    [0, 0],
    [0.12, 0.87],
    [0.31, 1],
    [0.69, 1],
    [0.88, 0.87],
    [1, 0],
  ])
    fade.addColorStop(x, 'rgba(0,0,0,' + a + ')')
  c.fillStyle = fade
  c.fillRect(0, 0, w, h)
  const width = 13.12
  const height = (width * h) / w
  ctx.drawImage(art, 6 - width / 2, 9.43 - 0.579 * height, width, height)
}
