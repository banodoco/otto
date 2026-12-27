// The same review guide can reach any one of the six neighborhoods.
// Leave the new checkpoint on that roof. Everyone else keeps working.
import { agent, halo, shadow, twinkle } from './actors.js'
import { dispatchGuide } from './guide.js'
import { folio } from './folio.js'
import { ramp, mix } from './motion.js'
import pieces from './pieces.json'

const { sin, PI } = Math
const teammate = [3, 4, 5, 1, 2, 0]
const pulse = (t, a, b) => sin(PI * ramp(t, a, b))

function dock(c, span, color, start) {
  c.save()
  const w = span * 0.5
  c.scale(1, start)
  c.beginPath()
  c.moveTo(-w - 0.09, 0)
  c.lineTo(-w + 0.14, 0.22)
  c.lineTo(w - 0.14, 0.22)
  c.lineTo(w + 0.09, 0)
  c.fillStyle = '#090d25'
  c.fill()
  c.fillStyle = '#121c37'
  c.fillRect(-w, -0.084, span, 0.195)
  c.fillStyle = '#465982'
  c.fillRect(-w, -0.118, span, 0.044)
  c.fillStyle = color
  c.fillRect(-w, 0.044, span, 0.033)
  for (const dir of [-1, 1]) {
    c.fillStyle = '#d7feff'
    c.fillRect(dir * (w - 0.091) - 0.038, -0.061, 0.076, 0.082)
  }
  c.restore()
}

// A little cantilever opens over the district. The sign that leaves the
// tower becomes the lintel. Its two roles now belong to the local pair.
function checkpoint(c, sheet, i, age, size, ready, point, detail, selected) {
  const pair = [i, teammate[i]]
  const sign = ramp(age, 847, 1480)
  const showFile = ramp(age, 1640, 2040) * (1 - ramp(age, 4050, 4390))
  const pass = ramp(age, 2050, 2880)
  const open = ramp(age, 2880, 3200) * (1 - ramp(age, 3890, 4110))
  const win = ramp(age, 3670, 3930)
  const height = 0.928 * sign
  const slide = ramp(age, 585, 1370)
  const color = pieces[i].color
  const light = win > 0.45 ? '#84ffca' : '#ffc878'
  c.save()
  c.translate(...point)
  c.scale(size, size)
  halo(c, 0, -0.955, 2.78, '#060621fc')
  halo(c, 0, -0.668, 2.24, '#060924ef')
  if (slide) {
    dock(c, 1.078 + 3.121 * slide, color, ready)
    for (const dir of [-1, 1]) {
      const x = dir * 0.92
      c.fillStyle = '#0a1332'
      c.fillRect(x - 0.081, -height, 0.162, height)
      c.fillStyle = '#455d83'
      c.fillRect(x - 0.061, -height, 0.122, height)
      c.fillStyle = light
      c.fillRect(x - 0.016, -height, 0.032, height)
    }
  }
  for (const dir of [-1, 1]) {
    const id = pair[dir > 0 ? 1 : 0]
    const x = dir * (1.493 * slide - 0.118 * open)
    const jump = pulse(age, 3870 + 80 * dir, 4220 + 80 * dir)
    const y = -0.507 - 0.22 * jump - 0.251 * sin(PI * slide)
    shadow(c, x, 0, 0.498)
    c.save()
    c.translate(x, y)
    c.rotate(dir * 0.116 * open - dir * 0.108 * pulse(age, 1130, 1650))
    agent(c, sheet, id, 0, 0, 0.428, dir > 0 ? slide : 1, { x: -dir, y: -0.637 * (1 - showFile), smile: win })
    c.restore()
  }
  if (showFile > 0 && detail) {
    const x = mix(-0.769, 0.737, pass) - 0.304 * open
    const y = -0.53 - 0.183 * sin(pass * PI)
    halo(c, x, y, 0.844, '#060626de')
    folio(c, x, y, (0.762 + 0.14 * open) * showFile, 0.12, 'code', 0.073 * (pass - 0.5), -0.061, open, win)
  }
  if (!detail) {
    // At city scale leave the same two-colored sign lit. No tiny type.
    c.fillStyle = '#090d27'
    c.fillRect(-1.152, -1.78, 2.304, 0.882)
    c.strokeStyle = selected ? '#ffefac' : '#63efcd'
    c.lineWidth = 0.089
    c.strokeRect(-1.152, -1.78, 2.304, 0.882)
    for (const dir of [-1, 1]) {
      c.fillStyle = pieces[pair[dir > 0 ? 1 : 0]].color
      c.fillRect(dir * 0.648 - 0.25, -1.602, 0.5, 0.485)
    }
    c.fillStyle = '#83ffd3'
    c.fillRect(-0.24, -1.401, 0.48, 0.121)
  } else if (age >= 1480) {
    c.save()
    c.translate(0, -1.621)
    dispatchGuide(
      c,
      pass,
      1.016,
      pair.map((j) => pieces[j].color),
      0,
    )
    const spark = pulse(age, 3670, 4410)
    if (spark) twinkle(c, 1.13, -0.619, 0.117 * spark, '#fffada')
    c.restore()
  }
  c.restore()
}

function arrival(c, sheet, scene, i, focus, still) {
  const dt = scene.since(i)
  const { preview, instant } = scene.shared[i]
  const seated = still || (scene.paused && instant)
  const age = seated && scene.latest === i ? 3480 : dt
  const [x, y] = scene.hubs[i]
  const [a, b] = scene.center
  const vivid = scene.latest === i && !(seated && scene.hover >= 0 && scene.hover !== i)
  const rise = ramp(age, 414, 1080)
  const settle = 1 - ramp(age, 4510, 5280)
  const detail = Math.max(vivid ? settle : 0, focus * 0.783 * (1 - settle))
  const size = mix(0.319, still && i === 5 ? 0.941 : 1.078, detail)
  // The far roofs open toward the middle so their signs stay inside
  // the planet's silhouette, clear of the keyboard focus ring.
  const hill = y < 4
  const anchor = [
    mix(x, 6, (hill ? 0.215 : 0.152) * detail),
    mix(y, 6, (hill ? 0.302 : 0.163) * detail) + 0.42 * size,
  ]
  if (age > 410) {
    // The pair keeps working after the first delivery. Coming back to
    // the same district reveals another review already underway.
    const shift = (scene.time + 921 * i) % 5120
    const work = age < 5280 ? age : seated ? 3480 : 1510 + shift
    checkpoint(c, sheet, i, work, mix(0.607, size, rise), rise, anchor, detail > 0.14, vivid)
  }
  if (age < 1480 && vivid) {
    const p = ramp(age, 39, 1480)
    const up = sin(PI * p)
    const lifted = ramp(age, 0, 195) * (1 - ramp(age, 1070, 1480))
    const turn = mix(-0.0425 * preview, (p - 0.75) * 0.225 * lifted, ramp(age, 0, 320))
    const u = mix(a, anchor[0], p)
    const v = mix(b - preview * 0.587, anchor[1] - size * 1.621, p) - up * 0.781
    c.save()
    c.translate(u, v)
    const back = mix(preview * 0.812, 1, ramp(age, 0, 230)) * (1 - ramp(age, 960, 1420))
    halo(c, 0, 0, 2.672 * back, '#03031cfd')
    halo(c, 0, 0, 1.61 * back, '#ffc671ad')
    const pair = p > 0.697 ? [pieces[i].color, pieces[teammate[i]].color] : undefined
    const start = mix(0.16, 1.081, preview)
    dispatchGuide(c, 0, mix(start, 1.016 * size, ramp(age, 0, 274)) + 0.381 * up, pair, turn)
    c.restore()
  }
}

export function districts(c, sheet, scene) {
  const { hubs, time, hover, latest, still, receding } = scene
  const age = scene.since(latest)
  const show = ramp(scene.t, 0.982, 0.998)
  if (!show) return
  const gaze = scene.attention(hover)
  const preview = Math.max(
    scene.shared[hover] ? 0 : gaze,
    scene.shared[receding] ? 0 : scene.attention(receding),
  )
  scene.preview = age > 5110 ? preview : 0
  const awake = still || scene.welcome === undefined ? 1 : ramp(time - scene.welcome, 2300, 3110)
  const intro = Math.max(gaze, awake, latest >= 0 ? 1 : 0)
  if (!intro) return
  c.save()
  c.globalAlpha *= show
  // Other districts carry on as usual. Lift the chosen crew from the
  // surface, above the rest of the traffic, without moving the camera.
  const emphasis = latest >= 0 && age < 5150 ? ramp(age, 0, 440) * (1 - ramp(age, 4230, 5150)) : 0
  if (emphasis > 0) {
    c.save()
    c.globalAlpha *= emphasis
    const dusk = c.createRadialGradient(6, 6, 3.361, 6, 6, 5.207)
    dusk.addColorStop(0, '#02062574')
    dusk.addColorStop(0.691, '#02062555')
    dusk.addColorStop(1, '#02062500')
    c.fillStyle = dusk
    c.fillRect(0, 0, 12, 12)
    c.restore()
  }
  for (const [i, [x, y]] of hubs.entries()) {
    if (scene.shared[i] && (scene.since(i) > 410 || i !== latest)) continue
    const here = scene.attention(i)
    const s = 0.203 + 0.167 * here
    const bob = 0.049 * sin(time / 623 + i * 14)
    const eye = pulse((time + i * 711) % 4818, 0, 118)
    const greet = pulse(time - scene.hoverAt, 0, 431) * here
    c.save()
    c.globalAlpha *= Math.max(awake, here, latest >= 0 ? 1 : 0) * (1 - 0.5 * emphasis)
    c.translate(x, y - 0.113 + bob)
    halo(c, 0, 0, 0.769 + here * 0.52, '#000226f2')
    dock(c, 1.023 + 0.521 * here, pieces[i].color, 0.892)
    agent(c, sheet, i, 0, -0.267 - 0.155 * here - 0.132 * greet, s, 1, {
      x: (6 - x) * 0.187,
      blink: eye,
      smile: greet,
    })
    c.restore()
  }
  for (let i = 0; i < hubs.length; i++) {
    if (i === latest || !scene.shared[i] || i === hover) continue
    arrival(c, sheet, scene, i, scene.attention(i), still)
  }
  if (latest >= 0) arrival(c, sheet, scene, latest, scene.attention(latest), still)
  if (hover >= 0 && hover !== latest && scene.shared[hover]) arrival(c, sheet, scene, hover, gaze, still)
  if (scene.preview > 0) {
    c.save()
    c.translate(scene.center[0], scene.center[1] - 0.587 * preview)
    c.globalAlpha *= preview
    halo(c, 0, 0, 2.007, '#000427f3')
    dispatchGuide(c, 0.38, 1.081 * preview)
    c.restore()
  }
  c.restore()
}
