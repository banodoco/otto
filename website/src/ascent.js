// Pass the original agreement through the changes of scenery.
import { folio } from './folio.js'
import { exchange } from './timing.js'
import { aim, agent, halo, shadow, twinkle } from './actors.js'
import { gathering } from './gathering.js'
import { mix, ramp } from './motion.js'
const pi = Math.PI

export function meadow(c, waterTime, thrust = 0) {
  c.save()
  for (let i = 0; i < 24; i++) {
    const t = (waterTime / 950 + i * 0.413) % 1
    const x = 2.92 + Math.sin(i * 18) * 0.37 - t * 0.22 - thrust * 0.62 * t * t
    c.fillStyle = 'rgba(236,255,255,' + 0.8 * (1 - t) + ')'
    c.fillRect(x, 7.68 + 3.46 * t * t, 0.023, 0.02 + 0.24 * t)
  }
  c.restore()
}

function launch(c, p, time, lift) {
  const f = Math.sin(Math.PI * ramp(p, 0.048, 0.959))
  if (f <= 0.001) return
  c.save()
  const speed = f * f
  c.globalAlpha *= speed
  for (let i = 0; i < 13; i++) {
    const x = -1.38 + ((i * 3.59) % 15)
    const phase = (i * 0.382 + p * 1.67 + time / 15200) % 1
    const y = phase * 16 - 2
    const len = (0.16 + 0.42 * (i % 4)) * speed
    const g = c.createLinearGradient(x, y, x, y + len)
    g.addColorStop(0, '#c4faffce')
    g.addColorStop(1, '#eaffff00')
    c.fillStyle = g
    c.fillRect(x, y, 0.017 + (i % 3) * 0.008, len)
  }
  c.globalAlpha = lift
  for (const [x, y] of [
    [2.93, 8.35],
    [4.83, 9.12],
    [7.38, 9.09],
    [9.33, 8.17],
  ]) {
    c.save()
    c.translate(x, y)
    const thrust = 0.72 + 2.55 * lift + 0.239 * Math.cos(time * 0.022 + x)
    c.scale(0.57, thrust)
    const g = c.createLinearGradient(0, 0, 0, 1.1)
    g.addColorStop(0, '#f4fcff')
    g.addColorStop(0.24, '#65eaff')
    g.addColorStop(1, '#146be000')
    halo(c, 0, 0.2, 1.14, '#24cfffce')
    c.fillStyle = g
    c.beginPath()
    c.moveTo(-0.71, 0)
    c.lineTo(0.71, 0)
    c.lineTo(0, 1.08)
    c.fill()
    c.restore()
  }
  c.restore()
}

// Terraces start behind the home island, then fall away at different rates.
// The lighthouse and village have their own waterfall and a few inhabitants.
const harbors = [
  [10.83, 6.12, 3.98, 1],
  [2.26, 9.12, 4.87, 3],
  [4.06, 2.66, 2.99, 2],
  [9.18, 10.15, 3.81, 0],
  [0.97, 5.46, 2.48, 2],
  [9.76, 3.08, 2.06, 3],
  [5.66, 9.5, 2.04, 1],
  [7.23, 1.83, 1.6, 0],
  [1.32, 3.16, 1.16, 0],
  [11.84, 8.39, 1.64, 2],
  [3.2, 4.86, 1.23, 1],
  [5.52, 4.02, 1.28, 3],
  [6.8, 11.02, 1.39, 2],
  [7.34, 8.07, 1.15, 3],
  [8.36, 4.22, 1.26, 0],
  [2.34, 1.72, 0.92, 3],
  [4.07, 10.5, 1.34, 0],
  [11.32, 4.24, 0.94, 1],
]
const launchTime = [0.475, 0.561, 0.628]
function village(i, t, time) {
  const [u, v, w, index] = harbors[i]
  const zoom = 1 + 1.87 * (1 - ramp(t, 0.008, 0.342))
  const behind = ramp(t, 0.426, 0.886)
  const fraction = w / 5
  const x = (u - 6) * zoom * (1 - 0.12 * behind) + 6
  const y = 6 + (v - 6) * zoom + behind * (3 + 3.1 * fraction) + Math.sin(time / 1300 + i * 1.212) * 0.062
  const width = w * zoom * (1 - 0.28 * behind)
  const lamp = [x - (index === 1 ? 0.035 : 0) * width, y - width * 0.215]
  return { x, y, width, lamp, index, fraction }
}
function terraces(c, t, time, atlas, sheet) {
  const side = atlas?.width / 2
  for (let i = harbors.length - 1; i >= 0; i--) {
    const { x, y, width, lamp, index, fraction } = village(i, t, time)
    const fade =
      ramp(t, 0.015 + i * 0.005, 0.237 + i * 0.003) *
      (1 - ramp(t, 0.436 + fraction * 0.12, 0.663 + fraction * 0.14))
    if (fade < 0.01 || x + width / 2 < -2.35 || x - width / 2 > 14.35 || !atlas) continue
    c.save()
    c.globalAlpha *= fade * (0.401 + 0.599 * fraction)
    c.drawImage(
      atlas,
      (index % 2) * side,
      Math.floor(index / 2) * side,
      side,
      side,
      x - width / 2,
      y - width / 2,
      width,
      width,
    )
    const slot = [2, 0, 1].indexOf(i)
    const leave = slot >= 0 ? launchTime[slot] : 1
    const toss = ramp(t, leave - 0.096, leave)
    if (i < 7)
      agent(
        c,
        sheet,
        [0, 3, 4, 5, 1, 2][i % 6],
        x + width * (0.171 - 0.097 * toss),
        y - width * (0.048 + 0.073 * Math.sin(toss * pi)),
        width * 0.061,
        0.98,
      )
    if (slot >= 0) {
      const power = ramp(t, 0.187 + slot * 0.045, 0.261 + slot * 0.043) * (1 - ramp(t, leave, leave + 0.041))
      c.globalAlpha *= power
      halo(c, ...lamp, 0.343 + 0.411 * fraction, '#ffb351ce')
      twinkle(c, ...lamp, 0.064 + 0.024 * fraction, '#fff4c4')
    }
    c.restore()
  }
}
function cloudEdge(c, top) {
  // Let the surface of an island disappear into haze rather than the
  // rectangular boundary of the transparent stage. Keep the text clear.
  c.save()
  c.globalCompositeOperation = 'destination-out'
  for (const [x1, y1, x2, y2] of [
    [0, top, 0, Math.min(1.48, top + 2.31)],
    [0, 14.4, 0, 12.68],
    [-2.4, 0, -0.38, 0],
    [14.4, 0, 12.46, 0],
  ]) {
    const fade = c.createLinearGradient(x1, y1, x2, y2)
    fade.addColorStop(0, '#000')
    fade.addColorStop(0.33, '#000b')
    fade.addColorStop(1, '#0000')
    c.fillStyle = fade
    if (x1 === x2) c.fillRect(-2.41, y2 > y1 ? -2.41 : y2, 16.82, y2 > y1 ? y2 + 2.41 : y1 - y2 + 0.01)
    else c.fillRect(Math.min(x1, x2), -2.41, Math.abs(x1 - x2), 16.82)
  }
  c.restore()
}
// Keep the plan in view through the change of medium. The fold
// becomes a gold corner in Rose's hands, then a change to review.
function carry(c, t, hx, hy, home, rose, deck, clock) {
  if (t <= 0.376 || t >= 0.982) return
  const get = ramp(t, 0.389, 0.576)
  const fly = ramp(t, 0.639, 0.884)
  const open = ramp(t, 0.704, 0.923)
  const set = ramp(t, 0.842, 0.953)
  const request = exchange(clock)
  const x = mix(mix(hx, rose[0] + rose[2] * 1.348, get) + 0.795 * Math.sin(pi * get), request.x, set)
  const y = mix(mix(hy - 3.682 * home, rose[1] - rose[2] * 0.633, get), deck + request.y - 6, set)
  const v = y - 0.471 * Math.sin(pi * get) - 0.317 * Math.sin(pi * fly)
  const fade = ramp(t, 0.376, 0.422) * (1 - ramp(t, 0.926, 0.982))
  c.save()
  c.globalAlpha *= fade
  const size = mix(0.664, request.w, open)
  halo(c, x, v, 1.027, '#ffc549af')
  halo(c, x, v, 0.461, '#ffec96cb')
  // The gold corner unfolds around the right edge, held next to Rose
  // as she moves between the decks. The page face is projected in 3D.
  folio(c, x, v, size, 0.182 + 1.092 * (1 - open), 'code', 0.108 - 0.601 * (1 - open), -0.109)
  if (open < 1) twinkle(c, x + 0.173, v - 0.189, 0.123 * (1 - open), '#fffedf')
  c.restore()
}
export function ascent(c, t, time, age, plinths, sheets, stages, atlas, faceFor, station, clock, top) {
  const bob = 0.05 * Math.sin(time / 1670)
  const pull = ramp(t, 0, 0.353)
  const rise = 0.58 * ramp(t, 0.394, 0.622) + 0.42 * ramp(t, 0.611, 0.855)
  const home = 1 - 0.572 * pull - 0.225 * rise
  const hx = 6 - 0.26 * pull
  const hy = 5.93 + bob + 0.03 * pull + 6.07 * rise
  terraces(c, t, time, atlas, sheets[0])
  c.save()
  c.translate(hx, hy)
  c.scale(home, home)
  c.translate(-6, -6)
  c.globalAlpha *= 1 - ramp(t, 0.611, 0.843)
  if (plinths[0]) c.drawImage(plinths[0], 0, 0, 12, 12)
  meadow(c, time, ramp(t, 0.35, 0.611))
  const transfer = ramp(t, 0.378, 0.463)
  gathering(c, time, age, null, 1, t, 1 - transfer)
  c.restore()
  // Decelerate to meet the team just above home, then follow the deck.
  const arrive = ramp(t, 0.33, 0.593)
  const follow = ramp(t, 0.654, 0.882)
  const stationSize = 0.861 + 0.139 * follow + 0.144 * (1 - arrive)
  const deck =
    5.93 +
    bob -
    10.23 * (1 - arrive) -
    3.164 * (arrive - follow) +
    0.346 * Math.sin(pi * ramp(t, 0.553, 0.665))
  const thrust = Math.sin(pi * ramp(t, 0.699, 0.98))
  if (t > 0.335) {
    c.save()
    c.translate(6, deck)
    c.scale(stationSize, stationSize)
    c.translate(-6, -6)
    launch(c, ramp(t, 0.343, 0.958), time, thrust)
    if (plinths[1]) c.drawImage(plinths[1], 0, 0, 12, 12)
    c.restore()
  }
  c.save()
  let rose
  c.globalAlpha = transfer
  // The little cast has the same six destinations. Follow each leap from
  // a receding island all the way to its berth on the approaching deck.
  for (const i of [0, 2, 1, 5, 4, 3]) {
    const [x, y, s] = stages[0][i],
      [u, v, q] = stages[1][i]
    const lag = [0, 0.078, 0.067, 0.135, 0.142, 0.137][i]
    const f = ramp(t, 0.504 + lag, 0.731 + lag)
    const brace = Math.sin(pi * ramp(t, 0.461 + lag, 0.518 + lag))
    const contact = ramp(f, 0.85, 1) * (1 - ramp(t, 0.765 + lag, 0.846 + lag))
    const hop = Math.sin(pi * f)
    const a = mix(hx + (x - 6) * home, 6 + (u - 6) * stationSize, f)
    const b = mix(hy + (y - 6) * home, deck + (v - 6) * stationSize, f) - 1.42 * hop + 0.123 * brace
    const size = mix(s * home, q * stationSize, f)
    const stage = f > 0.538 ? 1 : 0
    const drift = 0.06 * Math.sin(time / 600 + i * 1.76)
    const dy = drift * f
    if (hop > 0.06) halo(c, a, b, hop * 1.23, '#67faff77')
    if (contact > 0) {
      c.save()
      c.globalAlpha *= contact
      halo(c, a, b + 0.8 * size, size * 2.15, '#8effffd9')
      c.restore()
    }
    shadow(c, a, b + size, size * (1 - hop))
    let face = faceFor(i, a, b, stage ? clock : time, stage, null)
    if (t > 0.29 && t < 0.725) face = aim(a, b, 6, 2)
    agent(c, sheets[stage], i, a, b - dy, size, 1, face)
    if (i === 4) rose = [a, b - dy, size]
  }
  c.restore()
  carry(c, t, hx, hy, home, rose, deck, clock)
  const settle = ramp(t, 0.926, 0.982)
  if (settle) {
    c.save()
    c.translate(0, deck - 6)
    c.globalAlpha = settle
    station(c, clock)
    c.restore()
  }
  cloudEdge(c, top)
}
