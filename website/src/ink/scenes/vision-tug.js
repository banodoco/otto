// The sketch in vision.md. Origin at the waterline, bow to port of the page.
// The hull goes a little below the surface so a foreground wave can lap at it.
export function drawTug(p, x, y, scale = 1, { q = 1, angle = 0, puff = 1 } = {}) {
  if (q <= 0) return
  const { C, line, shape, oval, ramp, group } = p
  const stroke = (start, duration) => ramp(q, start, duration)

  group(x, y, angle, scale, () => {
    const hull = 'M-55 -25 Q-19 -19 12 -18 Q34 -17 55 -20 L43 7 Q2 12 -41 7 Q-51 -6 -55 -25 Z'
    const cabin = 'M-26 -21 L-24 -47 Q2 -47 29 -45 L28 -18 Q2 -17 -26 -21 Z'
    const chimney = 'M-7 -47 L-5 -80 L15 -79 L13 -46 Z'
    shape(hull, C.gold, 4.7, stroke(0, .35))
    line('M-42 -16 Q-40 -8 -35 -4', 2.8, C.cream, stroke(.27, .08))
    shape(cabin, C.gold, 4.3, stroke(.28, .31))
    oval(-9, -33, 5.7, 5.9, C.cream, 3.8, stroke(.5, .09))
    oval(11, -32, 5.6, 6, C.cream, 3.8, stroke(.57, .09))
    shape(chimney, C.cream, 4.4, stroke(.62, .2))
    shape('M-5 -70 L14 -69 L14 -60 L-6 -61 Z', C.ink, 1, stroke(.76, .07), .24)
    line([-6, -80, 16, -79], 5.3, C.ink, stroke(.8, .06))

    if (puff > 0 && q > .82) {
      group(6, -81, 0, puff, () => {
        const steam = 'M0 0 C-1 -5 1 -12 8 -13 C7 -24 19 -28 26 -23 C29 -38 54 -38 54 -23 C54 -13 45 -7 33 -10 C30 -4 23 -2 17 -5 Q13 1 8 0'
        shape(steam, C.cream, 3.7, stroke(.82, .18))
      })
    }
  })
}
