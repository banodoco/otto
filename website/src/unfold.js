// The completed 5 × 5 plane has the camera angle of the island. Start
// each piece at its exact old footprint, then roll it out of the plane.
import { packed } from './board.js'
import pieces from './pieces.json'
import { agent, halo, pixel, shadow } from './actors.js'
import { clamp, mix, ramp, smooth } from './motion.js'
const { cos, sin, PI } = Math
const rad = PI / 180
const edge = 1.6
const yaw = 32 * rad
const ground = sin(yaw)
export const flatEnd = 0.694
const delays = [0, 0.074, 0.035, 0.092, 0.057, 0.086]

export function land(c, p, time, dry, island) {
  const arrive = ramp(p, 0.61, 0.697)
  const trees = ramp(p, 0.698, 0.869)
  const fall = clamp((p - 0.789) / 0.165)
  if (!arrive || !island) return
  c.save()
  const bob = mix(-0.04, -0.07 + 0.05 * sin(time / 1670), ramp(p, 0.828, 1))
  c.translate(0, bob)
  if (dry && fall < 1) {
    // Root the soil under the board, then let its rock face grow down.
    c.globalAlpha = arrive
    c.save()
    c.translate(0, (1 - arrive) * 0.79)
    c.drawImage(dry, 0, 0, 12, 12)
    c.restore()
    c.globalAlpha = trees
    if (trees > 0) {
      // Hold back only the water curtain. As Blue steps away the first
      // water spills over the lip and accelerates downwards.
      c.beginPath()
      c.rect(0, 0, 12, 12)
      const tip = 7.39 + fall * fall * 4.6
      c.rect(1.57, tip, 2.77, 12 - tip)
      c.clip('evenodd')
      c.drawImage(island, 0, 0, 12, 12)
      if (fall > 0) {
        halo(c, 2.95, 7.63, 0.65 * sin(fall * PI), '#d0fffbb0')
      }
    }
  } else {
    c.globalAlpha = arrive
    c.drawImage(island, 0, 0, 12, 12)
  }
  c.restore()
}

const boundaries = pieces.map((piece) => {
  const span = Math.max(...piece.cells.map(([x]) => x)) + 1
  const lines = []
  for (const [x, y] of piece.cells) {
    const l = x - span / 2,
      t = y - 1
    for (const [dx, dy, u, v, w, h] of [
      [0, 1, l, t + 1, l + 1, t + 1],
      [-1, 0, l, t, l, t + 1],
      [1, 0, l + 1, t + 1, l + 1, t],
      [0, -1, l + 1, t, l, t],
    ]) {
      if (!piece.cells.some(([i, j]) => i === x + dx && j === y + dy)) lines.push([u, v, w, h, dx, dy])
    }
  }
  return lines
})

// Rotate a whole piece about its lowest contact, then let it leap.
// A progressively deeper side is visible as each flat shape stands up.
function hinge(c, i, f, x, y, size, turn, time, sheet, face) {
  const ease = ramp(f, 0.019, 0.803)
  const finalYaw = [-1, 1, -1, 1, 1, -1][i] * 24 * rad
  const roll = (yaw + (turn * PI) / 2) * (1 - ease)
  const side = finalYaw * ease
  const pitch = mix(-58, 20, ramp(f, 0.01, 0.727)) * rad
  const a = cos(roll),
    b = sin(roll)
  const A = cos(side),
    B = sin(side),
    C = cos(pitch),
    D = sin(pitch)
  const xx = a * A,
    xy = b * C - a * B * D,
    xz = a * B * C + b * D
  const yx = -b * A,
    yy = a * C + b * B * D,
    yz = -b * B * C + a * D
  const depth = 0.95 * ramp(f, 0, 0.479)
  const zx = -B * depth,
    zy = -D * A * depth
  const pivot = 1 - ramp(f, 0.044, 0.486)
  const footX = sin((turn * PI) / 2) * (turn === 1 ? 1.5 : 1),
    footY = cos((turn * PI) / 2)
  x += pivot * (-sin(yaw) * edge * (turn === 1 ? 1.5 : 1) - (xx * footX + yx * footY) * size)
  y += pivot * (cos(yaw) * ground * edge * (turn === 1 ? 1.5 : 1) - (xy * footX + yy * footY) * size)
  if (f < 0.814) {
    c.save()
    c.translate(x, y)
    c.scale(size, size)
    c.translate(-zx / 2, -zy / 2)
    c.globalAlpha = 1 - ramp(f, 0.707, 0.814)
    if (depth > 0) {
      for (const [u, v, w, h, nx, ny] of boundaries[i]) {
        if (nx * xz + ny * yz > 0) continue
        const x1 = u * xx + v * yx,
          y1 = u * xy + v * yy
        const x2 = w * xx + h * yx,
          y2 = w * xy + h * yy
        c.beginPath()
        c.moveTo(x1, y1)
        c.lineTo(x1 + zx, y1 + zy)
        c.lineTo(x2 + zx, y2 + zy)
        c.lineTo(x2, y2)
        c.closePath()
        c.fillStyle = pieces[i].color
        c.fill()
        c.fillStyle = nx ? '#231c5e65' : '#311d5f55'
        c.fill()
        c.strokeStyle = '#19153780'
        c.lineWidth = 0.019
        c.stroke()
      }
    }
    c.transform(xx, xy, yx, yy, 0, 0)
    // Keep eyes upright relative to their original pixel orientation.
    const counter = turn * (1 - ease)
    c.rotate((-counter * PI) / 2)
    pixel(c, i, 0, 0, 1, counter, time, [0, -0.55 * sin(f * PI), 0, 0, 0])
    c.restore()
  }
  if (f > 0.659) agent(c, sheet, i, x, y, size, ramp(f, 0.659, 0.763), face)
}

export function stand(c, p, time, sheet, stops) {
  const poses = packed.map(([x, y, turn], i) => {
    const f = clamp((p - flatEnd - delays[i]) / 0.204)
    const walk = smooth(f)
    const [u, v, z] = stops[i]
    const ox = 6 + edge * (x * cos(yaw) - y * sin(yaw))
    const oy = 5.96 + edge * (x * sin(yaw) + y * cos(yaw)) * ground
    const bob = (-0.07 + 0.05 * sin(time / 1670)) * ramp(f, 0.611, 1)
    const s = mix(edge, z, ramp(f, 0, 0.657))
    const height = sin(PI * walk) * [2.26, 1.31, 1.127, 1.532, 0.55, 1.383][i]
    const curve = [-0.14, -0.38, 0.094, 0.315, 0.186, 0.265][i] * sin(walk * PI)
    return { i, f, turn, s, ox, oy, x: mix(ox, u, walk) + curve, y: mix(oy, v, walk) + bob, height }
  })
  // Movers are always painted in front of their empty sockets.
  poses.sort((a, b) => a.height + a.y * 0.071 - (b.height + b.y * 0.071))
  for (const { i, f, turn, s, x, y, height } of poses) {
    if (f > 0) shadow(c, x, y + s, s * ramp(f, 0, 0.657))
    const landing = 0.087 * sin(PI * ramp(f, 0.878, 1))
    hinge(c, i, f, x, y - height + landing, s, turn, time, sheet, {
      x: i === 3 ? 0.64 : 0,
      y: i === 3 ? 1 : 0,
      blink: sin(PI * ramp(f, 0.843, 0.997)),
    })
  }
}
