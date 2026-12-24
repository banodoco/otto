// These pieces exactly tile a five-by-five board. The order follows pieces.json.
// PPMMM    VPPMO    VVVOO    YYBOO    YYBBB
export const packed = [
  [1, -1.5, 0],
  [-1.5, 1.5, 0],
  [-1, -0.5, 2],
  [1, 1.5, 0],
  [-1, -1.5, 0],
  [1.5, 0, 1],
]

// Relative to a common 12-unit view. The waiting team already occupies
// 21 cells of the square. A quarter turn leaves the lead perched on the
// right shoulder instead of filling the last four.
export const cell = 1.48
export const middle = 7.57
export const waiting = packed.map(([x, y, angle], i) => [
  6 + x * cell,
  i ? middle + y * cell : 1.52,
  cell,
  angle,
])

export function misstep(time) {
  const t = Math.max(0, time) % 10300
  function ease(start, end) {
    const k = Math.max(0, Math.min(1, (t - start) / (end - start)))
    return k * k * (3 - 2 * k)
  }
  const spin = ease(1230, 1530) - ease(2930, 3490)
  const plunge = Math.min(1, Math.max(0, (t - 1440) / 270)) ** 2
  const contact = plunge - ease(2880, 3050)
  const rebound = Math.sin(Math.PI * ease(1710, 1930))
  const approach = ease(0, 1180) - ease(1220, 1440)
  const nudge = ease(2640, 2880) - ease(2880, 2980)
  const spring = 0.17 * nudge - 0.13 * Math.sin(Math.PI * ease(2970, 3180))
  const tilt = 0.051 * Math.sin(Math.PI * ease(2050, 2530))
  const angle = spin - tilt - 0.045 * Math.sin(Math.PI * ease(1060, 1230))
  const x = waiting[0][0] + 0.5 * cell * spin - tilt * 3
  const y =
    waiting[0][1] +
    1.21 * approach +
    0.65 * spin +
    (middle - 3 * cell - waiting[0][1] - 0.65) * contact -
    0.15 * rebound -
    tilt * 1.6 +
    spring -
    0.51 * Math.sin(Math.PI * ease(2910, 3510)) +
    0.09 * Math.sin(Math.PI * ease(3510, 4030))
  return {
    t,
    lead: [x, y, cell, angle],
    spin,
    spring,
    impact: 0.075 * Math.sin(Math.PI * ease(1710, 1890)),
  }
}
