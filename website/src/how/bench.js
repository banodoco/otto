import {host} from './host.js'
import {exchange,second,sign} from './second.js'
import {fittings,fronts,lift} from './cabinet.js'
import {closed,note,twoWays,vision,deskPaper,report,crossing,nextReview} from './papers.js'
import {ease,mix} from '../ink/paths.js'
import {rays,shade} from '../ink/scenes/improve-pen.js'

const {max,sin,PI}=Math
const nudge=(t,a,b,r=.14,f=.33)=>ease(t,a,r)-ease(t,b,f)
const since=(s,name)=>s.still?Infinity:s.actions?.[name]??Infinity

function idle(t,delay){
  const u=(t+delay)%9.8
  return nudge(u,5.2,5.78,.52,.65)-.084*nudge(u,4.92,5.19)-.043*nudge(u,6.42,6.58)
}

function source(p,s,t,q,letter,file){
  const {group}=p
  twoWays(p,1-ease(q,0,.5))
  const a=ease(q,.04,.63), fold=s.still?0:idle(t,.6)*(1-a)
  const open=s.still?0:idle(t,-1.15)*(1-a)
  const x=mix(424,409,fold)+5*sin(t*1.74)
  group(x,308+4*sin(2*t)+fold*197+a*209-36*letter,-.117+.063*sin(t*2.17)+.18*letter,.843-.18*fold-.2*a,()=>closed(p))
  if(q<.57)group(779+5*sin(t*1.14),306+4*sin(2.98*t)+open*188+206*ease(q,0,.55)-31*file,
    .143+.045*sin(t*1.88)-.2*file,.83-.19*open,()=>note(p,ease((t+.1)%9.8,.1,.34)))
}

function aim(p,s,t,q,file){
  const u=ease(q,.22,.78)-ease(q,1.02,.62)
  if(u<=0)return
  const k=.28+.73*u+.06*sin(PI*u)+.028*file
  p.group(773-183*u,540-337*u+4*sin(1.76*t)-14*file,.16-.19*u+.008*sin(1.56*t)-.059*file,k,()=>{
    vision(p,t,s,u)
  })
}

function issue(p,s,t,q,letter){
  const u=ease(q,1.02,.92), aside=ease(q,2,.81),away=ease(q,4,.44)
  if(!u||away>=1)return
  const age=s.age%10.8
  const crash=(1-aside)*(s.still?0:nudge(age,2.1,2.46,.35,.29))
  const chime=(1-aside)*(s.still?0:nudge(age,2.45,2.7,.1,.26))
  const flight=ease(u,0,.76)
  const x=63+429*flight-116*aside+39*away+3*sin(t*1.83)
  const y=199+87*flight-77*sin(PI*flight)-37*aside+268*away+4*sin(t*2.12)+29*crash-14*letter
  const k=.41*ease(u,0,.21)+.746*flight-.406*aside-.14*away
  const roll=-.056-.103*aside+.117*letter+.023*sin(t*1.58)+.03*crash-.51*(1-flight)+.21*sin(PI*flight)
  if(u>0&&aside<1){
    const trail=ease(flight,.15,.78)*(1-aside)*max(s.still?1:1-ease(s.age,3.3,.96),letter)
    const {line,C}=p
    line('M63 220 C93 192 221 132 251 177 C267 199 233 225 220 205 C197 165 260 121 314 138',3.65,C.ink,trail)
    line('M123 208 Q165 192 196 191 M293 114 L315 119',2.4,C.ink,trail)
  }
  p.group(x,y,roll,k,()=>{
    report(p,t,s,ease(u,.54,.46)*(1-away),max(chime,letter),ease(q,2.13,.66))
    rays(p,-132,54,-1.89,chime)
    rays(p,134,54,1.89,chime)
  })

}

function thread(p,t,u){
  const {C,line,dot}=p
  if(u<=0)return
  const bow=352+6*sin(2.17*t)
  line('M431 251 Q476 '+bow+' 571 286',7.9,C.ink,u)
  line('M431 251 Q476 '+bow+' 571 286',3.97,C.red,u)
  for(const [x,y,a] of [[431,251,1],[571,286,ease(u,.86,.14)]]){
    dot(x,y,10.43*a)
    dot(x-1,y-.5,6.6*a,C.red)
    dot(x-2.6,y-2.7,2.4*a,C.white)
  }
}

function stamp(p,q,down,hit,x,y){
  if(q<=0)return
  const {C,group,shape,line}=p
  group(x-9*(1-down),y-84*(1-down),-.11+.18*(1-down),.69*q,()=>{
    p.layer('desk.stamp',()=>{
      shade(p,'M-63 -16 L62 -21 63 -1 -63 4Z','#33312e',4.72,5.26)
      shape('M-65 -43 L65 -46 67 -13 -65 -11Z','#eda44f',4.51)
      shade(p,'M-65 -43 L-50 -56 45 -58 66 -46Z','#fbd79c',4.12,5.31)
      shape('M-32 -51 C-28 -65 -11 -78 -20 -99 C-24 -113 -39 -124 -38 -147 C-35 -192 34 -188 36 -148 C39 -124 23 -113 18 -101 C8 -78 28 -63 28 -54 Q8 -41 -32 -51Z',C.red,4.8)
      p.hatch('M5 -171 Q43 -157 23 -121 Q11 -105 12 -84 L22 -57 -3 -48 Q-12 -79 2 -109 Q28 -151 5 -171Z',5.38,-1.05,1.47,'#800c0c9d')
      line('M-25 -137 Q-25 -159 -12 -162 M-52 -34 L25 -35',4.1,'#ffe7c0')
      line('M-55 -4 L56 -6',6.3,'#ac1d14')
    },[-74,-192,150,207],1.28)
    rays(p,-80,-4,-1.04,hit)
    rays(p,78,-7,1.12,hit)
  })
}

function judge(p,s,t,q,letter,file,review){
  const up=ease(q,2.16,.83), done=ease(q,4,.84)
  if(up<=0)return
  const k=.27+.57*up+.165*done+.05*sin(PI*up)+.015*file*(1-done)
  const x=784-73*up-done
  const y=510-292*up-10*done+(1-done)*(3*sin(1.3*t)-7*file)
  const angle=(1-done)*(.147-.106*up+.014*sin(1.48*t)+file*.034)
  const u=review?.filed||0,bow=sin(PI*u)
  // The signed drawing goes into Files. Lift a blank guide behind it.
  // Both sheets run backwards when we go back to the handoff.
  if(u>0)p.group(710+7*bow,208-16*bow,.039*bow,1.005-.046*bow,()=>nextReview(p,t,s))
  p.group(710+62*u-26*bow,208+239*u-24*bow,-.146*bow-.042*u,1-.647*u,()=>{
    p.ctx.translate(-710,-208)
    p.group(x,y,angle,k,()=>{
      const renew=ease(done,.07,.87)
      deskPaper(p,'plan.md',ease(q,3.54,.41),renew)
      if(u<1)crossing(p,t,s,q-3,up,max(letter,file))
      else p.layer('desk.filed',()=>crossing(p,0,{still:true},2,1,0),[-185,-82,367,151],.7)
    })
    sign(p,review)
  })
  const attach=ease(q,3.55,.44)-ease(q,4,.21)
  thread(p,t,attach)
  if(attach>0){
    // GitHub checks the link. A second agent checks the passage.
    const age=s.age,tap=since(s,'stamp')
    const stampAt=Math.min(age,tap+.99)
    const active=s.still?0:attach*nudge(stampAt,1,1.98,.25,.27)
    const down=nudge(stampAt,1.29,1.59,.18,.34)
    const hit=nudge(stampAt,1.45,1.62,.08,.23)
    const by=311+3*sin(2.17*t)
    const confirmed=s.still||tap<2.8||age>1.47
    if(confirmed)p.group(488,by,-.096,attach*(1+.14*hit),()=>{
      p.oval(0,0,24,24,p.C.cream,3.5)
      p.line('M-12 0 L-2 12 16 -14',5,p.C.red)
    })
    stamp(p,active,down,hit,488,by)
  }
}

export function bench(p,s) {
  const t=s.still?3:s.t,q=s.phase
  const file=nudge(since(s,'files'),0,.31),letter=nudge(since(s,'letter'),0,.31)
  const u=ease(q,.32,.62), hand=ease(q,1,.53)-ease(q,2.27,.68)
  lift(p,601+79*ease(q,2.27,.71)-91*hand,501-145*u+132*hand,u)
  fittings(p,.36*t+.78*q+.61*file-.69*letter)
  if(q<1)source(p,s,t,q,letter,file)
  if(q>0&&q<2)aim(p,s,t,q,file)
  if(q>1)issue(p,s,t,q,letter)
  const review=exchange(s)
  if(q>2)judge(p,s,t,q,letter,file,review)
  second(p,s,review)
  fronts(p)
  host(p,s)
}
