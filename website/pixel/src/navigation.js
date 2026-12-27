import { clamp, mix } from './motion.js'

// The five chapters are the only destinations. Each trip is timed once,
// independently of scroll distance, refresh rate and time spent in a scene.
// Leave most of the path at cruising speed so the little turns and handoffs
// already animated in the artwork don't get another long ease-in and out.
const duration = [1120, 900, 920, 1640]

function glide(t) {
  const edge = 0.14
  if (t < edge) return (t * t) / (2 * edge * (1 - edge))
  if (t > 1 - edge) return 1 - glide(1 - t)
  return (t - edge / 2) / (1 - edge)
}

export function travel(from, to, start) {
  const distance = Math.abs(to - from)
  if (distance > 1 || distance === 0) return null
  const scene = Math.floor(Math.min(from, to))
  const length = Math.max(100, duration[scene] * distance * (to < from ? 0.78 : 1))
  return {
    from,
    to,
    start,
    length,
    at(now) {
      const t = clamp((now - this.start) / length)
      if (t === 1) return to
      return mix(from, to, glide(t))
    },
  }
}

// A trackpad can send a long sequence of decreasing deltas well after the
// fingers have lifted. Consume one direction per burst, even if the animation
// finishes before inertia does. A genuine reversal can interrupt immediately.
export class WheelGesture {
  last = -Infinity
  sum = 0
  used = 0

  read(delta, time) {
    if (!delta) return 0
    const direction = Math.sign(delta)
    const gap = time - this.last
    this.last = time
    if (gap > 180) {
      this.used = 0
      this.sum = 0
    }
    if (direction === this.used) {
      this.sum = 0
      return 0
    }
    if (Math.sign(this.sum) !== direction) this.sum = 0
    this.sum += delta
    if (Math.abs(this.sum) < (this.used ? 55 : 32)) return 0
    this.sum = 0
    this.used = direction
    return direction
  }
}

export function listenForSteps(stage, step, jump) {
  const wheel = new WheelGesture()
  const directory = document.querySelector('#workspaces')
  const zoomed = () => window.visualViewport?.scale > 1.01
  const free = () => zoomed() || directory.matches(':popover-open')
  const touchMode = () => (stage.style.touchAction = zoomed() ? 'auto' : 'pan-x pinch-zoom')
  touchMode()
  window.visualViewport?.addEventListener('resize', touchMode)

  addEventListener(
    'wheel',
    (event) => {
      if (
        event.defaultPrevented ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        event.altKey ||
        free()
      )
        return
      const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? innerHeight : 1
      const y = event.deltaY
      if (Math.abs(event.deltaX) > Math.abs(y) || !y) return
      event.preventDefault()
      const direction = wheel.read(y * unit, event.timeStamp)
      if (direction) step(direction)
    },
    { passive: false },
  )

  // Keep pinch zoom and native horizontal gestures. A swipe claims at most
  // one chapter, regardless of velocity or how far the finger travels.
  let touch
  const release = () => {
    touch = undefined
  }
  stage.addEventListener(
    'touchstart',
    (event) => {
      release()
      if (free() || event.touches.length !== 1) return
      const { clientX, clientY } = event.touches[0]
      touch = { x: clientX, y: clientY }
    },
    { passive: true },
  )
  stage.addEventListener(
    'touchmove',
    (event) => {
      if (!touch || event.touches.length !== 1) return
      const dx = Math.abs(event.touches[0].clientX - touch.x)
      const dy = touch.y - event.touches[0].clientY
      if (dx > 25 && dx > Math.abs(dy)) return release()
      if (Math.abs(dy) < 34 || Math.abs(dy) < dx * 1.2) return
      release()
      if (!free()) step(Math.sign(dy))
    },
    { passive: true },
  )
  for (const name of ['touchend', 'touchcancel']) stage.addEventListener(name, release, { passive: true })

  addEventListener('keydown', (event) => {
    const { key, target } = event
    if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey || free()) return
    if (target.isContentEditable || target.closest?.('input,textarea,select')) return
    const space = key === ' ' && !target.closest?.('button,[role=button]')
    const up = key === 'PageUp' || key === 'ArrowUp' || (space && event.shiftKey)
    const down = key === 'PageDown' || key === 'ArrowDown' || space
    if (!up && !down && key !== 'Home' && key !== 'End') return
    event.preventDefault()
    if (event.repeat) return
    if (up || down) step(up ? -1 : 1, true)
    else jump(key === 'End')
  })
}
