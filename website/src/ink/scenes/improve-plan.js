import { pulse } from './improve-pen.js'

const { sin, cos, PI } = Math
const ink = '#204996'
const chalk = '#fffaee'

// Draw on the river in blue pencil. Both designs have the same endpoints.
// The new survey sets the rise, so the crown changes with the vessel.
export function guides(p, q) {
  const { now, rise, reel=0 } = q, { line, ease } = p
  if(reel===1)return
  // The old headroom cuts across the mast. Move this line with the
  // reel, replacing it with the measured guides after contact.
  if(q.tall && !q.build && now<2.63) {
    const show = ease(now,1.51,.28)*(1-ease(now,2.41,.22))*(1-(q.fade||0))
    const y=505-rise
    p.fade(show,()=>{
      for(let x=598;x<=823;x+=15)line([x,y,x+9,y],3.52,chalk)
    })
  }
  const mark = ease(now,2.38,.26)
  if(!mark)return
  const extension = ease(now,2.64,.34)
  // The foot of the arrow follows the brass hook. Rub each row of
  // chalk back toward the tape as the hook clears that end.
  for(const a of [505-rise,727]) {
    const end = a<520 ? extension*(1-ease(reel,.58,.42)) : mark*(1-ease(reel,0,.32))
    for(let i=0; i<17; i++){
      const n = ease(end,i/17,.09)
      line([600+i*14,a,608+i*14,a],2.65,chalk,n)
    }
  }
  const alert = pulse(p,now,2.34,2.75,.26,.48)
  const red = '#ee391f'
  const span = (213+rise)*(1-reel)
  const h = 4+Math.max(35,span)
  p.group(653,505-rise,0,Math.min(1,span/35), () => {
    const arrow = 'M0 '+h+' L0 4 M-11 20 L0 4 11 20 M-11 '+(h-15)+' L0 '+h+' 11 '+(h-15)
    line(arrow,8.5,chalk,mark)
    line(arrow,4.52,red,mark)
    p.fade(alert, () => line(arrow,5.47,red,mark))
  })
}

export function arch(p, q) {
  const { now, rise } = q, { ease, shape, line, hatch } = p
  const deck = ease(now,2.93,.77)
  if(!deck)return
  const h = 727 + rise
  const body = 'M836 '+h+' L788 '+h+' 788 599 Q788 505 744 505 L660 505 Q616 505 616 599 L616 '+h+' 569 '+h+' 569 557 Q700 378 836 557 Z'
  const soffit = 'M798 '+h+' L798 599 Q798 495 744 495 L660 495 Q606 495 606 599 L606 '+h
  p.group(0,-rise,0,1, () => {
    shape(body,'#fffaedf3',3.65,deck,.6,ink)
    hatch(body,5.68,-1,1.31,'#2e5eab88',deck)
    line(soffit,2.24,ink,deck)
    for (let i=0; i<=12; i++) {
      const t = i/12 * PI
      const x = 702 + 94*cos(t), y = 599 - 104*sin(t)
      const u = 702 + 130*cos(t), v = 579 - 110*sin(t)
      line([x,y-6*sin(2*t)**2,u,v],1.7,ink,ease(deck,i/14,.13))
    }
    for (const x of [569,788]) for (let y=619; y<h; y+=33) {
      line([x,y,x+47,y],1.6,ink,deck)
    }
    shape('M846 564 C782 439 614 439 558 565 L554 550 C615 418 778 414 850 551Z', chalk,3.83,deck,1,ink)
    const rails = ease(now,3.52,.47)
    line('M556 541 C615 401 776 396 846 541',3.16,ink,rails)
    for(let i=0; i<11; i++){
      const t = i/10, u = 1-t
      const x = u*u*u*846+3*u*u*t*776+3*u*t*t*615+t*t*t*556
      const y = u*u*u*541+3*u*u*t*396+3*u*t*t*401+t*t*t*541
      line([x,y-3,x,y+14],2.58,ink,ease(rails,(10-i)/12,.15))
    }
  })
}

export function vessel(p, tall, mark) {
  const { C,line,shape } = p
  if(!mark)return
  if(tall) {
    line('M718 687 L718 475',4.41,ink,mark)
    line('M718 686 L718 477',2.11,C.white,mark)
    shape('M720 476 Q737 475 753 488 L720 497Z', C.red,2.7,mark,1,ink)
    shape('M721 504 Q754 557 773 663 L721 664Z', chalk,3.33,mark,1,ink)
    shape('M712 528 L711 665 669 665Z',chalk,3.1,mark,1,ink)
    line('M728 562 L758 652 727 654',2.1,ink,mark)
  } else {
    shape('M705 615 L705 534 729 534 729 615Z',chalk,3.22,mark,1,ink)
    for(const y of [546,572,595])line([706,y,728,y],10.7,ink,mark)
    shape('M685 684 L686 614 752 614 752 684Z','#ffed95',3.48,mark,1,ink)
    for(const x of [705,732]) {
      p.oval(x,646,9.21,10.43,C.cream,3.52,mark,1,ink)
      p.dot(x-3.72,643,4.52*mark,ink)
    }
  }
  shape('M662 678 Q726 691 777 673 Q775 699 752 710 L685 710 Q667 701 662 678Z',tall ? chalk : '#ffed95',3.54,mark,1,ink)
  line('M670 687 Q724 703 769 685',2.28,ink,mark)
  line('M671 710 Q680 704 687 710 Q696 716 707 710 Q714 706 726 710 Q733 715 742 710 Q750 706 763 709',4,chalk,mark)
}
