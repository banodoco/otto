import {ease, mix, ramp} from '../paths.js'

// The apprentice tries the same trick twice. Blue catches on the second
// time. Leave a gap for the string pluck, then finish before the high five.
// The last two rounds are for a reader who stays in this formation.
const rounds=[
  [4.06,'scissors','paper'],
  [9.94,'scissors','rock'],
  [16.4,'paper','rock'],
  [21.72,'rock','paper'],
]
const beats={rock:'scissors',paper:'rock',scissors:'paper'}

export function gameAt(mail,weight){
  if(!weight)return
  for(const [start,white,blue] of rounds){
    const t=mail%28-start
    if(t<0||t>=2.94)continue
    const look=weight*(ease(t,0,.2)-ease(t,2.61,.33))
    const reach=weight*(ease(t,.12,.43)-ease(t,2.49,.38))
    const show=ease(t,1.51,.115)-ease(t,2.49,.16)
    const react=look*(ease(t,1.78,.18)-ease(t,2.42,.34))
    return {t,white,blue,look,reach,show,react,whiteWon:beats[white]===blue}
  }
}

// Send the two arms up on slightly different beats. The last downstroke
// lands together. Both hands use the same local clock even on a rewind.
export function playHand(game,white,reach){
  const {t,show}=game
  const move=white?game.white:game.blue
  const lag=white?0:.048*(1-ease(t,1.1,.42))
  const count=ramp(t-lag,.51,1.13)
  const up=Math.sin(count*Math.PI*3)**2
  const snap=Math.sin(Math.PI*ease(t,1.54,.21))
  const tuck=up*4
  const drop=4*snap-37*up+2*Math.sin(7*t)
  const pitch=.12+.34*up-.14*snap
  const advance=show*(move==='rock'?19:7)+4*snap
  const wrist=white?[187-tuck+advance,-94+drop,-pitch]
    :[-27+tuck-advance,-97+drop,Math.PI+pitch]
  const elbow=white?[132,39,151,-58-26*up]
    :[-58,-71,7,-66-34*up]
  reach(game.reach,wrist,elbow,{move,white,show,reach:game.reach,t})
}

export function watchGame(game,white,other,mood,watch){
  const {t,react,look}=game
  const winner=white===game.whiteWon
  const toHands=look*(ease(t,.42,.28)-ease(t,1.92,.17))
  watch(other,look)
  watch([white?759:665,643],toHands)
  if(look>.8)mood.focused=true
  mood.nod=(mood.nod||0)+toHands*3*Math.cos(ramp(t,.51,1.13)*6*Math.PI)
  mood.tiltBy+=(white?1:-1)*react*(winner?.15:-.14)
  mood.brow+=(white?1:-1)*react*(winner?6:-4)
  if(winner)mood.wink=look*(ease(t,2.06,.08)-ease(t,2.21,.13))
  else {
    mood.surprise+=look*.94*(ease(t,1.61,.1)-ease(t,1.8,.18))
    mood.lid=mix(mood.lid,.97,react)
    mood.frown+=react*.75
  }
}

// The gloves point along the forearm. Mirror Blue's thumb back to the
// top after the half turn, and let the two extended fingers snip once.
export function gameGlove(p,{move,white,show,reach,t}){
  const size=.68+.32*reach
  const extend=move==='rock'||show<.35?1:mix(.64,1,ease(show,.35,.65))
  p.ctx.scale(size*extend,white?size:-size)
  const ink=d=>p.shape(d,p.C.white,4.6)
  if(show<.35||move==='rock'){
    ink('M-3 -10 Q1 -16 9 -18 C15 -23 26 -23 30 -18 C43 -21 47 -10 41 -4 Q48 2 40 9 Q41 20 27 20 C10 22 -5 18 -3 9 Z')
    p.line('M30 -18 C48 -2 31 1 24 -7 L17 -6 M41 -4 L34 -4 M40 9 L28 8',3.3)
  }else if(move==='paper'){
    ink('M-3 -10 Q2 -16 12 -23 L23 -30 C31 -34 37 -26 27 -17 L54 -18 C66 -18 66 -8 59 -6 C72 -7 72 6 59 7 C64 12 61 19 52 19 L24 20 Q0 21 -3 10 Z')
    p.line('M59 -6 L33 -5 M59 7 L34 7 M27 -17 L19 -10',3.25)
  }else{
    const spread=show*(1-.64*Math.sin(Math.PI*ease(t,1.96,.29)))
    const a=10+16*spread,b=6+14*spread
    ink('M-3 -10 Q1 -16 14 -16 L56 '+(-a-6)+' C68 '+(-a-9)+' 71 '+(-a+4)+' 60 '+(-a+8)+' L34 -1 L58 '+(b-7)+' C70 '+(b-3)+' 65 '+(b+10)+' 54 '+(b+6)+' L28 14 Q21 25 8 19 Q-4 17 -3 9 Z')
    p.line('M28 14 Q33 3 22 4 Q22 -7 10 -5 M22 4 L15 4',3.4)
  }
}
