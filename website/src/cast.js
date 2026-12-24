import { buildCity, commute, highway, elevator, assembleTower, dispatcher } from './city.js'
import { land, stand, flatEnd } from './unfold.js'
import { delivery, meadow, hourglass, ascent, agreement } from './ascent.js'
import { Planet } from './planet.js'
import { crossing, prepareCity, prepareSky, clipApproach } from './crossing.js'
import { clamp, smooth, mix, ramp } from './motion.js'
import { waiting, misstep, middle, cell } from './board.js'
import pieces from './pieces.json'

import { assembly, expressions, poses } from './opening.js'
import { agent, parcel, halo, shadow, trail, twinkle, aim } from './actors.js'

const pi = Math.PI
const blend = (a, b, t) => a.map((v, i) => mix(v, b[i], t))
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
function faceFor(i, x, y, time, islandTime, generation, pointer, trialTime) {
  const see = (u, v, amount) => aim(x, y, u, v, amount)
  const eyes = { blink: Math.sin(pi * ramp((time + i * 1370 + 1820) % 5200, 0, 131)) }
  if (generation === 0) {
    const { a, b, t } = delivery(islandTime)
    Object.assign(eyes, see(a, b, ramp(t, 180 + i * 42, 470 + i * 62) * (1 - ramp(t, 3430, 3860))))
    if (i === 4) {
      const sees = ramp(t, 734, 1570) * (1 - ramp(t, 3900, 4530))
      Object.assign(eyes, { x: sees, y: -0.88 * (1 - sees) })
      eyes.blink = Math.max(eyes.blink, 0.742 * Math.sin(pi * ramp(t, 2530, 2770)))
    }
    if (i === 5 || i === 4) {
      const dt = t - (i === 5 ? 0 : 183)
      eyes.smile = ramp(dt, 3300, 3370) * (1 - ramp(dt, 3660, 3780))
    }
  } else if (generation === 1) {
    const cycle = time % 3600
    if (i === 2) {
      Object.assign(eyes, see(7.21, 4.92, ramp(cycle, 640, 1050) * (1 - ramp(cycle, 2730, 3070))))
      eyes.blink = Math.max(eyes.blink, 0.68 * ramp(cycle, 2630, 2820) * (1 - ramp(cycle, 3000, 3190)))
    } else if (i === 4 || i === 0)
      Object.assign(eyes, see(7.38, 4.05, ramp(cycle, 0, 370) * (1 - ramp(cycle, 1790, 2060))))
  } else if (trialTime === undefined && (i === 1 || i === 2)) {
    Object.assign(eyes, see(i === 2 ? 2.67 : 9.19, 4.41))
  } else if (trialTime !== undefined && i < 3) {
    Object.assign(eyes, see(6, 6.32, ramp(trialTime, 0, 340) * (1 - ramp(trialTime, 2530, 3040))))
    const t = trialTime - i * 112
    eyes.smile = ramp(t, 1930, 2060) * (1 - ramp(t, 2380, 2630))
  }
  if (pointer && Math.hypot(x - pointer[0], y - pointer[1]) < 3.41) {
    Object.assign(eyes, see(...pointer, 1))
    eyes.smile = 0
  }
  return eyes
}
function station(c, time, sheet, solo = false) {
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
  c.globalAlpha *= 0.267
  c.lineWidth = 0.025
  const radius = (tick * 0.85) % 1
  c.beginPath()
  c.ellipse(6, 5.88, 1.37 * radius, 0.67 * radius, 0, 0, pi * 2)
  c.stroke()
  c.restore()
  if (!solo) requests(c, time, 0)
}
// Move the entire row from the station to the city. Rotating around
// the middle ticket keeps its order and spacing as the exit changes.
function requests(c, time, t, trialTime, departure = 0) {
  const turn = ramp(t, 0.215, 0.911)
  const angle = mix(-0.584, -3.518, turn)
  const space = mix(0.795, 0.678, turn)
  const midX = mix(6.793, 8.919, turn)
  const midY = mix(5.154, 5.555, turn) + 0.55 * Math.sin(pi * turn)
  const cycle = (time % 3600) / 3600
  const settle = ramp(t, 0, 0.196)
  const offered = trialTime !== undefined
  const claimed = offered ? ramp(trialTime, 32, 287) : ramp(departure, 0.004, 0.034)
  const tested = offered ? ramp(trialTime, 850, 1710) * ramp(t, 0.588, 0.975) : 0
  c.save()
  // Keep the queue separate from the bright reactor underneath it.
  c.translate(midX, midY)
  c.rotate(angle)
  c.scale(1, 0.375)
  halo(c, 0, 0, 2.214, '#090927e3')
  c.restore()
  for (let i = 0; i < 3; i++) {
    const arrive = i === 2 ? ramp(cycle, 0.05, 0.39) : 1
    const clear = ramp(cycle, 0.845, 1)
    const jam = Math.sin(pi * ramp(cycle, 0.389 + 0.054 * (2 - i), 0.485 + 0.054 * (2 - i))) * (1 - settle)
    const row = (1 - i + ((arrive - 1) * 1.1 + clear) * (1 - settle) + 0.46 * tested) * space
    const x = midX + Math.cos(angle) * row
    const y = midY + Math.sin(angle) * row - 0.127 * jam
    const alpha = mix(i === 0 ? 1 - ramp(clear, 0.46, 0.91) : arrive, 1, settle)
    const collect = i === 0 ? claimed * ramp(t, 0.713, 0.994) : 0
    parcel(c, x, y, 0.452 * (1 - 0.79 * collect), alpha * (1 - collect), 0.138 * jam)
  }
}
function grow(c, p, time, cast, pointer, islandTime, clock) {
  const { plinths, sheets, trialTime, extras, globe, haze: top, city } = cast
  // Pull the camera out along the same axis. The disk shrinks continuously
  // while the far districts and orbit emerge from just outside the frame.
  const reveal = ramp(p, 3.5, 3.592)
  const bob = Math.sin(time / 1670) * 0.05 * (1 - reveal)
  if (reveal > 0) {
    globe.base(c, plinths[3], sheets[1], extras.district)
    if (!plinths[2] || !sheets[2]) {
      globe.front(c, sheets[1])
      return
    }
  }
  if (p > 1 && p < 2) {
    ascent(
      c,
      p - 1,
      time,
      islandTime,
      plinths,
      sheets,
      stages,
      extras.neighbors,
      faceFor,
      station,
      clock,
      top,
    )
    return
  }
  const n = Math.max(0, Math.min(2, Math.floor(p) - 1)),
    next = Math.min(2, n + 1)
  const amount = n === 2 ? 0 : clamp(p - n - 1)
  const rise = ramp(amount, 0.13, 0.86)
  const closeUp =
    trialTime === undefined
      ? 0
      : ramp(trialTime, 101, 1320) *
        (1 - ramp(trialTime, 2190, 3280)) *
        ramp(p, 2.966, 3) *
        (1 - ramp(p, 3, 3.105))
  // Once its foundation is in place the city grows past both sides of
  // the station. The last few streets disappear over the skyline.
  const expansion = ramp(p, 2.213, 3) * (1 - ramp(p, 3.225, 3.46))
  const scale =
    0.101 * closeUp +
    1 +
    0.088 * Math.sin(rise * pi) +
    0.075 * ramp(p, 2, 3) -
    0.821 * reveal +
    expansion * (city.scale - 1.075)
  const shift = bob + closeUp * 0.487
  c.save()
  const center =
    reveal > 0
      ? globe.center
      : [6 + city.dx * expansion + (city.dx ? 0.34 * closeUp : 0), 5.93 + city.dy * expansion]
  c.translate(center[0], center[1] + shift + 0.36 * rise * (1 - rise))
  c.scale(scale, scale)
  c.translate(-6, -6)
  if (pointer && expansion > 0)
    pointer = [6 + (pointer[0] - center[0]) / scale, 6 + (pointer[1] - center[1] - shift) / scale]
  if (p > 2.716 && reveal < 1) {
    c.save()
    c.globalAlpha *= ramp(p, 2.716, 3) * (1 - reveal) * (1 - closeUp * 0.84)
    highway(c, time, sheets[1], city)
    c.restore()
  }
  if (n === 1 && amount && extras.raise && plinths[2]) {
    buildCity(c, extras.raise, plinths[1], plinths[2], amount)
  } else if (!rise || !plinths[next]) {
    const ground = reveal > 0 && extras.distant ? extras.distant : plinths[n]
    if (ground) c.drawImage(ground, 0, 0, 12, 12)
  } else {
    // Replace the surface from below. Follow its depth instead of
    // drawing a horizontal seam across the perspective view.
    const transition = (ground, upper) => {
      if (!ground) return
      c.save()
      c.beginPath()
      const end = upper ? 0 : 12
      c.moveTo(0, end)
      for (let j = 0; j <= 32; j++) {
        const x = j * 0.375
        const y =
          13.8 -
          16 * rise +
          Math.sin(pi * rise) * (0.29 * (x - 6) - 0.12 * Math.abs(x - 6) + 0.11 * Math.sin(2 * x))
        c.lineTo(x, y + (upper ? 0.03 : 0))
      }
      c.lineTo(12, end)
      c.closePath()
      c.clip()
      c.drawImage(ground, 0, 0, 12, 12)
      c.restore()
    }
    transition(plinths[n], true)
    transition(plinths[next], false)
  }
  for (const i of [0, 2, 1, 5, 4, 3]) {
    const lag = [0.15, 0.22, 0.11, 0.08, 0.04, 0][i]
    const u = ramp(amount, lag, 0.82 + lag * 0.78)
    const arc = Math.sin(pi * u)
    let [x, y, s] = blend(stages[n][i], stages[next][i], u)
    const generation = n === 2 ? 2 : u < 0.51 ? n : next
    const rising = n === 1 && i < 3
    if (rising) [x, y, s] = elevator(c, i, amount, stages[1][i], stages[2][i])
    if (generation === 0 && i === 4) {
      const deliveryPose = delivery(islandTime)
      x = deliveryPose.x
      y = deliveryPose.y
      s = deliveryPose.size
    }
    const proximity = pointer ? 1 - ramp(Math.hypot(pointer[0] - x, pointer[1] - y), 0.38, 1.7) : 0
    if (generation !== 2) shadow(c, x, y + s, s)
    const jump = clamp(((islandTime % 5950) - 3200) / 495)
    const hop = i === 5 ? Math.sin(jump * pi) * 1.95 : Math.max(0, Math.sin(time / 900 + i * 3.47)) ** 23
    const flight = (n === 0 ? 1.04 : 1.46) * arc
    const idle =
      generation === 0
        ? i === 4
          ? 0
          : hop * (i === 0 ? 0.34 : 0.17)
        : generation === 1
          ? 0.06 * Math.sin(time / 600 + i * 1.76)
          : 0
    if (!rising) y -= idle + (n === 1 ? 0.37 : 1) * flight + proximity * 0.16
    else y -= idle * (1 - ramp(amount, 0, 0.18)) + proximity * 0.05
    if (generation === 2) {
      // On the direct route Blue waits at the other abutment. If
      // there's a backup, step aside so Sunny can see the courier off.
      if (i === 3) {
        if (trialTime === undefined) {
          const go = ramp(p, 3.006, 3.118)
          x = mix(x, 6 + 5.23 * Math.cos(2.506), go)
          y = mix(y, 5.04 + 2.77 * Math.sin(2.506), go) - 0.364 * Math.sin(pi * go)
          s = mix(s, 0.254, go)
        } else {
          const open = ramp(p, 3, 3.113)
          x += 1.03 * open
          y -= 0.916 * open
          s *= 1 - open
        }
      }
      halo(c, x, y, s * 2.35, pieces[i].color + '55')
    }
    if (n === 1 && i === 5) {
      dispatcher(c, sheets[1], amount, { x: 1, y: 0.3 })
      continue
    }
    if (n === 2 && i === 5) continue
    const face = faceFor(
      i,
      x,
      y,
      generation === 1 ? clock : time,
      islandTime,
      generation,
      pointer,
      trialTime,
    )
    if (n === 1 && (i === 2 || i === 1) && amount > 0.24) {
      const look = ramp(amount, i === 2 ? 0.24 : 0.42, i === 2 ? 0.47 : 0.594)
      Object.assign(face, aim(x, y, i === 1 ? 9.19 : 2.65, 4.4, look))
      y += 0.146 * Math.sin(look * pi)
    }
    if (rising) assembleTower(c, sheets, i, x, y, s, face, amount)
    else agent(c, sheets[generation], i, x, y, s * (1 + 0.07 * proximity), 1, face)
  }
  c.save()
  c.globalAlpha *= 1 - Math.sin(pi * rise)
  const stage = rise < 0.5 ? n : next
  if (stage === 0) meadow(c, islandTime, sheets[0])
  else if (stage === 1) station(c, clock, sheets[1], true)
  else commute(c, time, sheets[1], trialTime, p - 3, n === 1, time - cast.cityStart, requests)
  c.restore()
  if (n === 1) requests(c, clock, amount, trialTime)
  if (p > 1.99) agreement(c, p, clock, trialTime)
  c.restore()
  if (reveal > 0) globe.front(c, sheets[1])
}

export class Cast {
  constructor(canvas, voyage) {
    this.globe = new Planet()
    this.voyage = voyage
    this.extraCtx = voyage.getContext('2d')
    this.extras = {}
    this.prepareCity = prepareCity
    this.trialTime = undefined
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')
    this.layout = 0
    this.current = poses[0]
    this.sheets = []
    this.plinths = []
    this.gazes = pieces.map(() => [0, 0, 0, 0, 0])
    this.cue = 0
    this.start = -10000
    this.pointer = null
  }
  resize() {
    this.frozen = false
    const layout = this.canvas.parentElement.getBoundingClientRect()
    const frame = this.voyage.parentElement.getBoundingClientRect()
    this.view = {
      x: layout.x + layout.width / 2 - frame.x,
      y: layout.y + layout.height / 2 - frame.y,
      unit: layout.width / 12,
      w: frame.width,
      h: frame.height,
    }
    const words = this.canvas.parentElement.previousElementSibling.getBoundingClientRect()
    this.haze =
      words.bottom <= layout.y + 2
        ? Math.min(
            0.907,
            Math.max(-2.401, 6 + (words.bottom - frame.y - this.view.y) / this.view.unit + 0.3),
          )
        : -2.405
    const { w, h, y, unit } = this.view
    const portrait = words.bottom <= layout.y + 2
    const limit = portrait
      ? words.bottom - frame.y + 16
      : this.canvas.closest('.stage').querySelector('header').getBoundingClientRect().bottom - frame.y + 12
    // Keep the stack planted. Only constrain the jump when a wide tablet
    // puts the shuffle control, or a short screen puts the nav, in its path.
    const floor = middle + 2.5 * cell
    const space = floor - 6 + (y - limit) / unit
    const framing = Math.max(0.75, Math.min(1, space / (floor + 0.24)))
    this.opening = { floor, framing, ceiling: floor - space / framing }
    const scale = portrait
      ? Math.min(1.264, (0.59 * w) / (5.23 * unit), Math.max(1.093, (h - limit - 39) / (10.42 * unit)))
      : 1.382
    this.city = {
      scale,
      dx: portrait ? 0 : 0.69,
      dy: Math.min(1.86, Math.max(portrait ? 0.19 : 0.915, 0.07 + (limit - y) / unit + 5.52 * scale)),
    }
    if (this.tracking) return
    const dim = layout.width * 1.4
    const backing = Math.min(1600, Math.round(dim * Math.min(2, window.devicePixelRatio || 1)))
    if (this.canvas.width !== backing || this.canvas.height !== backing) {
      this.canvas.width = this.canvas.height = backing
    }
    const units = this.canvas.width / 16.8
    this.ctx.setTransform(units, 0, 0, units, units * 2.4, this.canvas.height / 2 - 6 * units)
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
    this.held = undefined
    if (!this.layout) this.cue = time + (instant ? 0 : 830)
  }
  camera(p, time, prepare) {
    const c = this.voyage
    const { x, y, w, h, unit } = this.view
    const t = p - 3
    const bridge = t > 0.106 && t < 0.767
    const covered = t >= 0.225 && t <= 0.609
    if (c.hidden === bridge) c.hidden = !bridge
    const into = ramp(t, 0.01, 0.183)
    const out = 1 - ramp(t, 0.668, 0.968)
    const zoom = t < 0.5 ? Math.pow(3.68 / this.city.scale, into) : Math.pow(5.87, out)
    const quality = Math.min(1.25, devicePixelRatio || 1, 1536 / w, 1200 / h)
    if (t > -0.22 && t < 0.106 && this.extras.dusk)
      prepareSky(this.extras.dusk, Math.round(w * quality), Math.round(h * quality))
    let target
    this.canvas.style.visibility = covered ? 'hidden' : ''
    // Build the first orbital backing under the still opaque street.
    // It can remain unchanged until the camera lifts above the deck.
    const wait = covered && !prepare
    if (!wait) {
      if (t > 0 && t < 0.968) {
        const { dx, dy, scale } = this.city
        const [u, v] =
          t < 0.5
            ? [6 + dx + 5.23 * Math.cos(2.35) * scale, 5.93 + dy + (-0.72 + 2.77 * Math.sin(2.35)) * scale]
            : this.globe.join
        const f = t < 0.5 ? into : out
        // The camera pans left with the courier before it reveals the
        // full sphere. Bring Sunny farther into frame on a narrow phone.
        const arrival = t < 0.5 ? 0 : ramp(t, 0.671, 0.798) * (1 - ramp(t, 0.824, 0.946))
        const lead = arrival * mix(1.46, 0.31, clamp((w / h - 0.55) * 1.32))
        const px = (w * (t < 0.5 ? 0.493 : 0.546) - x + (6 - u) * zoom * unit) * f + unit * zoom * lead
        const py = (h * (t < 0.5 ? 0.662 : 0.531) - y + (6 - v) * zoom * unit) * f
        target = { x: x + px, y: y + py, unit: unit * zoom }
        this.tracking = true
        // Render into a viewport-sized backing store so a street keeps
        // the resolution of its own model as we get closer.
        const layer = this.canvas
        layer.style.width = w + 'px'
        layer.style.height = h + 'px'
        layer.style.transform =
          'translate3d(-50%,-50%,0) translate(' + (w / 2 - x) + 'px,' + (h / 2 - y) + 'px)'
        const resolution = t > 0.526 ? Math.min(quality, 1088 / w, 1024 / h) : quality
        if (layer.width !== Math.round(w * resolution) || layer.height !== Math.round(h * resolution)) {
          layer.width = Math.round(w * resolution)
          layer.height = Math.round(h * resolution)
        }
        const { unit: k, x: a, y: b } = target
        this.ctx.setTransform(
          k * resolution,
          0,
          0,
          k * resolution,
          (a - 6 * k) * resolution,
          (b - 6 * k) * resolution,
        )
      } else if (this.tracking) {
        this.tracking = false
        this.canvas.style.cssText = ''
        this.resize()
      }
    }
    if (
      (bridge || (t === 0 && this.extras.dusk)) &&
      (c.width !== Math.round(w * quality) || c.height !== Math.round(h * quality))
    ) {
      c.width = Math.round(w * quality)
      c.height = Math.round(h * quality)
    }
    if (!bridge) return false
    const rail =
      target && t > 0.5
        ? (a, b) => {
            const [x, y] = this.globe.rail(a, b)
            return [
              ((target.x + (x - 6) * target.unit) * c.width) / w,
              ((target.y + (y - 6) * target.unit) * c.height) / h,
            ]
          }
        : null
    crossing(
      this.extraCtx,
      t,
      time,
      this.extras.dusk,
      this.sheets[1],
      agent,
      this.trialTime !== undefined,
      this.trialTime >= 1970,
      rail,
    )
    return wait
  }
  draw(progress, time, paused) {
    const c = this.ctx
    if (!paused && progress === 3 && this.plinths[3] && this.globe.atlas !== this.plinths[3]) {
      this.globe.update(0.51, 0, null, true)
      this.globe.plates(this.plinths[3])
    }
    if (progress > 3.5) this.globe.update(progress - 3, time, this.pointer, paused)
    else this.globe.t = 0
    if (progress > 3.5 && progress <= 3.526 && this.plinths[3]) this.globe.plates(this.plinths[3])
    // The top-down backing plate holds still for this part of the shot.
    // The street, courier and lights still run on the foreground canvas.
    const reuse =
      progress > 3.526 &&
      progress < 3.668 &&
      this.plinths[3] &&
      this.extras.district &&
      this.sheets[1] &&
      this.plinths[2] &&
      this.sheets[2]
    const prepare = reuse && progress <= 3.609
    const covered = this.camera(progress, time, prepare)
    if (reuse && this.frozen) return
    this.frozen = Boolean(reuse)
    if (covered) return
    const shuffle = clamp((time - this.start) / 830)
    if (progress >= 0.82) {
      this.layout = 0
      this.start = -10000
      this.cue = time
      this.held = 0
    } else if (progress === 0) {
      this.cue = time - (this.held ?? time - this.cue)
      this.held = undefined
    } else if (this.held === undefined) {
      // Hold the exact pose where scrolling took over. A mid-air
      // interruption must never trigger the later impact or reaction.
      this.held = Math.max(0, time - this.cue)
    }
    const beat = this.layout === 0 && shuffle === 1 ? misstep(this.held ?? time - this.cue) : null
    this.current = beat
      ? [beat.lead, ...waiting.slice(1)]
      : shuffle < 1
        ? this.prev.map((item, i) => {
            const pos = blend(item, poses[this.layout][i], smooth(shuffle))
            pos[1] -= Math.sin(pi * shuffle) * [0.19, -0.4, 0.15, -0.37, 0.55, 0.3][i]
            pos[2] *= 1 - 0.22 * Math.sin(pi * shuffle)
            return pos
          })
        : poses[this.layout]
    c.save()
    c.resetTransform()
    c.clearRect(0, 0, this.canvas.width, this.canvas.height)
    c.restore()
    // Direct visits should reveal a complete scene. Never flash the
    // pixel characters on an empty backdrop while the chapter decodes.
    if (progress >= flatEnd) {
      const current = Math.min(3, Math.max(0, Math.round(progress) - 1))
      const ready = (i) => this.plinths[i] && (i === 3 || this.sheets[i])
      if (!ready(current)) {
        if (current > 0 && current < 3 && progress < current + 1 && ready(current - 1)) progress = current
        else if (current === 0 && progress < 1) progress = 0.663
        else return
      }
    }
    const pointer = paused ? null : this.pointer
    if (progress > 0.61 && progress < 1) land(c, progress, time, this.extras.bedrock, this.plinths[0])
    if (progress < flatEnd) {
      const { floor, framing, ceiling } = this.opening
      const k = mix(framing, 1, ramp(progress, 0.26, 0.494))
      const cursor = pointer && [6 + (pointer[0] - 6) / k, floor + (pointer[1] - floor) / k]
      if (!paused) this.gazes = expressions(this.current, time, cursor, this.gazes, beat)
      c.save()
      c.translate(6, floor)
      c.scale(k, k)
      c.translate(-6, -floor)
      assembly(
        c,
        this.current,
        this.layout,
        progress,
        time,
        shuffle,
        this.gazes,
        beat,
        this.ready && !this.layout,
        ceiling,
      )
      c.restore()
    }
    if (progress >= flatEnd && progress < 1) stand(c, progress, time, this.sheets[0], stages[0])
    if (progress < 0.963 || this.islandStart === undefined) this.islandStart = time
    if (progress < 2 || this.stationStart === undefined) this.stationStart = time - 1450
    if (progress > 2 && progress < 3) {
      if (this.reviewTime === undefined) this.reviewTime = time - this.stationStart
      this.stationStart = time - this.reviewTime
    } else this.reviewTime = undefined
    if (progress > 1 && progress < 2) {
      if (this.deliveryTime === undefined) this.deliveryTime = time - this.islandStart
      this.islandStart = time - this.deliveryTime
    } else this.deliveryTime = undefined
    const age = time === 0 ? 1590 : time - this.islandStart
    if (this.cityStart === undefined || progress < 3) this.cityStart = time
    if (progress >= 1) {
      const passing = progress > 3.106 && progress < 3.225
      if (passing) {
        c.save()
        clipApproach(c, progress - 3)
      }
      const view = prepare ? 3.625 : progress
      grow(c, view, time, this, pointer, age, time === 0 ? 2020 : time - this.stationStart)
      if (passing) c.restore()
    }
    if (progress > 0.434 && progress <= 1) {
      const f = ramp(progress, 0.431, 0.969)
      const { a, b, sand, t } = delivery(age)
      const x = mix(7.57, a, f) + 0.713 * Math.sin(f * pi)
      const y = mix(4.11, b - 0.162, f) - 2.183 * Math.sin(f * pi)
      const appear = ramp(progress, 0.431, 0.479)
      if (f < 0.973) {
        const strength = appear * (1 - ramp(f, 0.54, 0.973))
        halo(c, x, y, 1.31 * strength, '#ffc752bf')
        twinkle(c, x, y, 0.151 * strength, '#fffaae')
      }
      const show = ramp(f, 0.818, 0.969)
      if (show) hourglass(c, x, y, 0.993 * show, sand, 0.176 * Math.sin(pi * ramp(t, 2530, 2830)))
    }
  }
}
