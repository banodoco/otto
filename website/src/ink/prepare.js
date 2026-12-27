import {createBrush} from './brush.js'
import {chapters} from './catalog.js'
import {turn,crossing} from './turn.js'
import {elapsed} from './timing.js'

// Sample the costly parts of each turn as well as each resting illustration.
// Only reusable layers are transferred. Characters still act on the live page.
const samples=[[.13,.53],[.26,.388],[.426,.86],[.2,.284,.571],[.25,.643,.93]]
const state=(id,t=chapters[id].still)=>({
  t,now:t,still:true,action:'',count:0,since:Infinity,poke:'',sincePoke:Infinity,
  pointer:null,hot:'',prev:null,actions:{}
})

export function prepare({data:{scale,order,cached}}){
  const c=new OffscreenCanvas(1,1)
  const ctx=c.getContext('2d')
  const press=createBrush(ctx,scale)
  const printed=new Set(cached)
  const layer=press.layer
  press.layer=(name,...args)=>{
    // A nested drawing must be printed inside its parent even if already
    // available to the page. Unneeded top-level draws can be skipped.
    if(press.ctx===ctx&&printed.has(name))return
    printed.add(name)
    return layer(name,...args)
  }
  const transfer=()=>{
    const pictures=press.release()
    if(pictures.length)self.postMessage({pictures},pictures.map(([,bitmap])=>bitmap))
  }
  const space={at:(_page,draw)=>{ctx.save();draw(press);ctx.restore()}}
  const ready=new Set()
  for(const id of order) {
    const scene=chapters[id]
    scene.draw(press,state(id))
    for(const paint of scene.warm||[])paint(press)
    transfer()
    ready.add(id)
    for(const next of [id-1,id+1]){
      if(!ready.has(next))continue
      const edge=Math.min(id,next)
      const trip=turn(edge,edge+1)
      for(const q of samples[edge]){
        trip.q=q
        crossing(space,trip,state(edge),state(edge+1,elapsed(edge,q)))
      }
      transfer()
    }
  }
  self.postMessage({done:true})
  self.close()
}
