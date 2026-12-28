import { ease, mix, ramp } from '../paths.js'
import {gameAt,watchGame} from './org-game.js'

const { PI, sin, cos, max } = Math
const cue = (t,a,b,up=.17,down=.28)=>ease(t,a,up)-ease(t,b,down)

// On the return trip, have the coffee safely out of the way by the turn.
export const guard = t=>cue(t,.64,2.025,.48,.54)

// Begin on the exact pose where yellow has just taken the letter.
// The two wrists keep their screen sides, even on a return pass.
export const delivered = 6.37
const exchanges = [0,6.32,13.2,20.44,28]
// Start the round table with the second conversation. The two pairs
// share the exact same opening pose, but red's return is a little bolder.
const clock = (time,page) => (time-delivered+(page===1?exchanges[2]:0))%28

export function handoff(time,page,left,right,cy,q) {
  const t=clock(time,page)
  const pass=exchanges.findIndex(end=>end>t)-1
  const since=t-exchanges[pass], until=exchanges[pass+1]-t
  const sign=pass%2 ? -1 : 1
  const holder=sign>0 ? right : left, other=sign>0 ? left : right
  const settle=ease(since,.06,.65)
  const check=cue(since,[.68,1.31,.43,.97][pass],[1.81,2.77,2.19,2.32][pass],.42,.61)
  const read=check*(pass===2||page===2?.56:1)
  const cock=cue(-until,-1.98,-1.48,.38,.42)
  const offer=ease(-until,-1.49,.86)
  const cross=ease(-until,-.54,.54)
  const hold=1-offer
  // The return on the third round gets a short underarm toss. Only
  // one glove follows at a time, and neither touches the letter in flight.
  const lob=pass===2
  const flight=lob ? ramp(-until,-1.01,.60) : 0
  const arc=4*flight*(1-flight)
  const carry=lob ? ease(-until,-1.13,.91) : cross
  const take=lob ? ease(-until,-.51,.15) : ease(-until,-.75,.31)
  const letGo=lob ? ease(-until,-1.09,.22) : ease(-until,-.44,.32)
  const empty=1-ease(since,.04,.62)+ease(-until,lob?-1.31:-1.84,.58)
  const away=1-take
  const delay=pass===1 ? cue(-until,-1.42,-.93,.19,.26) : 0
  const lean=settle*(page===2 ? 6 : sign>0 ? 14 : 27)
  const width=38+lean+2*read+8*cock+16*delay
  const x=499+sign*(width*hold-38*carry)
  const y=cy+(8-5*settle-28*read+13*cock)*hold-15*sin(PI*offer)+8*carry-56*arc
  const a=sign*((-.175+.12*settle-.22*read+.24*cock)*hold+.175*carry+.36*arc)
  const dx=53*q*cos(a),dy=53*q*sin(a)
  const wrist=(who,side)=>{
    const giving=who===holder
    const open=giving ? letGo : away
    const grip=giving ? letGo<.12 : take>.79
    const reach=giving ? 1 : empty
    // Let the giving palm fall away and the receiving one rise to
    // meet the arc. Watch the flight without towing either wrist along.
    const wait=lob ? arc : 0
    return {
      who,grip,reach:reach*q,flex:ease(time,delivered,.34),
      x:x+side*(dx+open*30+wait*29),
      y:y+side*dy+open*10+wait*(giving?46:32),
    }
  }
  const accent=cue(-until,-.45,-.27,.12,.26)
  // Yellow checks the brief, red reads the very same marked fold later.
  const peep=page===0&&pass===0||page===1&&pass===2
  const open=peep?cue(since,.59,1.93,.26,.33):0
  const paper=peep?cue(since,.76,1.68,.32,.38):0
  const checked=page===0&&pass===0?ease(since,1.24,.26):1
  return {
    x,y,a,q,accent,open,paper,checked,send:wrist(left,-1),take:wrist(right,1),
    holder,other,check,request:cue(-until,-2.67,-1.73),follow:max(offer,1-settle),arc,
  }
}

const answers={
  red:'builder',builder:'courier',courier:'gold',gold:'apprentice',
  apprentice:'blue',blue:'apprentice',
}

// Remember only the height of the last lift. Even a rapid sequence of
// taps on different characters can't knock the cup out of the hand.
function lift(age,from=0) {
  return mix(from,1,ease(age,.05,.29))*(1-ease(age,.74,.43))
}
export function interrupt(last,t,who) {
  if(who!=='gold')return last
  return {at:t,from:last?lift(t-last.at,last.from):0}
}

// Hands and faces use the same local clock. Reorganizing starts a new
// conversation. The bottom pair can play as soon as the chart settles.
export function score(s,{page,mail,retract=1,pose,age:sceneAge}) {
  if(s.still)return null
  const age=s.poke?s.sincePoke??Infinity:Infinity
  const mixOut=(1-(s.leave||0))*retract
  const game=page===0?gameAt(mail,mixOut):null
  if(mail<=delivered&&!(age<1.53)&&!game)return null
  const t=mail>delivered?clock(mail,page):0
  const mark=(a,b,up,down)=>mixOut*cue(t,a,b,up,down)
  // An early poke gets a startle, then the five resume their shared glare.
  const react=sceneAge-age<1.6 ? mixOut*(1-ease(sceneAge,1.48,.174)) : mixOut
  const tap=react*cue(age,.05,.86,.21,.45)
  const raised=s.pauses?lift(s.t-s.pauses.at,s.pauses.from):s.poke==='gold'?lift(age):0
  const drink=mixOut*raised*(page?ease(mail,3.75,.24):1)
  const five=page===0 ? mark(6.51,7.09,.34,.55) : 0
  return {
    t, page, game, live:mixOut*ease(mail,delivered,.26),
    who:s.poke,tap,startle:react*cue(age,0,.135,.075,.19),
    answer:react*cue(age,.21,1.04,.17,.48),
    drink,sip:pose.u*max(mark(.99,2.11,.63,.76),mark(15.3,16.53,.61,.58),.92*drink),
    cup:max(mark(.83,1.77,.16,.22),mark(15.12,16.2,.15,.2)),
    peek:mark(16.59,16.94,.085,.19),
    note:mark(9.46,10.45,.31,.38)+mark(24.91,25.86,.23,.47)+(page===2?mark(3.43,4.42,.31,.38):0),
    approve:mark(7.7,8.85,.29,.45),
    call:mark(2.49,3.54,.34,.57)+mark(16.48,17.4,.28,.42),
    reply:mark(3.41,4.35,.25,.44)+mark(17.33,18.48,.41,.38),
    five,meet:page===0?mark(6.70,7.08,.2,.39):0,
    surprise:mark(19.36,20.72,.23,.41),
  }
}

export function direct(s,name,f,mail,mood) {
  const {blocks,pose}=f
  const {t,who,tap,startle,answer,drink,sip,cup,peek,note,call,reply,meet,approve,surprise,live,game}=pose.life
  const [x,y]=blocks[name]
  const watch=(target,w)=>{
    if(!w)return
    mood.target[0]=mix(mood.target[0],target[0],w)
    mood.target[1]=mix(mood.target[1],target[1],w)
    mood.attention=(mood.attention??1)*(1-.84*w)
  }
  // A request precedes the offered hand. The holder looks at the note
  // first and then up at the person waiting to take it back.
  if(mail?.holder){
    const giving=mail.holder===name,taking=mail.other===name
    if(giving||taking){
      watch(blocks[giving?mail.other:mail.holder],live)
      const read=giving ? mail.check : 0
      watch([mail.x,mail.y],live*max(read,mail.follow))
      const ask=live*(taking?mail.request:read)
      mood.brow+=(giving?6:-7)*ask
      mood.tiltBy+=ask*(giving?.12:-.14)
      mood.lid+=ask*(giving?.28:-.24)
      const sign=giving&&mail.paper?sin(PI*mail.checked):0
      mood.nod=(4*read+6*sign)*live
      mood.surprise+=live*mail.arc
    }
    if(name==='red'&&f.page!==1){
      const check=live*cue(t,9.52,10.76)
      watch(blocks[mail.holder],live)
      watch([mail.x,mail.y],live*mail.follow)
      watch(blocks.gold,check)
      watch([x,y+5],approve)
      watch([mail.x,mail.y],surprise)
      mood.wink=live*cue(t,8.04,8.24,.088,.15)
      mood.surprise+=surprise*1.24
      mood.tiltBy+=.18*approve-.11*surprise
      mood.brow+=7*approve
      mood.nod=7*surprise*sin(PI*ease(t,20.18,.56))
    }
    if(name==='apprentice'||name==='blue'){
      const white=name==='apprentice'
      const turn=live*(cue(t,2.4,4.35)+cue(t,16.33,18.43)+cue(t,5.65,7.88))
      const exchange=white?call:reply
      watch(blocks[white?'blue':'apprentice'],turn)
      watch([mail.x,mail.y],surprise)
      mood.surprise+=.68*meet+.71*surprise
      mood.brow+=(white?-5:5)*exchange
      mood.tiltBy+=(white?.2:-.23)*(exchange+meet)
      mood.nod=4*exchange-2*meet
    }
    if(name==='builder')watch(blocks.red,live*cue(t,8,9.24))
    if(name==='courier')watch(blocks.apprentice,live*cue(t,2.83,3.8))
  }
  if(game&&(name==='apprentice'||name==='blue')){
    watchGame(game,name==='apprentice',blocks[answers[name]],mood,watch)
  }
  if(name==='gold'){
    // Find the rim first. On the second sip the wave below opens one eye.
    watch([x-89,y+48],note)
    watch([x+32-29*sip,y+45-55*sip],cup)
    watch(blocks.apprentice,peek)
    if(peek>0)mood.focused=true
    mood.shut=max(mood.shut,(1-drink)*ease(sip,.76,.22))
    mood.wink=peek
    mood.tiltBy+=.17*note-.12*sip
    mood.brow-=6*note+4*peek
    mood.nod=-4*sip
  }
  if(s.pointer&&mood.attention!==undefined){
    const dist=Math.hypot(s.pointer.x-x,s.pointer.y-y)
    mood.attention=max(mood.attention,1-ease(dist,108,151))
  }
  if(who===name&&(tap||startle)){
    const prickly=name==='red'||name==='blue'||name==='courier'
    const look=s.pokedAt
    watch(look?[look.x,look.y]:[x,y],tap)
    mood.surprise+=1.35*startle
    mood.shut=max(mood.shut,startle*.94)
    mood.brow+=tap*(name==='gold'?1:prickly?-6:6)
    mood.tiltBy+=tap*(prickly?.24:-.2)
    mood.nod=(mood.nod||0)+5*startle-4*tap
    mood.frown=max(mood.frown,prickly?tap:0)
    mood.lid=mix(mood.lid,prickly?1:0,tap)
  }else if(name===answers[who]){
    watch(blocks[who],answer)
    mood.tiltBy-=.18*answer
    mood.brow+=6*answer
    mood.surprise+=.84*answer
  }
  return mood
}
