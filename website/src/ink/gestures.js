// Treat an inertial trackpad tail as part of the preceding gesture, including
// the common gap when the browser coalesces events. Don't accumulate requests
// while an earlier turn is playing.
export class WheelBurst {
  last = -Infinity
  used = 0
  sum = 0
  lastDelta = 0
  tail = false
  coasted = false
  selected = false

  read(delta,time) {
    if(!delta)return 0
    const direction=Math.sign(delta),value=Math.abs(delta)
    const gap=time-this.last
    this.last=time
    // A click can fall between the last big wheel event and a few delayed
    // crumbs. Keep only the direction across that click. A real wheel
    // detent or a fresh trackpad push should still work immediately.
    const detent=(this.selected&&value>=75&&gap>100) ||
      (this.coasted&&this.lastDelta<=8&&value>=100&&gap>80)
    const falling=this.used===direction && value<this.lastDelta
    const quiet=this.selected&&value<28?630:falling?540:380
    // Two or three small deltas can arrive as one *larger* delta after
    // a missed frame. Even their sum still belongs to the same coast.
    if(gap>quiet || detent || (gap>160 && (value>=48&&!falling||!this.used) && !this.tail)) {
      this.used=0
      this.sum=0
      this.tail=false
      this.coasted=false
      this.selected=false
    }
    if(this.used===direction) {
      // A fresh push through a trackpad coast has increasing energy. Never
      // revive an old request just because several crumbs add up to a line.
      // A slowing stroke is still the same stroke when an expensive frame
      // delays a large sample. Keep reversals and fresh impulses separate.
      if(falling||gap>150 && value<48)this.tail=true
      // Allow a deliberate second stroke without requiring a dead stop.
      // After losing almost all momentum, require two larger samples,
      // the second strong enough to rule out one delayed clump.
      const push=this.coasted&&this.lastDelta>=10&&value>=55&&value>this.lastDelta*1.14
      if(push||((gap>125||this.selected&&gap>100) && value>=Math.max(48,this.lastDelta*2.7))){
        this.used=0
        this.tail=false
        this.coasted=false
        this.sum=0
        this.selected=false
      } else {
        this.coasted||=value<=8
        this.lastDelta=value
        this.sum=0
        return 0
      }
    }
    this.lastDelta=value
    if(Math.sign(this.sum)!==direction)this.sum=0
    this.sum+=delta
    if(Math.abs(this.sum)<(this.used ? 52 : 30))return 0
    this.sum=0
    this.tail=false
    this.coasted=false
    this.selected=false
    this.used=direction
    return direction
  }

  claim(time) {
    if(time-this.last<1100) {
      if(!this.used)this.used=Math.sign(this.sum)
      this.sum=0
      this.last=time
      this.tail=true
      this.coasted=false
      this.selected=true
    }
  }
}

export function listen(page, commands) {
  const wheel=new WheelBurst()
  const directory=document.getElementById('workspaces')
  const zoomed=()=>window.visualViewport?.scale>1.01
  const free=()=>document.documentElement.classList.contains('reading')||zoomed()||directory.open
  const touchMode=()=>document.documentElement.toggleAttribute('data-zoomed',zoomed())
  touchMode()
  window.visualViewport?.addEventListener('resize',touchMode)
  addEventListener('wheel',e=>{
    if(e.defaultPrevented||e.metaKey||e.ctrlKey||e.altKey||e.shiftKey||free())return
    const unit=e.deltaMode===1?20:e.deltaMode===2?innerHeight:1
    if(!e.deltaY||Math.abs(e.deltaX)>Math.abs(e.deltaY))return
    e.preventDefault()
    const delta=e.deltaY*unit
    const direction=wheel.read(delta,e.timeStamp)
    if(direction)commands.step(direction,'wheel')
    if(!wheel.used&&Math.abs(wheel.sum)>=4)commands.pull(wheel.sum,'wheel')
    else if(wheel.used===Math.sign(delta))commands.push(delta)
  },{passive:false})

  let touch, suppress=-Infinity
  function end(){
    if(touch?.drag)commands.drop(0)
    touch=null
  }
  addEventListener('blur',end)
  document.addEventListener('visibilitychange',end)
  const chapter=target=>target.closest('a[href^="#"]:not([data-open])')
  function choose(anchor,time){
    wheel.claim(time)
    commands.open(anchor.hash.slice(1))
  }
  page.addEventListener('touchstart',e=>{
    end()
    if(free()||e.touches.length!==1)return
    const {clientX,clientY}=e.touches[0]
    touch={x:clientX,y:clientY,at:e.timeStamp,anchor:chapter(e.target),turn:commands.turnDirection(e.timeStamp)}
    suppress=-Infinity
  },{passive:true})
  page.addEventListener('touchmove',e=>{
    if(!touch||e.touches.length!==1||free())return end()
    const dx=Math.abs(e.touches[0].clientX-touch.x)
    const dy=touch.y-e.touches[0].clientY
    if(dx>12||Math.abs(dy)>12){
      suppress=e.timeStamp+600
      touch.moved=true
    }
    if(dx>22&&dx>Math.abs(dy))return end()
    if(!touch.drag&&(Math.abs(dy)<5||Math.abs(dy)<dx*1.25))return
    // A stroke begun while the last page is still landing must not carry
    // through into another chapter. An intentional reversal is allowed.
    if(touch.turn){
      if(Math.abs(dy)>=32&&Math.sign(dy)!==touch.turn){
        commands.step(-touch.turn,'touch')
        touch=null
      }
      return
    }
    touch.drag=true
    touch.distance=dy
    commands.pull(dy,'touch')
  },{passive:true})
  page.addEventListener('touchend',e=>{
    const start=touch
    touch=null
    if(start?.drag){
      const dy=start.distance
      const commit=!free()&&!e.touches.length&&Math.abs(dy)>=32
      commands.drop(commit?Math.sign(dy):0)
      if(commit||start.moved){
        suppress=e.timeStamp+450
        return
      }
    }
    // Some mobile browsers discard the compatibility click immediately
    // after a fast flick. A clean tap on a chapter wins over that flick.
    if(!start?.anchor||free()||e.touches.length||e.timeStamp<suppress||e.timeStamp-start.at>560)return
    const point=e.changedTouches[0]
    if(!point||Math.hypot(point.clientX-start.x,point.clientY-start.y)>10)return
    if(e.cancelable)e.preventDefault()
    suppress=e.timeStamp+450
    choose(start.anchor,e.timeStamp)
  },{passive:false})
  page.addEventListener('touchcancel',end)
  page.addEventListener('click',e=>{
    if(free()||e.ctrlKey||e.altKey||e.metaKey||e.shiftKey)return
    if(e.detail&&e.timeStamp<suppress){
      e.preventDefault()
      e.stopPropagation()
      return
    }
    const a=chapter(e.target)
    if(!a)return
    e.preventDefault()
    choose(a,e.timeStamp)
  },true)
  addEventListener('keydown',e=>{
    if(e.defaultPrevented||e.altKey||e.ctrlKey||e.metaKey||free())return
    const {target,key}=e
    if(target.isContentEditable||target.closest?.('input,textarea,select'))return
    // Let Escape dismiss an open dialog or leave browser zoom by itself.
    // On the story it freezes the drawing without moving to another page.
    if(key==='Escape'&&!e.repeat&&!e.isComposing)return commands.toggleMotion()
    const space=key===' '&&!target.closest?.('button,[role=button]')
    const up=key==='PageUp'||key==='ArrowUp'||(space&&e.shiftKey)
    const down=key==='PageDown'||key==='ArrowDown'||(space&&!e.shiftKey)
    if(!up&&!down&&key!=='Home'&&key!=='End')return
    e.preventDefault()
    if(e.repeat)return
    wheel.claim(e.timeStamp)
    if(up||down)commands.step(up?-1:1)
    else commands.open(key==='Home'?'org':'world')
  })
}
