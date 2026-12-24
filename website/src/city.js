// The station is the city's foundation. Raised pads, passengers, routes,
// piers and the traffic that follows all share its 12-unit coordinates.
import { agent, halo, trail, twinkle } from './actors.js'
import { mix, ramp } from './motion.js'
import pieces from './pieces.json'

const pi = Math.PI
// Only the existing path from Violet is in the city model. This line
// becomes a usable second track as the backup agent lays the new span.
function backupTrack(c, f, time, phase, arrival) {
  const x = (t) => mix(2.68, 5.842, t)
  const y = (t) => mix(5.89, 6.573, t)
  c.save()
  c.globalAlpha *= arrival
  const path = (from, to, offset, width, color) => {
    c.beginPath()
    c.strokeStyle = color
    c.lineWidth = width
    c.moveTo(x(from), y(from) + offset)
    c.lineTo(x(to), y(to) + offset)
    c.stroke()
  }
  if (f < 1) {
    path(f, 1, 0, 0.138, '#091932c4')
    c.save()
    c.setLineDash([0.133, 0.096])
    c.lineDashOffset = -time * 0.00015
    path(f, 1, 0, 0.057, '#ffec99ef')
    c.restore()
  }
  if (f > 0) {
    // Telescoping supports light in sequence as the railway advances.
    for (const n of [0.281, 0.655]) {
      const k = ramp(f, n - 0.11, n)
      if (!k) continue
      const u = x(n),
        v = y(n)
      const depth = 0.645 * k
      const girder = c.createLinearGradient(u - 0.062, v, u + 0.062, v)
      for (const [j, color] of [
        [0, '#2f315c'],
        [0.17, '#454c86'],
        [0.23, '#191937'],
        [0.61, '#141831'],
        [0.63, '#354771'],
        [1, '#111531'],
      ])
        girder.addColorStop(j, color)
      c.fillStyle = girder
      c.fillRect(u - 0.062, v, 0.124, depth)
      c.fillStyle = '#0c112d'
      c.fillRect(u - 0.09, v + depth - 0.065, 0.18, 0.103)
      c.fillStyle = '#44c4c6'
      c.fillRect(u - 0.078, v + depth - 0.057, 0.156, 0.014)
      c.fillStyle = '#f8b157'
      c.fillRect(u - 0.067, v + 0.326 * k, 0.134, 0.021)
    }
    // A shadowed edge and narrow illuminated tracks let the same
    // girder stand up to the view from street level.
    path(0, f, 0.044, 0.194, '#090e31')
    path(0, f, 0.023, 0.163, '#414872')
    path(0, f, 0.016, 0.143, '#22203d')
    path(0, f, 0.094, 0.01, '#8e6695')
    path(0, f, 0.071, 0.015, '#ffc059')
    path(0, f, 0, 0.1, '#414366')
    path(0, f, 0, 0.081, '#1c1c37')
    path(0, f, -0.042, 0.016, '#56f0bd')
    path(0, f, 0.032, 0.011, '#ffecaf')
    path(0, f, 0.007, 0.015, '#ffcc6d')
    for (let i = 0; i < 17; i++) {
      const n = (i + 0.45) / 17
      if (n > f) break
      const u = x(n),
        v = y(n)
      c.fillStyle = i % 2 ? '#886288' : '#ddb996'
      c.fillRect(u - 0.007, v + 0.101, 0.014, 0.026)
      halo(c, u, v + 0.042, 0.174, '#ffbb4b52')
    }
    for (const n of [0, 1]) {
      if (n > f) continue
      // The couplings seat the ends in the tower and the central plaza.
      c.save()
      c.translate(x(n), y(n))
      c.rotate(0.213)
      c.fillStyle = '#0a1234'
      c.fillRect(-0.06, -0.113, 0.12, 0.257)
      c.fillStyle = '#556282'
      c.fillRect(-0.053, -0.101, 0.106, 0.183)
      c.fillStyle = '#273750'
      c.fillRect(-0.037, -0.085, 0.074, 0.21)
      c.fillStyle = '#ffec87'
      c.fillRect(-0.019, -0.084, 0.038, 0.12)
      halo(c, 0, 0, 0.225, '#ffc844a8')
      c.restore()
    }
    if (f < 1) {
      halo(c, x(f), y(f), 0.414, '#ffe97cd0')
      twinkle(c, x(f), y(f), 0.067, '#fffed9')
    }
    if (phase > 1700 && phase < 2480) {
      const k = ramp(phase, 1700, 2480)
      trail(c, x(1 - k), y(1 - k), 0.061, '#fff6b8')
    }
  }
  c.restore()
}

export function commute(c, time, sheet, trialTime, departure, transferring, age, requests) {
  // The break is on the outside of the same ring that the audience
  // will visit at street level. Its two warning lamps frame the gap.
  const interrupted = 1 - ramp(departure, 0.24, 0.55)
  const angle = 2.35
  const toBridge = (a) => [6 + 5.23 * Math.cos(a), 5.28 + 2.77 * Math.sin(a)]
  if (trialTime > 0 && trialTime < 3130 && departure < 0.015) {
    // Let the pair in the plaza take the light during the trial.
    c.save()
    c.globalAlpha *=
      ramp(trialTime, 0, 475) * (1 - ramp(trialTime, 2080, 3130)) * (1 - ramp(departure, 0, 0.015))
    c.beginPath()
    c.ellipse(6, 5.28, 5.23, 2.77, 0, 0, pi)
    for (const [width, tint] of [
      [0.59, '#07092623'],
      [0.38, '#0f0b3138'],
      [0.194, '#120f392e'],
    ]) {
      c.lineWidth = width
      c.strokeStyle = tint
      c.stroke()
    }
    c.restore()
  }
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
  // The outer express line and both paths to the same review plaza.
  for (let i = 0; i < 9; i++) {
    if (transferring && i === 5) continue
    const progress = i === 5 ? (0.129 + age / 5600) % 1 : (time / (i % 2 ? 4400 : 5700) + i * 0.387) % 1
    const dir = i % 2 ? 1 : -1
    const a = pi * (dir === 1 ? progress : 1 - progress)
    const x = 6 + (5.23 + 0.065 * dir) * Math.cos(a),
      y = 5.28 + (2.77 + 0.04 * dir) * Math.sin(a)
    c.save()
    const quiet = trialTime === undefined ? 0 : 1 - ramp(trialTime, 2100, 2850)
    const clear = ramp(Math.abs(a - angle), 0.104, 0.218)
    c.globalAlpha *=
      ramp(departure, -0.178, 0) *
      Math.min(1, Math.sin(a) * 8) *
      (1 - quiet * 0.73) *
      (1 - interrupted * (1 - clear)) *
      (1 - ramp(departure, 0.03, 0.146))
    for (let j = 0; j < 6; j++) {
      const b = a - dir * j * 0.017
      halo(c, 6 + 5.23 * Math.cos(b), 5.28 + 2.771 * Math.sin(b), 0.105, pieces[i % 6].color + '66')
    }
    agent(c, sheet, i % 6, x, y - 0.1, 0.104 + 0.061 * Math.sin(a))
    c.restore()
  }
  // Keep the remaining queue visible while one request peels off.
  const offered = trialTime !== undefined
  const phase = offered ? Math.min(2930, trialTime) : 0
  const track = ramp(phase, 0, 1540)
  backupTrack(c, track, time, phase, ramp(departure, -0.259, -0.056))
  if (!transferring) requests(c, 0, 1, trialTime, departure)
  if (departure > 0 && departure < 0.29) {
    const go = ramp(departure, 0.013, 0.178)
    for (const sign of [-1, 1]) {
      if (sign === -1 && !offered) continue
      const [x, y] = toBridge(angle - sign * 0.156)
      const u = mix(sign > 0 ? (offered ? 6.538 : 7.5) : 5.462, x, go)
      const v = mix(offered ? 6.32 : 5.79, y - 0.24, go) + 0.238 * Math.sin(go * pi)
      const s = mix(offered ? 0.379 : 0.261, sign > 0 ? 0.29 : 0.247, go)
      agent(c, sheet, sign === 1 ? 4 : 1, u, v, s, ramp(departure, 0.007, 0.023), { x: -sign })
    }
  }
  if (!offered) {
    // Rose notices the clock, then looks across the plaza to Sunny.
    // They wait for the owner to open the route.
    const ready = transferring ? ramp(departure, -0.385, -0.077) : 1
    const beat = age % 5300
    const look = ramp(beat, 510, 911) * (1 - ramp(beat, 3270, 3820))
    const nod = Math.sin(pi * ramp(beat, 1410, 1860))
    const x = 2.68 - 0.63 * (1 - ready),
      y = 5.63 - 0.33 * (1 - ready) - 0.124 * nod
    halo(c, x, y, 0.55 + 0.048 * Math.sin(time / 529), '#ffb94588')
    agent(c, sheet, 1, x, y - 0.16 * Math.sin(pi * ready), 0.287, ready, {
      x: 0.08 + 0.92 * look,
      y: 0.44 * (1 - look),
      blink: 0.57 * nod,
    })
    const wait = ready * (1 - ramp(departure, 0.007, 0.023))
    if (wait) {
      const lift = 0.092 * Math.sin(pi * ramp(beat, 680, 1060))
      halo(c, 7.5, 5.79, 0.621, '#56092dcc')
      agent(c, sheet, 4, 7.5, 5.79 - lift, 0.261, wait, {
        x: 0.77 - 1.77 * look,
        y: -0.96 + 0.85 * look,
        blink: Math.sin(pi * ramp(beat, 2020, 2190)),
      })
    }
    return
  }
  for (const dir of [-1, 1]) {
    const f = ramp(phase, dir > 0 ? 280 : 60, 1840)
    const reach = dir > 0 ? ramp(phase, 0, 280) : 1
    const x = 6 + dir * mix(dir > 0 ? 1.5 + 0.85 * reach : 3.32, 0.538, f)
    const y = mix(dir < 0 ? 5.89 : 6.03, 6.61, f)
    const dip = dir < 0 ? 0.132 * Math.sin(pi * ramp(phase, 1620, 1910)) : 0
    const lift = 0.255 * Math.sin(f * pi) - dip + 0.226 * Math.sin(reach * pi)
    c.save()
    c.lineWidth = 0.087
    c.strokeStyle = dir < 0 ? '#ffde6e' : '#ff739e'
    if (dir > 0) {
      c.beginPath()
      c.moveTo(8.35, 6.03)
      c.lineTo(x, y)
      c.stroke()
    }
    halo(c, x, y - 0.19, 0.76, dir > 0 ? '#ff3857a5' : '#ffd43785')
    const dt = phase - (dir > 0 ? 120 : 0)
    const face = { x: -dir * ramp(dt, 421, 1110), smile: ramp(dt, 1780, 1940) * (1 - ramp(dt, 2210, 2540)) }
    const size = mix(dir < 0 ? 0.29 : 0.261, 0.381, ramp(phase, 100, 1180))
    if (!transferring || dir < 0 || departure > -0.272)
      agent(
        c,
        sheet,
        dir > 0 ? 4 : 1,
        x,
        y - 0.285 - lift,
        size,
        (1 - ramp(departure, 0.007, 0.023)) * (dir < 0 ? 1 : ramp(departure, -0.275, -0.073)),
        face,
      )
    c.restore()
  }
  if (phase > 1810) {
    // The queued request meets the backup. The reply lights up the central plaza.
    const arrival = ramp(phase, 1810, 2120)
    c.save()
    c.globalAlpha *= arrival * (1 - ramp(departure, 0, 0.074))
    c.translate(6, 5.7 - 0.33 * arrival)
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
  if (phase > 2170 && phase < 2930) {
    const f = ramp(phase, 2170, 2930)
    trail(c, 6, mix(6.6, 4.4, f), 0.089, '#71ffbc')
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
  const x = mix(9.25 + 1.419 * load, 6 + 5.295 * Math.cos(angle), depart)
  const s = mix(0.63 - 0.07 * load, 0.104 + 0.061 * Math.sin(angle), depart)
  const bottom = 6.04 + 0.628 * load
  const y = mix(bottom - s, 5.18 + 2.81 * Math.sin(angle), depart) - 0.986 * Math.sin(depart * pi)
  platform(c, x, bottom, 0.791, pieces[5].color, ramp(t, 0.044, 0.169) * (1 - ramp(t, 0.533, 0.719)))
  agent(c, sheet, 5, x, y, s, 1, face)
}
