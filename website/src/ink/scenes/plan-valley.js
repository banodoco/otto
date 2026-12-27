import { drawTug } from './vision-tug.js'
import {breeze,whistle} from './plan-beats.js'

const { sin, cos, PI, max, min, atan2 } = Math
const sheet = 'M15 697 Q58 510 104 317 Q117 265 145 259 C126 295 182 282 250 280 Q536 276 882 282 C929 283 935 248 952 265 Q961 276 958 325 L983 668 C986 705 945 727 896 722 Q530 714 155 722 C84 720 3 751 15 697 Z'

// The loose corners turn back on themselves. The graph lines are closer
// together across the far side and describe the curl in front of the blocks.
function paper(p) {
  const { C, line, shape, hatch, clip } = p
  const lip = 'M889 721 Q948 718 962 669 L983 683 Q972 733 889 721 Z'
  const corner = 'M15 711 Q15 699 40 692 Q35 724 66 728 Q23 733 15 711 Z'
  const back = 'M104 317 Q115 264 145 259 Q123 282 104 317 Z'
  for (const d of ['M18 715 L26 702 L970 682 Q971 736 901 730 L116 729 Q29 743 18 715 Z',
    'M49 718 L141 714 L909 719 L964 714 L925 730 L865 726 L268 727 L57 734 Z']) {
    hatch(d, 5, -.43, 1, '#40261488')
  }
  shape(sheet, '#fff8ed', 4.2, 1, .47)
  clip(sheet, () => {
    for (let i = -12; i <= 12; i++) {
      const x = 483 + i * 41
      line(`M${495 + 33*i} 256 Q${498 + 37*i} 535 ${x} 727`, 1.29, '#80695636')
    }
    for (let i = 0; i <= 15; i++) {
      const y = 298 + i * (21 + i * .47)
      line(`M5 ${y - 11} Q98 ${y + 3} 226 ${y} Q544 ${y - 4} 899 ${y} Q955 ${y} 988 ${y - 17}`, 1.22, '#80695638')
    }
    // A very light fold right down the spine of the book.
    line('M501 277 Q507 419 505 722', 9, '#e1c4a418')
    line([503,278,507,724], 5, '#ffffffb5')
    hatch('M944 254 Q978 313 965 556 L951 343 Q953 294 944 254 Z', 4, -.7, 1.1, '#57412f6c')
    hatch('M703 723 L911 702 L980 668 L969 735 Z', 4.5, -.56, 1, '#7f553b30')
  })
  for (const d of [back, lip, corner]) {
    shape(d, '#ecdac4', 3.2)
    hatch(d, 4.7, -.94, 1.15, '#39231470')
  }
  line('M112 319 Q115 306 126 293 M950 311 Q951 278 946 274 M937 708 Q948 700 951 693', 1.5, '#59402cba')
}

// Position where the unwinding paper first reveals a printed detail.
export function inkEdge(p,t){
  const shut=1-p.ease(t,.03,.77)
  return 720-136*shut-min(23,shut*69)-1.9
}

export function roller(p, y, shut) {
  const { shape, line, hatch } = p
  const r = min(23, shut * 69)
  if (r <= 0) return
  const x = 16 + (704 - y) * .24, end = 980 - (704 - y) * .06
  p.group(0, y, 0, 1, () => {
    const roll = `M${x} ${-r} Q425 ${-r - 3} ${end} ${-r} Q${end + r} 0 ${end} ${r} L${x} ${r} Z`
    shape(roll, '#ffeeda', 3.7)
    line([x + 5, -r * .7, end - 7, -r * .7], r * .34, '#ffffffb4')
    hatch([x, .1 * r, end, .3 * r, end, r, x, r], 4.4, -.9, 1.1, '#51392973')
    p.oval(x, 0, r * .51, r, '#dcc2a6', 3.7)
    p.group(x, 0, 0, r / 22, () => line('M-3 -19 Q8 -16 5 5 Q3 19 -3 10 Q-6 2 -1 -4', 3))
  })
}

// Each horizontal ledge is a cutout on the flat map. As the page settles
// the three risers open in succession, carrying the higher courses with them.
const banks = [
  [
    { h: 59, edge: [[89,494],[247,493],[294,483],[324,483],[334,463],[354,462],[369,416]],
      joints: [[.47],[],[],[],[],[]] },
    { h: 72, edge: [[103,420],[247,420],[299,405],[339,390],[364,359],[374,335]],
      joints: [[.41],[],[],[],[]] },
    { h: 61, edge: [[110,325],[240,327],[211,360],[286,361],[306,337],[332,337],[373,279]],
      joints: [[],[],[],[],[],[]], back: [[369,271],[332,268],[284,268],[262,261],[154,254]] },
  ], [
    { h: 58, edge: [[920,495],[757,493],[738,477],[684,475],[664,439],[627,424],[640,391]], joints: [[.57],[],[],[],[],[]] },
    { h: 74, edge: [[914,424],[758,424],[703,411],[664,388],[641,364],[647,342]], joints: [[.32],[],[],[],[]] },
    { h: 64, edge: [[888,326],[823,327],[844,367],[730,367],[709,344],[664,342],[647,292],[650,279]],
      joints: [[],[],[.52],[],[],[],[]], back: [[689,273],[798,268],[856,273]] },
  ],
]
const tiers = [0,1,2]
function rise(p, t, i, side) {
  const start = .12 + .103 * i + .058 * side
  return .29 + p.ease(t, start, .32) * .71 + .053 * (p.ease(t, start + .19, .14) - p.ease(t, start + .33, .125))
}

function printCourse(p, spec, side, i, sketch) {
  const { line, shape, hatch, mix, fade, C } = p
  const { h, edge, joints } = spec
  const top = edge
  const back = spec.back || (side ? [[747,300],[870,302]] : [[337,306],[158,307]])
  const thick = h
  const direction = side ? -1 : 1
  for (let j = top.length - 2; j >= 0; j--) {
    const [x0, y0] = top[j], [x1, y1] = top[j + 1]
    if (y1 > y0 + 5 || (x1 - x0) * direction < -6) continue
    const front = Math.abs(y0 - y1) < 6
    const d = [x0, y0 - 1, x1, y1 - 1, x1, y1 + thick, x0, y0 + thick, x0, y0 - 1]
    shape(d, front ? '#f9ebdb' : '#deccb6', 3.43, 1, .63)
    if (!front) {
      hatch(d, 4.33, -.92, 1.28, '#331d1292')
      hatch(d, 8.69, .97, .86, '#68473147')
    } else {
      hatch(d, 5.6, -.82, 1.02, '#69452e1e')
      line([x0 + direction * 3, y0 + 4, x1 - direction * 5, y1 + 4], 3.6, '#fffbeb99')
      line([x0, y0 + thick - 4, x1, y1 + thick - 4], 4, '#a97d5121')
    }
    if (sketch) fade(sketch, () => {
      hatch(d, 3.2, -.98, 3.6, '#38312d')
      hatch(d, 4.1, -1.05, .86, '#fff7dd87')
    })
    for (const a of joints[j]) {
      const x = mix(x0, x1, a), v = mix(y0, y1, a)
      line([x,v,x-1,v+thick], 2.45, '#392a21')
      line([x,v+thick-4,x+4,v+thick], 2.3)
    }
  }
  const cap = top.concat(back, [top[0]])
  shape(cap, C.cream, 3.8, 1, .45)
  p.clip(cap, () => {
    line(top.map(([u,v]) => [u,v-4]), 5, '#ffffff95')
    if (i === 2) {
      hatch(top.map(([u,v]) => [u,v-11]).concat([...top].reverse()), 5.1, -.62, 1, '#ad785028')
    } else {
      const shade = top.map(([u,v]) => [u,v-16]).concat(back)
      hatch(shade, 4.6, -.53, 1.1, '#34231365')
    }
  })
}

// The hatching is dry ink. Move each piece as a whole and uncover it
// from the bottom. Only the foot of the advancing wall needs a fresh line.
const slabs=banks.map((courses,side)=>courses.map((spec,i)=>{
  const low=Math.max(...spec.edge.map(z=>z[1]))+spec.h+7
  const high=i===2?244:287
  return {rect:[side?616:81,high,326,low-high],key:'map:ledge:'+side+':'+i}
}))
function course(p,spec,side,y,height,i,sketch){
  const {rect,key}=slabs[side][i]
  p.group(0,y,0,1,()=>{
    const sheet=()=>{
      if(sketch<1)p.layer(key,()=>printCourse(p,spec,side,i,false),rect)
      if(sketch)p.fade(sketch,()=>p.layer(key+':ink',()=>printCourse(p,spec,side,i,true),rect))
    }
    if(height>=1)return sheet()
    const thick=height*spec.h
    const coast=spec.edge.map(([x,v])=>[x,v+thick+2])
    const [x0,v0]=coast[0],[x1,v1]=coast.at(-1),d=side?-1:1
    const outline=[[x0-d*8,169],[x0-d*8,v0],...coast,[x1+d*8,v1],[x1+d*8,169]]
    p.clip(outline,sheet)
    for(let j=1;j<coast.length;j++){
      const [x,v]=coast[j-1],[u,w]=coast[j]
      if(w>v+5||(u-x)*d< -6)continue
      p.line([x,v-2,u,w-2],3.43)
    }
  })
}

export function bank(p, t, side) {
  const spec = banks[side]
  const heights = tiers.map(i => rise(p,t,i,side))
  const y = tiers.map(i => spec.slice(0, i+1).reduce((a,c,j)=>a + c.h * (1 - heights[j]),0))
  const sketch = 1 - p.ease(t,.09,.43)
  for (const i of tiers) course(p,spec[i],side,y[i],heights[i],i,sketch)
  p.group(0, y[2], 0, 1, () => {
    p.line(side ? 'M657 318 L736 318 L749 336 L828 335' : 'M293 324 L315 289 L363 289', 2.84)
    p.line(side ? 'M785 335 L807 365' : 'M185 325 L225 265 M291 327 L283 340', 1.45, '#8e61395b')
    p.line(side ? 'M872 316 L875 319 M877 314 L878 315 M849 306 L851 306' : 'M315 324 L317 323 M322 318 L324 315 M318 316 L318 315', 1.7,'#705036ae')
  })
  return y
}

function sprig(p, x, y, scale, t, q) {
  if (!q) return
  const gust=breeze(t-((x-167)/1000))
  p.group(x,y,0,scale, () => {
    const { line, hatch } = p
    hatch('M-26 0 Q1 -6 33 -1 L22 4 L-28 4 Z', 4,-.54,1,'#432a17af')
    for (const [i, [a,b,c,d]] of [[-6,1,-17,-12],[-3,0,-6,-22],[2,-1,10,-22],[6,0,18,-15],[12,0,23,-6]].entries()) {
      const bend = 1.48 * sin(t*3 + x + i*.27) + gust*(4+.74*sin(t*8+i))
      const blade = `M${a} ${b} Q${(a+c)/2 - 2 + bend} ${d*.84} ${c + bend*1.5} ${d+3*gust}`
      line(blade,5.9,'#b3af68bd',q)
      line(blade,2.7,p.C.ink,q)
    }
  })
}

function ladder(p, t) {
  // Bury the far stile just behind the shaded edge as the bank rises.
  const up=p.ease(t,.56,.4)
  p.group(604,393,.42,.12+.88*up, () => {
    const { C, line, shape } = p
    for (let i = 0; i < 7; i++) {
      const y = i * -9.3 - 6
      line([1,y,18,y],4.5)
      line([2,y,16,y],1.28,C.stone)
    }
    for (const x of [0,18]) shape([x-2,1,x-3,-74,x+2,-74,x+2,1,x-2,1], '#edcea3',2.55)
  })
  p.line('M594 393 Q599 390 604 393 Q608 396 612 393 M612 401 Q617 398 622 401 L628 400',2.6)
}

function shadows(p) {
  p.hatch('M51 554 L201 529 L320 540 L349 553 L308 565 L108 567 Z',5,-.51,1.18,'#402614a3')
  p.hatch('M605 502 L904 536 L952 558 L709 564 Z',5,-.51,1.18,'#40261499')
}

function ground(p,t,wind=t) {
  const { shape, hatch } = p
  shape('M350 391 L350 343 Q397 337 421 353 L439 365 L444 387 L422 402 L396 414 Z', '#e7d2ba',3)
  hatch('M350 391 L350 343 L439 365 L444 387 L422 402 L396 414 Z',4.4,-.75,1,'#3021128c')
  shape('M345 377 L351 342 Q398 337 424 355 L439 365 L412 379 Z','#fff2dd',3)
  p.line('M393 380 L393 409 M419 375 L420 399',2.2)
  shape('M515 371 Q532 349 573 353 Q614 347 658 334 L691 375 Z','#ffefda',3)
  sprig(p,397,359,.74,wind,p.ramp(t,.48,.16))
  sprig(p,564,356,.65,wind,p.ramp(t,.47,.16))
  ladder(p,t)
}

function ledges(p,t,wind=t) {
  const [left,right]=banks.map((_,side)=>bank(p,t,side))
  const q = p.ramp(t,.62,.18)
  sprig(p,167,395+left[1],1.05,wind,q)
  sprig(p,261,326+left[2],.87,wind,q)
  sprig(p,779,332+right[2],.96,wind,q)
  sprig(p,819,286+right[2],.94,wind,q)
  sprig(p,884,406+right[1],.97,wind,q)
  return [left[2],right[2]]
}

const river = 'M303 767 C304 735 303 690 343 666 Q365 656 359 633 Q353 616 377 603 C411 584 359 565 332 550 L311 360 Q380 363 438 362 Q458 356 479 361 Q498 364 512 359 Q535 356 562 364 L695 369 L683 533 C613 535 560 557 540 580 C514 609 498 579 482 625 Q474 640 452 649 Q446 670 431 672 C395 687 398 732 397 768 Z'

function stream(p) {
  const { C, line, shape, hatch } = p
  shape(river, C.blue, 4)
  p.clip(river, () => {
    shape('M320 391 L448 370 L437 405 L404 436 L391 476 L337 547 L293 544 Z', '#1843ad54', 0)
    hatch('M332 545 L311 362 L462 366 L452 405 L395 456 L359 525 Z', 5.3, -.9, 1.5, '#183d8b7c')
    shape('M624 406 L663 375 L701 359 L690 550 L532 590 L567 559 L609 528 Z','#0736994f',0)
    hatch('M618 404 L663 375 L701 365 L684 546 L567 562 Z', 5.4,-.79,1.3,'#15133b70')
    line('M429 680 Q393 689 395 764 M305 765 Q303 695 334 675', 9, '#1e4fa977')
    for (let i=0;i<9;i++) {
      const x = 311+i*9.9
      line(`M${x} 771 Q${x-4} 709 ${x+24} 687`, 4+2*sin(i*8), i%3 ? '#ffffff42' : '#244da857')
    }
  })
}

const ripples = [
  [451,375,26],[559,395,17],[453,414,26],[417,446,19],[569,443,25],[399,487,25],
  [565,490,24],[413,548,19],[522,550,19],[473,561,28],[450,582,21],[422,608,23],
  [434,627,18],[383,664,26],[423,535,9],
]

function water(p,t) {
  p.layer('plan:water', () => stream(p), [286,345,429,436])
  for (const [i,[x,y,size]] of ripples.entries()) {
    const thin = i === 1 || i === 10 || i === 14
    const a = i * 4 + t * 1.84
    const swell = 3.9 + sin(a) * 1.6
    p.group(x + 3.7 * cos(a), y + 3.5 * sin(a), -.04 - .021 * i, size/23, () => {
      p.line(`M-28 1 C-15 ${-swell} -11 ${-swell} -3 0 Q7 ${swell} 18 0 Q24 -3 29 -1`, thin?3:3.34,thin?p.C.cream:p.C.ink)
    })
  }
  // A pair of broken reflections follow the channel around the bend and
  // tip over the edge with the faster, darker strokes of the falls.
  for(let i=0;i<2;i++) {
    const age=(.48*t+i*.53)%1
    const x=485-i*30-98*age+9*sin(2*PI*age)
    const y=542+139*age**1.31
    const width=sin(age*PI)*(.55+.16*sin(14*age))
    p.group(x,y,-.17-.26*age,width,()=>{
      p.line('M-16 2 Q-6 4 2 0 Q7 -3 13 -2 M18 -1 L21 0',3.3,p.C.white)
    })
  }
}

// The same boat from the easel gains a small wake. Clip the bow behind the
// moving waterline so the paint never slides on top of the ink.
function ferry(p,t,open,s={t}) {
  const { C, line, clip } = p
  const toot=whistle(t,s)
  const wakeKick=whistle(t,s,.12)
  // The river folds back into the same chalk line on the easel.
  const wave=(rate,offset=0)=>p.mix(sin(s.t*rate+offset),sin(t*rate+offset),open)
  const x = 496 - 12 * open - 9 * wave(1.13,.48)-5*wakeKick
  const lift = wave(3.1)
  const y = 521 + 2.5 * lift - 35*(1-open)
  p.group(x,y,0,1, () => {
    const wake = `M-100 -1 Q-87 ${-6-6*wakeKick} -76 -2 C-64 4 -56 ${8*lift-11*wakeKick} -44 0 Q-31 ${-7*lift} -18 1 Q-2 ${8*lift} 11 0 Q23 ${-8*lift} 37 0 Q51 ${7*lift} 62 -1 Q72 ${-5-7*wakeKick} 85 1 Q91 3 98 0`
    clip(wake + ' L115 -164 L-110 -164 Z', () => {
      drawTug(p, 0, 1.3*lift-2.7*toot, 1.14, {angle:.047*wave(3.1,.6)+.041*toot,puff:.98+.057*wave(2.7,PI/2)-.27*(1-open)+.29*toot})
    })
    line(wake,3.98)
    line(`M-80 5 Q-72 ${9+2*lift} -67 6 M52 8 Q61 ${3-2*lift} 69 5`,2.6,C.cream)
    if(toot>0)p.group(-15,-86,-.11,toot,()=>{
      line('M-8 -3 L-26 -6 M-4 -9 Q-11 -15 -18 -21 M1 -14 L-4 -30',3.3,C.cream)
    })
    if(wakeKick>0)p.group(-65,-9,.19,wakeKick,()=>{
      p.shape('M-3 -3 Q-19 -5 -21 -12 Q-20 -20 -12 -16 Q-7 -13 -3 -3 Z',C.cream,2.7)
      p.dot(-29,-22,3,C.white)
    })
    const phase = t%3.8
    if (phase > 1.45 && phase < 3.1) {
      const age = (phase-1.45)/1.65
      p.fade(sin(age*PI)*open, () => p.oval(74+19*age,-129-17*age,4.4+age*2,4.4+age,C.cream,2.4))
    }
  })
}

function falls(p,t,flow) {
  const { C, line, shape } = p
  const end = 720+47*flow
  p.clip(river, () => {
    for (let i=0;i<8;i++) {
      const age = (t*1.38 + i*.27)%1
      const x = 312 + i*11.05
      const y = 657 + 119*age
      const trace = v => x + max(0,(749-v)/73)**2 * 24
      const length = i%2 ? 31 : 22
      line(`M${trace(y)} ${y} Q${trace(y+length/2)-1.4} ${y+length/2} ${trace(y+length)} ${y+length}`,i%2 ? 3.36 : 2.47,i%2 ? C.white : '#0b2261', p.ramp(end,y,length))
    }
  })
  p.group(351,end+sin(t*7)*1.6,0,1, () => {
    shape('M-48 -8 Q-58 -5 -57 3 Q-55 13 -39 7 Q-29 2 -22 8 Q-14 16 -4 9 Q6 2 15 9 Q27 17 35 7 Q40 3 48 6 Q59 9 57 1 Q56 -4 45 -6', C.white, 3.75)
    shape('M-48 -7 Q-38 -3 -32 -11 Q-24 -20 -15 -10 Q-6 -1 4 -13 Q10 -20 20 -11 Q28 -2 32 -9 Q40 -19 47 -7 L46 1 L-47 1 Z', C.white,0)
    line('M-44 -9 Q-39 -6 -33 -11 M-15 -11 Q-6 -5 0 -12 M29 -6 Q34 -13 40 -12',2.2,C.cream)
  })
  if (flow < 1) return
  for (const side of [-1,1]) {
    for (let i=0;i<2;i++) {
      const age = (t*.98+.47*i+.13*side)%1
      const x = 351+side*(45+30*age+i*7)
      const y = 763 - (i ? 18 : 34)*sin(PI*age)
      p.group(x, y, atan2(-cos(age*PI)*2,side), .35+.65*sin(PI*age), () => {
        shape('M-9 -1 C-2 -5 7 -8 8 -1 C10 6 0 7 -9 -1 Z',C.cream,2.9)
      })
    }
  }
}

export function valley(p,s,stage) {
  const { t,ambient=t } = s
  const open = p.ease(t,0,.81)
  const shut = 1 - p.ease(t,.03,.77)
  const roll = 720 - 136*shut
  const flow = p.ease(t,.79,.19)
  p.group((1-open)*213,0,0,.71+.29*open, () => {
    const paperLayers = () => {
      p.layer('plan:paper', () => paper(p), [0,245,1000,505])
      p.layer('plan:shade', () => shadows(p), [36,480,940,93])
    }
    if (shut>0) p.clip([0,0,1000,0,1000,roll,0,roll],paperLayers)
    else paperLayers()
    if (flow < 1) {
      const end = roll + 47*flow
      p.clip([0,0,1000,0,1000,end,0,end], () => water(p,ambient))
      if (flow) p.fade(p.ease(flow,0,.54), () => falls(p,ambient,flow))
      if (shut>0) p.fade(p.ease(shut,0,.1), () => roller(p,roll,shut))
    } else {
      water(p,ambient)
      falls(p,ambient,flow)
    }
    ground(p,t,ambient)
    const [left,right] = ledges(p,t,ambient)
    ferry(p,ambient,open,s)
    stage(left,right)
  })
}

export {paper,shadows,water,falls,ground,ledges,ferry,banks,sprig,ripples}
