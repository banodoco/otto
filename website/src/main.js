import { Cast, streetCoversFrame } from './cast.js'
import { clamp, ramp, mix } from './motion.js'
import { paintNight, paintGalaxy } from './night.js'
import { setupDirectory } from './directory.js'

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
  deadline = 16100,
  req = 0
let position = 0,
  progress = 0,
  target = 0,
  backwards = false,
  settleTimer,
  resting,
  previousDraw = -1,
  focusLevel = -1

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

function renderLevel(l) {
  const prior = active
  if (sections[prior]?.contains(document.activeElement) && focusLevel === -1) focusLevel = l
  active = l
  stage.dataset.level = l + 1
  sections.forEach((s, i) => {
    s.inert = i !== l
    if (i === l) levels[i].setAttribute('aria-current', 'step')
    else levels[i].removeAttribute('aria-current')
  })
  $('#now').textContent = levels[l].getAttribute('aria-label')
  $('.level span').textContent = 'Level 0' + (l + 1)
  const caption = sections[l].querySelector('.illustration').getAttribute('aria-label')
  $('figcaption').textContent = caption + (l === 4 ? ' Choose which teams adopt the review guide.' : '')
  if (l === 0) {
    deadline = elapsed + 16100
    stage.classList.toggle('shuffled', !!cast.layout)
  }
  cast.resize()
  if (!paused && prior !== -1 && Math.abs(position - l) < 0.86) {
    sections[l].animate(
      [
        { opacity: 0.62, translate: '0 ' + (l > prior ? 8 : -8) + 'px' },
        { opacity: 1, translate: '0 0' },
      ],
      { duration: 220, easing: 'cubic-bezier(.15,.55,.3,1)' },
    )
  }
  if (l > 0) {
    load(l - 1)
    if (location.hash === levels[l].hash && previousDraw === -1) {
      // A late neighbor must not compete with the visible chapter.
      setTimeout(() => load(l), 645)
    } else load(l)
  }
}
function offset(level) {
  const i = Math.min(stops.length - 2, Math.floor(level))
  return stops[i] + (level - i) * (stops[i + 1] - stops[i])
}
// Scroll chooses a destination. The camera moves independently so that a
// fast gesture can still show a short, coherent turn or crossing.
function naturalStop(p) {
  if (p > 0.114 && p < 0.455) return p < 0.287 ? 0.235 : 0.486
  if (p >= 0.455 && p < 0.5) return 1
  if (p > 1.246 && p < 1.46) return 1.362
  // The crossing has room for several short swipes. Let each one
  // reveal a new pose. On the way back favor the road under the globe.
  if (p > 3.181 && p < (backwards ? 3.858 : 3.709)) {
    if (p < 3.248) return 3.235
    if (p < 3.407) return 3.311
    // Once the span lands, let both travelers meet. Stopping at
    // impact leaves them waiting on opposite banks indefinitely.
    if (p < 3.441) return 3.476
    if (p < 3.652 || !backwards) return 3.565
    return 3.797
  }
  return Math.round(p)
}
function cameraSpeed(p, to) {
  if (p < 1) return p > 0.555 && p < 0.98 ? 0.000517 : 0.00103
  if (p < 2 && to < 2.34) return 0.000528
  if (Math.max(p, to) > 3 && Math.min(p, to) >= 2.93) {
    if (to > p && elapsed - cast.cityStart < 3100 && p < 3.072)
      return mix(0.000459, 0.000105, ramp(p, 2.94, 3) * (1 - ramp(p, 3.057, 3.072)))
    // When the thumb jumps a whole chapter, give the two travelers
    // a moment to inspect their work before flying out to orbit.
    const together = to > p ? ramp(p, 3.414, 3.491) * (1 - ramp(p, 3.601, 3.673)) : 0
    return mix(0.000459, 0.000182, together)
  }
  if (p >= 2 && p < 3 && to < 3.19) {
    if (to > p && p < 2.284 && elapsed - cast.stationStart < 3300) return 0.000398
    return 0.000623
  }
  return 0.0012
}
const gestureSlop = 0.042
let pausedOffset

function sync(event) {
  // Resizing the scroll track itself sends one synthetic scroll event.
  // Keep the frame the visitor chose until their next deliberate input.
  if (pausedOffset !== undefined) {
    const same = Math.abs(pausedOffset - scrollY) < 1
    pausedOffset = undefined
    if (paused && same && event?.type === 'scroll') return
  }
  const last = sections.length - 1
  let i = 0
  while (i < last - 1 && scrollY >= stops[i + 1]) i++
  const next = i + clamp((scrollY - stops[i]) / (stops[i + 1] - stops[i]))
  if (Math.abs(next - position) > 0.0001) backwards = next < position
  const level = Math.round(next)
  if (previousDraw !== -1 && next > 0) load(Math.min(last - 1, Math.floor(next)))
  if (next < position && active > 1) load(active - 2)

  clearTimeout(settleTimer)
  if (paused || previousDraw === -1) {
    // Pause freezes the shot in front of you. Once you navigate, show
    // the frame that best explains each feature, regardless of uptime.
    if (paused && progress !== level) chapterStill = true
    progress = target = level
    scenery()
  } else {
    const base = Math.floor(next)
    const fractional = base === 3 ? clamp((next - base - 0.036) / 0.928) : clamp((next - base - 0.075) / 0.85)
    let desired = base + fractional
    if (resting) {
      // A settled camera can be ahead of the thumb. A slight wheel
      // movement should continue from the shot the visitor is looking
      // at. Rejoin the native scroll position across the next gesture.
      const distance = Math.abs(next - resting.from)
      const rejoin = ramp(distance, gestureSlop, 0.192)
      const atAnchor = Math.abs(next - level) < 0.001
      if (atAnchor || rejoin >= 1) resting = undefined
      else desired = mix(resting.pose, desired, rejoin)
    }
    if (next === position || (next - position) * (desired - progress) >= 0) target = desired
    else target = progress
  }
  position = next
  settleTimer = setTimeout(
    () => {
      // A slow reader can pause on the notch, the solved square or
      // either side of the crossing without those poses fighting the wheel.
      const still = resting && Math.abs(next - resting.from) <= gestureSlop
      if (!paused) target = still ? resting.pose : naturalStop(next)
      if (!paused && Math.abs(next - target) > 0.045) {
        // A second deliberate move may land on the same shot from a
        // different scroll position. Measure the next gesture from there.
        if (!still) resting = { from: next, pose: target }
      } else resting = undefined
      const settled = target > 3 && target < 3.91 ? 3 : Math.round(target)
      if ((location.hash || settled !== 0) && levels[settled].hash !== location.hash)
        history.replaceState(null, '', levels[settled].hash)
      schedule()
    },
    Math.abs(next - level) < 0.08 ? 120 : 860,
  )
  schedule()
}
function scenery() {
  const level = progress > 3 ? (progress < 3.482 ? 3 : 4) : Math.round(progress)
  if (level !== active) renderLevel(level)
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
  copy.style.opacity = 1 - ride
  copy.style.visibility = ride === 1 ? 'hidden' : 'visible'
  if (copy.inert !== ride > 0.35) copy.inert = ride > 0.35
  const next = progress > 3.918 ? 0 : Math.min(4, level + 1)
  if (previousDraw === -1 || cue.hash !== levels[next].hash) {
    cue.querySelector('span').textContent = next ? 'Scroll' : 'Back to top'
    cue.setAttribute('href', levels[next].hash)
    cue.classList.toggle('up', !next)
    cue.setAttribute(
      'aria-label',
      next ? 'Scroll to ' + levels[next].getAttribute('aria-label') : 'Back to top',
    )
  }
  if (focusLevel === level && !copy.inert) {
    const title = sections[level].firstElementChild
    title.focus({ preventScroll: true })
    if (document.activeElement === title) focusLevel = -1
  }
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
    const dt = lastTime ? Math.min(now - lastTime, 180) : 16.7
    elapsed += lastTime ? Math.min(now - lastTime, 260) : dt
    lastTime = now
    if (
      active === 0 &&
      position < 0.06 &&
      progress === 0 &&
      elapsed > deadline &&
      !$('.drop').matches(':focus, :hover') &&
      !$('.relay').matches(':focus, :hover')
    )
      shuffle(true)
    if (progress !== target) {
      // Measure during camera movement only. Pick one resolution for
      // the entire crossing so motion never resizes the street mid-shot.
      if (dt > 0 && dt < 180) interval += 0.085 * (dt - interval)
      if (progress < 2.77 || progress > 3.97) cast.lightweight = interval > 32
      const diff = target - progress
      const speed = cameraSpeed(progress, target) * (1 + Math.max(0, Math.abs(diff) - 0.68) * 2.1)
      progress += Math.sign(diff) * Math.min(speed * dt, Math.abs(diff) * (1 - Math.exp(-dt / 65)))
      if (Math.abs(target - progress) < 0.003) progress = target
      scenery()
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
  if (stage.hasAttribute('data-staging') && (!active || cast.plinths[active - 1])) {
    stage.removeAttribute('data-staging')
  }
  previousDraw = now
}
function schedule() {
  if (!req) req = requestAnimationFrame(draw)
}
let previousSize
function resize() {
  const size = stage.clientWidth + 'x' + stage.clientHeight
  if (size === previousSize) {
    cast.resize()
    schedule()
    return
  }
  previousSize = size
  loaded.forEach(setBackground)
  const previous = stops
  stops = anchors.map((el) => el.offsetTop)
  const rotated = previous.length && previous.some((y, i) => y !== stops[i])
  if (rotated) scrollTo({ top: offset(position), behavior: 'instant' })
  paintNight(night, stage.clientWidth, stage.clientHeight)
  cast.resize()
  sync()
}
function shuffle(automatic = false) {
  if (position > 0.06) scrollTo({ top: 0, behavior: paused ? 'instant' : 'smooth' })
  deadline = automatic ? elapsed + (cast.layout === 2 ? 16100 : 3800) : Infinity
  cast.shuffle(elapsed, paused)
  stage.classList.toggle('shuffled', !!cast.layout)
  schedule()
}
function motion(value) {
  paused = value
  const track = stage.parentElement
  if (track.classList.contains('stills') !== paused) {
    track.classList.toggle('stills', paused)
    stops = anchors.map((el) => el.offsetTop)
    scrollTo({ top: offset(position), behavior: 'instant' })
    pausedOffset = scrollY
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
  // A pause should leave the camera where it was. The next scroll
  // goes directly to a chapter when motion is off.
  if (paused) {
    clearTimeout(settleTimer)
    if (req) cancelAnimationFrame(req)
    req = 0
    schedule()
  } else sync()
}
pause.onclick = () => motion(!paused)
reduce.addEventListener('change', () => {
  motion(reduce.matches)
  if (reduce.matches) sync()
})
$('#shuffle-button').onclick = () => shuffle()
all('a[href^="#"]').forEach((link) =>
  link.addEventListener('click', (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    const id = link.hash
    const index = anchors.indexOf($(id))
    resting = undefined
    // The first link may be followed before the scroll settles.
    if (!location.hash && active > 0) history.replaceState(null, '', levels[active].hash)
    if (location.hash !== id) history.pushState(null, '', id)
    focusLevel = e.detail === 0 ? index : -1
    if (!copy.inert && index === active && focusLevel >= 0) {
      sections[index].firstElementChild.focus({ preventScroll: true })
      focusLevel = -1
    }
    scrollTo({ top: anchors[index].offsetTop, behavior: paused ? 'instant' : 'smooth' })
    // The thumb can reach the bottom before the camera. After pausing
    // there, navigating to the same anchor emits no second scroll event.
    if (paused) sync()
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
  $('#now').textContent = name + ' selected.'
}
signal.onclick = (e) => {
  if (e.detail) cast.look(e.clientX, e.clientY)
  const { district, count } = cast.globe.send(e.detail ? cast.globe.nearest(cast.pointer) : undefined)
  if (!e.detail) recipient(0, false)
  $('#now').textContent = district + ' adopted the review guide. ' + count + ' of 6 districts connected.'
  schedule()
}
$('.relay').onclick = () => {
  cast.sendRequest(elapsed)
  deadline = Infinity
  $('#now').textContent = 'Mint sent a request through the team.'
  schedule()
}
const drop = $('.drop')
function ready() {
  cast.ready = drop.matches(':hover, :focus-visible')
  schedule()
}
for (const name of ['focus', 'blur', 'pointerenter', 'pointerleave']) drop.addEventListener(name, ready)
const figure = $('figure')
figure.addEventListener('pointermove', (e) => {
  cast.look(e.clientX, e.clientY)
  deadline = Math.max(deadline, elapsed + 5200)
})
figure.addEventListener('pointerleave', () => cast.look(null))
addEventListener('keydown', (e) => {
  if (e.key === 'Tab') focusLevel = -1
  if (e.defaultPrevented || e.target.closest?.('#workspaces')) return
  if (!paused) {
    // From street level one page turn should always land on a chapter,
    // including directly after a pause has resized the scroll track.
    if (
      progress > 3.106 &&
      progress < 3.929 &&
      !e.altKey &&
      !e.ctrlKey &&
      !e.metaKey &&
      (e.key === 'PageDown' || e.key === 'PageUp')
    ) {
      e.preventDefault()
      levels[e.key === 'PageDown' ? 4 : 3].click()
    }
    return
  }
  const space = e.key === ' ' && e.target.matches?.('body, h1, h2')
  if ((space || ['PageDown', 'PageUp'].includes(e.key)) && !e.altKey && !e.ctrlKey && !e.metaKey) {
    e.preventDefault()
    const reverse = space ? e.shiftKey : e.key === 'PageUp'
    levels[Math.max(0, Math.min(active + (reverse ? -1 : 1), levels.length - 1))].click()
  } else if (['Home', 'End'].includes(e.key)) requestAnimationFrame(sync)
})
addEventListener(
  'pointerdown',
  () => {
    focusLevel = -1
  },
  { passive: true },
)
addEventListener('scroll', sync, { passive: true })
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
addEventListener('popstate', () => {
  clearTimeout(settleTimer)
  const next = linkedLevel()
  focusLevel = -1
  resting = undefined
  scrollTo({ top: anchors[next].offsetTop, behavior: 'instant' })
  sync()
})
stage.parentElement.classList.toggle('stills', paused)
const deepLink = linkedLevel()
overview().catch(() => {}) // The primary renders also work independently.
if (deepLink > 0) scrollTo({ top: anchors[deepLink].offsetTop, behavior: 'instant' })
resize()
motion(paused)
document.fonts.ready.then(resize)
if (active === 0) requestAnimationFrame(() => load(0))
