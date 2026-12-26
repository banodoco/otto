import { buildCity, commute, highway, elevator, assembleTower, dispatcher } from './city.js'
import { land, stand, flatEnd } from './unfold.js'
import { meadow, ascent } from './ascent.js'
import { gathering, meadowSpots } from './gathering.js'
import { station, stationMove, stationSpots, attend } from './review.js'
import { readingTime, linkedTime, processState, departingReview } from './timing.js'
import { workflow } from './workflow.js'
import { Planet } from './planet.js'
import { crossing, crossingStill, prepareCity, prepareSky, clipApproach } from './crossing.js'
import { clamp, smooth, mix, ramp } from './motion.js'
import { waiting, misstep, middle, cell } from './board.js'
import pieces from './pieces.json'

import { assembly, expressions, poses } from './opening.js'
import { agent, halo, shadow, twinkle, aim } from './actors.js'

const pi = Math.PI
const blend = (a, b, t) => a.map((v, i) => mix(v, b[i], t))
const stages = [
  meadowSpots,
  stationSpots,
  [
    [6, 1.78, 0.85],
    [2.65, 4.41, 0.7],
    [9.19, 4.42, 0.71],
    [9.263, 6.273, 0.464],
    [2.737, 6.273, 0.476],
    [8.95, 6.47, 0.38],
  ],
]
function faceFor(i, x, y, time, generation, pointer, state) {
  const see = (u, v, amount) => aim(x, y, u, v, amount)
  const eyes = { blink: Math.sin(pi * ramp((time + i * 1370 + 1820) % 5200, 0, 131)) }
  if (generation === 0) {
    Object.assign(eyes, see(6, 2.38))
  } else if (generation === 1) {
    attend(i, x, y, time, eyes)
  } else if (state) {
    const { x: u, scan, check, t } = state
    Object.assign(eyes, see(mix(u, 6, scan), mix(6.217, 4.811, scan)))
    const beat = t - i * 112
    eyes.smile = check * ramp(beat, 2770, 3020) * (1 - ramp(beat, 3510, 3790))
  }
  if (pointer && Math.hypot(x - pointer[0], y - pointer[1]) < 3.41) {
    Object.assign(eyes, see(...pointer, 1))
    eyes.smile = 0
  }
  return eyes
}
function grow(c, p, time, cast, pointer, islandTime, clock) {
  // The crews keep changing shifts in the central district even when
  // the camera has pulled back to reveal the rest of the world.
  const processAge =
    p > 3.5
      ? 6420 + Math.max(0, cast.globe.age)
      : time === 0
        ? linkedTime
        : Math.max(0, time - cast.cityStart)
  const state = p > 2 ? processState(processAge) : null
  const { plinths, sheets, extras, globe, haze: top, city } = cast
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
  if (p === 1) {
    c.save()
    c.translate(0, bob - 0.07)
    if (plinths[0]) c.drawImage(plinths[0], 0, 0, 12, 12)
    meadow(c, time)
    gathering(c, time, islandTime, pointer)
    c.restore()
    return
  }
  const n = Math.max(0, Math.min(2, Math.floor(p) - 1)),
    next = Math.min(2, n + 1)
  const amount = n === 2 ? 0 : clamp(p - n - 1)
  const rise = ramp(amount, 0.13, 0.86)
  // Once its foundation is in place the city grows past both sides of
  // the station. The last few streets disappear over the skyline.
  const expansion = ramp(p, 2.213, 3) * (1 - ramp(p, 3.225, 3.46))
  const scale =
    1 +
    0.088 * Math.sin(rise * pi) +
    0.075 * ramp(p, 2, 3) -
    0.821 * reveal +
    expansion * (city.scale - 1.075)
  c.save()
  const center = reveal > 0 ? globe.center : [6 + city.dx * expansion, 5.93 + city.dy * expansion]
  c.translate(center[0], center[1] + bob + 0.36 * rise * (1 - rise))
  c.scale(scale, scale)
  c.translate(-6, -6)
  if (pointer && expansion > 0)
    pointer = [6 + (pointer[0] - center[0]) / scale, 6 + (pointer[1] - center[1] - bob) / scale]
  if (p > 2.716 && reveal < 1) {
    c.save()
    c.globalAlpha *= ramp(p, 2.716, 3) * (1 - reveal)
    highway(c, time, sheets[1], city)
    c.restore()
  }
  if (n === 1 && amount && extras.raise && plinths[2]) {
    buildCity(c, extras.raise, plinths[1], plinths[2], amount)
  } else if (!rise || !plinths[next]) {
    // The full street texture is for the dive. At a distance use the
    // prefiltered texture if it has enough pixels for this canvas.
    const overhead = reveal > 0 || (p === 3 && c.canvas.width <= 1152)
    const ground = overhead && extras.distant ? extras.distant : plinths[n]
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
    if (n === 2 && i >= 3) continue
    const lag = [0.15, 0.22, 0.11, 0.08, 0.04, 0][i]
    const u =
      i === 4
        ? ramp(amount, 0.007, 0.582)
        : i === 3
          ? ramp(amount, 0.16, 0.805)
          : ramp(amount, lag, 0.82 + lag * 0.78)
    const arc = Math.sin(pi * u)
    let [x, y, s] = blend(stages[n][i], stages[next][i], u)
    const generation = n === 2 ? 2 : i >= 3 || u < 0.51 ? n : next
    const rising = n === 1 && i < 3
    if (rising) [x, y, s] = elevator(c, i, amount, stages[1][i], stages[2][i])
    const [sx, sy, lean] = n === 1 ? stationMove(i, clock) : [0, 0, 0]
    const departure = 1 - ramp(amount, 0, 0.181)
    // Rose clears the left pad first. Route Blue in front of the
    // other three pads, to the other end of the new railway.
    if (i === 4) {
      x -= 0.927 * arc
      y += 0.983 * arc
    }
    if (i === 3) y += 1.373 * arc
    const proximity = pointer ? 1 - ramp(Math.hypot(pointer[0] - x, pointer[1] - y), 0.38, 1.7) : 0
    if (generation !== 2) shadow(c, x, y + s, s)
    const flight = 1.46 * arc
    const idle = generation === 1 ? 0.06 * Math.sin(time / 600 + i * 1.76) : 0
    if (!rising) y -= idle + (n === 1 ? 0.37 : 1) * flight + proximity * 0.16
    else y -= idle * (1 - ramp(amount, 0, 0.18)) + proximity * 0.05
    x += departure * sx
    y += departure * sy
    if (generation === 2) {
      if (i === 0 && p > 3.003 && p < 3.25) {
        const takeoff = ramp(p, 3.012, 3.163)
        x = mix(x, 2.38, takeoff)
        y = mix(y, 5.384, takeoff) - 1.21 * Math.sin(pi * takeoff)
        s = mix(s, 0.62, takeoff)
      }
      halo(c, x, y, s * 2.35, pieces[i].color + '55')
    }
    if (n === 1 && i === 5) {
      dispatcher(c, sheets[1], amount, { x: 1, y: 0.3 })
      continue
    }
    const face = faceFor(i, x, y, generation === 1 ? clock : time, generation, pointer, state)
    if (n === 1 && (i === 2 || i === 1) && amount > 0.24) {
      const look = ramp(amount, i === 2 ? 0.24 : 0.42, i === 2 ? 0.47 : 0.594)
      Object.assign(face, aim(x, y, i === 1 ? 9.19 : 2.65, 4.4, look))
      y += 0.146 * Math.sin(look * pi)
    }
    if (lean && departure) {
      c.save()
      c.translate(x, y + s)
      c.rotate(lean * departure)
      c.translate(-x, -y - s)
    }
    if (rising) assembleTower(c, sheets, i, x, y, s, face, amount)
    else
      agent(
        c,
        sheets[generation],
        i,
        x,
        y,
        s * (1 + 0.07 * proximity),
        n === 1 && i >= 3 ? 1 - ramp(amount, 0.737, 0.886) : 1,
        face,
      )
    if (lean && departure) c.restore()
  }
  if (n === 1 && amount < 0.56) station(c, clock, amount, time === 0)
  if (n === 2 || amount > 0.56) {
    c.save()
    c.globalAlpha *= ramp(p, 2.526, 2.906)
    commute(c, time, sheets[1], p - 3, n === 1, processAge)
    c.restore()
  }
  if (p > 2.23 && (p < 3.3 || reveal > 0)) workflow(c, sheets[1], p, processAge, time, reveal > 0)
  c.restore()
  if (reveal > 0) globe.front(c, sheets[1])
}

export function streetCoversFrame(p) {
  return p >= 3.225 && p <= 3.609
}

export class Cast {
  constructor(canvas, voyage) {
    this.globe = new Planet()
    this.voyage = voyage
    this.extraCtx = voyage.getContext('2d')
    this.extras = {}
    this.prepareCity = prepareCity
    this.canvas = canvas
    this.ctx = canvas.getContext('2d')
    this.layout = 0
    this.current = poses[0]
    this.sheets = []
    this.plinths = []
    this.gazes = pieces.map(() => [0, 0, 0, 0, 0])
    this.cue = 0
    this.start = -10000
    this.sentAt = Infinity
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
        ? Math.min(0.907, Math.max(-2.401, 6 + (words.bottom - frame.y - this.view.y) / this.view.unit + 0.3))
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
  sendRequest(time) {
    this.sentAt = Math.max(time, this.start + 832)
  }
  shuffle(time, instant) {
    this.layout = (this.layout + 1) % poses.length
    this.prev = this.current
    this.start = instant ? -10000 : time
    if (this.layout && !instant) this.sendRequest(time)
    else this.sentAt = Infinity
    this.held = undefined
    if (!this.layout) this.cue = time + (instant ? 0 : 830)
  }
  camera(p, time, prepare) {
    const c = this.voyage
    const { x, y, w, h, unit } = this.view
    const t = p - 3
    const bridge = t > 0.106 && t < 0.767
    const covered = streetCoversFrame(p)
    if (c.hidden === bridge) c.hidden = !bridge
    const into = ramp(t, 0.01, 0.183)
    const out = 1 - ramp(t, 0.668, 0.968)
    const zoom = t < 0.5 ? Math.pow(3.68 / this.city.scale, into) : Math.pow(5.87, out)
    const light = this.lightweight && w > 1152
    const quality = Math.min(
      1.25,
      devicePixelRatio || 1,
      (light ? 1216 : 1536) / w,
      (light ? 1080 : 1200) / h,
    )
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
        const resolution = t > 0.526 ? Math.min(quality, (light ? 930 : 1088) / w, 1024 / h) : quality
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
    crossing(this.extraCtx, t, time, this.extras.dusk, this.sheets[1], agent, rail)
    return wait
  }
  draw(progress, time, paused, chapterStill) {
    const c = this.ctx
    if (!paused && progress === 3 && this.plinths[3] && this.globe.atlas !== this.plinths[3]) {
      this.globe.update(0.51, 0, null, true)
      this.globe.plates(this.plinths[3])
    }
    if (progress > 3.5)
      this.globe.update(progress - 3, chapterStill ? 0 : time, this.pointer, paused, chapterStill)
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
    // On wide tablets and short phones the caption can end immediately
    // above the page. Pull back around the foot of the waterfall so the
    // plan has room to glow. Keep the change continuous in both directions.
    let pointer = paused ? null : this.pointer
    const meadowFrame =
      this.haze > -1.84 && progress > 0.6 && progress < 1.36
        ? ramp(progress, 0.6, 0.924) * (1 - ramp(progress, 1, 1.36))
        : 0
    if (meadowFrame) {
      const k = 1 - Math.max(0, this.haze + 0.32) * 0.087 * meadowFrame
      c.save()
      c.translate(6, 12)
      c.scale(k, k)
      c.translate(-6, -12)
      if (pointer) pointer = [6 + (pointer[0] - 6) / k, 12 + (pointer[1] - 12) / k]
    }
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
        time - this.sentAt,
      )
      c.restore()
    }
    if (progress >= flatEnd && progress < 1) {
      c.save()
      c.globalAlpha = 1 - ramp(progress, 0.947, 1)
      stand(c, progress, time, this.sheets[0], stages[0])
      c.restore()
    }
    if (progress < 0.963 || this.islandStart === undefined) this.islandStart = time
    let view = progress
    if (progress < 1.967 || this.stationStart === undefined) this.stationStart = time - 555
    if (progress > 2 && progress < 3) {
      if (this.reviewTime === undefined) this.reviewTime = this.departure = time - this.stationStart
      const { clock, lift } = departingReview(this.departure, this.reviewTime, progress - 2)
      this.reviewTime = clock
      this.stationStart = time - clock
      view = 2 + lift
    } else this.reviewTime = undefined
    if (progress > 1 && progress < 2) {
      if (this.deliveryTime === undefined) this.deliveryTime = time - this.islandStart
      this.islandStart = time - this.deliveryTime
    } else this.deliveryTime = undefined
    const demoTime = chapterStill && progress >= 1 ? 0 : time
    const age = demoTime === 0 ? 2660 : time - this.islandStart
    if (this.cityStart === undefined || progress < 2.914) this.cityStart = time
    // Let the first change through before the camera dives toward it.
    if (progress > 3) this.cityStart = Math.min(this.cityStart, time - linkedTime * ramp(progress, 3, 3.072))
    if (progress >= 1) {
      const passing = progress > 3.106 && progress < 3.225
      if (passing) {
        c.save()
        clipApproach(c, progress - 3)
      }
      const still = chapterStill && progress === 4
      if (still) {
        c.save()
        c.translate(0.816, 0)
        c.scale(0.864, 0.864)
      }
      grow(
        c,
        prepare ? 3.625 : view,
        demoTime,
        this,
        pointer,
        age,
        demoTime === 0 ? readingTime : time - this.stationStart,
      )
      if (passing || still) c.restore()
      if (still) crossingStill(c, this.sheets[1], agent)
    }
    // A spark from the last cell illuminates the page.
    if (progress > 0.434 && progress < 1) {
      const f = ramp(progress, 0.431, 0.895)
      const x = mix(7.57, 6, f) + 0.713 * Math.sin(f * pi)
      const y = mix(4.11, 4.37, f) - 2.183 * Math.sin(f * pi)
      if (f < 1) {
        const strength = ramp(progress, 0.431, 0.479) * (1 - ramp(f, 0.791, 1))
        halo(c, x, y, 1.31 * strength, '#ffc752bf')
        twinkle(c, x, y, 0.151 * strength, '#fffaae')
      }
      if (progress > 0.785) {
        c.save()
        c.translate(0, -0.07 + 0.05 * Math.sin(time / 1670))
        gathering(c, time, Math.max(0, age), null, progress, 0, ramp(progress, 0.947, 1))
        c.restore()
      }
    }
    if (meadowFrame) {
      c.restore()
      // Let the last sparks disappear into the sky below the text.
      c.save()
      const edge = c.createLinearGradient(0, this.haze - 0.12, 0, this.haze + 0.55)
      edge.addColorStop(0, '#000')
      edge.addColorStop(1, '#0000')
      c.globalCompositeOperation = 'destination-out'
      c.globalAlpha = meadowFrame
      c.fillStyle = edge
      c.fillRect(-2.41, -2.41, 16.82, this.haze + 2.98)
      c.restore()
    }
  }
}
