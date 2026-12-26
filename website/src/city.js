// The station is the city's foundation. Raised pads, passengers, routes,
// piers and the traffic that follows all share its 12-unit coordinates.
import { agent, halo, twinkle } from './actors.js'
import { mix, ramp } from './motion.js'
import pieces from './pieces.json'

const pi = Math.PI
export function commute(c, time, sheet, departure, transferring, age) {
  // The break is on the outside of the same ring that the audience
  // will visit at street level. Its two warning lamps frame the gap.
  const interrupted = 1 - ramp(departure, 0.24, 0.55)
  const angle = 2.35
  const toBridge = (a) => [6 + 5.23 * Math.cos(a), 5.28 + 2.77 * Math.sin(a)]
  if (interrupted) {
    c.save()
    c.globalAlpha *= interrupted
    c.lineWidth = 0.25
    c.strokeStyle = '#121331'
    c.beginPath()
    c.ellipse(6, 5.28, 5.23, 2.77, 0, angle - 0.079, angle + 0.079)
    c.stroke()
    for (const dir of [-1, 1]) {
      const [x, y] = toBridge(angle + dir * 0.077)
      halo(c, x, y, 0.26, '#ffb03aad')
      c.fillStyle = '#ffebae'
      c.fillRect(x - 0.03, y - 0.12, 0.06, 0.192)
    }
    c.restore()
  }
  // The express line circles the work in the foreground.
  if (departure <= -0.178 || departure >= 0.146) return
  for (let i = 0; i < 9; i++) {
    if (transferring && i === 5) continue
    const progress = i === 5 ? (0.129 + age / 5600) % 1 : (time / (i % 2 ? 4400 : 5700) + i * 0.387) % 1
    const dir = i % 2 ? 1 : -1
    const a = pi * (dir === 1 ? progress : 1 - progress)
    const x = 6 + (5.23 + 0.065 * dir) * Math.cos(a),
      y = 5.28 + (2.77 + 0.04 * dir) * Math.sin(a)
    c.save()
    const clear = ramp(Math.abs(a - angle), 0.104, 0.218)
    c.globalAlpha *=
      ramp(departure, -0.178, 0) *
      Math.min(1, Math.sin(a) * 8) *
      (1 - interrupted * (1 - clear)) *
      (1 - ramp(departure, 0.03, 0.146))
    for (let j = 0; j < 6; j++) {
      const b = a - dir * j * 0.017
      halo(c, 6 + 5.23 * Math.cos(b), 5.28 + 2.771 * Math.sin(b), 0.105, pieces[i % 6].color + '66')
    }
    agent(c, sheet, i % 6, x, y - 0.1, 0.104 + 0.061 * Math.sin(a))
    c.restore()
  }
}

// Pass close enough to the edge of the district to see traffic on a
// second level. Project a tapered, banked road and the piers under it.
function viaduct(t, side = 0, z = 0) {
  const x = (t) =>
    (1 - t) ** 3 * 1.534 - 3 * 0.08 * t * (1 - t) ** 2 + 0.936 * 3 * t * t * (1 - t) + 10.655 * t ** 3
  const y = (t) =>
    (1 - t) ** 3 * 6.47 + 7.43 * 3 * t * (1 - t) ** 2 + 9.825 * 3 * t * t * (1 - t) + 11.946 * t ** 3
  const u = x(t),
    v = y(t),
    w = 0.15 + 0.395 * t * t
  const a = Math.atan2(y(t + 0.001) - v, x(t + 0.001) - u)
  return [u - side * w * Math.sin(a), v + side * w * Math.cos(a) * 0.71 + w * z]
}
const beams = []
for (const [side, z, line, c1, c2] of [
  [0, 0.83, 2.4, '#0c142f', '#050e28'],
  [0, 1.15, 1.569, '#14255a', '#182253'],
  [0, 1.153, 1.27, '#0b1635', '#0d0e25'],
  [0, 0.18, 2.41, '#243b66', '#2c3865'],
  [0, 0, 2.24, '#7699cb', '#5676b9'],
  [0, 0, 1.85, '#283361', '#141d43'],
  [0, 0, 1.52, '#172147', '#0e1539'],
  [0, 0, 0.044, '#f3bf85', '#fdbd8f'],
  [-1, -0.114, 0.105, '#77c3f4', '#40edff'],
  [1, 0.28, 0.105, '#ffd991', '#ef7866'],
]) {
  const path = new Path2D()
  for (let i = 0; i < 48; i++) {
    const t = i / 47,
      u = side - 0.5 * line
    path.lineTo(...viaduct(t, u, z))
  }
  for (let i = 47; i >= 0; i--) path.lineTo(...viaduct(i / 47, side + 0.5 * line, z))
  path.closePath()
  beams.push([path, c1, c2])
}
export function highway(c, t, sheet, city) {
  // A soft edge where the road disappears into the clouds on tall screens.
  const extent = Math.min(11.9, 5.95 + (8.4 - city.dy) / city.scale)
  for (const s of [0.156, 0.417, 0.64, 0.812]) {
    const [x, y] = viaduct(s)
    const w = 0.08 + 0.21 * s * s
    if (y >= extent) continue
    for (const [color, u, v] of [
      ['#101637', -w, w * 2],
      ['#2c3668', -0.26 * w, w * 1.31],
      ['#579fc5', -0.26 * w, 0.105 * w],
    ]) {
      const drop = c.createLinearGradient(x, y, x, Math.min(y + 1.9, extent))
      drop.addColorStop(0, color)
      drop.addColorStop(0.51, color + 'bf')
      drop.addColorStop(1, color + '00')
      c.fillStyle = drop
      c.fillRect(x + u, y, v, 2.1)
    }
  }
  for (const [path, c1, c2] of beams) {
    const fill = c.createLinearGradient(0, 6.42, 0, extent)
    fill.addColorStop(0, c1)
    fill.addColorStop(0.68, c2)
    fill.addColorStop(1, c2 + '00')
    c.fillStyle = fill
    c.fill(path)
  }
  for (let i = 0; i < 14; i++) {
    const dir = i % 2 ? 1 : -1
    const f = (t / (dir > 0 ? 5700 : 4800) + Math.floor(i * 0.5) / 7 + dir * 0.053 + 0.08) % 1
    const n = dir > 0 ? f : 1 - f
    const [x, y] = viaduct(n, dir * 0.44)
    const w = 0.075 + 0.115 * n * n
    const light = 1 - ramp(y, extent - 1.6, extent - 0.03)
    if (!light) continue
    c.save()
    c.globalAlpha *= light
    c.beginPath()
    c.moveTo(...viaduct(n - 0.043 * dir, dir * 0.44))
    c.lineTo(x, y)
    c.lineWidth = 0.039 * n + 0.015
    c.strokeStyle = dir > 0 ? '#99e3ffb0' : '#ffaf758c'
    c.stroke()
    halo(c, x, y - w * 0.28, w * 1.8, pieces[(i + 2) % 6].color + '66')
    agent(c, sheet, (i + 2) % 6, x, y - w, w)
    c.restore()
  }
}

// Four renders from the same model. Keep the deck at rest as each
// district rises out of it and the transit ring snaps into place.
export function buildCity(c, image, old, city, t) {
  const s = image.width / 2
  function layer(k, alpha, scale = 1, base = 6) {
    if (!alpha) return
    c.save()
    c.globalAlpha *= alpha
    c.translate(0, base * (1 - scale))
    c.scale(1, scale)
    c.drawImage(image, (k % 2) * s, Math.floor(k / 2) * s, s, s, 0, 0, 12, 12)
    c.restore()
  }
  const deck = ramp(t, 0.1, 0.325)
  layer(0, ramp(deck, 0, 0.4))
  if (old && deck < 1) {
    c.save()
    c.globalAlpha *= 1 - ramp(deck, 0.39, 1)
    c.translate(0, 0.29 * deck)
    c.drawImage(old, 0, 0, 12, 12)
    c.restore()
  }
  const blocks = ramp(t, 0.242, 0.659)
  layer(1, ramp(blocks, 0, 0.19), 0.42 + 0.58 * blocks, 6.812)
  for (const [a, b, base, roof, start, end] of towers) {
    const u = ramp(t, start, end)
    if (!u) continue
    c.save()
    c.beginPath()
    c.rect(a, 0, b - a, base + 0.5)
    c.clip()
    c.translate(0, (1 - u) * (base - roof))
    layer(2, ramp(u, 0, 0.109))
    c.restore()
  }
  // Start beyond the central plaza and meet on the near side of the
  // district. The mask follows the actual projection of the rail.
  const travel = ramp(t, 0.452, 0.879)
  if (travel) {
    c.save()
    const a = pi * (1.5 - travel)
    const b = pi * (1.5 + travel)
    if (travel < 1) {
      c.beginPath()
      c.ellipse(6, 5.28, 3.588, 2.1, 0, 0, pi * 2)
      c.moveTo(6, 5.28)
      c.ellipse(6, 5.28, 13, 7.23, 0, a, b)
      c.closePath()
      c.clip()
    }
    layer(3, ramp(travel, 0, 0.192))
    c.restore()
    for (const direction of [a, b]) {
      const x = 6 + 5.23 * Math.cos(direction),
        y = 5.28 + 2.77 * Math.sin(direction)
      const glow = ramp(travel, 0.2, 0.44) * (1 - ramp(travel, 0.971, 1))
      if (!glow) continue
      halo(c, x, y, 0.75 * glow, '#6dfffae8')
      twinkle(c, x, y, 0.11 * glow, '#fffde5')
    }
  }
  if (city && t > 0.875) {
    c.save()
    c.globalAlpha *= ramp(t, 0.875, 0.986)
    c.drawImage(city, 0, 0, 12, 12)
    c.restore()
  }
}

// Atlas clips, projected foundation, roof, and construction interval.
// The landing points come from the three pads in art/arcology.py.
const towers = [
  [4.4, 7.45, 5.332, 2.55, 0.381, 0.781],
  [0, 4.4, 6.594, 5, 0.321, 0.657],
  [7.45, 12, 6.403, 5, 0.289, 0.612],
]

function platform(c, x, y, radius, light, alpha) {
  if (!alpha) return
  c.save()
  c.globalAlpha *= alpha
  c.translate(x, y)
  c.scale(radius, radius * 0.515)
  // The station's flattened octagonal landing pads remain attached
  // to the actors until each roof locks into its final position.
  for (const [w, z, color] of [
    [1, 0.28, '#0c1736'],
    [1, 0.15, '#2f4366'],
    [1, 0, light],
    [0.89, -0.026, '#14223d'],
  ]) {
    c.beginPath()
    for (let i = 0; i < 8; i++) {
      const a = (i * pi) / 4 + 0.277
      c.lineTo(Math.cos(a) * w, Math.sin(a) * w + z)
    }
    c.fillStyle = color
    c.fill()
  }
  halo(c, 0, 0, 1.14, light + 'bb')
  c.restore()
}

export function elevator(c, i, t, from, to) {
  const [, , base, roof, start, end] = towers[i]
  const move = ramp(t, 0.044, start)
  const up = ramp(t, start, end)
  const dock = ramp(t, end - 0.056, end + 0.147)
  const x = mix(from[0], to[0], move)
  const floor = mix(from[1] + from[2], base, move) - (base - roof) * up
  const s = mix(from[2], to[2], ramp(t, start - 0.074, end))
  const y = floor - mix(from[2], roof - to[1], move) + 0.058 * Math.sin(pi * dock)
  const visible = ramp(t, 0.056, 0.195) * (1 - dock)
  const pulse = Math.sin(pi * dock)
  platform(c, x, floor, i === 0 ? 1.013 : 0.849, pieces[i].color, visible)
  if (pulse > 0) halo(c, x, floor, 0.851 * pulse, pieces[i].color + 'aa')
  return [x, y, s]
}

export function assembleTower(c, sheets, i, x, y, s, face, t) {
  // Window lights climb the facade instead of switching the actor's
  // material all at once. All eyes remain on the same pair of windows.
  const [, , , , begin, end] = towers[i]
  const z = ramp(t, begin + 0.019, end - 0.045)
  const line = y + s * mix(1.43, -1.43, z)
  for (const generation of [1, 2]) {
    if ((generation === 1 && z === 1) || (generation === 2 && z === 0)) continue
    c.save()
    if (z > 0 && z < 1) {
      c.beginPath()
      c.rect(x - 2 * s, line, s * 4, (generation === 2 ? 3.15 : -3.15) * s)
      c.clip()
    }
    agent(c, sheets[generation], i, x, y, s, 1, face)
    c.restore()
  }
  if (z > 0.01 && z < 0.99) {
    const glow = Math.sin(pi * z)
    const width = s * 1.54 * glow
    const beam = c.createLinearGradient(x - width, line, x + width, line)
    for (const [k, v] of [
      [0, '00'],
      [0.46, 'da'],
      [1, '00'],
    ])
      beam.addColorStop(k, pieces[i].color + v)
    c.fillStyle = beam
    c.fillRect(x - width, line - 0.024, width * 2, 0.048)
  }
}

export function dispatcher(c, sheet, t, face) {
  // The sixth agent leaves the outpost to become the first commuter.
  const load = ramp(t, 0.099, 0.348)
  const depart = ramp(t, 0.527, 0.856)
  const angle = 0.129 * pi
  const x = mix(7.756 + 2.913 * load, 6 + 5.295 * Math.cos(angle), depart)
  const s = mix(0.494 + 0.066 * load, 0.104 + 0.061 * Math.sin(angle), depart)
  const bottom = 7.345 - 0.677 * load
  const y = mix(bottom - s, 5.18 + 2.81 * Math.sin(angle), depart) - 0.986 * Math.sin(depart * pi)
  platform(c, x, bottom, 0.791, pieces[5].color, ramp(t, 0.044, 0.169) * (1 - ramp(t, 0.533, 0.719)))
  agent(c, sheet, 5, x, y, s, 1, face)
}
