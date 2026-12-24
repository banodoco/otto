import { Cast, clamp, smooth } from './cast.js'
import { paintNight, paintGalaxy } from './night.js'
import { openExample } from './example.js'

const $ = (s) => document.querySelector(s)
const all = (s) => [...document.querySelectorAll(s)]
const stage = $('.stage'),
  night = $('#night')
const cast = new Cast($('#cast'))
const backgrounds = all('.world'),
  sections = all('section'),
  notes = all('.notes')
const levels = all('.rail a'),
  anchors = all('.anchors div'),
  meter = all('.level i')
const reduce = matchMedia('(prefers-reduced-motion: reduce)')
const pause = $('#pause')
let paused = reduce.matches,
  active = -1,
  step = 0,
  elapsed = 0,
  lastTime = 0,
  deadline = 7800,
  req = 0
let position = 0,
  progress = 0,
  target = 0,
  settleTimer,
  previousDraw = -1,
  focusLevel = -1

// The downloadable document supplies an inline asset map. Hosted versions
// load each texture only when the corresponding scene comes within reach.
const asset = (name) => window.OTTO_ART?.[name] || '/art/' + name + '.webp'
const loaded = new Set()
// Choose one atlas resolution per visit, including when a phone is rotated.
const displayWidth = $('figure').getBoundingClientRect().width
const artSuffix =
  Math.min(screen.width, innerWidth) <= 740 || displayWidth * devicePixelRatio <= 720 ? '-small' : ''
function setBackground(i) {
  if (i === 3) {
    paintGalaxy(backgrounds[i], stage.clientWidth, stage.clientHeight)
    return
  }
  const suffix = innerWidth <= 740 ? '-small' : ''
  backgrounds[i].style.backgroundImage = 'url(' + asset(['valley', 'outpost', 'city'][i] + suffix) + ')'
}
function load(i) {
  if (i < 0 || i > 3 || loaded.has(i)) return
  if (i === 3) load(2)
  loaded.add(i)

  const img = new Image(),
    ground = new Image()
  if (i !== 3) img.src = asset('pieces' + (i + 2) + artSuffix)
  ground.src = asset(['island', 'reactor', 'arcology', 'planet'][i] + artSuffix)
  setBackground(i)
  const decode = (image, collection) => {
    image
      .decode()
      .then(() => {
        collection[i] = image
        schedule()
      })
      .catch(() => {
        loaded.delete(i)
      })
  }
  if (i !== 3) decode(img, cast.sheets)
  decode(ground, cast.plinths)
}

function renderLevel(l) {
  const prior = active
  const carriesFocus = sections[prior]?.contains(document.activeElement)
  active = l
  stage.dataset.level = l + 1
  const to = (l + 1) % sections.length
  sections.forEach((s, i) => {
    s.inert = i !== l
    if (notes[i - 1]) notes[i - 1].inert = i !== l
    meter[i].classList.toggle('on', i <= l)
    if (i === l) levels[i].setAttribute('aria-current', 'step')
    else levels[i].removeAttribute('aria-current')
  })
  $('#now').textContent = levels[l].getAttribute('aria-label')
  $('.level span').textContent = 'Level 0' + (l + 1)
  $('.scroll span').textContent = to ? 'Scroll to evolve' : 'Back to top'
  $('.scroll').setAttribute('href', levels[to].hash)
  $('.scroll').classList.toggle('up', !to)
  $('figcaption').textContent = [
    'Six block agents can form different teams. The mint piece fits the last gap in a square.',
    'The square becomes an island. An agent carries work across a bridge toward a shared goal.',
    'The same team staffs a station. Work passes from the author to a crowded review queue.',
    'The pieces become a city. The backup reviewer takes the request and signs off.',
    'The city is one district on a planet made of thousands of blocks. Teams exchange work across the world.',
  ][l]
  if (l === 0) deadline = elapsed + 7800
  if (!paused && prior !== -1 && Math.abs(position - l) < 0.86)
    for (const node of [sections[l], notes[l - 1]]) {
      if (node === notes[0]) continue
      node?.animate(
        [
          { opacity: 0.62, translate: '0 ' + (l > prior ? 8 : -8) + 'px' },
          { opacity: 1, translate: '0 0' },
        ],
        { duration: 220, easing: 'cubic-bezier(.15,.55,.3,1)' },
      )
    }
  if (focusLevel === l || (carriesFocus && focusLevel === -1)) {
    sections[l].firstElementChild.focus({ preventScroll: true })
    focusLevel = -1
  }
  if (l > 0) {
    load(l - 1)
    load(l)
  }
}
function sync() {
  const last = sections.length - 1
  const next = clamp(scrollY / step / last) * last
  const level = Math.round(next)
  if (next > 0) load(Math.min(last - 1, Math.floor(next)))

  clearTimeout(settleTimer)
  if (paused || previousDraw === -1) {
    progress = target = level
    scenery()
  } else {
    const base = Math.floor(next)
    const fractional = clamp((next - base - 0.075) / 0.85)
    const desired = base + fractional
    if (next === position || (next - position) * (desired - progress) >= 0) target = desired
    else target = progress
  }
  position = next
  settleTimer = setTimeout(
    () => {
      // A slow reader can pause on the notch or on the solved square.
      // Avoid undoing their work at every individual detent of a mouse wheel.
      if (!paused) target = next > 0.114 && next < 0.5 ? (next < 0.287 ? 0.235 : 0.486) : level
      if (location.hash && levels[level].hash !== location.hash)
        history.replaceState(null, '', levels[level].hash)
      schedule()
    },
    Math.abs(next - level) < 0.08 ? 120 : 860,
  )
  schedule()
}
function scenery() {
  const level = Math.round(progress)
  if (level !== active) renderLevel(level)
  backgrounds.forEach((el, i) => {
    const f = i === 0 ? smooth((progress - 0.44) / 0.41) : smooth((progress - i - 0.17) / 0.64)
    el.style.opacity = f
    el.style.visibility = f === 0 || progress > i + 1.86 ? 'hidden' : 'visible'
    el.style.transform = f > 0 && f < 1 ? 'scale(' + (1 + 0.125 * (1 - f)) + ')' : 'none'
  })
  // The first card and the solved square share the foreground.
  // Wait for the slab to tip away before the example comes into view.
  notes[0].style.opacity = smooth((progress - 0.69) / 0.18)
  $('.shade').style.opacity = smooth((progress - 0.44) / 0.41)
}
const modal = $('dialog')
function draw(now) {
  req = 0
  if (document.hidden || modal.open) {
    lastTime = 0
    return
  }
  if (!paused) {
    const dt = lastTime ? Math.min(now - lastTime, 180) : 16.7
    elapsed += lastTime ? Math.min(now - lastTime, 260) : dt
    lastTime = now
    if (active === 0 && position < 0.06 && elapsed > deadline) shuffle()
    if (progress !== target) {
      const diff = target - progress
      const speed =
        (progress < 1 || progress > 3 ? 0.00091 : 0.0012) * (1 + Math.max(0, Math.abs(diff) - 0.8) * 1.9)
      progress += Math.sign(diff) * Math.min(speed * dt, Math.abs(diff) * (1 - Math.exp(-dt / 65)))
      if (Math.abs(target - progress) < 0.003) progress = target
      scenery()
    } else if (now - previousDraw < 31 && elapsed > cast.start + 840) {
      schedule()
      return
    }
    schedule()
  }
  cast.draw(progress, elapsed, paused)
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
  const newStep = anchors[1].offsetTop
  const rotated = step && step !== newStep
  step = newStep
  if (rotated) scrollTo({ top: position * step, behavior: 'instant' })
  paintNight(night, stage.clientWidth, stage.clientHeight)
  cast.resize()
  sync()
}
function shuffle() {
  if (position > 0.06) scrollTo({ top: 0, behavior: paused ? 'instant' : 'smooth' })
  deadline = elapsed + (cast.layout === 2 ? 9600 : 5400)
  cast.shuffle(elapsed, paused)
  schedule()
}
function motion(value) {
  paused = value
  if (paused) cast.start = -10000
  lastTime = 0
  stage.classList.toggle('paused', paused)
  pause.title = paused ? 'Play animation' : 'Pause animation'
  pause.setAttribute('aria-label', pause.title)
  pause.querySelector('path').setAttribute('d', paused ? 'M5 2l13 8L5 18Z' : 'M4 3h4v14H4zm8 0h4v14h-4z')
  sync()
}
pause.onclick = () => motion(!paused)
reduce.addEventListener('change', () => motion(reduce.matches))
$('#shuffle-button').onclick = shuffle
all('.inspect').forEach((button) => (button.onclick = () => openExample(button.dataset.example)))
$('dialog').addEventListener('close', schedule)
all('a[href^="#"]').forEach((link) =>
  link.addEventListener('click', (e) => {
    if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return
    e.preventDefault()
    const id = link.hash
    const index = anchors.indexOf($(id))
    if (location.hash !== id) history.pushState(null, '', id)
    focusLevel = e.detail === 0 ? index : -1
    if (index === active && focusLevel >= 0) {
      sections[index].firstElementChild.focus({ preventScroll: true })
      focusLevel = -1
    }
    scrollTo({ top: index * step, behavior: paused ? 'instant' : 'smooth' })
  }),
)
const figure = $('figure')
figure.addEventListener('pointermove', (e) => {
  cast.look(e.clientX, e.clientY)
  deadline = elapsed + 5200
})
figure.addEventListener('pointerleave', () => cast.look(null))
addEventListener('keydown', (e) => {
  if (e.key === 'Tab') focusLevel = -1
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
new ResizeObserver(resize).observe(figure)
const deepLink = levels.findIndex((link) => link.hash === location.hash)
if (deepLink > 0) scrollTo({ top: anchors[deepLink].offsetTop, behavior: 'instant' })
resize()
motion(paused)
document.fonts.ready.then(resize)
if (active === 0) requestAnimationFrame(() => load(0))
