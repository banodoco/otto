import {shade,shadow} from '../ink/scenes/improve-pen.js'

const {sin,cos,PI}=Math

function table(p){
  const {C,shape,line,hatch,dot}=p
  shadow(p,474,724,442,16,-.007)
  for(const [x,y,a] of [[145,606,.28],[866,604,-.27]]){
    p.group(x,y,a,1,()=>{
      shape('M-28 1 L9 4 15 126 -21 127Z','#e7c9a7',4)
      shade(p,'M9 4 L24 -5 31 112 15 127Z','#bd9872',3.3,4.8)
      hatch('M-28 27 L11 29 13 81 -24 68Z',4.8,-1.2,1.3,'#271709a6')
      line('M-19 87L-17 108 M7 92Q4 94 6 120',1.8,'#6b4f35')
    })
  }
  shape('M19 621 Q412 628 978 610 L977 641 926 652 Q408 663 20 659Z','#e1bf9c',4)
  shade(p,'M978 610 L977 641 926 652 926 621Z','#b88e68',3.9,5.1)
  shape('M18 625 L83 551 Q504 544 921 548 L978 610 926 622 Q517 631 18 625Z','#f3e2cf',4.2)
  line('M48 591 Q261 593 297 590 M340 590 Q661 585 952 581 M43 636 Q238 640 308 636 M480 649 L704 645 M744 632 Q791 629 908 632',1.8,'#68452499')
  line('M302 609 Q352 606 378 609 T473 606 M329 612 L356 613 M906 594 L943 592 M588 611 L736 609 M199 649 L258 649 M639 641L712 642',1.4,'#78503c89')
  for(const x of [70,898]){
    const y=x<300?641:636
    dot(x,y,5)
    dot(x-.3,y-.6,2.4,C.stone)
    line([x-3,y+1,x+3,y-2],1.9)
  }
  shadow(p,450,579,148,20)
  shadow(p,792,581,158,20)
  shadow(p,591,585,49,11)
}

// Two card drawers, with the fronts printed separately. Everything that
// travels into or out of a drawer has to pass between the two pieces.
function backs(p,blue){
  const {shape,C,line,hatch}=p
  const side=blue?'#316bd1':'#d63720',lit=blue?C.sky:C.coral
  shade(p,'M-111 2 L-92 -45 112 -43 136 -3 133 124 105 145 -109 139Z',side,3.8,5.4)
  shape('M-111 2 L-92 -45 Q9 -42 112 -43 L136 -3 123 -2 105 -34 -86 -35 -100 8Z',lit,3.8)
  shape('M-100 -2 L-85 -35 105 -35 126 1 98 57 -102 66Z','#4a322c',3)
  hatch('M-100 7 L-85 -34 105 -34 120 7Z',5.5,-1,1.8,'#21160cb0')
  for(const [x,y,a,w,tab,col] of [
    [-2,-19,-.048,86,1,C.cream],
    [7,-10,.066,85,0,blue?'#f7d897':'#ffb291'],
    [0,2,.02,91,2,C.white],
  ]){
    p.group(x,y,a,1,()=>{
      const d=(tab-1)*53
      shape('M'+(-w)+' 37 L'+(-w)+' -19 '+(d-25)+' -19 '+(d-20)+' -32 '+(d+18)+' -32 '+(d+24)+' -21 '+w+' -21 '+w+' 34Z',col,3.1)
      line([d-10,-26,d+10,-26],1.68)
    })
  }
}

function drawer(p,blue){
  const {C,line,shape,hatch,dot,write,width}=p
  const side=blue?'#2556b7':'#ce2e1a'
  shade(p,'M95 7 L135 -4 Q137 40 136 124 L99 148Z',side,4,5.5,-.99,'#211521bb')
  const face='M-112 -1 Q-84 -4 -44 -2 Q-34 25 -17 25 L18 25 Q32 25 43 -3 L99 -4 Q103 69 99 148 Q0 145 -110 146 Q-112 73 -112 -1Z'
  shape(face,blue?C.blue:C.red,4.5)
  hatch('M-107 86 L-98 116 49 143 -109 143Z',6,-.87,1.2,'#43221a59')
  line('M-104 7 L-54 7 M47 4 L88 3 M92 14 L93 64 M91 103 L91 131',2.7,'#fff6ca9e')
  line('M-31 33 Q-3 40 27 33 M-102 59 L-101 111 M-44 133 L83 136',2.2,'#34140591')
  // An old drawer pull enclosing the handwritten label.
  const d='M-89 49 L75 46 78 114 -88 117Z'
  shade(p,'M-88 55 L81 51 81 120 -86 122Z','#af7341',3.4,4.5)
  shape(d,'#f3c772',3.7)
  shape('M-75 56 L62 54 64 106 -73 109Z',C.cream,3.05)
  for(const x of [-82,70]){
    dot(x,81,3.62)
    dot(x-.4,80,1.4,C.sun)
  }
  const label=blue?'files':'issues'
  p.group(-6,96,-.025,1,()=>{
    const size=blue?38:31,x=-width(label,size)/2
    write(label,x,0,size)
    write(label,x+.8,-.4,size)
  })
}

function gear(p,large){
  const teeth=large?12:8,r=large?39:26
  const d=[]
  for(let i=0;i<teeth;i++){
    for(const [u,w]of [[0,-3.6],[.21,-3.6],[.3,4.1],[.71,4.1],[.81,-3.6]]){
      const a=2*PI*(i+u)/teeth
      d.push((r+w)*cos(a),(r+w)*sin(a))
    }
  }
  d.push(d[0],d[1])
  p.shape(d,large?'#f0bf6a':'#d2a463',2.95)
  p.hatch(d,5.2,-1,.87,'#7039168a')
  p.oval(0,0,r*.66,r*.66,large?'#fcda95':'#ecc58a',2.7)
  if(large)for(const x of [-16,16])p.dot(x,0,5.7)
  p.dot(0,0,9)
  p.dot(0,0,5.7,p.C.stone)
  p.line([-4,2,4,-2],2.41)
}

export function fittings(p,angle){
  p.layer('desk.table',()=>{
    table(p)
    p.group(418,443,.012,1,()=>backs(p,false))
    p.group(771,437,-.024,1.038,()=>backs(p,true))
    shade(p,'M538 488 L562 472 670 471 679 543 545 551Z','#d4c3b0',3.5,4.6)
    p.shape('M539 490 L667 485 676 560 535 565Z','#eee5d9',3.24)
    p.line('M548 492 L602 483 M573 545 L649 550',2.2,'#493827')
    p.oval(574,535,43,43,'#ac906e',3.3)
    p.oval(625,496,28,28,'#ac906e',3.3)
  },[9,347,978,415])
  for(const [x,y,a,large] of [[578,529,angle,true],[630,488,-angle*1.5+.29,false]]){
    p.group(x,y,a,1,()=>p.layer('desk.gear.'+large,()=>gear(p,large),[-48,-48,96,96],1.21))
  }
}

export function fronts(p){
  p.layer('desk.fronts',()=>{
    p.group(418,443,.012,1,()=>drawer(p,false))
    p.group(771,437,-.024,1.038,()=>drawer(p,true))
  },[292,419,638,187],1.21)
}

// A lift on the drive between the two spools. Draw it before the cabinet
// so it can fold back into the machine.
export function lift(p,x,y,a){
  if(a<.002)return
  const {C,shape,line,group}=p
  const base=601,length=Math.hypot(x-base,y-499)
  group(base,499,Math.atan2(y-499,x-base)+PI/2,1,()=>{
    shape('M-12 8 L-10 -'+length+' 11 -'+length+' 13 4Z','#a7aaad',3.7)
    line([4,-2,2,-length],3.54,C.white)
    const n=length*.56
    shade(p,'M-16 8 L-16 -'+n+' 15 -'+n+' 17 7Z','#f4c679',3.53,5)
    line([-9,-n,10,-n],6.9)
    line([0,-n+9,0,-12],4.79,'#fff6cff0')
  })
  group(x,y,0,a,()=>{
    shape('M-47 -23 L44 -21 48 9 44 14 -35 14 -45 8Z','#ebb563',4.1)
    p.dot(0,0,8.4)
    p.dot(0,0,4.42,C.stone)
  })
}
