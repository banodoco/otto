import { track, bridgeTime } from '../scenes/world-lens.js'
import { ease, mix } from '../paths.js'
import { arches, bridgeFace } from '../scenes/improve-crossing.js'
import { pulse, shadow } from '../scenes/improve-pen.js'
import { bridge, rails } from '../scenes/world-crossing.js'
import { blink as wink } from '../scenes/world-people.js'
import { sides } from '../scenes/world-pen.js'

const {PI,sin}=Math
const pitch=458/342
const offsetX=500-500/pitch, offsetY=512-119/pitch

// Register at the centre of the red T. The changing tilt of the camera
// exposes the top of the deck while foreshortening the two uprights.
export function lens(u,time=bridgeTime(u)) {
  const {x,y,k}=track(time)
  const X=a=>x+(a-500)*k, Y=b=>y+(b-512)*k
  return {x,y,k,X,Y,time,at:(p,draw)=>p.group(X(0),Y(0),0,k,draw)}
}

function support(p,u,dir){
  const {C,shape,line,hatch,dot}=p
  const q=ease(u,dir>0?.2:.12,.57)
  const x=(a,b)=>mix(a/pitch,b,q)
  const y=(a,b)=>mix(offsetY+a/pitch,b,q)
  const point=(a,b,c,d)=>x(a,c)+' '+y(b,d)
  const fade=1-q
  p.group(500,0,0,1,()=>{
    p.ctx.scale(dir,1)
    if(fade)p.fade(fade,()=>{
      shadow(p,x(162,122),y(302,618),36)
      shadow(p,x(258,175),y(251,577),38)
    })
    const vault='M'+point(199,86,161,552)+' L'+point(267,120,179,534)+' Q'+point(291,196,199,523)+' '+point(292,239,208,565)+' L'+point(247,262,196,571)+' '+point(226,247,175,569)+' '+point(223,176,175,569)+'Z'
    shape(vault,'#bb8960',1.64)
    hatch(vault,2.4,-1.05,.94)
    const wall='M'+point(200,86,138,492)+' Q'+point(290,89,186,493)+' '+point(302,226,207,534)+' L'+point(302,252,207,572)+' '+point(265,267,190,575)+' '+point(265,267,190,556)+' C'+point(256,154,188,522)+' '+point(208,144,150,521)+' '+point(208,246,149,555)+' L'+point(208,246,149,594)+' '+point(195,246,132,605)+' Z'
    shape(wall,C.stone,1.64)
    hatch(wall,3.2,1.29,.89,'#7f421e77')
    shape('M'+point(195,93,136,505)+' Q'+point(291,93,197,498)+' '+point(305,232,207,557)+' L'+point(305,232,207,573)+' '+point(320,220,221,563)+' '+point(320,220,221,540)+' Q'+point(302,66,208,482)+' '+point(190,73,154,472)+'Z',C.cream,1.76)
    line('M'+point(209,99,156,497)+' Q'+point(281,110,203,504)+' '+point(299,224,214,553),1.22)
    if(fade>0)for(let i=0;i<10;i++){
      const a=i/10,b=201+177*a-75*a*a,c=94+21*a+118*a*a
      line([x(b,165+49*a),y(c,497+56*a),x(b+12,165+49*a),y(c-19+9*a,480+56*a)],1.08,'#7140227e',fade)
    }
    for(let i=0;i<3;i++){
      const rise=ease(u,.42+.051*i,.2)
      if(!rise)continue
      const a=x(216+40*i,165+i*23),b=y([92,115,180][i],[493,505,530][i])
      line([a,b,a,b-17*rise],3.7)
      line([a,b,a,b-16*rise],1.3,C.white)
      dot(a,b-17*rise,2.74*rise)
    }
    line('M157 473 Q198 481 212 515',1.7,C.ink,ease(u,.47,.29))
    const shoe=ease(u,.17,.37)
    const foot=y(293,619)
    if(shoe<1)p.group(x(155,121),foot,0,1,()=>{
      p.ctx.scale(1/pitch,(1-shoe)/pitch)
      shape([-31,-3,-20,-7,19,-8,30,-1,30,11,-20,13,-31,6,-31,-3],C.coral,2.84)
      shape([-20,-1,30,-1,30,11,-20,13,-20,-1],C.red,2.39)
    })
    const side=[x(122,90),y(120,513),x(134,128),y(123,513),x(135,123),foot,x(123,97),y(289,599),x(123,97),y(189,552),x(122,86),y(138,532),x(122,90),y(120,513)]
    shape(side,'#c52f1d',1.86)
    hatch(side,2.25,-1.16,1.1,'#441d15bb')
    const l=x(134,106),r=x(177,138),top=y(122,526)
    shape([l,top,r,top,x(176,136),foot,x(135,105),foot,l,top],C.red,2.13)
    line([x(173,109),y(151,539),x(172,109),y(286,613)],1.17,C.coral)
    hatch([l,y(138,527),r,y(139,527),r,y(152,543),l,y(168,538)],2.21,-.85,.78)
    if(fade>0){
      const h=y(141,527)
      shape([l-5,h,l,h+16*fade,r-1,h+16*fade,r+5,h,l-5,h],C.red,2*fade)
      for(const a of [142,168])dot(x(a,a===142?112:130),y(154,532),1.8*fade,'#962d15')
    }
    for(const a of [142,168])dot(x(a,a===142?112:130),y(282,612),1.1+.63*fade,'#ae2915')
  })
}

export function crossing(p,u){
  const {C,shape,line,hatch}=p
  const q=ease(u,.03,.77)
  if(q===1)return bridge(p)
  if(!q)return p.group(offsetX,offsetY,0,1/pitch,()=>p.layer('improve:span',()=>arches(p),[153,44,694,285]))
  for(const s of sides)support(p,u,s)
  const y=(a,b)=>mix(offsetY+a/pitch,b,q)
  const back=y(72,472),deck=y(91,491),base=y(143,532)
  const tail=y(198,558)+sin(PI*q)*3.2
  const tone=Math.round(176+73*q).toString(16)+Math.round(150+87*q).toString(16)
  shape([329,deck,342,back,657,back,671,deck,329,deck],'#ff'+tone,1.93)
  line([333,deck-3,668,deck-3],1.04,'#ba7853ad')
  for(let i=0;i<18;i++)line([340+i*18,deck-1,347+i*17.27,back+1],.74,'#b07b5166')
  shape([329,deck,671,deck,671,base,534,base,534,tail,466,tail,466,base,329,base,329,deck],C.red,mix(2.91,2.58,q))
  line([333,deck+3,667,deck+3],1.64,'#ffb18e')
  line([332,base-3,469,base-3,469,tail-3,531,tail-3,531,base-3,668,base-3],1.12,'#952b18ae')
  hatch('M332 520 L339 528 382 528 332 531 Z M620 529 L669 521 669 532 621 532Z',2.2,-.92,.8,'#991609c7',q)
  for(const a of [336,369,402,435,565,598,631,664]){
    p.dot(a,510,1.77,'#942613')
    p.dot(a-.46,509.42,.84,'#ffb09d')
  }
  // The old rail is on the far side of the road. Its finials dip out of
  // sight before the nearer ones click up, one after another.
  const sink=ease(u,.06,.24)
  if(sink<1)p.group(500,y(77,484),0,1,()=>{
    p.ctx.scale(1/pitch,(1-sink)/pitch)
    p.layer('port:rear',()=>{
      for(const h of [-17,-8]){
        line([-210,h,210,h],4)
        line([-210,h-.5,210,h-.5],1.5,C.cream)
      }
      for(let i=-5;i<=5;i++){
        const x=i*42
        p.oval(x,0,5.3,1.97,C.stone,1.65)
        p.box(x-2.57,-20,5.1,19,C.cream,2.17)
        p.oval(x,-21,4.35,4.07,C.white,2.3)
      }
    },[-221,-31,442,41],1.38)
  })
}

export function railing(p,u){
  if(u>=.84)return rails(p)
  if(u<=.38)return
  const {C,line,ease}=p
  for(const y of [479,485]) {
    const f=ease(u,.45+.007*(y-479),.34)
    line([336,y,663,y],2.54,C.ink,f)
    line([336,y-.31,663,y-.31],.81,C.stone,f)
  }
  for(let i=0;i<11;i++) {
    const x=339+i*32.22, q=ease(u,.38+i*.029,.16)
    if(!q)continue
    const h=q*(1+.44*sin(PI*q))
    p.oval(x,488,4.22*q,1.69*q,C.stone,1.21)
    p.box(x-1.8,488-17*h,3.6,16.3*h,C.white,1.36)
    p.oval(x,488-18*h,3.55*q,3.07*q,C.white,1.49)
    line([x-1,488-14*h,x-1,488-5*h],.75,'#ad7e51')
  }
}

export function face(p,u,low,high){
  const q=ease(u,.015,.83)
  const follow=sin(PI*ease(u,.07,.63))
  bridgeFace(p,low,{
    x:mix(500-2/pitch,499,q),y:512,r:mix(15.46/pitch,11.38,q),
    tilt:.017*q*sin(high.t),weight:1-q,lookX:-follow*.74,lookY:-follow*1.65,
    shut:Math.max(wink(high.t+2.42)*q,pulse(p,u,.314,.354,.048,.045)),
  })
}
