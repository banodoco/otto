// Orthographic hardback. A cut corner, the amber edge and a folded leaf
// distinguish the shared file even when the casting changes around it.
const { sin, cos, PI } = Math

function paint(c, points, fill, edge, width = 0.012) {
  c.beginPath()
  for (const [x, y] of points) c.lineTo(x, y)
  c.closePath()
  c.fillStyle = fill
  c.fill()
  if (edge) {
    c.strokeStyle = edge
    c.lineWidth = width
    c.stroke()
  }
}
function gradient(c, line, colors) {
  const g = c.createLinearGradient(...line)
  colors.forEach((v, i) => g.addColorStop(i / (colors.length - 1), v))
  return g
}
function stroke(c, points, color, w) {
  c.strokeStyle = color
  c.lineWidth = w
  c.beginPath()
  for (const [x, y] of points) c.lineTo(x, y)
  c.stroke()
}
function flat(c, x, y, w, h, r, fill) {
  c.beginPath()
  c.roundRect(x, y, w, h, r)
  c.fillStyle = fill
  c.fill()
}
function git(c) {
  // The head of the new branch catches the first spark from the square.
  c.save()
  c.translate(-0.036, -0.338)
  const ink = '#242043'
  const knots = [
    [-0.47, -0.58],
    [-0.47, 0.65],
    [0.54, -0.208],
  ]
  for (const [color, d] of [
    ['#fffdf3', 0.047],
    [ink, 0],
  ]) {
    c.save()
    c.translate(0, d)
    c.lineWidth = 0.164
    c.strokeStyle = color
    c.beginPath()
    c.moveTo(-0.47, -0.58)
    c.lineTo(-0.47, 0.65)
    c.bezierCurveTo(-0.47, -0.116, 0.54, 0.597, 0.54, -0.208)
    c.stroke()
    for (const [u, v] of knots) {
      c.beginPath()
      c.arc(u, v, 0.27, 0, 2 * PI)
      c.fillStyle = color
      c.fill()
    }
    c.restore()
  }
  for (const [i, [u, v]] of knots.entries()) {
    c.beginPath()
    c.arc(u, v, 0.118, 0, 2 * PI)
    c.fillStyle = i === 2 ? '#54ffb0' : '#ffeba0'
    c.fill()
  }
  c.restore()
}
// Rose fills this notch in the file before sending it back.
const slot = [
  [-0.591, -0.278],
  [0.591, -0.278],
  [0.591, 0.094],
  [0.19, 0.094],
  [0.19, 0.457],
  [-0.19, 0.457],
  [-0.19, 0.094],
  [-0.591, 0.094],
]
function cutout(c, ink, weight) {
  c.save()
  c.setLineDash([0.096, 0.103])
  stroke(c, [...slot, slot[0]], ink, weight)
  c.restore()
}
// A little diagram on the plan becomes a line of work, then the
// crossing itself. The same two banks frame it at all three scales.
function diagram(c, arrival, ink, sign = false) {
  c.save()
  const color = ink ? '#292342' : '#b8c5e1'
  const strokeColor = ink ? '#1d3344' : '#0d3445'
  const k = Math.min(1, arrival * 2.7)
  const shape = arrival * arrival * (3 - 2 * arrival)
  c.globalAlpha *= k
  for (const d of [1, -1]) {
    c.save()
    c.scale(d, 1)
    c.translate(0.31 * (1 - shape), 0)
    paint(
      c,
      [
        [0.616, -0.157],
        [1.261, -0.157],
        [1.261, 0.424],
        [0.267, 0.424],
        [0.267, 0.256],
        [0.615, 0.256],
      ],
      color,
    )
    flat(c, 0.68, -0.103, 0.526, 0.063, 0.008, ink ? '#ffe6a9' : '#f8fffb')
    if (!sign) {
      const size = d === 1 ? 0.351 : 0.313
      flat(c, 0.787, -0.188 - size, size, size, 0.036, color)
      flat(c, 0.816, -0.156 - size, size - 0.061, size - 0.065, 0.018, d === 1 ? '#ff7192' : '#ffd346')
      flat(c, 0.882, -0.071 - size, 0.04, 0.109, 0.008, color)
      flat(c, 0.992, -0.071 - size, 0.04, 0.109, 0.008, color)
    }
    c.restore()
  }
  if (k > 0.001) {
    const y = -0.157 - (1 - shape) * (sign ? 0.382 : 0.636)
    c.translate(0, y)
    paint(
      c,
      [
        [-0.55, 0],
        [0.55, 0],
        [0.55, 0.354],
        [0.193, 0.354],
        [0.193, 0.711],
        [-0.193, 0.711],
        [-0.193, 0.354],
        [-0.55, 0.354],
      ],
      '#58f5ba',
      strokeColor,
      0.062,
    )
    flat(c, -0.474, 0.028, 0.96, 0.04, 0.013, '#c7ffeb')
    flat(c, -0.107, 0.11, 0.064, 0.148, 0.014, strokeColor)
    flat(c, 0.049, 0.11, 0.064, 0.148, 0.014, strokeColor)
  }
  c.restore()
}
function vision(c, plan) {
  // The Git mark seats itself in the masthead instead of taking
  // turns with the drawing. The plan stays open for the late reader.
  c.save()
  const seat = Math.min(1, plan * 1.52)
  const size = 1 - 0.694 * seat
  c.translate(-0.974 * seat, -1.102 * seat)
  c.scale(size, size)
  git(c)
  c.restore()
  if (plan > 0.371) {
    c.save()
    c.translate(0.013, -0.093)
    c.scale(1, 1.116)
    diagram(c, (plan - 0.371) / 0.629, true)
    c.restore()
  }
  // Draw with an ordinary pixel font size even on tiny raster backings.
  c.save()
  c.translate(0, 1.022)
  c.scale(0.01, 0.01)
  c.textBaseline = 'middle'
  c.textAlign = 'center'
  c.font = '500 43px "IBM Plex Mono",monospace'
  c.fillStyle = '#fffded'
  c.fillText('vision.md', 0, 4)
  c.fillStyle = '#292240'
  c.fillText('vision.md', 0, 0)
  c.restore()
}
function code(c) {
  // The proposed crossing travels with the code. Keep the two banks
  // visible on a closed cover as well as in the reviewer’s diff.
  c.save()
  paint(
    c,
    [
      [-1.33, -1.438],
      [0.701, -1.438],
      [1.33, -0.809],
      [1.33, 0.246],
      [-1.33, 0.246],
    ],
    gradient(c, [-1.3, -1.41, 0.822, 0.611], ['#fffef0', '#fff3c4', '#ffdc78']),
  )
  c.translate(0, -0.419)
  c.scale(0.992, 1.012)
  diagram(c, 1, true)
  c.restore()
  c.translate(0, 0.766)
  c.scale(0.803, 0.628)
  for (const d of [1, -1]) {
    stroke(
      c,
      [
        [0.542 * d, -0.292],
        [0.961 * d, 0.12],
        [0.542 * d, 0.527],
      ],
      '#fffbec',
      0.229,
    )
  }
  stroke(
    c,
    [
      [0.174, -0.546],
      [-0.174, 0.81],
    ],
    '#6dffcc',
    0.23,
  )
}
function markdown(c, linked) {
  // At phone scale the cover is only 34 pixels across. One suffix
  // distinguishes checking a reference from approving source code.
  c.save()
  c.translate(-0.061, 0.506)
  c.scale(0.01, 0.01)
  c.font = '700 135px "Space Grotesk",sans-serif'
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.fillStyle = '#fffcde'
  c.fillText('.md', 0, 0)
  c.restore()
  c.save()
  c.translate(0.013, -0.536)
  for (const d of [1, -1]) {
    c.save()
    c.scale(d, 1)
    flat(c, 0.688, -0.123, 0.429, 0.246, 0.024, linked ? '#90cfda' : '#ffaf58')
    c.restore()
  }
  if (linked) {
    paint(c, slot, '#6affc5')
  } else {
    cutout(c, '#ffba65', 0.069)
  }
  c.restore()
}
function records(c) {
  stroke(
    c,
    [
      [0.556, -0.881],
      [0.556, -0.068],
      [0.924, 0.263],
      [0.924, 0.847],
    ],
    '#7effd3',
    0.113,
  )
  for (const [x, y, length] of [
    [0.556, -0.881, 1.248],
    [0.556, -0.063, 1.01],
    [0.924, 0.841, 1.04],
  ]) {
    flat(c, x - 0.228, y - 0.226, 0.456, 0.452, 0.074, '#77f8cf')
    flat(c, x + 0.338, y - 0.137, length, 0.219, 0.058, '#e2edf9')
  }
}
function face(c, kind, w, h, fold, plan) {
  const dark = kind !== 'vision' && kind !== 'blueprint'
  const grad = (...colors) => gradient(c, [-w, -h, 0, h], colors)
  const sheet = (inset) => {
    const u = w - inset,
      v = h - inset,
      r = 0.093
    return [
      [-u, -v + r],
      [-u + r, -v],
      [u - fold, -v],
      [u, -v + fold],
      [u, v - r],
      [u - r, v],
      [-u + r, v],
      [-u, v - r],
    ]
  }
  paint(c, sheet(0), grad('#fffbca', '#ffc24c', '#ee9c3e', '#ffe185', '#d96b20'), '#753734', 0.044)
  paint(c, sheet(0.039), grad('#ffe7a7', '#fc9d2c', '#ffdc6b', '#fcaa31', '#fff6b8'), '#fffdd1', 0.027)
  paint(
    c,
    sheet(0.117),
    dark ? grad('#252344', '#344474', '#111731') : grad('#fffde4', '#fffde8', '#ffedac'),
    '#b1662f',
    0.024,
  )
  const u = w - 0.126,
    v = h - 0.126
  if (!dark) {
    paint(
      c,
      [
        [-u + 0.044, -v + 0.096],
        [u - fold - 0.14, -v + 0.096],
        [-u + 0.044, 0.694],
      ],
      '#ffffff4a',
    )
    if (kind === 'blueprint') {
      c.save()
      c.translate(0, 0.098)
      c.scale(1.026, 1.379)
      diagram(c, 1, true)
      c.restore()
    } else vision(c, plan)
  } else if (kind === 'code') code(c)
  else markdown(c, plan)
  // A bevel on the underside of the turned corner.
  const a = u - fold,
    b = -v + fold
  paint(
    c,
    [
      [a, -v],
      [u, b],
      [u - 0.12, b + 0.105],
      [a + 0.08, b + 0.105],
      [a - 0.092, b - 0.05],
    ],
    '#3a183966',
  )
  paint(
    c,
    [
      [a, -v],
      [u, b],
      [a + 0.108, b],
      [a, b - 0.106],
    ],
    grad('#fff7ab', '#ffb33f', '#ffd066'),
    '#d08133',
    0.025,
  )
  stroke(
    c,
    [
      [a + 0.018, -v + 0.048],
      [a + 0.018, b - 0.096],
      [a + 0.111, b - 0.014],
      [u - 0.045, b - 0.014],
    ],
    '#fffac7',
    0.048,
  )
}
// Project all edges rather than squashing an image as it turns. Seams
// visible on the near side make the code file read as the same object.
export function folio(c, x, y, width, yaw, kind = 'vision', roll = 0, pitch = -0.107, open = 0, plan = 0) {
  if (width < 0.003) return
  const w = 1.5,
    h = kind === 'vision' ? 1.785 : 1.602
  const a = cos(yaw),
    b = sin(yaw),
    d = cos(pitch),
    e = sin(pitch)
  const fold = kind === 'vision' ? 0.747 : 0.651
  const depth = kind === 'vision' ? 0.185 : 0.149
  const pos = (u, v, z) => [u * a + z * b, -u * b * e + v * d + z * a * e]
  c.save()
  c.translate(x, y)
  c.rotate(roll)
  c.scale(width / 3, width / 3)
  c.lineJoin = 'round'
  c.lineCap = 'round'
  const contour = [
    [-w, -h + 0.096],
    [-w + 0.096, -h],
    [w - fold, -h],
    [w, -h + fold],
    [w, h - 0.096],
    [w - 0.096, h],
    [-w + 0.096, h],
    [-w, h - 0.096],
  ]
  const rim = [
    [-1, '#763439'],
    [-0.79, '#ee9428'],
    [-0.6, '#ffd265'],
    [-0.28, '#fff0c7'],
    [0.47, '#d27a24'],
    [0.81, '#fff976'],
    [1, ''],
  ]
  for (let i = 0; i < contour.length; i++) {
    const p = contour[i],
      q = contour[(i + 1) % contour.length]
    const facing = (q[0] - p[0]) * -e + (q[1] - p[1]) * d * b
    if (facing >= 0) continue
    for (let k = 1; k < rim.length; k++) {
      const z = depth * rim[k - 1][0],
        t = depth * rim[k][0]
      paint(c, [pos(...p, z), pos(...q, z), pos(...q, t), pos(...p, t)], rim[k - 1][1], rim[k - 1][1], 0.015)
    }
  }
  // Hinged review page on the left. The author cannot sign their own work.
  if (open > 0) diff(c, pos, w, h, depth, open, kind, plan)
  c.transform(a, -b * e, 0, d, ...pos(0, 0, depth))
  face(c, kind, w, h, fold, plan)
  c.restore()
}
function diff(c, pos, w, h, depth, open, kind, plan) {
  const [x, y] = pos(-w, 0, depth)
  const [x2, y2] = pos(-w - 2.614 * sin((open * PI) / 2), -0.026, depth + 0.711 * sin(open * PI))
  c.save()
  c.transform((x - x2) / 2.62, (y - y2) / 2.62, 0, 1, x2, y2)
  flat(c, 0, -h + 0.08, 2.7, 2 * h - 0.16, 0.146, '#d89344')
  flat(c, 0.088, -h + 0.166, 2.62, 2 * h - 0.331, 0.099, '#171c37')
  if (kind === 'plan') {
    records(c)
    c.restore()
    return
  }
  for (let i = 0; i < 2; i++) {
    const v = i * 0.815 - 0.414
    const ink = ['#ff8b9b', '#6dffbf'][i]
    flat(c, 0.174, v - 0.362, 2.363, 0.723, 0.049, ink + '23')
    if (i === 1 && plan > 0) {
      c.save()
      c.globalAlpha *= plan
      flat(c, 0.174, v - 0.362, 2.363, 0.723, 0.049, '#81ffce47')
      flat(c, 0.174, v - 0.362, 0.057, 0.723, 0.021, ink)
      c.restore()
    }
    stroke(
      c,
      [
        [0.33, v],
        [0.796, v],
      ],
      ink,
      0.115,
    )
    if (i === 1)
      stroke(
        c,
        [
          [0.563, v - 0.228],
          [0.563, v + 0.228],
        ],
        ink,
        0.115,
      )
    if (i === 0) {
      flat(c, 0.988, v - 0.086, 0.47, 0.172, 0.045, ink)
      flat(c, 1.968, v - 0.086, 0.47, 0.172, 0.045, ink)
    } else {
      c.save()
      c.translate(1.742, v - 0.101)
      c.scale(0.571, 0.611)
      diagram(c, 1, false, true)
      c.restore()
    }
  }
  flat(c, 0.299, -1.167, 1.32, 0.128, 0.043, '#6c81ac')
  flat(c, 0.304, 1.019, 1.791, 0.133, 0.05, '#6c81ac')
  c.restore()
}
