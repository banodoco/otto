// The pair and the filename are the same on the checkpoint and in
// the copy another team adopts. The review happens in the hands of
// the receiver. This sign tells the crew where to send the work.
import { halo, twinkle } from './actors.js'
import { mix, ramp } from './motion.js'
const { PI } = Math
function line(c, a, b, width, color) {
  c.beginPath()
  c.moveTo(...a)
  c.lineTo(...b)
  c.strokeStyle = color
  c.lineWidth = width
  c.stroke()
}

function glyph(c, x, y, progress, size, color) {
  c.save()
  c.translate(x, y)
  c.rotate(-0.443)
  c.scale(size, size)
  c.lineCap = c.lineJoin = 'round'
  for (const s of [-1, 1]) {
    c.save()
    c.scale(s, 1)
    c.translate(0.134 * (1 - progress), 0.012 * (1 - progress))
    c.beginPath()
    c.moveTo(0.12, -0.203)
    c.lineTo(0.271, -0.203)
    c.arc(0.271, 0, 0.203, -PI / 2, PI / 2)
    c.lineTo(0.116, 0.203)
    c.strokeStyle = color
    c.lineWidth = 0.117
    c.stroke()
    c.restore()
  }
  if (progress > 0.001) line(c, [-0.216 * progress, 0], [0.216 * progress, 0], 0.109, color)
  if (progress < 0.689) {
    c.globalAlpha *= 1 - progress
    for (const s of [1, -1]) line(c, [-0.042 * s, -0.211 * s], [-0.016 * s, -0.354 * s], 0.065, '#fff7dd')
  }
  c.restore()
}

// The first pair leaves their instructions on the station. A miniature
// handoff on the sign leads the next pair across the same route.
export function instructions(c, state, color) {
  const { run, original, stage, confirm, guide, check } = state
  const pair = state.pair || (run ? ['#ff944e', '#ba9bff'] : ['#ff789b', '#63c7ff'])
  const sent = original ? 0 : ramp(stage, 211, 1820)
  c.save()
  c.lineCap = c.lineJoin = 'round'
  for (const dir of [-1, 1]) {
    const x = dir * 0.781
    c.fillStyle = '#0a0c1c'
    c.fillRect(x - 0.218, -0.421, 0.436, 0.406)
    c.fillStyle = pair[dir > 0 ? 1 : 0]
    c.fillRect(x - 0.194, -0.424, 0.388, 0.37)
    c.fillStyle = '#ffffff6a'
    c.fillRect(x - 0.194, -0.424, 0.388, 0.05)
    c.fillStyle = '#12162b'
    for (const eye of [-1, 1]) c.fillRect(x + eye * 0.058 - 0.026, -0.288, 0.052, 0.128)
  }
  if (guide < 1) {
    c.save()
    c.globalAlpha *= 1 - guide
    glyph(c, 0, -0.227, check, 0.654, color)
    c.restore()
  }
  c.save()
  c.globalAlpha *= guide
  const mint = '#7bffca'
  line(c, [-0.484, -0.236], [0.432, -0.236], 0.07, mint)
  for (const d of [-1, 1]) line(c, [0.266, -0.236 + d * 0.136], [0.452, -0.236], 0.064, mint)
  if (sent > 0 && sent < 1) {
    const x = mix(-0.49, 0.49, sent)
    halo(c, x, -0.236, 0.209, '#85fffdbd')
    twinkle(c, x, -0.236, 0.055, '#fcfff3')
  }
  if (confirm > 0) halo(c, 0.781, -0.233, 0.401, '#82ffed74')
  c.restore()
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.scale(0.01, 0.01)
  c.font = '600 35px "IBM Plex Mono",monospace'
  c.fillStyle = check > 0.65 ? '#fff6db' : '#ffebc1'
  c.fillText('review.md', 0, 24)
  c.restore()
}

// A little gold-edged copy lifts out of the central district. The
// recipient gets the reviewed instructions that run the checkpoint.
export function dispatchGuide(c, k, scale, pair, turn = 0.177 * (2 * k - 1)) {
  c.save()
  c.rotate(turn)
  c.scale(scale, scale)
  for (const [w, h, color] of [
    [1.243, 0.692, '#060c23'],
    [1.203, 0.659, '#ffb04e'],
    [1.194, 0.606, '#fff5b3'],
    [1.144, 0.56, '#131935'],
  ]) {
    c.fillStyle = color
    c.beginPath()
    c.roundRect(-w, -h, w * 2, h * 2, 0.107)
    c.fill()
  }
  instructions(
    c,
    { pair, run: true, original: false, stage: 209 + 1607 * k, confirm: 0, guide: 1, check: 1 },
    '#7effd3',
  )
  c.restore()
}
