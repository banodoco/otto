import {ease,mix} from '../paths.js'
import {water,falls,ground,ledges,banks,sprig,ripples,shadows,ferry} from '../scenes/plan-valley.js'
import {socks} from '../scenes/plan-crew.js'
import {approach,river,ripple,grass,roadCone,trestle,tug} from '../scenes/review-span.js'

const {sin,cos,PI,max,min}=Math

// Match each edge of the three stone courses to its new line of sight.
// The deeply foreshortened second course ends up tucked under the first.
const profile=[
  [
    {edge:[[54,277],[285,277],[311,268],[311,268],[342,244],[342,244],[363,244]],back:[[346,229],[104,231]],
      sole:[[55,345],[284,349],[313,331],[313,331],[345,320],[345,320],[345,320]],shade:1},
    {edge:[[91,211],[159,211],[288,216],[342,179],[369,181],[384,181]],back:[[326,143],[139,143]],
      sole:[[91,276],[159,276],[288,277],[340,277],[366,250],[366,250]],shade:2},
    {edge:[[90,173],[174,175],[160,216],[288,216],[314,179],[314,179],[380,173]],back:[[362,160],[340,145],[310,124],[258,124],[134,123]],
      sole:[[91,211],[160,211],[159,276],[288,277],[340,277],[340,277],[366,250]],shade:3},
  ],[
    {edge:[[953,275],[737,277],[736,277],[736,277],[654,250],[647,248],[647,248]],back:[[768,228],[906,222]],
      sole:[[952,340],[740,345],[739,345],[739,345],[648,308],[647,308],[647,308]],shade:1},
    {edge:[[924,220],[892,220],[718,225],[686,218],[649,206],[648,205]],back:[[771,148],[884,146]],
      sole:[[923,256],[922,275],[737,277],[680,258],[648,248],[648,248]],shade:2},
    {edge:[[932,153],[873,157],[893,207],[720,207],[685,181],[652,181],[642,167],[642,167]],back:[[739,126],[800,123],[887,119]],
      sole:[[932,218],[893,221],[892,252],[718,250],[649,221],[649,221],[645,171],[645,171]],shade:3},
  ],
]
const between=(a,b,q)=>a.map(([x,y],j)=>[mix(x,b[j][0],q),mix(y,b[j][1],q)])
const joint=(a,b,q)=>[mix(a[0],b[0],q),mix(a[1],b[1],q)]

function terrace(p,spec,side,row,q){
  const goal=profile[side][row]
  const edge=between(spec.edge,goal.edge,q)
  const back=between(spec.back||(side?[[747,300],[870,302]]:[[337,306],[158,307]]),goal.back,q)
  const sole=between(spec.edge.map(([x,y])=>[x,y+spec.h]),goal.sole,q)
  const clear=1-ease(q,.29,.66)
  const {C,line,shape,hatch}=p
  for(let i=edge.length-2;i>=0;i--){
    if(row===2&&i===1)continue
    const a=edge[i],b=edge[i+1],c=sole[i+1],d=sole[i]
    if(Math.abs(a[0]-b[0])+Math.abs(d[0]-c[0])<1.6)continue
    const face=[[a[0],a[1]-clear],[b[0],b[1]-clear],c,d,[a[0],a[1]-clear]]
    const wasDark=Math.abs(spec.edge[i][1]-spec.edge[i+1][1])>=6
    const shaded=(wasDark?clear:0)+(i>=goal.shade?1-clear:0)
    const tint='rgb('+[255-6*clear-25*shaded,246-11*clear-35*shaded,232-13*clear-44*shaded].join(',')+')'
    shape(face,tint,3.43*clear,1,.63)
    if(shaded>.06)p.fade(shaded,()=>hatch(face,4.33+.67*q,-.92,1.31,'#331d1292',1,4.7))
    else if(clear>.1)hatch(face,5.6,-.82,1.02,'#69452e1e',clear)
    const keep=i===0||i===goal.shade||(row===2&&i===2)||(!row&&!side&&i===2)
    if(clear<1){
      line([d,c],3.5*(1-clear*clear))
      if(keep)line([a,d],3.4*(1-clear*clear))
    }
    for(const fraction of spec.joints[i]){
      const x=mix(fraction,side?.54:.52,q)
      line([joint(a,b,x),joint(d,c,x)],2.65,C.ink,row===0?1:clear)
    }
  }
  if(clear<1)line([edge.at(-1),sole.at(-1)],3.4*(1-clear*clear))
  const cap=edge.concat(back,[edge[0]])
  shape(cap,C.cream,3.8,1,.45)
  if(row<2&&clear>.08)p.clip(cap,()=>{
    const shade=edge.map(([x,y])=>[x,y-16]).concat(back)
    p.fade(clear,()=>hatch(shade,4.6,-.53,1.1,'#34231365'))
  })
}

function rock(p,t,q) {
  if(!q)return ledges(p,t)
  for(const [side,bank] of banks.entries()){
    for(const [row,spec] of bank.entries())terrace(p,spec,side,row,q)
  }
  p.group(0,-147*q,0,1,()=>{
    p.line('M657 318 L736 318 L749 336 L828 335 M293 324 L315 289 L363 289',2.84,p.C.ink,1-q)
    p.line('M785 335 L807 365 M185 325 L225 265 M291 327 L283 340',1.45,'#8e61395b',1-q)
  })
  for(const [x,y,k,a,b] of [[167,395,1.05,105,159],[261,326,.87,220,149],[779,332,.96,791,192],[819,286,.94,867,178],[884,406,.97,880,231]]){
    const size=k*(1-ease(q,.54,.42))
    if(size>0)sprig(p,mix(x,a,q),mix(y,b,q),size,t,1)
  }
  if(q>.5)grass(p,791,192+140*(1-q),.65*ease(q,.5,.5))
}

// The falling stream tips away from us. Its foam becomes the wake on
// the near shore, while the river spreads out under the abutments.
const near=[
  [334,549],[350,559],[376,573],[380,577],[387,584],[382,599],[366,611],[358,627],[360,643],[354,659],
  [331,675],[316,697],[308,721],[303,767],[397,768],[398,718],[405,697],[422,677],[437,667],[452,650],
  [468,641],[482,625],[490,606],[505,599],[533,587],[562,563],[598,549],[640,538],[683,533],
]
const far=[
  [55,346],[161,361],[143,363],[231,371],[213,373],[309,385],[275,389],[402,402],[385,404],[402,409],
  [421,413],[430,416],[438,418],[448,420],[534,417],[518,413],[659,399],[626,397],[746,382],[724,379],
  [808,370],[783,366],[860,364],[831,359],[927,356],[919,352],[936,346],[945,343],[953,340],
]
const peaks=[[134,352,.57],[321,353,.62],[399,383,.62],[668,371,.63],[585,332,.62],[462,398,.55],[759,352,.55],[543,374,.76],[285,372,.53],[568,353,.65],[574,392,.65]]
const routes=[0,5,4,1,6,8,3,2,7,9,10]
function current(p,t,q,h){
  if(!q){
    water(p,t)
    falls(p,t,1)
    return
  }
  const {C,line,shape,group}=p
  const spread=ease(q,.18,.82)
  const tip=q+.14*sin(PI*q)
  const base=between(near,far,spread).map(([x],i)=>[x,mix(near[i][1],far[i][1],mix(q,tip,sin(PI*i/28)))])
  const crest=between([[683,533],[695,369],[562,364],[545,360],[512,359],[479,361],[438,362],[392,363],[311,360],[334,549]],
    [[953,340],[731,342],[651,306],[590,305],[518,303],[466,304],[402,304],[344,317],[285,346],[55,346]],q)
  const tint='rgb('+[mix(73,107,q),mix(136,155,q),255].join(',')+')'
  const wave=crest.map(([x,y],j)=>{
    if(!j)return 'M'+x+' '+y
    const [a,b]=crest[j-1]
    const height=q*(j%2?7:-7)
    return ' Q'+[(a+x)/2,(b+y)/2+height,x,y].join(' ')
  }).join('')
  const s=wave+' L'+base.slice(1).flat().join(' ')+' Z'
  shape(s,tint,0)
  line(wave,3.8)
  line(base,4*(1-q))
  p.clip(s,()=>{
    const k=1-ease(q,0,.44)
    if(q<.35)group((base[13][0]+base[14][0])*.5,base[13][1],0,1-ease(q,0,.35),()=>{
      line('M78 -87 Q42 -78 44 -3 M-46 -2 Q-48 -72 -17 -92',9,'#1e4fa977')
      for(let j=0;j<9;j++){
        const x=-40+j*9.9
        line('M'+x+' 4 Q'+(x-4)+' -58 '+(x+24)+' -80',4+2*sin(j*8),j%3?'#ffffff42':'#244da857')
      }
    })
    if(k>.12)group(500,374-62*q,.02*q,1,()=>{
      p.ctx.scale(1,k)
      p.ctx.translate(-500,-374)
      p.shape('M320 391 L448 370 L437 405 L404 436 L391 476 L337 547 L293 544 Z','#1843ad54',0)
      p.hatch('M332 545 L311 362 L462 366 L452 405 L395 456 L359 525 Z',5.3,-.9,1.5,'#183d8b7c')
      p.shape('M624 406 L663 375 L701 359 L690 550 L532 590 L567 559 L609 528 Z','#0736994f',0)
      p.hatch('M618 404 L663 375 L701 365 L684 546 L567 562 Z',5.4,-.79,1.3,'#15133b70')
    })
    for(const [i,[x,y,size]] of ripples.entries()){
      const j=routes[i]??i,goal=peaks[j]||[431,398,0]
      const a=i*4+t*1.84
      const k=mix(size/23,goal[2],q)
      const xx=mix(x+3.7*cos(a),goal[0]+sin(j+2.3*h)*6,spread)
      const yy=mix(y+3.5*sin(a),goal[1]+sin(j*4+2.06*h)*1.8,q)
      const thin=q<.6?(i===1||i===10||i===14):j%3===0
      if(k>.08)group(xx,yy,(-.04-.021*i)*(1-q),k,()=>{
        line('M-27 1 Q-16 -5 -1 -1 Q11 5 31 0',mix(3.3,thin?5.9:4.7,q),thin?C.white:C.ink)
      })
    }
  })
  const foam=1-ease(q,.21,.56)
  if(foam>0)group((base[13][0]+base[14][0])*.5,base[13][1],-.03*sin(PI*q),1,()=>{
    p.ctx.scale(.5+.5*foam,foam)
    p.ctx.translate(-351,-767)
    falls(p,t,1)
  })
}

// The windsock furls against the mast. A pair of braces, hinged at the
// middle, scissor out from the same post and carry the rails with them.
function unfold(p,t,shake,q){
  const {C,group,shape,box,line,dot}=p
  const furl=ease(q,.05,.39)
  const open=ease(q,.345,.57)
  const y=308-150*q
  if(furl<1)group(852,y,.085*sin(PI*furl),1,()=>{
    p.ctx.scale(1-furl,1-.175*furl)
    p.ctx.translate(-852,-308)
    socks(p,t,shake)
  })
  if(!open)return
  group(854,y,-.035*sin(PI*open),1,()=>{
    p.ctx.translate(-854,-158)
    if(open===1)return trestle(p)
    const spread=open+.141*sin(PI*open)
    const at=x=>mix(854,x,spread)
    const roof=ease(open,.35,.65)
    if(roof>0){
      shape([at(805),69,at(825),69-11*roof,at(927),69-13*roof,at(908),69,at(805),69],C.cream,2.4)
      shape([at(908),69,at(927),69-13*roof,at(927),78-11*roof,at(908),78,at(908),69],C.stone,2.5)
      box(at(919),38,7,108,C.stone,2.6)
    }
    const arc=12*sin(PI*open)
    const braces='M'+at(812)+' '+(61-arc)+' L'+at(900)+' '+(136+arc)+' M'+at(897)+' '+(62-arc)+' L'+at(818)+' '+(139+arc)
    line(braces,7.6,C.ink)
    line(braces,3.2,C.cream)
    for(const x of [809,895])box(at(x+4)-4,39,9,119,C.stone,2.65)
    for(const y of [62-arc,121+arc]){
      box(at(797),y,116*spread,8,C.cream,2.4)
      for(const x of [813,899])dot(at(x),y+4,2.4)
    }
    if(roof>0)grass(p,867,178,.77*roof)
  })
}

export const ascent=v=>ease(v,.215,.425)
export function banksAndWater(p,s,a,v,high) {
  const q=ascent(v), t=s.t+v*.78
  if(q>=1){
    p.layer('review:banks',()=>{
      approach(p)
      river(p)
    },[29,16,951,423])
    ripple(p,high.t)
    return
  }
  if(q<.45)p.group(500,550-199*q,0,1-ease(q,0,.45),()=>{
    p.ctx.translate(-500,-550)
    p.layer('plan:shade',()=>shadows(p),[36,480,940,93])
  })
  current(p,t,q,high.t)
  if(q<.65)p.group(500,370-73*q,0,1,()=>{
    p.ctx.scale(1,1-ease(q,0,.65))
    p.ctx.translate(-500,-370)
    ground(p,t)
  })
  rock(p,t,q)
  unfold(p,t,a.shake*(1-q),q)
  const cone=ease(q,.71,.29)
  if(cone>0)p.group(170,154+153*(1-q),.22*sin(PI*cone),cone,()=>{
    p.ctx.translate(-170,-154)
    roadCone(p)
  })
}


// Pull off the pen-and-paper elevation into profile. The two cabin
// windows become eyes and the chimney telescopes up through its stripes.
export function boat(p,s,v,high,state) {
  const t=s.t+v*.78, q=ascent(v)
  const turn=ease(v,.225,.38)
  if(turn<=0)return ferry(p,t,1)
  if(q>=1)return tug(p,high.t,state,0,true)
  const {C,group,shape,line,oval,hatch}=p
  const lift=sin(t*3.1)
  const x=mix(484-9*sin(t*1.13+.48),374,turn)-18*sin(PI*turn)
  const y=mix(521+2.5*lift,347+sin(high.t*3.1)*1.3,q)+9*sin(2*PI*q)
  const angle=mix(.047*sin(t*3.1+.6),.017*sin(high.t*3.4),q)+.055*sin(PI*2*q)
  group(x,y,angle,mix(1.14,.88,turn),()=>{
    const k=turn, steam=1-ease(k,0,.68)
    const a=mix(-7,-39,k),b=mix(14,-16,k),z=mix(-80,-138,k)
    if(steam>0)group(a+12,z,.15*k,steam,()=>{
      shape('M0 0 C-1 -5 1 -12 8 -13 C7 -24 19 -28 26 -23 C29 -38 54 -38 54 -23 C54 -13 45 -7 33 -10 C30 -4 23 -2 17 -5 Q13 1 8 0',C.cream,3.7)
    })
    shape([a,-43,a,z,b,z,b,-43,a,-43],C.cream,3.9)
    for(let i=0;i<4;i++){
      const y=z+i*24
      const h=min(12,-44-y)
      if(h>0)shape([a,y,b,y,b,y+h,a,y+h,a,y],C.ink,1.4,1,.2)
    }
    oval((a+b)*.5,z,(b-a)*.53,k*3.4,C.cream,2.4)
    const cabin=between([[-26,-21],[-24,-47],[4,-47],[29,-45],[28,-18],[-26,-21]],
      [[-53,-23],[-56,-61],[-11,-64],[21,-62],[33,-22],[-53,-23]],k)
    shape(cabin,C.gold,4.1)
    if(k>.3)hatch(cabin.slice(0,2).concat([[cabin[1][0]+11,cabin[1][1]],[cabin[0][0]+12,-21]]),4,-.92,1.2,'#ac760e',ease(k,.3,.7))
    const cy=mix(-33,-47,k),r=mix(5.8,13.4,k),eyes=ease(k,.12,.43)
    for(const side of [-1,1]){
      const xx=mix(side<0?-9:11,-1+side*.97*r,k)
      oval(xx,cy,r,r*1.04,C.white,mix(3.8,2.7,k),1,0)
      p.dot(xx+eyes*r*(.91*.57-side*.09),cy-r*.12,r*.46*eyes)
    }
    const bow=mix(55,80,k),stern=mix(-55,-83,k)
    const hull='M'+stern+' '+mix(-25,-36,k)+' C'+[mix(-28,-44,k),mix(-19,-26,k),mix(31,39,k),mix(-17,-27,k),bow,mix(-20,-46,k)].join(' ')+
      ' Q'+mix(48,72,k)+' -4 '+mix(43,57,k)+' 3 Q0 6 '+mix(-41,-57,k)+' 3 Q'+mix(-51,-70,k)+' -5 '+stern+' '+mix(-25,-36,k)+' Z'
    shape(hull,C.gold,4.25)
    line([stern+13,mix(-16,-27,k),stern+33,mix(-11,-22,k),mix(-30,17,k),mix(-10,-25,k)],2.55,C.cream)
    group(0,k*3,0,.88+.12*k,()=>{
      line('M-104 1 Q-80 -8 -66 0 Q-54 6 -34 0 Q-18 -6 -4 0 Q11 7 30 1 Q52 -9 63 -2 Q80 5 96 -7',3.7)
      line('M-102 -8 Q-83 -15 -73 -7 M59 -3 Q69 -13 86 -9',4,C.cream,k)
    })
  })
}
