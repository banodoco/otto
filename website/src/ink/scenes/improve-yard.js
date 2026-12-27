import { grass, shade, shadow } from './improve-pen.js'

const { sin, cos, hypot, round, abs, max, min, PI } = Math
const river = 'M329 329 Q353 311 388 316 Q416 324 454 315 Q499 305 539 317 Q570 322 606 313 Q628 307 670 320 L847 405 911 710 Q874 759 807 766 Q761 782 691 774 C617 787 557 773 495 752 L202 457 Z'

function water(p, outline=river) {
  const { ctx, clip, shape } = p
  shape(outline, '#4b8cff', 2, 1, 1, '#325db9')
  clip(outline, () => {
    ctx.lineCap = 'round'
    for (let j = 0; j < 5; j++) {
      ctx.lineWidth = .96 + .46 * (j % 3)
      ctx.strokeStyle = ['#d3eeff85', '#1747aabb', '#1d77db97', '#fffafa76', '#a8ceff85'][j]
      ctx.beginPath()
      for (let i = 0; i < 270; i++) {
        const x = 520 + 308 * sin(837.4 * i + j), y = 543 + 236 * cos(15.71 * i + 2 * j)
        ctx.moveTo(x, y)
        ctx.quadraticCurveTo(x + 6, y - 2, x + 17 + 10 * sin(i), y - 1 + sin(j))
      }
      ctx.stroke()
    }
    const reflected = 'M340 329 L440 325 417 336 441 341 402 346 418 353 363 350Z M602 325 L670 323 663 363 635 369 640 356 610 349 635 340Z'
    shape(reflected, '#162d7e46', 0)
    p.hatch(reflected, 4, -.12, 1.6, '#2b237e5e')
  })
}

function ripples(p, t, outline=river) {
  p.clip(outline, () => {
    const c = p.ctx
    c.lineCap = 'round'
    for (let layer = 0; layer < 2; layer++) {
      c.beginPath()
      for (let i = 0; i < 16; i++) {
        const y = 332 + 28 * i + layer * 10
        for (let j = 0; j < 5; j++) {
          const s = 7 * i + j, a = t * 1.53 + 4.7 * s
          const x = 305 + min(204, 23 * i) + 77 * j + sin(s) * 28 + sin(a) * 6
          const w = (layer ? 17 : 30) + sin(s * 2.7 + layer) * 11 + 4 * sin(a)
          const b = y + 3 * sin(a * .7), h = 4 + sin(a)
          c.moveTo(x, b)
          c.quadraticCurveTo(x + .24 * w, b - h, x + .51 * w, b)
          c.quadraticCurveTo(x + .78 * w, b + h, x + w, b - 1)
        }
      }
      c.lineWidth = layer ? 2 : 2.42
      c.strokeStyle = layer ? '#e5f6ffc9' : '#152442df'
      c.stroke()
    }
  })
}

// Follow the jagged stonework around the bend, laying each course
// below the previous one. The pale upper face is a tiled work floor.
function quay(p, front, back, depth, base = 0, w = 2.22) {
  const { shape, clip, line, hatch } = p
  const stone = (x, y, u, v, h, down) => {
    const facet = [x,y, u,v, u,v+h, x,y+h, x,y]
    const facing = abs(u-x) > abs(v-y)*1.3
    shape(facet, down ? '#ceb29c' : facing ? '#f3e0cf' : '#ecd0b6', w*.79)
    hatch(facet, down ? 3.13 : 4.28, facing ? -1.02 : 1.19, w*.43, down ? '#391e1799' : '#63351e79')
    if (!facing || down) hatch(facet, 6.43, facing ? .57 : -.46, .74, '#33150855')
    line([x+2, y+1, u-1,v+2], .94, '#fffae3c2')
  }
  for (const down of base ? [1,0] : [0]) {
    const count = front.length
    for (let j = 2; j < count; j += 2) {
      const x = front[j-2], y = front[j-1], dx = front[j]-x, dy = front[j+1]-y
      const n = max(1, round(hypot(dx, dy) / (down ? 64 : 48)))
      for (let i = 0; i < n; i++) {
        stone(x+dx*i/n, y+dy*i/n, x+dx*(i+1)/n, y+dy*(i+1)/n, depth+(down ? base+2*sin(j) : 0), down)
      }
    }
  }
  const floor = [...front, ...back, front[0], front[1]]
  shape(floor, p.C.cream, w)
  clip(floor, () => {
    for (let j = -6; j < 26; j++) {
      const a = 38*j
      line([0,a, 1000,a+348], 1, '#8e532737')
      line([0,a+117, 1000,a-204], 1, '#8e532737')
    }
    for (let i = 0; i < 240; i++) {
      const x = 508 + 473*sin(i*10.8), y = 410 + 337*sin(i*1.6)
      p.dot(x, y, .5 + .45 * sin(i*8), '#b4855b8a')
    }
  })
}

function bollard(p, x, y, k = 1) {
  p.group(x, y, 0, k, () => {
    shadow(p, 0, 0, 19)
    p.oval(0, -2, 15, 5, p.C.stone, 2.5)
    shade(p, [-8,-2,-8,-25,8,-25,8,-2,-8,-2], '#c3ada0', 2.4, 3.1)
    p.line([4,-19,4,-6], 1.72, p.C.white)
    p.oval(0, -25, 16, 5.86, p.C.cream, 2.7)
  })
}

function banks(p) {
  quay(p, [31,324, 58,338, 42,358, 101,377, 92,403, 168,424, 236,402, 258,411, 330,388, 324,376, 385,354, 377,339, 402,330, 402,298],
    [345,271, 280,173, 169,159, 107,183, 85,212, 96,246, 40,265], 31, 25)
  quay(p, [599,293, 599,325, 621,320, 627,327, 669,315, 703,318, 752,329, 782,355, 841,414, 902,435, 891,419, 960,393, 958,369, 980,353, 979,304],
    [928,285, 941,250, 907,228, 918,206, 782,165, 696,176, 648,272], 18, 15)
  bollard(p, 367, 345, .9)
  bollard(p, 659, 308, .86)
  grass(p, 75, 339, .6)
  grass(p, 938, 371, .55)
}

function piers(p) {
  quay(p, [13,665, 22,702, 65,720, 54,731, 141,752, 159,745, 214,760, 326,753, 339,764, 450,750, 479,756, 556,731, 553,681, 540,664, 550,626, 536,615, 549,576, 511,549],
    [484,493, 414,473, 397,444, 323,421, 256,422, 168,448, 135,438, 82,457, 79,485, 37,510, 43,535, 14,561], 24, 0, 2.8)
  quay(p, [825,557, 839,581, 828,621, 841,638, 831,680, 849,699, 839,722, 899,736, 947,716, 939,701, 975,681, 970,655, 989,644, 983,569],
    [964,523, 971,494, 942,474, 948,449, 907,434, 833,453, 811,474, 817,505], 24, 21, 2.8)
  grass(p, 450, 733, .95)
  grass(p, 94, 479, .93)
  grass(p, 944, 686, .88)
  bollard(p, 890, 703)
}

export function yard(p, s) {
  p.layer('improve:water', () => water(p), [180,293,760,499])
  ripples(p, s.t)
  p.layer('improve:banks', () => banks(p), [14,100,982,443])
}

export function foreland(p) {
  p.layer('improve:piers', () => piers(p), [4,375,992,423])
}

export {water, ripples, banks, piers, quay, bollard}
