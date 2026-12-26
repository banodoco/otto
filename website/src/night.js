// The first landscape is a low-resolution drawing, sized to land on whole pixels.
export function paintNight(canvas, width, height) {
  const scale = Math.max(2, Math.round(width / 510))
  const w = (canvas.width = Math.ceil(width / scale))
  const h = (canvas.height = Math.ceil(height / scale))
  const ctx = canvas.getContext('2d')
  let seed = 391
  const rand = () => (seed = Math.imul(seed, 16807) >>> 0) / 4294967296
  const put = (x, y, w, h, c) => {
    ctx.fillStyle = c
    ctx.fillRect(Math.floor(x), Math.floor(y), Math.floor(w), Math.floor(h))
  }
  const sky = ctx.createLinearGradient(0, 0, 0, h)
  ;['#070819', '#0a0b21', '#101034', '#231d55', '#6c4291', '#191230'].forEach((s, i) =>
    sky.addColorStop([0, 0.42, 0.64, 0.78, 0.9, 1][i], s),
  )
  put(0, 0, w, h, sky)
  const glow = ctx.createRadialGradient(0.65 * w, 0.95 * h, 0, 0.65 * w, 0.95 * h, 0.51 * w)
  glow.addColorStop(0, '#6445df35')
  glow.addColorStop(1, '#4822d000')
  put(0, 0, w, h, glow)
  const clear = (x, y) => {
    // The resource links take a larger share of a tablet's top row.
    if (y < 0.12) return width <= 740 || x < 0.17 || x > Math.min(0.73, 0.905 - 303 / width)
    // On short phones the headline and caption use almost the full row.
    if (width <= height) return y < 0.47 && (width < 380 || height <= 730 || (x > 0.07 && x < 0.93))
    if (width <= 740) return x < 0.5 && y < 0.75
    return x > 0.077 && x < 0.434 && y > 0.19 && y < 0.75
  }
  // Scattered points, with the brightest stars near the edges.
  for (let i = 0; i < (w * h) / 530; i++) {
    const x = rand() * w,
      y = rand() * h * 0.89
    if (clear(x / w, y / h)) continue
    put(x, y, 1, 1, ['#575393', '#373564', '#534c87', '#353261', '#777ba9'][i % 5])
  }
  for (const [x, y] of [
    [0.06, 0.27],
    [0.285, 0.18],
    [0.447, 0.323],
    [0.537, 0.18],
    [0.941, 0.219],
    [0.953, 0.527],
    [0.065, 0.697],
    [0.4, 0.718],
    [0.823, 0.127],
    [0.18, 0.783],
    [0.329, 0.616],
    [0.538, 0.557],
    [0.843, 0.69],
  ]) {
    if (clear(x, y)) continue
    put(x * w - 1, y * h, 3, 1, '#7f83c2')
    put(x * w, y * h - 1, 1, 3, '#7f83c2')
    put(x * w, y * h, 1, 1, '#f3f5ff')
  }
  // Wisps of cloud.
  for (let i = 0; i < 34; i++) {
    const x = rand() * w,
      y = h * (0.745 + rand() * 0.16)
    for (let n = 0; n < 6; n++) put(x + n * 4, y - rand() * 3, rand() * 25, 1, '#8471d218')
  }
  const profile = (line, x) => {
    const k = line.findIndex((p) => x <= p[0])
    if (k <= 0) return line[0][1]
    const [xa, ya] = line[k - 1],
      [xb, yb] = line[k]
    return ya + ((x - xa) / (xb - xa)) * (yb - ya)
  }
  function mountain(line, c, top, texture) {
    let noise = 0,
      last
    for (let x = 0; x < w; x++) {
      noise = noise * 0.88 + rand() * 1.7 - 0.85
      const y = Math.round(h * profile(line, x / w) + noise)
      put(x, y, 1, h, c)
      if (!last || last >= y) {
        put(x, y, 1, 1 + rand() * 2, top)
        if (texture) for (let j = 1; j < rand() * 6; j++) put(x - j, y + 2 * j, 1, 2, texture)
      }
      last = y
    }
  }
  mountain(
    [
      [0, 0.77],
      [0.04, 0.805],
      [0.087, 0.771],
      [0.17, 0.843],
      [0.217, 0.807],
      [0.31, 0.865],
      [0.37, 0.841],
      [0.425, 0.878],
      [0.5, 0.861],
      [0.57, 0.899],
      [0.657, 0.867],
      [0.7, 0.876],
      [0.79, 0.815],
      [0.85, 0.846],
      [0.937, 0.772],
      [1, 0.822],
    ],
    '#3e307d',
    '#805abe',
    '#564494',
  )
  mountain(
    [
      [0, 0.811],
      [0.08, 0.88],
      [0.12, 0.84],
      [0.19, 0.885],
      [0.235, 0.842],
      [0.34, 0.903],
      [0.46, 0.888],
      [0.54, 0.927],
      [0.67, 0.88],
      [0.73, 0.902],
      [0.847, 0.84],
      [0.87, 0.855],
      [0.951, 0.804],
      [1, 0.777],
    ],
    '#231d51',
    '#51408c',
    '#362769',
  )
  function tree(x, y, z, c) {
    put(x, y - z, 1, z, c)
    for (let m = 2; m < z; m++) {
      const n = Math.floor(m * 0.19 * (0.6 + (m % 5) * 0.11) + rand() * 0.65)
      put(x - n, y - z + m, n * 2 + 1, 1, c)
    }
  }
  for (let row = 0; row < 3; row++) {
    const c = ['#171339', '#0d0e28', '#07091b'][row]
    for (let x = 0; x < w; x++) {
      const edge = Math.abs(x / w - 0.51) * 2
      const y = h * (0.945 + 0.035 * row - 0.088 * edge ** 2) + Math.sin(x * 0.046 + row) * 2
      const z = rand() * (0.026 + 0.035 * edge ** 4) * h
      if (rand() < 0.52) tree(x, y, Math.round(z), c)
      put(x, y, 1, h, c)
    }
    for (const i of [0, 0.013, 0.043, 0.071, 0.095, 0.135, 0.881, 0.913, 0.947, 0.976, 0.996])
      tree(
        Math.floor(w * i + rand() * 5),
        0.95 * h,
        Math.round(h * (0.16 * rand() + 0.085) * Math.abs(i - 0.5) * 2),
        c,
      )
  }
}

// A second night sky at the far end of the journey. The little four-point
// stars from the opening reappear here as clusters in a deep field.
export function paintGalaxy(canvas, width, height) {
  const scale = Math.min(1.4, 1360 / width, 1180 / height)
  const w = (canvas.width = Math.floor(width * scale))
  const h = (canvas.height = Math.floor(height * scale))
  const c = canvas.getContext('2d', { alpha: false })
  let seed = 8123
  const rand = () => (seed = Math.imul(seed, 16807) >>> 0) / 4294967296
  const glow = (x, y, r, color) => {
    const g = c.createRadialGradient(x, y, 0, x, y, r)
    g.addColorStop(0, color)
    g.addColorStop(1, color.slice(0, 7) + '00')
    c.fillStyle = g
    c.fillRect(x - r, y - r, 2 * r, 2 * r)
  }
  c.fillStyle = '#06071a'
  c.fillRect(0, 0, w, h)
  c.globalCompositeOperation = 'lighter'
  const mobile = h >= w
  const stacked = !mobile && height >= 570 && width >= 800
  const x = w * 0.5,
    y = h * (mobile ? 0.7 : 0.36),
    dia = Math.min(w, h)
  glow(x, y, dia * 0.92, '#102654bf')
  glow(x + 0.27 * dia, y - 0.24 * dia, dia * 0.7, '#12447d99')
  glow(x - 0.32 * dia, y + 0.19 * dia, dia * 0.51, '#4e2060a6')
  c.save()
  c.translate(x, y)
  c.rotate(-0.43)
  for (let i = 0; i < 260; i++) {
    const u = rand() * 2 - 1,
      v = (rand() + rand() + rand() - 1.5) * 0.24
    c.globalAlpha = 0.05 + rand() * 0.1
    glow(u * dia, v * dia, 0.032 * dia + rand() * 0.14 * dia, u < 0 ? '#ab57966b' : '#5a91ce7b')
  }
  c.restore()
  for (let i = 0; i < Math.floor((w * h) / 735); i++) {
    const u = rand() * w,
      v = rand() * h
    const size = 0.47 + rand() ** 5 * 1.52
    const quiet = mobile
      ? v < h * 0.46 || v > h - 88 * scale
      : v < h * 0.14 || (stacked ? v > h * 0.59 && Math.abs(u - x) < w * 0.37 : u < w * 0.51)
    c.globalAlpha = (0.28 + rand() * 0.67) * (quiet ? 0.17 : 1)
    if (size > 1.8) glow(u, v, 8, '#5581ffb0')
    c.fillStyle = i % 8 === 1 ? '#ffc478' : '#b8d8ff'
    c.fillRect(u, v, size, size)
    if (i % 90 === 0) {
      c.fillRect(u - 4, v, 9, 1)
      c.fillRect(u, v - 4, 1, 9)
      glow(u, v, 13, '#b0d7ff70')
    }
  }
}
