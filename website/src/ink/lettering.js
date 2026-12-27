// Hand-printed letters on the characters' paperwork. A nib lifts at each
// change of stroke, even across a single character, e.g. dotting an i.
const glyphs = {
  a:[24,'M18 15 C11 8 -1 27 6 32 Q13 36 20 13 Q15 23 19 32'],
  b:[24,'M10 1 Q5 17 3 32 Q13 36 20 21 C22 8 10 14 5 24'],
  c:[22,'M19 16 C14 6 1 21 4 29 Q7 36 18 29'],
  d:[25,'M18 15 C8 7 -2 31 7 32 Q16 33 23 1 Q18 18 18 32'],
  e:[22,'M5 24 C18 23 21 14 15 13 C4 12 -5 43 18 28'],
  f:[20,'M0 39 C10 39 5 0 17 1 Q21 1 20 7','M1 17 L18 16'],
  g:[24,'M19 17 C12 3 -3 32 6 32 Q14 33 20 14 C19 35 13 54 1 41'],
  h:[24,'M10 1 Q4 22 3 32 C9 16 24 -1 17 32'],
  i:[11,'M6 14 Q4 22 3 32','M8 5 L8 6'],
  j:[14,'M10 14 C7 31 9 49 -5 42','M12 5 L12 6'],
  k:[22,'M9 1 Q3 24 3 32','M21 13 L7 22 18 32'],
  l:[12,'M9 1 Q1 29 5 32'],
  m:[34,'M5 15 L3 32 Q15 1 14 21 L13 32 Q25 2 28 17 Q29 18 28 32'],
  n:[24,'M5 14 L3 32 C12 14 23 1 18 31'],
  o:[24,'M14 13 C6 9 -4 36 11 32 C22 30 25 12 13 13'],
  p:[24,'M8 13 L2 43','M7 23 C17 3 28 15 16 27 Q10 34 6 30'],
  q:[25,'M18 16 C9 7 0 28 5 31 Q11 36 21 13 Q17 22 15 43'],
  r:[19,'M5 14 L3 32 Q10 10 18 15'],
  s:[20,'M18 15 C14 8 -3 17 9 22 C25 28 7 37 2 30'],
  t:[19,'M11 3 Q-2 42 16 29','M1 14 L18 13'],
  u:[24,'M6 13 Q-2 52 21 14 L18 32'],
  v:[22,'M4 13 Q5 27 8 32 Q14 23 20 14'],
  w:[33,'M5 13 Q1 51 17 15 Q17 50 30 13'],
  x:[24,'M5 13 L18 31','M21 13 L2 32'],
  y:[24,'M5 12 Q6 45 21 14 C17 27 14 48 1 43'],
  z:[21,'M5 15 L20 13 3 32 19 32'],
  '!':[13,'M9 1 L4 22','M3 31 L3 32'],
  '?':[24,'M4 8 C6 -4 30 0 18 13 Q9 19 10 24','M9 31 L9 32'],
  '.':[10,'M4 31 L4 32'],
  ',':[10,'M5 31 L1 37'],
  ':':[11,'M6 15 L6 16','M4 31 L4 32'],
  '-':[19,'M3 22 L16 21'],
  '+':[26,'M3 19 L22 18','M14 8 L11 29'],
  '#':[27,'M10 2 L4 32','M22 3 L16 32','M4 12 L25 11','M2 23 L23 22'],
  '/':[20,'M20 2 L0 33'],
  0:[24,'M15 3 C5 3 -5 35 10 32 C20 32 27 2 14 3'],
  1:[17,'M3 9 L13 3 8 32'],
  2:[23,'M4 10 C17 -7 33 7 2 31 L20 31'],
  3:[22,'M5 7 C25 -7 25 13 10 16 C30 17 15 41 2 28'],
  4:[24,'M14 1 L2 22 22 21','M19 8 L16 32'],
  5:[22,'M22 4 L8 4 5 16 C27 5 20 40 2 29'],
  6:[24,'M20 3 C7 -1 -4 36 11 32 C24 31 24 6 4 22'],
  7:[23,'M5 3 L22 4 Q12 17 7 32'],
  8:[23,'M14 15 C28 4 11 -3 7 8 C4 14 24 23 17 30 C9 37 -6 28 14 15'],
  9:[23,'M20 13 C22 -3 6 2 5 15 Q7 27 20 12 L13 32'],
  ' ':[12],
}
export function lettering(line,group) {
  function width(text,height) {
    let n=0
    for(const ch of text.toLowerCase())n+=(glyphs[ch]||glyphs[' '])[0]+1.5
    return n*height/32
  }
  function write(text,x,y,height,q=1,color='#151210') {
    if(q<=0)return
    const scale=height/32
    let n=0
    group(x,y-height,0,scale,()=>{
      let shift=0
      for(const ch of text.toLowerCase()){
        const a=glyphs[ch]||glyphs[' '],pos=n++
        const start=q*text.length-pos
        if(start<=0)break
        group(shift,Math.sin(pos*7.7)*1.15,.032*Math.cos(pos*8),1,()=>{
          for(let j=1;j<a.length;j++){
            line(a[j],3.7,color,Math.min(1,start*(a.length-1)-j+1))
          }
        })
        shift+=a[0]+1.5
      }
    })
  }
  return {write,width}
}
