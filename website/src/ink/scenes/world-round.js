import { ease, mix } from '../paths.js'
import { nib } from './world-pen.js'
import { message } from './world-note.js'
import { round, stay, beat } from './world-life.js'
import { schedule } from './world-crossing.js'

const { sin, PI, max }=Math

export const districts={
  harbor:{center:[178,370],desk:[194,360],mast:[266,255],watch:[191,439],zoom:1.88,pair:['white','gold']},
  works:{center:[564,152],desk:[500,241],mast:[491,57],watch:[636,166],zoom:2.16,pair:['blue','gold']},
  rail:{center:[801,317],desk:[801,271],mast:[794,207],watch:[801,326],pair:['blue','red']},
}

// One piece of ordinary correspondence, never an approval. A short loose
// arc, then time to read, show a partner, and decide where to send it.
const calls=[
  ['harbor',5.82,7.36],
  ['works',8.55,12.41],
  ['rail',13.79,19.28],
  ['traveler',20.85,24.73],
  ['harbor',25.96,28.76],
]

function hand(key,t){
  if(key==='traveler')return [375+schedule(t)[0],425,1]
  const [x,y]=districts[key].desk
  return [x,y-19,.81]
}

export function roundAt(s,growth){
  const t=s.t%round, last=calls.length-1
  if(t<calls[0][1]-.5||t>calls[last][2]+.35)return {}
  const clear=s.action?1-stay(s.since,0,5.12,.23,.68):1
  const room=s.live*ease(growth,4.03,.60)*clear
  if(!room)return {}
  const now={room}
  for(let i=0;i<calls.length;i++){
    const [key,arrive,depart]=calls[i]
    if(t>=arrive-.58&&t<depart+.47){
      const receive=i?beat(t,arrive-.16,.52):0
      const send=i<last?beat(t,depart-.26,.5):0
      const reach=stay(t,arrive-.49,depart,.43,.41)
      const read=stay(t,arrive+.36,depart-.76,.37,.45)
      const span=(t-arrive)/(depart-arrive)
      const pass=sin(PI*span)*sin(2*PI*span)
      const attempt=i===0||key==='traveler'?0:Math.max(0,.95+span*2.7)
      now[key]={receive:room*receive,send:room*send,reach:room*reach,read:room*read,attempt}
      if(t>=arrive&&t<depart){
        const [x,y,k]=hand(key,t)
        const size=i===0?ease(t,arrive,.24):i===last?1-ease(t,depart-.25,.25):1
        const carry=key==='traveler'
        const dx=carry?read*3:6.4*pass
        const dy=carry?8*read:6*sin(PI*span)*(.35-.56*sin(3*PI*span))
        now.letter=[x+dx,y+dy,k*size,carry?-.25*read:.17*pass]
        now.open=carry?.85*read:read
      }
    }
    if(i===last||t<depart)continue
    const [next,land]=calls[i+1]
    if(t<land){
      const start=hand(key,depart),end=hand(next,land)
      const q=ease(t,depart,land-depart)
      const wave=sin(PI*q)
      const height=[55,56,71,77][i]
      // Round the traveller's curl before descending into the open palm.
      const at=r=>[mix(start[0],end[0],r)-(next==='traveler'?160*r*r*sin(PI*r):0),
        mix(start[1],end[1],r)-height*sin(PI*r)]
      const sign=i<2?1:-1
      now.letter=[...at(q),mix(start[2],end[2],q)+.88*wave,sign*.49*sin(2*PI*q)]
      now.path={q,at}
    }
  }
  return now
}

export function correspondence(p,{post}){
  if(!post.letter)return
  p.fade(post.room,()=>{
    if(post.path){
      const {q,at}=post.path
      const tail=.245*sin(q*PI)
      for(let j=1;j<=4;j++){
        const b=max(0,q-tail*.25*j),a=max(0,b-tail*.12)
        if(b<=a)continue
        const path=[...at(a),...at(b)]
        nib(p,path,3.74,p.C.cream)
        nib(p,path,1.67)
      }
    }
    const [x,y,size,angle]=post.letter
    message(p,x,y,null,post.open||0,angle,size)
  })
}
