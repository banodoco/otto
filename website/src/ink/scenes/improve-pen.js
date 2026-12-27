// Ground shadows, edges and the few marks the crews have in common.
const { sin, cos, PI, hypot } = Math

export function shadow(p, x, y, w, h = w * .21, tilt = -.04) {
  p.group(x, y, tilt, 1, () => {
    p.oval(2, 0, w, h, '#71431c21', 0, 1, 0)
    const n = Math.round(w * .47)
    for (let i = 0; i < n; i++) {
      const q = (i + .5) / n, a = w * (q * 2 - 1), b = h * (.72 * sin(q * PI) + .21)
      p.line([a - b * 1.1 + sin(i), b, a + b * 1.53 + cos(i), -b], .9 + .27 * sin(i * 6.7), '#402715a6')
    }
  })
}

export function shade(p, d, fill, w = 3, size = 4, angle = -.94, color = '#331d1280') {
  p.shape(d, fill, w)
  p.hatch(d, size, angle, Math.min(1.38, size * .29), color)
}

export function pulse(p, t, a, b, rise = .12, fall = .21) {
  return p.ease(t, a, rise) - p.ease(t, b, fall)
}

export function blink(p, s, delay) {
  return s.still ? 0 : pulse(p, (s.t + delay) % (4.38 + delay * .33), 3.97, 4.04, .066, .105)
}

export function rays(p, x, y, angle, size) {
  if (size <= .02) return
  p.group(x, y, angle, size, () => p.line('M-6 -4 L-15 -15 M0 -8 Q0 -11 1 -24 M6 -5 L15 -18', 3.25))
}

// Aiming in the plane of the face keeps a glance connected to a prop
// even while its owner is leaning away.
export function gaze(p, x, y, r, a, u, v, blink, brow = 0, lid = 0) {
  const d = Math.max(26, hypot(u - x, v - y))
  const dx = ((u - x) * cos(a) + (v - y) * sin(a)) / d
  const dy = ((v - y) * cos(a) - (u - x) * sin(a)) / d
  p.group(x + 4 * dx, y + 3 * dy, a, r / 14, () => {
    p.eyes(0, 0, 14, dx, dy, blink, lid)
    for (const k of [-1, 1]) {
      p.group(k * 14, -19 - k * brow * 4 + lid * 6 + blink * 2, k * (.16 - lid * .22), 1, () =>
        p.line('M-8 1 Q-3 -5 7 -1', 2.8))
    }
  })
}

export function grip(p, x, y, angle, size = 1) {
  p.group(x, y, angle, size, () => {
    p.shape('M-10 2 C-12 -6 -6 -11 2 -10 Q13 -10 9 -3 Q13 1 9 5 Q10 12 1 11 Q-9 10 -10 2Z', p.C.white, 3.5)
    p.line('M2 -3 L9 -3 M3 4 L9 4', 2.1)
  })
}

export function pencil(p, x, y, angle, size, color) {
  p.group(x, y, angle, size, () => {
    p.shape('M-5 -68 Q0 -71 6 -68 L6 -12 L0 0 L-5 -12 Z', color, 3.5)
    p.shape('M-5 -60 L-5 -68 Q0 -71 6 -68 L6 -60 Z', p.C.coral, 2.2)
    p.line('M-5 -56 L6 -56 M-1 -54 L-2 -15', 1.74, '#45200991')
    p.shape('M-5 -12 Q-2 -10 1 -12 Q4 -10 6 -12 L0 0 Z', p.C.stone, 2.5)
    p.line([1, -3, 0, 0], 3.84)
  })
}

export function grass(p, x, y, k = 1) {
  p.group(x, y, 0, k, () => {
    p.oval(0, 2, 23, 3, '#4e3a2438', 0, 1, 0)
    for (const w of [6.9, 2.6]) {
      p.line('M-13 0 Q-16 -8 -22 -9 M-5 0 Q-9 -17 -16 -18 M1 -2 Q3 -20 11 -23 M9 -1 Q13 -11 22 -12', w, w > 6 ? '#d2ca73' : p.C.ink)
    }
  })
}
