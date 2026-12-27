import { Cast, streetCoversFrame } from './cast.js'
import { ramp } from './motion.js'
import { paintNight, paintGalaxy } from './night.js'
import { setupDirectory } from './directory.js'

import { travel, listenForSteps } from './navigation.js'

const $ = (s) => document.querySelector(s)
const all = (s) => [...document.querySelectorAll(s)]
const stage = $('.stage'),
  night = $('#night')
const cast = new Cast($('#cast'), $('#voyage'))
const backgrounds = all('.world'),
  sections = all('section'),
  copy = $('.copy')
const cue = $('.scroll')
const shade = $('.shade'),
  sky = $('.sky'),
  rail = $('.rail')
const levels = all('.rail a'),
  anchors = all('.anchors div')
const reduce = matchMedia('(prefers-reduced-motion: reduce)')
const pause = $('#pause')
let paused = reduce.matches,
  chapterStill = paused,
  active = -1,
  stops = [],
  elapsed = 0,
  lastTime = 0,
  interval = 16.7,
  deadline = 7600,
  req = 0
let destination = 0,
  progress = 0,
  trip,
  previousDraw = -1,
  focusLevel = -1
const figure = $('figure')
const status = $('#now')
const last = levels.length - 1

// The downloadable document supplies an inline asset map. Hosted versions
// load each texture only when the corresponding scene comes within reach.
const asset = (name) => window.OTTO_ART?.[name] || new URL('art/' + name + '.webp', document.baseURI).href
const loaded = new Set()
// Choose one atlas resolution per visit, including when a phone is rotated.
const displayWidth = $('figure').getBoundingClientRect().width
const artSuffix =
  Math.min(screen.width, innerWidth) <= 740 || displayWidth * devicePixelRatio <= 720 ? '-small' : ''

// Keep the full experience interactive while the individual renders arrive.
// The small set shares the exact coordinates from art/responsive.sh. A late
// preview can only fill an empty slot, never replace a sharper texture.
async function overview() {
  if (window.OTTO_ART) return
  const image = new Image()
  image.fetchPriority = 'high'
  image.src = asset('overview')
  await image.decode()
  const tile = (x, y, w, h = w) => {
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    canvas.getContext('2d').drawImage(image, x, y, w, h, 0, 0, w, h)
    return canvas
  }
  cast.plinths[0] ??= tile(0, 0, 248)
  cast.plinths[1] ??= tile(248, 0, 248)
  cast.plinths[2] ??= tile(512, 0, 288)
  cast.plinths[3] ??= tile(0, 256, 320)
  for (let i = 0; i < 3; i++) {
    cast.sheets[i] ??= tile(i === 1 ? 560 : 320, i === 2 ? 416 : 288, 240, 128)
    cast.sheets[i].stageNumber = i
  }
  cast.extras.dusk ??= tile(560, 416, 240, 136)
  cast.frozen = false
  schedule()
}
function setBackground(i) {
  if (i === 3) {
    paintGalaxy(backgrounds[i], stage.clientWidth, stage.clientHeight)
    return
  }
  const suffix = innerWidth <= 740 ? '-small' : ''
  // Paint a simple gradient while the landscape travels. Release it
  // once the opaque image is ready so it never moves under the scene.
  const background = backgrounds[i]
  const name = ['valley', 'outpost', 'city'][i] + suffix
  if (background.dataset.texture === name) return
  background.dataset.texture = name
  const image = new Image()
  image.onload = () => {
    if (background.dataset.texture === name)
      background.style.setProperty('--landscape', 'url(' + image.src + ')')
  }
  image.onerror = () => {
    if (background.dataset.texture === name) delete background.dataset.texture
  }
  image.src = asset(name)
}
// Keep each decoded texture resident through the shot. Decode a blob
// once where supported. Image.decode also works in the offline edition.
async function texture(name, store, key, suffix = artSuffix) {
  const url = asset(name + suffix)
  const priority = store === cast.plinths && active === key + 1 ? 'high' : 'auto'
  let surface
  if (window.createImageBitmap && !window.OTTO_ART) {
    try {
      const file = await fetch(url, { priority })
      if (file.ok) surface = await createImageBitmap(await file.blob())
    } catch {
      /* Older engines can decode WebP only with Image. */
    }
  }
  if (!surface) {
    surface = new Image()
    surface.fetchPriority = priority
    surface.src = url
    await surface.decode()
  }
  if (store === cast.sheets) surface.stageNumber = key
  store[key] = surface
  cast.frozen = false
  schedule()
  // The detailed street texture becomes a small district in orbit.
  // Downsample once for the pullback instead of filtering 5.3M pixels
  // whenever a nearby courier moves. The original is the fallback.
  if (name === 'arcology' && surface.width > 1536 && window.createImageBitmap) {
    const small = await createImageBitmap(surface, {
      resizeWidth: 1152,
      resizeHeight: 1152,
      resizeQuality: 'medium',
    }).catch(() => null)
    if (small) {
      cast.extras.distant = small
      cast.frozen = false
      schedule()
    }
  }
}
function extras() {
  if (cast.extras.pending || paused || !loaded.has(2)) return
  cast.extras.pending = true
  cast.prepareCity()
  const suffix = innerWidth <= 740 ? '-small' : ''
  const extra = (name, quality) => {
    texture(name, cast.extras, name, quality).catch(() => {
      cast.extras.pending = false
    })
  }
  extra('raise', suffix)
  extra('dusk', suffix)
  extra('district', suffix)
}
// A close-up of the planet needs the city and its actors, but it does
// not need the assets for launching the station. Track shared requests
// separately from visits, including a reverse trip from a direct link.
const requested = new Set()
function load(i) {
  if (i < 0 || i > 3 || loaded.has(i)) return
  loaded.add(i)
  const request = (name, ...args) => {
    if (requested.has(name)) return
    requested.add(name)
    // Keep the overview in place if both decode paths fail. Retry once
    // without waiting for another visit or restarting other downloads.
    texture(name, ...args).catch(() => {
      setTimeout(() => {
        texture(name, ...args).catch(() => {
          requested.delete(name)
          loaded.delete(i)
        })
      }, 640)
    })
  }
  const actors = (index) =>
    request('pieces' + (index + 2), cast.sheets, index, index === 1 && innerWidth > 900 ? '' : artSuffix)
  const surface = (index) =>
    request(
      ['island', 'reactor', 'arcology', 'planet'][index],
      cast.plinths,
      index,
      index >= 2 && innerWidth > 740 ? '' : artSuffix,
    )
  surface(i)
  if (i < 3) actors(i)
  if (i >= 2) actors(1)
  if (i === 3) {
    surface(2)
    actors(2)
  }
  setBackground(i)
  if (i === 0 && !paused) texture('bedrock', cast.extras, 'bedrock', '').catch(() => {})
  if (i === 1 && !paused) texture('neighbors', cast.extras, 'neighbors', '').catch(() => {})
  if (i === 2) extras()
}

// Keep work for the following chapter off the critical frames of the
// current transition. The small shared atlas covers a jump to any chapter.
function warm(level) {
  if (level >= last || loaded.has(level)) return
  const next = () => {
    if (!trip && destination === level) load(level)
  }
  if (window.requestIdleCallback) requestIdleCallback(next, { timeout: 500 })
  else setTimeout(next, 80)
}

// On a phone the heading and the illustration share a column. Preserve
// the previous on-screen bounds when text is exchanged, then incorporate
// the new framing in the camera move. Progress also drives this in reverse.
let framing
function frameArtwork() {
  if (!framing) return
  const remaining = trip ? 1 - ramp(Math.abs(progress - framing.cut), 0, 0.39) : 0
  if (remaining === 0) {
    cast.canvas.style.transform = ''
    framing = undefined
    return
  }
  const { y, unit } = cast.view
  const dy = (framing.y - y) * remaining
  const scale = 1 + (framing.unit / unit - 1) * remaining
  cast.canvas.style.transform = 'translate3d(-50%,calc(-50% + ' + dy + 'px),0) scale(' + scale + ')'
}

function renderLevel(l) {
  const prior = active
  if (sections[prior]?.contains(document.activeElement) && focusLevel === -1) focusLevel = l
  active = l
  stage.dataset.level = l + 1
  sections.forEach((s, i) => {
    s.inert = i !== l
  })
  $('.level span').textContent = 'Level 0' + (l + 1)
  const caption = sections[l].querySelector('.illustration').getAttribute('aria-label')
  $('figcaption').textContent = caption + (l === 4 ? ' Choose which teams adopt the review guide.' : '')
  if (l === 0 && deadline !== Infinity) deadline = elapsed + 7600
  const before = cast.view
  cast.resize()
  if (trip && prior < last && l < last && (before.y !== cast.view.y || before.unit !== cast.view.unit)) {
    const cut = (prior + l) / 2
    if (framing?.cut === cut) {
      // A reversal across the same cut returns to its original box.
      framing = undefined
      cast.canvas.style.transform = ''
    } else framing = { ...before, cut }
  }
}

function indicate(index) {
  levels.forEach((link, i) => {
    if (i === index) link.setAttribute('aria-current', 'step')
    else link.removeAttribute('aria-current')
  })
  const next = (index + 1) % levels.length
  cue.querySelector('span').textContent = next ? 'Scroll' : 'Back to top'
  cue.setAttribute('href', levels[next].hash)
  cue.classList.toggle('up', !next)
  cue.setAttribute(
    'aria-label',
    next ? 'Scroll to ' + levels[next].getAttribute('aria-label') : 'Back to top',
  )
}

function arrive() {
  trip = undefined
  progress = destination
  stage.classList.remove('travelling')
  scenery()
  status.textContent = levels[active].getAttribute('aria-label')
  if (focusLevel === active) {
    sections[active].firstElementChild.focus({ preventScroll: true })
    focusLevel = -1
  }
  warm(active)
}

function align() {
  const top = stops[destination]
  if (Math.abs(scrollY - top) > 1) scrollTo({ top, behavior: 'instant' })
}

// Only this function changes the destination. Anchor position, history and
// the highlighted link all commit to the same chapter on the input event.
function go(index, { focus = false, push = false, native = false, jump = false } = {}) {
  if (index < 0 || index > last) return
  const hash = levels[index].hash
  if ((location.hash || index || push) && location.hash !== hash)
    history[push ? 'pushState' : 'replaceState'](null, '', hash)
  focusLevel = focus ? index : -1
  const same = destination === index
  destination = index
  if (!native) align()
  if (same && trip && !paused && !jump) return
  if (index > 0) load(index - 1)
  if (paused && progress !== index) chapterStill = true
  indicate(index)
  trip = !paused && !jump && travel(progress, destination, performance.now())
  if (trip) {
    stage.classList.add('travelling')
  } else arrive()
  schedule()
}

function step(direction, focus = false) {
  // Never queue a second page behind a gesture in flight. A reversal
  // travels back from the actual pose, even before the title changes.
  if (trip && !paused && Math.sign(trip.to - trip.from) === direction) return
  const index = direction > 0 ? Math.floor(progress) + 1 : Math.ceil(progress) - 1
  go(index, { focus })
}

// A scrollbar drag, find-in-page or assistive scroll may move the native
// track directly. An event emitted by align() is already at its destination.
function sync() {
  if (Math.abs(scrollY - stops[destination]) <= 1) return
  let nearest = 0
  for (let i = 1; i < stops.length; i++) {
    if (Math.abs(scrollY - stops[i]) < Math.abs(scrollY - stops[nearest])) nearest = i
  }
  if (nearest !== destination) go(nearest, { native: true, jump: true })
}

function scenery() {
  const level = progress > 3 ? (progress < 3.482 ? 3 : 4) : Math.round(progress)
  if (level !== active) renderLevel(level)
  frameArtwork()
  const flying = ramp(progress, 1.149, 1.935)
  const ride = ramp(progress, 3.008, 3.095) * (1 - ramp(progress, 3.948, 3.996))
  // Backdrops overlap only during their cross-fade. Once the street
  // fills the frame, its own skyline covers even the far stars.
  const covered = streetCoversFrame(progress)
  if (sky.hidden !== covered) sky.hidden = covered
  night.style.visibility = progress >= 0.85 ? 'hidden' : 'visible'
  backgrounds.forEach((el, i) => {
    const f =
      i === 0
        ? ramp(progress, 0.44, 0.85)
        : i === 1
          ? ramp(progress, 1.333, 1.86)
          : i === 3
            ? ramp(progress, 3.45, 3.64)
            : ramp(progress, i + 0.17, i + 0.81)
    el.style.opacity = f
    const hidden = f === 0 || progress >= [1.86, 2.81, 3.64, Infinity][i]
    el.style.visibility = hidden ? 'hidden' : 'visible'
    if (hidden) return
    if (i === 0 && flying > 0)
      el.style.transform = 'translateY(' + 18 * flying + '%) scale(' + (1 + 0.36 * flying) + ')'
    else if (i === 1 && flying < 1)
      el.style.transform = 'translateY(' + -14 * (1 - flying) + '%) scale(' + (1 + 0.31 * (1 - flying)) + ')'
    else el.style.transform = f > 0 && f < 1 ? 'scale(' + (1 + 0.125 * (1 - f)) + ')' : 'none'
  })
  stage.style.setProperty('--street', String(ride))
  stage.classList.toggle('crossing', progress > 3.01 && progress < 3.978)
  stage.classList.toggle('illustrated', chapterStill && level === 4)
  rail.style.setProperty('--across', String(ramp(progress, 3.012, 3.929)))
  const change = Math.abs(progress - level)
  const opacity = progress >= 3 ? 1 - ride : 1 - ramp(change, 0.335, 0.49)
  copy.style.opacity = opacity
  copy.style.visibility = opacity === 0 ? 'hidden' : 'visible'
  const hideControls = ride > 0.35
  if (copy.inert !== hideControls) copy.inert = hideControls
  shade.style.opacity = ramp(progress, 0.44, 0.85) * (1 - ride)
}

setupDirectory()
function draw(now) {
  req = 0
  if (document.hidden) {
    lastTime = 0
    return
  }
  if (!paused) {
    const dt = lastTime ? now - lastTime : 16.7
    elapsed += Math.min(dt, 260)
    lastTime = now
    if (
      !trip &&
      active === 0 &&
      elapsed > deadline &&
      !$('.drop').matches(':focus, :hover') &&
      !$('.relay').matches(':focus, :hover')
    )
      shuffle(true)
    if (trip) {
      if (dt > 0 && dt < 180) interval += 0.085 * (dt - interval)
      if (progress < 2.77 || progress > 3.97) cast.lightweight = interval > 26
      progress = trip.at(now)
      if (progress === destination) arrive()
      else scenery()
    } else if (now - previousDraw < 31 && elapsed > cast.start + 840) {
      schedule()
      return
    }
    schedule()
  }
  cast.draw(progress, elapsed, paused, chapterStill)
  if (previousDraw === -1) {
    $('#shuffle-button').disabled = false
    pause.disabled = false
  }
  if (stage.hasAttribute('data-staging') && (!active || cast.plinths[active - 1]))
    stage.removeAttribute('data-staging')
  previousDraw = now
}
function schedule() {
  if (!req) req = requestAnimationFrame(draw)
}
let previousSize
function resize() {
  const size = stage.clientWidth + 'x' + stage.clientHeight
  const before = stops
  stops = anchors.map((el) => el.offsetTop)
  if (before.some((y, i) => y !== stops[i])) align()
  if (size !== previousSize) {
    previousSize = size
    loaded.forEach(setBackground)
    paintNight(night, stage.clientWidth, stage.clientHeight)
  }
  cast.resize()
  schedule()
}
function shuffle(automatic = false) {
  if (trip || destination !== 0) return
  cast.shuffle(elapsed, paused)
  deadline = automatic ? elapsed + (cast.layout === 0 ? 6400 : 7600) : Infinity
  stage.classList.toggle('shuffled', !!cast.layout)
  schedule()
}
function motion(value) {
  if (trip && value !== paused) {
    if (value) trip.frozenAt = previousDraw
    else trip.start += performance.now() - trip.frozenAt
  }
  paused = value
  const track = stage.parentElement
  if (track.classList.contains('stills') !== paused) {
    track.classList.toggle('stills', paused)
    stops = anchors.map((el) => el.offsetTop)
    align()
  }
  if (!paused) {
    chapterStill = false
    extras()
    if (loaded.has(0) && !cast.extras.bedrock) texture('bedrock', cast.extras, 'bedrock', '').catch(() => {})
    if (loaded.has(1) && !cast.extras.neighbors)
      texture('neighbors', cast.extras, 'neighbors', '').catch(() => {})
  }
  lastTime = 0
  stage.classList.toggle('paused', paused)
  stage.classList.toggle('illustrated', chapterStill && active === 4)
  pause.title = paused ? 'Play animation' : 'Pause animation'
  pause.setAttribute('aria-label', pause.title)
  pause.querySelector('path').setAttribute('d', paused ? 'M5 2l13 8L5 18Z' : 'M4 3h4v14H4zm8 0h4v14h-4z')
  schedule()
}
pause.onclick = () => motion(!paused)
reduce.addEventListener('change', () => {
  motion(reduce.matches)
  if (reduce.matches && trip) arrive()
})
$('#shuffle-button').onclick = () => shuffle()
all('a[href^="#"]').forEach((link) =>
  link.addEventListener('click', (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    if (link === cue && trip) {
      if (paused) go(destination, { focus: e.detail === 0 })
      return
    }
    const index = levels.findIndex((level) => level.hash === link.hash)
    go(index, { focus: e.detail === 0, push: true })
  }),
)
const signal = $('.signal')
const label = signal.getAttribute('aria-label')
function recipient(step, preview = true) {
  const district = cast.globe.choose(step, preview)
  signal.setAttribute('aria-label', 'Share the review guide with ' + district)
  schedule()
  return district
}
signal.onfocus = () => {
  if (signal.matches(':focus-visible')) recipient()
}
signal.onblur = signal.onpointerdown = () => {
  cast.globe.choosing = false
  cast.globe.focusChange = true
  signal.setAttribute('aria-label', label)
  schedule()
}
signal.onkeydown = (e) => {
  if (e.altKey || e.ctrlKey || e.metaKey || !['ArrowLeft', 'ArrowRight'].includes(e.key)) return
  e.preventDefault()
  const name = recipient(e.key === 'ArrowRight' ? 1 : -1)
  status.textContent = name + ' selected.'
}
signal.onclick = (e) => {
  if (e.detail) cast.look(e.clientX, e.clientY)
  const { district, count } = cast.globe.send(e.detail ? cast.globe.nearest(cast.pointer) : undefined)
  if (!e.detail) recipient(0, false)
  status.textContent = district + ' adopted the review guide. ' + count + ' of 6 districts connected.'
  schedule()
}
$('.relay').onclick = () => {
  cast.sendRequest(elapsed)
  deadline = Infinity
  status.textContent = 'Mint sent a request through the org.'
  schedule()
}
const drop = $('.drop')
function ready() {
  cast.ready = drop.matches(':hover, :focus-visible')
  schedule()
}
for (const name of ['focus', 'blur', 'pointerenter', 'pointerleave']) drop.addEventListener(name, ready)
figure.addEventListener('pointermove', (e) => {
  cast.look(e.clientX, e.clientY)
  deadline = Math.max(deadline, elapsed + 5200)
})
figure.addEventListener('pointerleave', () => cast.look(null))
addEventListener('keydown', (e) => {
  if (e.key === 'Tab') focusLevel = -1
})
listenForSteps(stage, step, (end) => go(end ? last : 0, { focus: true, jump: true }))
addEventListener(
  'pointerdown',
  () => {
    focusLevel = -1
  },
  { passive: true },
)
addEventListener('scroll', sync, { passive: true })
addEventListener('scrollend', align, { passive: true })
addEventListener('resize', resize)
document.addEventListener('visibilitychange', schedule)
for (const el of [$('#cast'), $('#voyage')])
  el.addEventListener('contextrestored', () => {
    cast.frozen = false
    resize()
  })
new ResizeObserver(resize).observe(figure)
// Restoring a portrait pixel offset in landscape can skip a whole
// chapter. History entries identify the scene, independent of geometry.
history.scrollRestoration = 'manual'
const linkedLevel = () =>
  Math.max(
    0,
    levels.findIndex((link) => link.hash === location.hash),
  )
addEventListener('popstate', () => go(linkedLevel(), { jump: true }))
stage.parentElement.classList.toggle('stills', paused)
overview().catch(() => {}) // The primary renders also work independently.
resize()
go(linkedLevel(), { jump: true })
motion(paused)
document.fonts.ready.then(resize)
