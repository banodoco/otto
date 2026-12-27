import { blink, gaze, grip, pulse, rays, shade } from '../ink/scenes/improve-pen.js'

const { PI, cos, sin, max, min } = Math

// Space the hatch marks far enough apart to survive a phone-size print.
function shadow(p,x,y,w,h,angle) {
  p.group(x,y,angle,1,()=>{
    p.oval(0,0,w,h,'#71431c21',0,1,0)
    const strokes=[]
    for(let i=8;i<2*w;i+=10){
      const a=i-w, b=h*(.12+.83*sin(i*PI/(2*w)))
      strokes.push('M',a-b+2*sin(i),b,'L',a+b+2*cos(i),-b)
    }
    p.line(strokes.join(' '),2.3,'#40271577')
  })
}

function look(p,s,x,y,r,tilt,tx,ty,brow,lid=0,shut=0,offset=0) {
  // Give the actor a moment to see what happened after a click before
  // looking back at the visitor.
  if(s.hot&&s.pointer){
    const watch=1-pulse(p,s.sincePoke,0,1.83,.12,.27)
    tx=p.mix(tx,s.pointer.x+offset,watch)
    ty=p.mix(ty,s.pointer.y,watch)
    brow+=.65*watch
    lid*=1-.68*watch
  }
  gaze(p,x,y,r,tilt,tx,ty,max(blink(p,s,.93),shut),brow,lid)
}

// The same tug in the finished print and on set. We see the wires only
// in the second cut. Its operator lifts the model a beat too soon.
function tug(p,s,x,y,k,a,up) {
  const {C,shape,line}=p
  p.group(x,y,a,k,()=>{
    p.layer('proof:tug',()=>{
      shape('M-42 -68 L-44 -138 Q-27 -142 -10 -139 L-9 -68Z',C.white,5.6)
      line('M-44 -132 L-10 -133 M-44 -104 L-11 -105 M-43 -77 L-9 -77',13)
      shape('M-67 -29 L-60 -74 L38 -76 L51 -25Z',C.gold,6)
      shape('M-104 -37 Q-27 -15 110 -47 Q103 -9 63 5 L-64 8 Q-95 -1 -104 -37Z',C.gold,6.6)
      p.hatch('M-99 -32 Q-73 -5 -35 5 L-63 7 Q-89 -2 -99 -32Z',5,-.77,2,'#954408a0')
      line('M-83 -24 Q-49 -12 66 -31',3.8,C.white)
    },[-114,-152,232,170],1.12)
    p.eyes(-2,-52,19.5,.89-up*.92,-.13-.84*up,blink(p,s,1.73))
  })
}

function camera(p) {
  const {C,line,dot,shape,oval}=p
  for(const x of [44,106,159]){
    line([113,10,x,106],10)
    line([113,10,x,106],3.7,C.stone)
  }
  shape('M69 -46 L9 -66 8 -6 71 -25Z','#3c3530',5.7)
  line('M20 -59 L19 -10',3.4,C.white)
  shape('M61 -66 Q109 -68 156 -65 L157 8 L61 10Z',C.blue,5.8)
  shade(p,'M157 8 L172 1 173 -65 156 -65Z','#345ac1',4.6,4)
  line('M86 -11 L112 -11 M86 -22 L110 -22',4)
  dot(137,-13,8)
  dot(137,-13,5,C.red)
  for(const x of [80,140]){
    oval(x,-82,28,28,C.cream,5.7)
    for(let i=0;i<5;i++){
      const a=i*PI*.4
      dot(x-15*sin(a),-82+15*cos(a),6.4)
    }
  }
}

function film(p,second) {
  const {C,shape,line,box}=p
  shape('M-214 -151 Q19 -155 215 -151 L214 150 Q5 154 -215 150Z','#2a221e',5.5,1,.27)
  for(const y of [-135,135])for(let i=-5;i<=5;i++)
    box(i*38-10,y-8,20,16,C.paper,0,1,0)
  box(-200,-114,400,228,C.cream,0)
  if(second){
    camera(p)
    return
  }
  shape('M-200 28 L-179 19 -143 14 -114 24 -90 49 -200 48 Z',C.stone,4)
  shape('M-181 20 L-171 -55 -148 -56 -137 15 Z',C.white,4.2)
  shape('M-178 -2 L-174 -25 -144 -26 -141 -5Z',C.red,3.8)
  box(-172,-75,23,19,C.gold,4.4)
  shape('M-181 -75 L-161 -93 -141 -76Z',C.red,4.5)
  line('M-179 -53 L-142 -53 M-160 -90 L-161 -100 M-160 -75 L-159 -56',3.4)
  line('M86 -59 Q98 -65 105 -54 Q110 -65 123 -64 M128 -82 Q138 -84 142 -75 Q145 -83 155 -83',4.7)
  shape('M-200 32 Q-169 38 -153 30 T-105 34 T-54 32 L52 32 Q66 39 85 34 T122 35 T158 31 T200 33 L200 115 -200 115Z',C.sky,4)
}

function ticket(p,second) {
  const {C,shape,line,box}=p
  const x=second?156:-161
  p.group(x,116,second?-.21:.23,1,()=>{
    p.layer('proof:ticket'+second,()=>{
      shape('M-60 -55 L59 -57 58 61 -58 62Z',C.white,5.3)
      box(-34,-30,65,66,null,5.7)
      if(!second)line('M-24 0 L-4 22 Q14 -10 46 -44',13.5)
      line('M-18 -62 Q-21 -81 -9 -81 Q2 -81 1 -69 L1 -41 Q1 -32 -8 -34 Q-12 -35 -11 -47 L-11 -67',5.3)
    },[-68,-90,136,160],1.14)
  })
}

function print(p,s,second,lift) {
  const {C,line,shape,group}=p
  group(second?737:259,second?247:223,second ? .107 : -.112,1,()=>{
    p.layer('proof:film'+second,()=>film(p,second),[-222,-162,444,324],1.16)
    p.clip([-200,-114,200,-114,200,114,-200,114],()=>{
      const rock=sin(s.t*2.35)
      if(second){
        // A glove enters from the top of the frame with the puppet.
        const x=-102+6*rock,y=53+3*cos(s.t*2.35)-66*lift
        const a=.057*rock-.32*lift
        const u=x+30*sin(a),v=y-30*cos(a)
        group(u,v,a,.77,()=>{
          line('M-66 -136 L-149 -222',8)
          line('M-84 -137 L82 -138',15)
          line('M-84 -137 L82 -138',7,'#e1a961')
          line('M-70 -133 L-69 42 M70 -136 L69 35',3.9)
          grip(p,-60,-137,1.46,2)
        })
        tug(p,s,x,y,.75,a,lift)
        shape('M-200 43 Q-176 63 -155 43 Q-136 62 -114 43 Q-91 62 -72 43 Q-48 61 -29 43 Q-5 60 14 43 L16 81 -200 81Z',C.blue,5)
        line('M-199 96 L28 96 M98 46 L198 44',2.4,'#46301769')
      }else{
        const y=68+5*cos(s.t*2.35)
        group(-22,y-145,-.31+.045*rock,.78+.06*rock,()=>{
          shape('M1 -4 Q-4 -13 -14 -10 Q-22 -8 -32 -16 Q-40 -12 -47 -20 C-77 -9 -82 -45 -56 -41 Q-43 -50 -31 -38 Q-16 -42 -14 -26 Q-3 -26 1 -11',C.white,3.3)
        })
        tug(p,s,8+8*rock,y,1,.045*rock,0)
        shape('M-200 64 Q-178 55 -152 63 T-98 64 T-42 64 T16 63 T71 65 T126 62 T169 65 T200 61 L200 114 -200 114Z',C.blue,4.3)
        group(12*rock,0,0,1,()=>{
          line('M-76 79 Q-61 72 -44 80 T-6 79 M79 87 Q88 79 105 85 T140 83 M136 48 Q150 42 167 49',4,C.white)
          line('M-31 99 Q-16 94 -5 99 T18 98 M34 79 Q49 74 61 79',3.1)
        })
      }
    })
    ticket(p,second)
  })
}

function stripe(p) {
  p.layer('proof:stripe',()=>{
    p.shape('M-12 -15 L235 -16 235 15 -13 14Z',p.C.white,5.4)
    for(let i=0;i<5;i++)p.group(i*50,0,0,1,()=>{
      p.shape('M-8 13 L11 -14 35 -14 15 13Z',p.C.ink,1)
    })
  },[-20,-21,264,42],1.08)
}

function director(p,s) {
  const {C,shape,line,group}=p
  const idle=(s.t+5.9)%10.7
  const u=s.sincePoke<Infinity?s.sincePoke%10.7:idle
  const gesture=(...args)=>p.mix(pulse(p,idle,...args),pulse(p,u,...args),p.ease(s.sincePoke,0,.14))
  const cut=gesture(.14,.67,.085,.38)
  const click=gesture(.195,.33,.06,.22)
  const pull=gesture(.24,1.13,.37,.69)
  const check=gesture(.53,2.24,.19,.3)
  print(p,s,false,0)
  print(p,s,true,pull)
  shadow(p,313,717,148,19,-.08)
  shadow(p,700,724,163,15,.013)
  const lean=check*.034+.012*sin(2*s.t)
  group(363,709,lean,1,()=>{
    p.ctx.translate(-410,-709)
    p.layer('proof:red',()=>{
      const side='#dc3c27'
      shade(p,'M141 471 L198 495 197 608 143 586Z',side,5.5,6.5)
      shade(p,'M254 582 L312 597 312 731 255 703Z',side,5.5,6)
      shape('M141 471 L463 434 524 455 198 495Z',C.coral,5.9)
      shape('M198 495 L524 455 525 566 414 580 414 712 312 731 311 594 197 608 Z',C.red,6.4)
      line('M205 502 L511 463 M320 602 L321 638',3.8,'#ffb2949e')
    },[133,425,404,316],1.08)
    // A soft blue beret, the only thing Red has added to the uniform.
    group(312,471,-.12+.05*pull,.91,()=>{
      p.layer('proof:cap',()=>{
        shape('M-62 -4 C-136 -17 -81 -64 -10 -57 Q49 -54 63 -12 L46 1Z',C.blue,5.5)
        shade(p,'M-63 -16 Q-4 -22 60 -11 L55 4 -61 0Z','#3062bf',4.8,5)
        line('M-29 -58 Q-26 -67 -39 -69',7)
        line('M-65 -43 Q-59 -47 -48 -47',4,C.sky)
      },[-110,-84,180,102],1.14)
    })
    look(p,s,398,536,27,-.11,687,611-405*check,.51+pull,.35-.33*pull,click,47)
    line('M292 644 C201 616 178 688 304 683',7)
    grip(p,315,684,.4,1.66)
  })
  const a=-.34*(1-cut)-.045*gesture(0,.13,.12,.08)
  group(599,574,.049,1,()=>{
    p.layer('proof:slate',()=>{
      shape('M-10 5 L229 4 L229 142 -12 144 Z','#302927',5.4,1,.32)
      line('M4 54 L210 53 M4 79 L210 80 M4 106 L208 105 M64 81 L63 138 M158 81 L158 137',3.7,C.cream)
      group(0,16,0,1,()=>stripe(p))
    },[-21,-6,263,158],1.1)
    group(0,-16,a,1,()=>stripe(p))
    shape('M-15 -19 L-15 28 24 28 25 -15 Q5 -27 -15 -19Z',C.stone,4.7)
    p.dot(3,-10,5.5)
    p.dot(4,13,5.5)
    rays(p,252,-5,1.22,click*2.2)
    const hand=53*sin(a)-20
    line(`M-255 59 C-163 125 -100 ${hand-31} ${53*cos(a)} ${hand}`,7.4)
    grip(p,53*cos(a),hand,a-.38,1.76)
  })
}

// A monitor from the same workshop as the desk. A timeline full of cuts
// underneath a progress bar with a very literal pace setter.
function monitor(p) {
  const {C,shape,box,line,oval,dot}=p
  const foot='M441 652 L804 653 866 677 864 702 395 705 397 683Z'
  shade(p,foot,'#cfb699',5.9,6)
  shape('M398 682 L461 634 796 641 866 677Z',C.cream,5.6)
  shade(p,'M534 595 L731 601 755 662 519 664Z',C.stone,5.7,6.1)
  shape('M285 119 L358 66 Q567 55 924 58 Q947 58 951 80 L887 134Z',C.white,6.1)
  shade(p,'M881 127 L949 75 Q967 80 966 108 L967 552 Q967 580 950 588 L864 628Z',C.stone,6.2,6)
  for(let i=0;i<5;i++){
    const x=910+i*9
    line([x,168-i*6,x+1,258-i*6],4.6)
  }
  shape('M285 113 Q567 104 860 106 Q895 104 896 136 L901 583 Q901 622 867 630 Q653 636 300 634 Q259 634 258 600 L254 153 Q254 114 285 113Z',C.cream,6.4)
  line('M276 148 Q277 130 292 130 L676 122',5.4,C.white)
  const bezel='M322 145 Q531 139 827 140 Q859 140 859 163 L862 498 Q863 529 836 530 Q594 535 337 533 Q302 533 301 504 L299 171 Q298 147 322 145Z'
  shape(bezel,'#493f37',5,1,.43)
  shape('M330 159 Q553 152 828 155 Q843 156 844 171 L846 500 Q846 515 828 515 L331 518 Q315 518 314 501 L313 177 Q313 160 330 159Z','#eae4d7',4)
  for(let i=0;i<7;i++)line([635+i*14,565,629+i*14,598],5.3)
  oval(804,579,28,26,C.stone,4.7)
  oval(804,575,18,18,C.gold,4.6)
  line('M791 595 Q802 604 816 595',2.4,'#73401277')
  dot(747,580,6.5)
  dot(747,580,4,C.red)
  // Floppy disk, shutter and label.
  shape('M339 189 L441 188 462 208 462 301 338 302Z',C.blue,5.7)
  shape('M365 189 L432 188 432 227 365 227Z',C.stone,4.8)
  box(409,191,13,28,C.ink,1)
  shape('M356 301 L356 251 Q355 244 363 244 L433 244 Q443 243 444 252 L444 300Z',C.white,4.8)
  line('M370 260 L426 259 M371 276 L404 277',3.3)
  // The tracks and playhead remain in place while the editor saves.
  line('M314 331 L842 327 M316 367 L845 363',4.4)
  for(let i=0;i<29;i++){
    const x=328+i*18
    line([x,364-i*.14,x,354-i*.14-(i%4?0:12)],3.3)
  }
  const clips=[
    [377,C.sky,505,C.sky,701,C.gold,756,C.blue,842],
    [373,C.coral,430,C.coral,530,C.red,738,C.coral,798,C.red,843],
    [375,C.sky,507,C.blue,615,C.sky,712,C.sky,844],
  ]
  for(const [j,row] of clips.entries()){
    const top=373+j*46
    for(let i=0;i<row.length-1;i+=2)box(row[i],top,row[i+2]-row[i],36,row[i+1],4)
    if(j===2){
      line('M334 477 L344 477 355 470 355 495 345 488 335 488 Z',3.5)
      for(let i=0;i<57;i++){
        const x=383+i*8,h=3+9*sin(i*.42)**2
        line([x,483-h,x,483+h],3.7)
      }
    }else{
      box(331,top+7,27,22,C.cream,3.8)
      line([357,top+15,366,top+9,366,top+23,357,top+20],3)
    }
  }
  line('M667 347 L667 510',10)
  line('M667 347 L667 510',5,C.white)
  shape('M646 338 L685 338 685 350 667 372 646 352Z',C.red,4.1)
}

function snail(p,x,stretch,up) {
  const {C,shape,group,line}=p
  group(x,249,0,1,()=>{
    const reach=stretch*11-10*up
    shape(`M-71 0 Q-59 -1 -43 -21 L8 -26 Q20 -23 ${28+reach} -42 C${32+reach} -51 ${65+reach} -50 ${61+reach} -24 Q${58+reach} -9 ${37+reach} 1Z`,C.sun,4.8)
    group(43+reach,-36,-.03-.28*up,1,()=>{
      line('M-7 -8 L-13 -21 M7 -8 L14 -24',4.7)
      p.dot(-14,-22,5.9)
      p.dot(14,-25,6.2)
      p.dot(5,2,4.6)
      line('M5 13 Q13 16 17 10',3.1)
    })
    group(-18-stretch*3,-30,-.19*stretch+.15*up,1,()=>{
      p.layer('proof:snail',()=>{
        p.oval(0,0,33,32,C.gold,5.6)
        line('M24 -21 C1 -44 -33 -7 -12 12 C5 30 28 -3 8 -7 Q-4 -9 1 4',4.7)
        line('M-24 -6 Q-21 -15 -14 -18',3.2,C.cream)
      },[-40,-40,81,81],1.15)
    })
  })
}

function watch(p,second,press) {
  const {C,shape,group,line,oval,box,dot}=p
  group(470,595,-.458,1,()=>{
    box(-18,-192,36,64,C.stone,5.1)
    group(0,12*press,0,1,()=>{
      shape('M-34 -200 Q-1 -209 35 -200 L34 -179 -35 -179Z',C.red,5.4)
      line('M-26 -197 L23 -197',2.9,C.coral)
    })
    group(0,0,.794,1,()=>{
      box(-12,-173,24,44,C.stone,5)
      box(-22,-179,44,21,C.gold,5.3)
    })
    p.layer('proof:dial',()=>{
      oval(5,5,157,154,'#e3a617',6.2)
      p.hatch('M-105 112 Q25 204 146 40 Q102 170 -25 155 Q-72 153 -105 112Z',5,-.88,1.9)
      oval(0,0,154,153,C.gold,6.6)
      oval(0,0,130,130,C.white,5.2)
      line('M-141 -16 Q-134 -79 -82 -116 M-70 -125 L-55 -131',5.3,C.sun)
      for(let j=0;j<40;j++)group(0,0,PI*j/20,1,()=>{
        if(j===8)shape('M-15 -126 L14 -125 1 -89Z',C.red,4.1)
        else line([0,-118,0,j%4?-109:-94],j%4?3.9:7.8)
      })
    },[-164,-165,336,332],1.13)
    group(0,0,second*PI/5,1,()=>{
      shape('M-8 29 L-6 -26 1 -110 9 -26 8 29Z',C.red,4.3)
      dot(0,0,14)
      dot(0,-1,7.3,C.red)
    })
  })
}

function save(p,s) {
  const {C,shape,line,group,ease}=p
  // Let the needle settle briefly at each tick. The second hand is
  // back at the starting line long before the snail gets there.
  const trial=v=>{
    const age=min(10,max(0,v-.25))
    return Math.floor(age)+ease(age%1,.86,.14)
  }
  const idle=(s.t+3.78)%11.6
  const u=s.sincePoke<Infinity?s.sincePoke%11.6:idle
  const since=ease(s.sincePoke,.06,.22)
  const press=pulse(p,u,0,.21,.122,.17)
  const doubt=pulse(p,u,2.38,4.13,.22,.35)+pulse(p,u,8.13,10,.21,.53)
  const up=pulse(p,u,.14,.56,.14,.52)
  const glance=pulse(p,u,1.67,4.12,.13,.31)+pulse(p,u,6.04,7.56,.19,.28)
  const step=v=>pulse(p,v,1.56,10.67,8.35,.72)
  const x=603+132*p.mix(step(idle),step(u),since)
  const sweep=p.mix(trial(idle),trial(u),since)
  group(111,13,0,1,()=>{
    p.ctx.scale(.888,.896)
    shadow(p,644,691,304,23,-.025)
    p.layer('proof:monitor',()=>monitor(p),[239,47,744,682],.985)
    p.box(489,249,331,51,C.white,5.5)
    p.box(489,249,x-489,51,C.gold,5.3)
    p.hatch([493,254,x-5,254,x-5,297,493,297],10,-.83,2.6,'#a2521472')
    snail(p,x,sin(s.t*3),up)
  })
  shadow(p,207,692,155,25,-.11)
  shadow(p,476,752,111,12,-.04)
  group(171,713,.007*sin(s.t*2)+.021*press-.015*doubt,1,()=>{
    p.ctx.translate(-171,-713)
    p.layer('proof:blue',()=>{
      shade(p,'M34 524 L118 555 120 710 34 673Z','#3363cb',6,6)
      shade(p,'M115 344 L204 371 205 526 116 499Z','#3563c8',6,6)
      shape('M33 524 L115 496 214 525 118 557Z',C.sky,5.6)
      shape('M115 343 L233 313 316 342 203 374Z',C.sky,5.9)
      shape('M118 555 L207 525 203 374 316 342 322 643 119 712Z',C.blue,6.4)
      line('M212 384 L303 359 M127 564 L200 540',3.3,'#b3d5ffb2')
    },[24,303,310,422],1.06)
    look(p,s,256,436,24.5,-.172,441+glance*222,570-glance*337,doubt,.07+doubt*.62,press)
    line(`M249 487 Q260 ${496-19*doubt} 273 482`,5.2)
  })
  const button=404+12*press,thumb=377+5*press
  const arm=`M310 492 Q357 ${button+75} ${thumb} ${button}`
  p.clip([330,360,398,360,398,510,330,510],()=>line(arm,13,C.cream))
  line(arm,7.4)
  watch(p,sweep,press)
  grip(p,thumb,button,.51,1.96)
  line('M193 563 Q230 661 306 623',7.4)
  grip(p,317,616,-.29,1.92)
  rays(p,354,383,-.15,press*1.72)
}

// An old electric bell. The clapper pivots about the screw on the top
// plate. Its tip meets the far rim of the gong.
function checker(p) {
  const {C,shape,oval,line,box}=p
  box(599,617,71,58,C.ink,4)
  box(826,609,65,41,C.ink,4)
  shade(p,'M548 385 L631 413 633 668 548 630Z','#3165c7',6.3,6.1,-.97,'#24151ab8')
  shape('M548 385 L854 353 946 376 631 413Z',C.sky,6.4)
  shape('M631 413 L946 376 946 624 633 668Z',C.blue,6.7)
  line('M640 423 L937 385',3.3,'#d7e4ffab')
  line('M649 654 L885 622',3.4,'#173eb8a1')
  for(const [x,y] of [[655,445],[923,410],[657,636],[922,599]]){
    oval(x,y,8,8,C.stone,3.8)
    line([x-6,y+3,x+4,y-4],2.7)
  }
  // An edge-on socket. We can slide the prongs right behind its lip.
  shape('M542 455 L580 449 590 453 591 568 544 576Z',C.stone,5.6)
  shape('M542 454 L565 463 564 582 542 575Z',C.cream,4.6)
  shape('M540 478 L558 485 558 559 540 551Z',C.ink,4)
  shade(p,'M658 375 L663 206 810 198 841 360 718 389Z','#8e7862',5.7,6.5)
  shape('M657 375 L715 389 720 232 660 231Z',C.stone,5.8)
}

function strike(p,ring,t) {
  const {C,group,shape,oval,line}=p
  const swing=sin(t*33)
  group(612,383,-.31+.304*ring*(swing+1)/2,1,()=>{
    shape('M-28 1 L-81 -157 -61 -162 -4 -2Z',C.stone,5.6)
    oval(-74,-161,33,32,C.gold,5.7)
    line('M-95 -165 Q-91 -179 -80 -180',4.1,C.white)
  })
  oval(599,379,24,17,C.gold,5.5)
  oval(599,379,7,6,C.cream,3.6)
  group(739+4*ring*sin(t*33-.2),215+3*ring*cos(t*33),.025*ring*swing,1,()=>{
    p.layer('proof:gong',()=>{
      oval(-23,0,144,156,C.ink,5.3)
      shade(p,'M-142 -62 C-172 104 -86 171 27 151 C-106 139 -129 22 -142 -62Z','#b84129',4.6,6)
      oval(5,0,158,159,C.red,6.5)
      const curve='M-125 68 C-59 160 85 115 131 15 C129 119 -47 221 -125 68Z'
      p.hatch(curve,6.6,-.93,2.4,'#631909b8')
      line('M-127 -46 C-112 -93 -67 -133 -8 -134 M11 -133 L25 -130',9,'#ffd3ab')
      line('M-110 -49 Q-94 -97 -41 -112',3.9,C.white)
      oval(6,1,103,103,null,3.3,1,0,'#8e26199b')
      oval(5,0,30,30,C.coral,5)
      shape('M-13 0 L-6 -15 12 -16 22 0 14 15 -7 17Z',C.cream,4.8)
      line([-7,10,14,-10],4.7)
    },[-176,-168,350,338],1.12)
  })
  for(const side of [-1,1]){
    group(742+side*160,127,side*.964,ring*(1+.12*swing),()=>{
      line('M-22 -15 L-44 -53 M0 -22 L1 -81 M22 -16 L39 -53',7)
    })
  }
}

function indicator(p,on) {
  const {C,group,line,shape}=p
  group(783,519,-.121,1,()=>{
    shape('M-96 -87 L100 -87 99 86 -93 87Z',C.ink,6.4)
    const panel='M-87 -77 L93 -77 90 76 -86 77Z'
    shape(panel,C.cream,3.4)
    p.fade(on,()=>shape(panel,C.gold,2.7))
    const tick='M-53 0 L-13 43 Q22 -8 66 -46'
    line(tick,27)
    line(tick,15,C.stone)
    line(tick,19,C.ink,on)
  })
}

function coffee(p,t,hop) {
  const {C,shape,oval,line}=p
  p.group(166+4*hop,294-67*hop,.23*hop,1.58,()=>{
    p.layer('proof:mug',()=>{
      shape('M-21 -15 Q-55 -17 -45 8 Q-40 23 -20 16 L-22 8 Q-41 10 -37 -3 Q-37 -8 -22 -7Z',C.white,3.7)
      shape('M-27 -20 L-25 23 Q-5 35 25 25 L27 -19 Z',C.cream,4)
      p.hatch('M-24 -14 L-16 -9 -15 26 -23 23Z',3.8,-.91,1.45,'#46250d77')
      oval(1,-19,27,7.8,C.white,3.85)
      oval(1,-18,21.2,4.2,C.ink,0,1,0)
      line('M-9 -2 L-16 5 -9 11 M4 -5 L-3 15 M12 -1 L18 5 12 11',3.47)
    },[-52,-32,88,68],1.68)
    if(hop){
      p.group(0,-18,0,hop,()=>{
        shape('M-16 0 Q-8 -3 -12 -12 Q-12 -20 -6 -15 Q1 -2 14 0Z',C.ink,1)
        p.dot(-22,-29,4)
        p.dot(13,-39,3.8)
      })
    }
    for(const i of [-1,1])p.group(i*7,-31,.19*sin(t*3+i),1-hop,()=>{
      line('M0 0 C8 -10 -11 -13 1 -31',3.14)
    })
  })
}

function plug(p,x,y) {
  const {C,group,shape,line,box}=p
  group(x,y,0,1,()=>{
    const socket=540-x
    p.clip([-85,-60,socket,-60,socket,60,-85,60],()=>{
      for(const row of [-26,17]){
        box(26,row,50,13,C.gold,4.7)
        p.dot(64,row+6.5,3.8)
      }
    })
    p.layer('proof:plug',()=>{
      shape('M-65 -17 L-40 -21 -40 21 -64 16Z',C.stone,5.1)
      line('M-57 -16 L-57 17',3.3)
      shape('M-43 -17 Q-33 -39 31 -43 L32 44 Q-25 43 -42 18Z',C.red,6)
      p.hatch('M-31 16 Q-12 25 25 27 L24 42 Q-12 37 -31 16Z',5,-.87,1.8)
      shape('M20 -46 L37 -48 39 48 22 47Z',C.coral,5.1)
      line('M-24 -22 Q-16 -27 10 -30',3.6,'#ffb88d')
    },[-71,-54,118,110],1.1)
  })
}

function alarm(p,s) {
  const {C,shape,group,line,ease}=p
  // There's only one broken connection. After a tap it stays put and
  // the reviewer can keep testing it to make sure it still rings.
  const fixed=s.count>0||s.sincePoke<Infinity
  const idle=(s.t+5.9)%9.1
  const u=fixed?min(s.sincePoke,4):idle
  const contact=fixed?(s.count>1?1:ease(u,.09,.25)):0
  const seat=max(contact,pulse(p,idle,.09,2.77,.25,.49))
  const on=ease(seat,.86,.14)
  const ring=pulse(p,u,.325,1.08,.12,.19)
  const startle=pulse(p,u,.355,.72,.125,.36)
  const jump=p.ramp(u,.383,.53)
  const hop=4*jump*(1-jump)
  const tilt=sin(s.t*1.98)
  const x=422+81*seat,y=516+(1-seat)*(5*tilt-22*sin(PI*seat))
  const lookUp=pulse(p,u,.288,2.39,.16,.34)
  shadow(p,196,670,158,24,-.097)
  shadow(p,736,672,218,26,-.04)
  p.layer('proof:checker',()=>checker(p),[521,292,449,424],1.04)
  strike(p,ring,u)
  indicator(p,on)
  const cord=`M${x-62} ${y+12} C${x-60} 656 465 718 549 718 C638 718 563 648 508 713 C439 787 311 753 259 626`
  line(cord,14.1)
  line(cord,4,'#60514b')
  const lean=.024*seat-.084*startle+.01*tilt
  group(133,693,lean,1,()=>{
    p.ctx.translate(-133,-693)
    p.layer('proof:gold',()=>{
      shade(p,'M45 338 L121 380 127 695 49 649Z','#e7ac1e',6.3,6.1,-.94,'#29170cbe')
      shape('M45 338 L255 299 330 332 121 380Z',C.sun,6.8)
      shape('M121 380 L330 332 336 637 127 695Z',C.gold,6.8)
      line('M130 388 L319 345',3.9,'#fffa9aaa')
      line('M137 685 L309 638',3.6,'#9b610f71')
    },[36,290,310,416],1.06)
    look(p,s,246,459,33,-.177,455+lookUp*229,512-276*lookUp,.89-startle,.41*(1-lookUp))
    if(startle>.1)p.oval(252,523,10*startle,12*startle,C.ink,1)
    else line(`M232 528 Q249 ${515+23*seat} 268 520`,5.1)
    p.oval(166,334,47-hop*13,10-hop*4,'#60280846',0,1,0)
    coffee(p,s.t,hop)
    line('M56 542 C8 573 28 441 69 432',7.4)
    grip(p,73,429,-1.23,1.81)
  })
  plug(p,x,y)
  const arm=`M299 571 Q${339+76*seat} ${637-23*seat} ${x-18} ${y+28}`
  p.clip([346,527,501,527,501,635,346,635],()=>line(arm,13,C.paper))
  line(arm,7.35)
  grip(p,x-18,y+28,-.48,1.87)
  if(!fixed)rays(p,501,455,-.32,(1-seat)*(1.78+.21*tilt))
}

export function proof(p,s) {
  if(s.still)s={...s,t:0,hot:false,count:0,sincePoke:Infinity}
  else if(s.sincePoke==null)s={...s,sincePoke:Infinity}
  if(s.i===0)director(p,s)
  if(s.i===1)save(p,s)
  if(s.i===2)alarm(p,s)
}
