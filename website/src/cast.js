import {tower} from './towers.js'
import pieces from './pieces.json'

export const clamp = n => Math.max(0, Math.min(1,n))
export const smooth = n => clamp(n)**2*(3-2*clamp(n))
const mix = (a,b,t) => a+(b-a)*t
const unit = 24
const width = p => Math.max(...p.cells.map(c=>c[0]))+1
const rgb = (color,k) => '#' + color.slice(1).match(/../g).map(c=>Math.round(mix(parseInt(c,16),k<0?0:255,Math.abs(k))).toString(16).padStart(2,'0')).join('')

// Draw each sprite once on its own pixel grid. The eyes animate separately.
function pixelSprite(piece) {
  const sprite = document.createElement('canvas')
  sprite.width = width(piece)*unit+4
  sprite.height = 2*unit+4
  const ctx = sprite.getContext('2d')
  const rect=(x,y,w,h,c)=>{
    ctx.fillStyle=c
    ctx.fillRect(x+2,y+2,w,h)
  }
  const base=piece.color
  for (const [x,y] of piece.cells) rect(x*unit-1,y*unit-1,unit+2,unit+3,'#05061c')
  for (const [x,y] of piece.cells) {
    ctx.save()
    ctx.translate(x*unit,y*unit)
    rect(0,0,24,24,rgb(base,-.41))
    rect(0,0,24,22,rgb(base,-.18))
    rect(0,0,22,22,rgb(base,.28))
    rect(2,2,20,19,base)
    rect(1,1,21,1,rgb(base,.52))
    rect(1,1,1,19,rgb(base,.42))
    rect(2,20,20,1,rgb(base,-.05))
    rect(3,3,4,1,rgb(base,.46))
    rect(3,4,1,2,rgb(base,.42))
    ctx.restore()
  }
  const [x,y]=piece.eye.map(t=>Math.round(t*unit))
  if (x%unit===0 || y%unit===0) {
    rect(x-10,y-8,20,16,base)
  }
  return sprite
}
const formations=[
  {slots:[[6,1.65,1.16],[3.32,5.08,1.07],[8.73,5.08,1.07],[1.94,8.57,1.05],[5.98,8.57,1.05],[10,8.57,1.05]],links:[[0,1],[0,2],[1,3],[1,4],[2,5]]},
  {slots:[[6,1.62,1.16],[9.92,5.15,1.05],[2.12,5.15,1.04],[8.5,8.6,1.05],[6,5.15,1.04],[3.47,8.6,1.05]],links:[[0,2],[0,4],[0,1],[2,5],[1,3]]},
  {slots:[[3.55,1.73,1.11],[3.55,8.56,1.08],[8.45,1.73,1.1],[2,5.15,1.01],[10,5.15,1.01],[8.45,8.56,1.06]],links:[[0,2],[0,3],[2,4],[3,1],[4,5],[1,5]]}
]
const scenes=[
  {slots:[[6,1.05,.86],[1.68,5.17,1.05],[10.23,5.17,.92],[2,9.33,.84],[6,9.33,.89],[10,9.33,.84]],links:[[0,1],[0,2],[1,3],[1,4],[2,5],[2,4]]},
  {slots:[[1.47,1.9,.95],[10.53,5.4,1.05],[10.57,1.9,.95],[1.44,5.4,.84],[1.42,8.92,.86],[10.56,8.92,.86]],links:[[0,2],[2,1],[1,3],[3,4],[4,5]]},
  {slots:[[6,1.49,1.26],[1.96,5.27,1.12],[10.11,5.14,1.08],[.89,8.89,.59],[10.83,8.7,.67],[6,9.69,.67]],links:[[0,1],[0,2],[1,3],[2,4],[1,5],[2,5]]}
]
const lerpSlots=(a,b,t)=>a.map((s,i)=>s.map((v,j)=>mix(v,b[i][j],t)))
const bitmaps=pieces.map(pixelSprite)
const bases=pieces.map((p,i)=>tower(p.color,[-1,1,-1,1,1,-1][i],i))
export class Cast {
  constructor(canvas) {
    this.canvas=canvas
    this.ctx=canvas.getContext('2d')
    this.layout=0
    this.current=formations[0].slots
    this.sheets=[]
    this.start=-10000
  }
  resize() {
    const {width:w,height:h}=this.canvas.getBoundingClientRect()
    const quality = Math.min(2,window.devicePixelRatio || 1,1600/w)
    this.canvas.width=Math.round(w*quality)
    this.canvas.height=Math.round(h*quality)
    this.scale=this.canvas.width/13.68
    this.ctx.setTransform(this.scale,0,0,this.scale,this.scale*.84,this.scale*.737)
  }
  shuffle(time,instant) {
    this.layout=(this.layout+1)%formations.length
    this.prev=this.current
    this.start=instant?-10000:time
  }
  draw(progress,time) {
    const ctx=this.ctx
    const base=formations[this.layout]
    const jump=clamp((time-this.start)/780)
    this.current=jump<1 ? lerpSlots(this.prev,base.slots,smooth(jump)) : base.slots
    const floor=Math.floor(progress), frac=progress-floor
    const a=floor===0?{...base,slots:this.current}:scenes[floor-1]
    const b=scenes[floor]||a
    const pose=lerpSlots(a.slots,b.slots,frac)
    ctx.clearRect(-1,-1,14,23)
    for (let i=0;i<pose.length;i++){
      const sin=Math.sin((time/970+i*2.35))
      const weight=i%2===0?1:-1
      pose[i][1]+=sin*.054*clamp(3-progress)+Math.sin(jump*Math.PI)*weight*.54
      pose[i][0]+=Math.sin(frac*Math.PI)*weight*.38
      pose[i][2]*=1-.19*Math.sin(Math.PI*jump)-.09*Math.sin(frac*Math.PI)
    }
    if(progress>2.42){
      ctx.save()
      ctx.globalAlpha=smooth((progress-2.42)/.58)
      for (const i of [0,1,2,3,4,5]){
        const [x,y,s]=pose[i]
        ctx.drawImage(bases[i],x-s+[0,0,.91,0,.4,.45][i]*s,y+.63*s,2*s,13*s)
      }
      ctx.restore()
    }
    const sw=1-Math.sin(jump*Math.PI)
    if(frac<1) this.connect(pose,a.links,time,sw*(1-frac),floor)
    if(frac>0) this.connect(pose,b.links,time,frac,floor+1)
    for (const i of [3,4,5,1,2,0]){
      const [x,y,s]=pose[i], piece=pieces[i]
      ctx.save()
      ctx.translate(x,y)
      ctx.rotate(Math.sin(frac*Math.PI)*(i%2?.13:-.13))
      ctx.scale(s,s)
      const glow=ctx.createRadialGradient(0,0,.7,0,0,2.07)
      glow.addColorStop(0,piece.color+(progress>1?'3a':'20'))
      glow.addColorStop(1,piece.color+'00')
      ctx.fillStyle=glow
      ctx.fillRect(-2.1,-2.1,4.2,4.2)
      const sprite=(level,alpha)=>{
        ctx.globalAlpha=clamp(alpha)
        const sheet=this.sheets[level-1]
        if (sheet) {
          ctx.imageSmoothingEnabled=true
          ctx.drawImage(sheet,i%3*576,i<3?0:460,576,460,-2,-1.5972,4,3.1944)
        } else {
          const w=width(piece), p=bitmaps[i]
          ctx.imageSmoothingEnabled=false
          ctx.drawImage(p,-w/2-2/unit,-1-2/unit,p.width/unit,p.height/unit)
          const look=Math.round(Math.sin(time/1402+i)*.76)
          const blink=((time+i*1340)%5120)<140 && time>0
          const height=blink?2:9
          for(const dx of [-5,5]){
            ctx.fillStyle='#101029'
            ctx.fillRect(piece.eye[0]-w/2+(dx-2+look)/unit,piece.eye[1]-1-.04-height/(2*unit),4/unit,height/unit)
          }
        }
      }
      sprite(floor,1-smooth((frac-.32)/.45))
      if(frac>.19) sprite(floor+1,smooth((frac-.19)/.45))
      ctx.restore()
    }
    if(progress<1)this.sparkle(ctx,time,progress)
  }
  connect(pose,links,time,alpha,level) {
    if(alpha<.001)return
    const ctx=this.ctx
    ctx.save()
    ctx.lineJoin='round'
    ctx.lineWidth=.052
    ctx.strokeStyle=['#a8a6e2','#aebafc','#89edff','#a2ffdd'][level]
    if(level>1) {
      ctx.shadowBlur=10
      ctx.shadowColor='#36dfff'
    }
    const paths=new Path2D()
    for(const [a,b] of links) {
      const [x,y]=pose[a], [u,v]=pose[b]
      paths.moveTo(x,y)
      if(level===3) {
        const endX=b===5?6:u, endY=b===5?7.68:v
        paths.bezierCurveTo(x,y+1.95,endX,endY-1.9,endX,endY)
        continue
      } else if (Math.abs(y-v)>.24) {
        const mid=(y+v)*.5
        paths.lineTo(x,mid)
        paths.lineTo(u,mid)
      }
      paths.lineTo(u,v)
    }
    if(level===3){
      ctx.globalAlpha=alpha
      ctx.strokeStyle='#1b1b42'
      ctx.lineWidth=.14
      ctx.stroke(paths)
      ctx.strokeStyle='#61f9d5'
      ctx.lineWidth=.065
    }
    ctx.globalAlpha=alpha*(level===3 ? 1 : level? .58:.92)
    if(!level)ctx.setLineDash([.14,.12])
    ctx.stroke(paths)
    if(level) {
      ctx.globalAlpha=alpha
      ctx.lineWidth=level===3?.092:.062;ctx.strokeStyle='white'
      ctx.setLineDash([.21,2.4])
      ctx.lineDashOffset=-time*.0016
      ctx.stroke(paths)
    }
    ctx.restore()
  }
  sparkle(ctx,time,p) {
    ctx.save()
    const stars=[[1.92,2.33,.092],[9.73,1.49,.082],[5.96,5.13,.052],[11.68,6.54,.068],[.32,6.56,.055],[8,9.98,.058],[.71,3.39,.046]]
    for(const [i,[x,y,r]] of stars.entries()){
      ctx.fillStyle=i%2?'#fce398':'#fff'
      ctx.globalAlpha=clamp(1-p)*(.75+.25*Math.sin(i+time*.003))
      ctx.fillRect(x-2.5*r,y-r/2,5*r,r)
      ctx.fillRect(x-r/2,y-2.5*r,r,5*r)
      ctx.fillRect(x-1*r,y-1*r,2*r,2*r)
    }
    ctx.restore()
  }
}
