// The first landscape is a low-resolution drawing, sized to land on whole pixels.
export function paintNight(canvas, width, height) {
  const scale = Math.max(2, Math.round(width / 510))
  const w = canvas.width = Math.ceil(width / scale)
  const h = canvas.height = Math.ceil(height / scale)
  const ctx = canvas.getContext('2d')
  let seed = 391
  const rand = () => (seed = Math.imul(seed, 16807) >>> 0) / 4294967296
  const put = (x,y,w,h,c) => {
    ctx.fillStyle = c
    ctx.fillRect(Math.floor(x),Math.floor(y),Math.floor(w),Math.floor(h))
  }
  const sky = ctx.createLinearGradient(0,0,0,h)
  ;['#070819','#0a0b21','#101034','#231d55','#6c4291','#191230'].forEach((s,i) =>
    sky.addColorStop([0,.42,.64,.78,.9,1][i],s))
  put(0,0,w,h,sky)
  const glow = ctx.createRadialGradient(.65*w,.95*h,0,.65*w,.95*h,.51*w)
  glow.addColorStop(0,'#6445df35')
  glow.addColorStop(1,'#4822d000')
  put(0,0,w,h,glow)
  const clear = (x,y) => {
    if (y<.12) return (x<.17 || x>.73)
    if (width<=height || width<=740) return x>.07&&x<.93&&y<.47
    return x>.077 && x<.434 && y>.19 && y<.75
  }
  // Scattered points, with the brightest stars near the edges.
  for(let i=0;i<w*h/530;i++){
    const x=rand()*w,y=rand()*h*.89
    if (clear(x/w,y/h))continue
    put(x,y,1,1,['#575393','#373564','#534c87','#353261','#777ba9'][i%5])
  }
  for(const [x,y] of [[.06,.27],[.285,.18],[.447,.323],[.537,.18],[.941,.219],[.953,.527],[.065,.697],[.4,.718],[.823,.127],[.18,.783],[.329,.616],[.538,.557],[.843,.69]]){
    if(clear(x,y))continue
    put(x*w-1,y*h,3,1,'#7f83c2')
    put(x*w,y*h-1,1,3,'#7f83c2')
    put(x*w,y*h,1,1,'#f3f5ff')
  }
  // Wisps of cloud.
  for(let i=0;i<34;i++){
    const x=rand()*w,y=h*(.745+rand()*.16)
    for(let n=0;n<6;n++) put(x+n*4,y-rand()*3,rand()*25,1,'#8471d218')
  }
  const profile = (line,x) => {
    const k=line.findIndex(p=>x<=p[0])
    if(k<=0)return line[0][1]
    const [xa,ya]=line[k-1], [xb,yb]=line[k]
    return ya+(x-xa)/(xb-xa)*(yb-ya)
  }
  function mountain(line,c,top,texture) {
    let noise=0,last
    for(let x=0;x<w;x++){
      noise=noise*.88+rand()*1.7-.85
      let y=Math.round(h*profile(line,x/w)+noise)
      put(x,y,1,h,c)
      if(!last||last>=y) {
        put(x,y,1,1+rand()*2,top)
        if(texture) for(let j=1;j<rand()*6;j++) put(x-j,y+2*j,1,2,texture)
      }
      last=y
    }
  }
  mountain([[0,.77],[.04,.805],[.087,.771],[.17,.843],[.217,.807],[.31,.865],[.37,.841],[.425,.878],[.5,.861],[.57,.899],[.657,.867],[.7,.876],[.79,.815],[.85,.846],[.937,.772],[1,.822]],'#3e307d','#805abe','#564494')
  mountain([[0,.811],[.08,.88],[.12,.84],[.19,.885],[.235,.842],[.34,.903],[.46,.888],[.54,.927],[.67,.88],[.73,.902],[.847,.84],[.87,.855],[.951,.804],[1,.777]],'#231d51','#51408c','#362769')
  function tree(x,y,z,c) {
    put(x,y-z,1,z,c)
    for(let m=2;m<z;m++){
      const n = Math.floor(m*.19*(.6+(m%5)*.11) + rand()*.65)
      put(x-n,y-z+m,n*2+1,1,c)
    }
  }
  for(let row=0;row<3;row++){
    const c=['#171339','#0d0e28','#07091b'][row]
    for(let x=0;x<w;x++){
      const edge=Math.abs(x/w-.51)*2
      const y=h*(.945+.035*row-.088*edge**2)+Math.sin(x*.046+row)*2
      const z=rand()*(.026+.035*edge**4)*h
      if(rand()<.52)tree(x,y,Math.round(z),c)
      put(x,y,1,h,c)
    }
    for(const i of [0,.013,.043,.071,.095,.135,.881,.913,.947,.976,.996])
      tree(Math.floor(w*i+rand()*5),.95*h,Math.round(h*(.16*rand()+.085)*Math.abs(i-.50)*2),c)
  }
}
